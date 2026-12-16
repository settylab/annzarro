"""Rate limits of the agent interface, each counted where the party it limits can be told apart (M2-CONTRACT 3i, 3j).

**A party that has proved itself** (a grant) is counted once for the whole server. :data:`BUDGETS` is the one table of the calls it may
make in 60 seconds, by kind; the counts and the one wait per grant live in ``<state_dir>/run/limits.json`` (0600, through
``atomic_store`` and its lock; it goes with the run directory). Counting and spending are one locked step, so two workers at the edge
cannot both pass. The windows are 60 seconds of wall-clock time, the same in every worker; a stamp more than a window ahead of now is
dropped, so a clock set back locks nobody out. Each worker keeps the calls it counted in memory in front of the file: it refuses earlier
from them and never admits more. A count that cannot be written refuses the request: it never passes uncounted (:class:`Unavailable`).

**A caller that has proved nothing** writes nothing (3h item 7). The one count left for it is a pairing code's tries
(:func:`code_try`), made only by who already holds the half that finds the code. It is counted once for the whole server, in the same
file under ``"codes"``, by the code's finder. A try that finds no code never gets here, and a refused try writes nothing.
"""
from __future__ import annotations

import collections
import math
import os
import secrets
import threading
import time

from annzarro.agent.wait import WAIT_MAX_S
from annzarro.server import atomic_store

Budget = collections.namedtuple("Budget", "per_minute tools")

#: The calls a grant may make in 60 seconds, by kind (3i item 1): the numbers. Which tool spends which budget is written on the tool's
#: own entry (``tools.Tool.budget``), and :func:`declare` makes :data:`BUDGETS` from them.
PER_MINUTE = {"read": 60, "work": 12, "wait": 20, "draw": 6, "propose": 6, "figures": 40}
#: calls that are not tools but spend a budget
NOT_TOOLS = {"figures": ("resources/read",)}
#: The one source of the refusals, ``whoami.limits``, the tool descriptions and the table on the agents page. ``name:stats`` is a call
#: of ``name`` with ``stats`` true.
BUDGETS = {name: Budget(count, NOT_TOOLS.get(name, ())) for name, count in PER_MINUTE.items()}


def declare(tools):
    """Make :data:`BUDGETS` from ``{tool: (budget, stats budget)}``, in the order of the table (so a page lists them as the table does)."""
    held = {name: [] for name in PER_MINUTE}
    for tool, (budget, with_stats) in tools.items():
        if with_stats:
            held[with_stats].append(f"{tool}:stats")
        if budget:
            held[budget].append(tool)
    for name, count in PER_MINUTE.items():
        BUDGETS[name] = Budget(count, tuple(held[name]) + NOT_TOOLS.get(name, ()))


CODE_TRIES = 10          # slow tries of one pairing code, a minute, for the whole server (chosen)
WINDOW_S = 60
WAITS_PER_USER = 2
WAIT_MARK_S = WAIT_MAX_S + 5      # the longest wait and a margin: frees a mark whose worker died
MAX_GRANTS = 2000
FILE = "limits.json"

clock = time.time       # wall-clock time: the one clock every worker shares

_lock = threading.Lock()
_counted = {name: {} for name in PER_MINUTE}      # budget -> grant -> stamps this worker put into the file


class Unavailable(Exception):
    """The count could not be written (a full disk, a read-only state directory, a lock that did not come): the request is refused."""


def _path(config) -> str:
    from . import owner
    return str(owner.run_dir(config) / FILE)


def budget_of(tool, args):
    """The budget one call of ``tool`` spends, or None (``pair``, whose caller has no grant)."""
    wanted = f"{tool}:stats" if isinstance(args, dict) and args.get("stats") is True else tool
    for key in (wanted, tool):
        for name, budget in BUDGETS.items():
            if key in budget.tools:
                return name
    return None


def _fresh(stamps, now):
    return [t for t in stamps if isinstance(t, (int, float)) and now - WINDOW_S < t <= now + WINDOW_S]


def _until_room(stamps, limit, now) -> int:
    """The seconds until a window that holds ``stamps`` (at least ``limit``) has room for one more."""
    return max(1, math.ceil(sorted(stamps)[len(stamps) - limit] + WINDOW_S - now))


def _spend(config, budget, grant, now):
    """The locked step on the server's file: None when the call was counted, else the seconds until one fits (nothing is written)."""
    path, limit = _path(config), BUDGETS[budget].per_minute
    try:
        with atomic_store.locked(path):
            try:
                data = atomic_store.read_json(path, {})
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            rows = data.get(budget) if isinstance(data.get(budget), dict) else {}
            data[budget] = rows
            calls = _fresh(rows.get(grant, []), now)
            if len(calls) >= limit:
                return _until_room(calls, limit, now)
            rows[grant] = calls + [now]
            for stale in [k for k, v in rows.items() if k != grant and not _fresh(v, now)]:
                del rows[stale]
            if len(rows) > MAX_GRANTS:       # the oldest go
                for old in sorted(rows, key=lambda k: max(rows[k]))[:len(rows) - MAX_GRANTS]:
                    del rows[old]
            atomic_store.write_json(path, data, durable=False)
            return None
    except (OSError, atomic_store.LockTimeout, TypeError, ValueError):
        raise Unavailable() from None


def take(config, grant, budget):
    """Spend one call of ``grant``'s ``budget`` for the whole server: None, or the seconds until one fits. A refused call spends
    nothing and writes nothing. Raises Unavailable."""
    now, limit = clock(), BUDGETS[budget].per_minute
    counted = _counted[budget]
    with _lock:
        mine = _fresh(counted.get(grant, []), now)
    if len(mine) >= limit:
        return _until_room(mine, limit, now)
    wait = _spend(config, budget, grant, now)
    if wait is None:
        with _lock:
            counted[grant] = _fresh(counted.get(grant, []), now) + [now]
            if len(counted) > MAX_GRANTS:
                for stale in [k for k, v in counted.items() if not _fresh(v, now)]:
                    del counted[stale]
    return wait


def code_try(config, finder):
    """Count one slow try of the code ``finder`` finds, for the whole server: None when it may be made, else the seconds to wait. A
    refused try is not counted and writes nothing, so a limit delays and never grows. A count is dropped once it is stale or its code is
    no longer in the store. Raises Unavailable."""
    from . import store
    path = _path(config)
    try:
        with atomic_store.locked(path):
            now = clock()
            try:
                data = atomic_store.read_json(path, {})
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            rows = data.get("codes") if isinstance(data.get("codes"), dict) else {}
            tries = _fresh(rows.get(finder, []), now)
            if len(tries) >= CODE_TRIES:
                return _until_room(tries, CODE_TRIES, now)
            # read inside this lock, past every cache: a code made a moment ago must not lose its count
            codes = atomic_store.read_json(store.path(config), {}).get("codes", {})
            live = {entry.get("finder") for entry in codes.values()}
            data["codes"] = {k: v for k, v in rows.items() if k in live and _fresh(v, now)}
            data["codes"][finder] = tries + [now]
            atomic_store.write_json(path, data, durable=False)
            return None
    except (OSError, atomic_store.LockTimeout, AttributeError, TypeError, ValueError):
        raise Unavailable() from None


def wait_room(config) -> int:
    """How many waits the whole server gives at one time: a quarter of the request threads that really serve, and at least one (3d).
    Under gunicorn that is the master's workers (``server.workers``, else ``min(2 x CPUs + 1, 4)``) times ``server.threads`` (else 4), as
    ``gunicorn_config`` resolves them; any other server (``annzarro start``: waitress, one process) has one worker and ``server.threads``
    (else the waitress default). A value that is not a positive number counts as unset."""
    from . import owner

    def number(name):
        try:
            value = int(config.get(name) or 0)
        except (TypeError, ValueError):
            return 0
        return value if value > 0 else 0
    if owner.under_gunicorn():
        workers = number("workers") or min((os.cpu_count() or 1) * 2 + 1, 4)
        threads = number("threads") or 4
    else:
        workers = 1
        from annzarro.server.server import WAITRESS_THREADS
        threads = number("threads") or WAITRESS_THREADS
    return max(1, workers * threads // 4)


def _live_marks(marks, now):
    """``{grant: user}`` of the marks still alive. A mark is ``{"until", "user"}``; a stamp from beyond a window ahead is not alive."""
    live = {}
    for grant, mark in marks.items():
        until = mark.get("until") if isinstance(mark, dict) else None
        if isinstance(until, (int, float)) and now < until <= now + WAIT_MARK_S + WINDOW_S:
            live[grant] = mark.get("user")
    return live


class Taken(str):
    """What :func:`begin_wait` answers. ``"given"`` carries the mark that was written (only the wait that took it may remove it,
    :func:`end_wait`); ``"own"`` carries ``retry_after``, the seconds the grant's live mark has left."""
    mark = None
    retry_after = None


def begin_wait(config, grant, user) -> str:
    """Take the mark of a wait, in one locked step that counts the live marks in all and of this user (3d): ``"given"`` (the caller may
    wait, and ends it with :func:`end_wait`), ``"own"`` (this grant already waits: the agent's own mistake), or ``"busy"`` (no room: the
    caller answers at once). A mark frees itself after 30 seconds. Raises Unavailable."""
    path, now = _path(config), clock()
    try:
        with atomic_store.locked(path):
            try:
                data = atomic_store.read_json(path, {})
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            marks = data.get("waiting") if isinstance(data.get("waiting"), dict) else {}
            live = _live_marks(marks, now)
            if grant in live:
                own = Taken("own")
                own.retry_after = max(1, math.ceil(marks[grant]["until"] - now))
                return own
            if len(live) >= wait_room(config) or sum(1 for u in live.values() if u == user) >= WAITS_PER_USER:
                return "busy"
            data["waiting"] = {g: marks[g] for g in live}
            mark = secrets.token_hex(8)
            data["waiting"][grant] = {"until": now + WAIT_MARK_S, "user": user, "id": mark}
            atomic_store.write_json(path, data, durable=False)
            given = Taken("given")
            given.mark = mark
            return given
    except (OSError, atomic_store.LockTimeout, TypeError, ValueError):
        raise Unavailable() from None


def end_wait(config, grant, taken=None) -> None:
    """End a wait. With ``taken`` (what :func:`begin_wait` returned) only that wait's own mark is removed: a wait that overran its 30
    seconds must not remove the mark of a newer wait of the same grant."""
    path = _path(config)
    try:
        with atomic_store.locked(path):
            data = atomic_store.read_json(path, {})
            marks = data.get("waiting") if isinstance(data, dict) and isinstance(data.get("waiting"), dict) else {}
            mark = marks.get(grant)
            if mark is not None and (taken is None or getattr(taken, "mark", None) is None
                                     or (isinstance(mark, dict) and mark.get("id") == taken.mark)):
                del marks[grant]
                atomic_store.write_json(path, data, durable=False)
    except (OSError, atomic_store.LockTimeout, TypeError, ValueError):
        pass            # the mark frees itself


def clear(config) -> None:
    """The counts and the decoy secret go with the run directory's other state (a start, a clean stop)."""
    from . import owner
    for name in (FILE, "prove-decoy.key"):          # the lock file holds nothing and stays: workers of one start may hold it
        try:
            os.unlink(owner.run_dir(config) / name)
        except OSError:
            pass


def reset(config=None):
    """Forget this process's counts, and with ``config`` the server's too (tests: a second worker is a process with empty memory)."""
    with _lock:
        for counted in _counted.values():
            counted.clear()
    if config is not None:
        clear(config)
