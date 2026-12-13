"""Rate limits of the agent interface, counted once for the whole server (M2-CONTRACT 3c, 2).

Tool calls per grant (6 a minute; ``describe_dataset`` with ``stats`` spends 3) and the one wait per grant live in
``<state_dir>/run/limits.json`` (0600, through ``atomic_store`` and its lock; it goes with the run directory). Counting and spending are
one locked step, so two workers at the edge cannot both pass. The windows are 60 seconds of wall-clock time, the same in every worker; a
stamp more than a window ahead of now is dropped, so a clock set back locks nobody out. Each worker keeps a counter in memory in front of
the file, with the same limit: once a worker has seen a grant's limit in the window it refuses without touching the file. A count that
cannot be written refuses the request: it never passes uncounted (:class:`Unavailable`).

A caller who has **not proved itself** (a pairing code to try) is counted in the worker's memory alone (:func:`unproven`; M2-CONTRACT 3h
item 7): a refusal writes nothing, one entry per key, ``MAX_UNPROVEN`` keys, the oldest out. With N workers a caller gets up to N times
the limit, which the guessing arithmetic of the codes allows for.
"""
from __future__ import annotations

import collections
import os
import secrets
import threading
import time

from annzarro.agent.wait import WAIT_MAX_S
from annzarro.core import read_guard
from annzarro.server import atomic_store

PER_MINUTE = 6          # calls per agent and minute (amendment 1, limits)
STATS_COST = 3          # ``describe_dataset`` with ``stats`` reads columns: it spends this many calls
WINDOW_S = 60
WAITS_PER_USER = 2
WAIT_MARK_S = WAIT_MAX_S + 5      # the longest wait and a margin: frees a mark whose worker died
MAX_GRANTS = 2000
MAX_UNPROVEN = 10_000      # chosen
FILE = "limits.json"

clock = time.time       # wall-clock time: the one clock every worker shares

_lock = threading.Lock()
_tries = {"calls": {}, "reads": {}}
_unproven = collections.OrderedDict()      # key -> (window, count)


class Unavailable(Exception):
    """The count could not be written (a full disk, a read-only state directory, a lock that did not come): the request is refused."""


def _path(config) -> str:
    from . import owner
    return str(owner.run_dir(config) / FILE)


def address_key(prefix: str, address) -> str:
    """``prefix:address``, an IPv6 address counted by its /64 (one host holds a whole /64), as the reads' fair share does."""
    return f"{prefix}:{read_guard.address_requester(address or '')}"


def _fresh(stamps, now):
    return [(t, c) for t, c in stamps if now - WINDOW_S < t <= now + WINDOW_S]


def unproven(key, limit):
    """One try of a caller who has proved nothing: None when it fits its ``limit`` a minute, else the seconds until it does again.
    Refused tries are not counted, so a limit delays and never grows."""
    now = clock()
    window = int(now // WINDOW_S)
    with _lock:
        seen, count = _unproven.get(key, (window, 0))
        if seen != window:
            count = 0
        if count >= limit:
            return max(1, int((window + 1) * WINDOW_S - now) + 1)
        _unproven[key] = (window, count + 1)
        _unproven.move_to_end(key)
        while len(_unproven) > MAX_UNPROVEN:
            _unproven.popitem(last=False)
    return None


def _in_memory(section, key, cost, limit, now) -> bool:
    """Count this try when it fits, and say whether it did."""
    with _lock:
        calls = _fresh(_tries[section].get(key, []), now)
        fits = sum(c for _, c in calls) + cost <= limit
        if fits:
            calls.append((now, cost))
        _tries[section][key] = calls
        if len(_tries[section]) > 2 * MAX_GRANTS:
            for stale in [k for k, v in _tries[section].items() if not _fresh(v, now)]:
                del _tries[section][stale]
        return fits


def _spend(config, section, key, cost, limit, now) -> bool:
    path = _path(config)
    try:
        with atomic_store.locked(path):
            try:
                data = atomic_store.read_json(path, {})
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            rows = data.get(section) if isinstance(data.get(section), dict) else {}
            data[section] = rows
            calls = _fresh([tuple(x) for x in rows.get(key, []) if isinstance(x, (list, tuple)) and len(x) == 2], now)
            if sum(c for _, c in calls) + cost > limit:
                return False
            calls.append((now, cost))
            rows[key] = [list(x) for x in calls]
            for stale in [k for k, v in rows.items() if k != key and not _fresh([tuple(x) for x in v], now)]:
                del rows[stale]
            if len(rows) > MAX_GRANTS:       # the oldest go
                newest = {k: max((x[0] for x in v), default=0) for k, v in rows.items()}
                for old in sorted(newest, key=newest.get)[:len(rows) - MAX_GRANTS]:
                    del rows[old]
            atomic_store.write_json(path, data, durable=False)
            return True
    except (OSError, atomic_store.LockTimeout, TypeError, ValueError):
        raise Unavailable() from None


def take(config, key, cost=1) -> bool:
    """Spend ``cost`` calls of grant ``key``'s minute for the whole server; False when that would pass the limit. Raises Unavailable."""
    now = clock()
    if not _in_memory("calls", key, cost, PER_MINUTE, now):
        return False
    return _spend(config, "calls", key, cost, PER_MINUTE, now)


def take_read(config, key, limit) -> bool:
    """One figure read of grant ``key``, of ``limit`` a minute for the whole server, counted apart from the tool calls
    (DECISIONS 2026-12-12, "Figure reads are metered on their own"). Raises Unavailable."""
    now = clock()
    if not _in_memory("reads", key, 1, limit, now):
        return False
    return _spend(config, "reads", key, 1, limit, now)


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


class Given(str):
    """``"given"``, with the mark that was written: only the wait that took it may remove it (:func:`end_wait`)."""
    mark = None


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
                return "own"
            if len(live) >= wait_room(config) or sum(1 for u in live.values() if u == user) >= WAITS_PER_USER:
                return "busy"
            data["waiting"] = {g: marks[g] for g in live}
            mark = secrets.token_hex(8)
            data["waiting"][grant] = {"until": now + WAIT_MARK_S, "user": user, "id": mark}
            atomic_store.write_json(path, data, durable=False)
            given = Given("given")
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
        for section in _tries.values():
            section.clear()
        _unproven.clear()
    if config is not None:
        clear(config)
