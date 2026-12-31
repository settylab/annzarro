"""Owner proof (amendment 4): the run directory, the run file, the local handshake, unlock keys and owner tokens.

With login off there is one agent user, the owner, and a page is the owner's only when it holds an owner token. The proof that a
requester is the operating-system user who started this server is a per-run secret in a file only that user can read
(``<state_dir>/run/agent-<instance>.json``, 0600 in a 0700 directory). The secret never travels: both sides prove they know it with
HMAC-SHA256 (wire encoding: M2-CONTRACT section 4a). What the proof buys is two things and nothing more: an unlock key for a page, and
a request of an agent on this computer, which waits for the user's Allow. It cannot allow an agent.

Everything several workers must agree on (used nonces, unlock keys, owner tokens) is in small JSON files of the run directory, changed
under ``atomic_store`` locks; the run directory is emptied at start and at a clean stop.

A caller that has proved nothing makes this module write nothing (M2-CONTRACT 3h item 7): the server's handshake nonce is stateless (4
random bytes, the time and a MAC under the run's secret) and is recorded only once a client proof over it has verified; an unlock key
is compared before anything is written. Secrets of 128 bits or more need no guessing limit, so a right one is accepted whatever wrong
ones came before.

Owner tokens live in ``<state_dir>/run/owner-tokens.json``: only the SHA-256 of a token is stored, so a copy of the file is not a
token. The file is in the run directory, which the server empties at start and at a clean stop, so a token ends with the server.
Workers read the file through ``files.cached`` (one ``stat`` per request, and a fresh read while the file is young).
"""
from __future__ import annotations

import atexit
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
import shlex
import stat
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from annzarro.agent import wire
from annzarro.server import atomic_store
from annzarro.server.policy import agents as settings
from annzarro.utils import process
from annzarro.utils.loopback import is_loopback
from . import forms, versions
from .files import cached
from .instance import state_dir
from annzarro.utils import private_files, windows_access

logger = logging.getLogger(__name__)

RUN_DIR = "run"
TOKENS_FILE = "owner-tokens.json"
TOKEN_PREFIX = "azown_"
HEADER = wire.OWNER_HEADER
#: Tokens kept at once; the oldest go first (a page that was locked or closed does not hand its token back).
MAX_TOKENS = 20
#: An owner token ends (M3 contract section 11): ``agent.owner_max_age_h`` after the unlock whatever is done with it, and after
#: ``agent.owner_idle_h`` without an accepted request. A use is written at most once in ``USED_WRITE_S``, so that a poll is not a write.
USED_WRITE_S = 300           # chosen


def run_dir(config) -> Path:
    return state_dir(config) / RUN_DIR


class Problem(str):
    """Why agent features stay off, for the log and the page. The string is the whole sentence; ``reason``, ``fix`` (a command to run,
    or None) and ``advice`` (what to do where no command does it, or None) are its parts."""

    def __new__(cls, reason, fix=None, advice=None):
        text = reason + (f". {advice}" if advice else "") + (f". Run `{fix}`, then restart AnnZarro" if fix else "") + "."
        self = super().__new__(cls, text)
        self.reason, self.fix, self.advice = reason, fix, advice
        return self


OWN_STATE = "start AnnZarro with a state directory of your own (ANNZARRO_SERVER_STATE_DIR)"


def _is_mine(st) -> bool:
    return st.st_uid == os.getuid()


def _is_root(st) -> bool:
    return st.st_uid == 0


def _user_name(uid) -> str:
    import pwd
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def _foreign_state(state, st) -> Problem:
    """A state directory of another user. ``chown`` is advised only where root made it and nobody else could write into it (the usual
    ``sudo annzarro``): anywhere else it would turn what another user keeps or planted there, their grants included, into the user's."""
    reason = f"{state} belongs to another user"
    if _is_root(st) and not st.st_mode & 0o022:
        return Problem(reason, f"sudo chown -R {shlex.quote(_user_name(os.getuid()))} {shlex.quote(str(state))}")
    return Problem(reason, advice=f"It belongs to {_user_name(st.st_uid)}. S{OWN_STATE[1:]}")


def _remove_run(run, reason) -> Problem:
    """``run/`` holds nothing that outlives a start, so what cannot be trusted goes whole and is never taken over."""
    return Problem(reason, f"sudo rm -rf {shlex.quote(str(run))}", "AnnZarro makes a new one at its next start")


def _remove_link(run, reason) -> Problem:
    """A ``run`` that is a link: the link goes (``chmod`` and ``chown -R`` would change, or miss, what it points to)."""
    return Problem(reason, f"rm {shlex.quote(str(run))}", "AnnZarro makes a directory of its own at its next start")


def problem_on_windows(path, otherwise, writing=False, copied=None):
    """The same from the access list, which is all Windows has. Nothing is changed there: the user runs the command. ``otherwise``: what to do
    where there is none; ``copied``: what others may have done meanwhile."""
    found = windows_access.problem(path, writing)
    if not found:
        return None
    if found.command:
        return Problem(found.what, found.command, "The command `icacls` is for PowerShell or cmd" + (f". {copied}" if copied else ""))
    if not found.readable:
        return Problem(found.what, advice=f"Start AnnZarro the way you did before (as administrator, or not). If that does not help, {otherwise}")
    return Problem(found.what, advice=otherwise[0].upper() + otherwise[1:])


def permission_problem(config):
    """Why the state directory or ``run/`` cannot be trusted, or None. Both must belong to the server's user. The state directory must
    not be writable by group or others (0755 is fine) and the server never changes its mode; ``run/``, which holds the secrets, is
    closed to them by :func:`prepare_run_dir`. Reads only."""
    state, run = state_dir(config), run_dir(config)
    for path in (state, run):
        try:
            st = os.stat(path)
            linked = path == run and os.path.islink(path)
            if hasattr(os, "getuid") and linked and st.st_mode & 0o077 and _is_mine(st):
                # never changed through a link: what it points to may be a directory with another purpose
                return _remove_link(path, f"{path} is a link to a directory open to group or others (mode {st.st_mode & 0o7777:04o})")
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as error:
            logger.warning("Agents: %s cannot be looked at: %s", path, error)
            return Problem(f"AnnZarro cannot look at {path}", advice="AnnZarro's log says why")
        if not hasattr(os, "getuid"):
            found = problem_on_windows(path, OWN_STATE if path == state else "move it away: AnnZarro makes a new one at its next start",
                                       writing=path == state)
            if found:
                return found
            continue
        if not _is_mine(st):
            if path == state:
                return _foreign_state(state, st)
            return (_remove_link if linked else _remove_run)(run, f"{run} belongs to another user")
        if path == state and st.st_mode & 0o022:
            return Problem(f"{path} can be written by other users of this computer (mode {st.st_mode & 0o7777:04o})",
                           f"chmod go-w {shlex.quote(str(path))}")
    return None


def _tighten(run):
    """``run/`` of the user's own becomes 0700, and what someone else left in it goes. The sweep is made at every start, not only when the
    mode was open: a start that failed half way has closed the directory already. Return the problem where something cannot go."""
    st = os.lstat(run)
    linked = stat.S_ISLNK(st.st_mode)
    if not linked and st.st_mode & 0o077:
        os.chmod(run, 0o700)                # first: nothing new arrives while the old entries are looked at
    stuck = []
    with os.scandir(run) as entries:
        for entry in entries:
            try:
                if _is_mine(entry.stat(follow_symlinks=False)):
                    continue
            except FileNotFoundError:       # another process put its finished file in place meanwhile
                continue
            try:
                if linked:
                    raise PermissionError("not deleted through a link")
                os.unlink(entry.path)
            except OSError as error:
                logger.warning("Agents: %s was made by another user and is not removed: %s", entry.path, error)
                stuck.append(entry.name)
    if not stuck:
        return None
    return (_remove_link if linked else _remove_run)(run, f"{run} holds something another user made ({sorted(stuck)[0]!r})")


def prepare_run_dir(config):
    """Make ``run/`` (0700) when it is missing and close it to group and others when it is open; return the problem that leaves it
    unusable (:func:`permission_problem`), or None."""
    problem = permission_problem(config)
    if problem:
        return problem
    directory = run_dir(config)
    try:
        private_files.makedirs(state_dir(config))
        directory.mkdir(mode=0o700, exist_ok=True)
        stuck = _tighten(directory) if hasattr(os, "getuid") else None
        if stuck:
            return stuck
    except OSError as error:
        logger.warning("Agents: %s cannot be prepared: %s", directory, error)
        return Problem(f"AnnZarro could not prepare {directory}", advice="AnnZarro's log says why")
    return permission_problem(config)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _tokens_path(config) -> str:
    return str(run_dir(config) / TOKENS_FILE)


def absolute_s(config) -> int:
    return settings.setting(config, "agent.owner_max_age_h") * 3600


def idle_s(config) -> int:
    return settings.setting(config, "agent.owner_idle_h") * 3600


def _live(config, row, now) -> bool:
    if not isinstance(row, dict) or not isinstance(row.get("created"), (int, float)):
        return False
    return now - row["created"] < absolute_s(config) and now - row.get("used", row["created"]) < idle_s(config)


def issue_token(config) -> str:
    """A new owner token (the caller has checked a key or the desktop app's proof). The run directory must be prepared."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = _now()
    entry = {"hash": _digest(token), "created": now, "used": now}

    def add(data):
        rows = [r for r in data.get("tokens", []) if _live(config, r, now)]      # ended rows go before the cap drops a live one
        data["tokens"] = (rows + [entry])[-MAX_TOKENS:]
    atomic_store.update_json(_tokens_path(config), add, default={"tokens": []}, form=forms.TOKENS)
    return token


def page_name(token) -> str:
    """What the activity calls the page holding ``token``: the first four hex digits of the token's digest, never the token."""
    return _digest(token)[:4]


def _row_of(config, token):
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        return None
    path = _tokens_path(config)
    if not os.path.exists(path):
        return None
    wanted = _digest(token)
    rows = cached(path, {"tokens": []}, forms.TOKENS).get().get("tokens", [])
    return next((r for r in rows if isinstance(r, dict) and r.get("hash") == wanted), None)


def token_valid(config, token) -> bool:
    """Whether ``token`` is a live owner token of this server, asked where it is used; an accepted request is a use. A token found past
    either end is removed in that step, so that a clock set back cannot revive it."""
    row = _row_of(config, token)
    if row is None:
        return False
    now = _now()
    if _live(config, row, now) and now - row.get("used", row["created"]) < USED_WRITE_S:
        return True
    path, wanted = _tokens_path(config), _digest(token)
    with atomic_store.locked(path):
        data = atomic_store.read_json(path, {"tokens": []}, forms.TOKENS)
        found = next((r for r in data.get("tokens", []) if isinstance(r, dict) and r.get("hash") == wanted), None)
        if found is None:
            return False
        live = _live(config, found, now)
        if live and now - found.get("used", found["created"]) < USED_WRITE_S:
            return True                                    # another worker wrote the use
        if live:
            found["used"] = now
        data["tokens"] = [r for r in data["tokens"] if _live(config, r, now)]
        atomic_store.write_json(path, data)
        return live


def expiry_of(config, token):
    """When the unlock of ``token`` ends (a time), or None for a token that is not there."""
    row = _row_of(config, token)
    return None if row is None else row["created"] + absolute_s(config)


def revoke_token(config, token) -> bool:
    """End one token (the panel's Lock). True when it was there."""
    wanted = _digest(token) if isinstance(token, str) else None
    path = _tokens_path(config)
    if not wanted or not os.path.exists(path):
        return False

    def drop(data):
        rows = data.get("tokens", [])
        kept = [r for r in rows if r.get("hash") != wanted]
        data["tokens"] = kept
        return len(kept) != len(rows)
    return atomic_store.update_json(path, drop, default={"tokens": []}, form=forms.TOKENS)


def clear_tokens(config) -> None:
    """Every token ends: at start and at a clean stop."""
    path = _tokens_path(config)
    if os.path.exists(path):
        atomic_store.update_json(path, lambda data: data.update(tokens=[]), default={"tokens": []}, form=forms.TOKENS)


# ---- the run file and the handshake -----------------------------------------------------------------------------------------

NONCE_TTL_S = 30
KEY_TTL_S = 300
_HEX32 = re.compile(wire.HEX32_PATTERN)
HANDSHAKE_FILE = "handshake.json"
_EMPTY = {"nonces": {}, "keys": {}}


def under_gunicorn() -> bool:
    """Whether this process is a gunicorn master or worker: the arbiter module is loaded *and* the program is gunicorn (a test runner
    or tool that merely imported it is not, and treating it as one would reuse another start's secret). Three things must hold: the arbiter
    module is loaded, the program is gunicorn, and ``SERVER_SOFTWARE`` says ``gunicorn/<version>``, which gunicorn's own ``Arbiter.__init__``
    sets in the master before it forks workers or loads a preloaded app. A plain server (``annzarro start``, waitress, the development
    server) never constructs an Arbiter, so a path with "gunicorn" in it plus an imported module is not enough."""
    return ("gunicorn.arbiter" in sys.modules and "gunicorn" in (sys.argv[0] if sys.argv else "")
            and os.environ.get("SERVER_SOFTWARE", "").startswith("gunicorn/"))


def owner_pid() -> int:
    """The process that owns this server's run file: the gunicorn master when there is one (its workers share the file and a recycled
    worker must not replace the secret), else this process."""
    return os.getppid() if under_gunicorn() else os.getpid()


def run_file(config, instance) -> Path:
    return run_dir(config) / f"agent-{instance}.json"


def local_url(config) -> str:
    """The address a same-machine program uses (the run file's ``url``)."""
    from annzarro.server.core import normalize_url_prefix
    from annzarro.server import listeners
    declared = config.get(listeners.KEY)
    port = declared["port"] if declared else config.get("port", 8000)
    https = bool(config.get("https_enabled"))
    host = run_host(config)
    host = f"[{host}]" if ":" in host else host
    return f"{'https' if https else 'http'}://{host}:{port}{normalize_url_prefix(config.get('url_prefix'))}"


def run_host(config):
    """The address literal programs on this machine use, never a name and never one the server did not bind (M2-CONTRACT 3h item 3 (b));
    None when there is no such address. Over TLS it is the listener's own address (the certificate's digest protects it); else a
    loopback one. Where the serving code declared nothing (another WSGI server), only a loopback or wildcard ``host`` is trusted."""
    from annzarro.server import listeners
    declared = config.get(listeners.KEY)
    host = str(config.get("host") or "127.0.0.1").strip("[]")
    if declared:
        first = (declared.get("addresses") or [None])[0]
        if config.get("https_enabled") and first and first not in listeners.WILDCARD.values():
            return first
        return listeners.literal_for(declared)
    if host in ("", "0.0.0.0", "::", "*", "localhost"):
        return "127.0.0.1"
    return host if is_loopback(host, mapped=True) else None


def _holder(config):
    """``(pid, whether it still runs)`` of the start whose files the run directory holds; ``(None, False)`` where none says so."""
    try:
        mark = json.loads((run_dir(config) / VIEWS_MARK).read_text(encoding="utf-8"))
        return mark["pid"], process.alive(mark["pid"], mark["started"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, False


def another_start(config):
    """Why this start leaves agent features off because another live one holds the run directory, or None (M2-CONTRACT 3h, L3): emptying
    it would end that server's agents and, without sign-in, lock its page out."""
    pid, runs = _holder(config)
    if runs and pid != owner_pid():
        # no command to copy: the usual cause is a live AnnZarro, whose file this is
        return Problem(f"another AnnZarro (process {pid}) is running with this state directory",
                       advice=f"Stop the other AnnZarro (process {pid}), or start this one with another state directory. Only if that "
                              f"process is not AnnZarro, remove the file it left: rm {shlex.quote(str(run_dir(config) / VIEWS_MARK))}")
    return None


OTHER_COMPUTER = ("This state folder was last used by an AnnZarro started on %s. If that one still runs, its local agents can no longer find it: "
                  "use one state folder for one running AnnZarro.")


def start_run(config, instance, entrance=None):
    """Write the run file (once per start: the starting process writes it, its workers read it) and empty the handshake files, so no
    key, nonce or token of an earlier run is alive. With an ``entrance`` the file names its address and AnnZarro's key, which the
    programs of this user check. Returns None, or the problem that leaves agent features off."""
    problem = prepare_run_dir(config)
    if problem:
        return problem
    path = run_file(config, instance)
    with atomic_store.locked(str(path)):
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = None
        if (under_gunicorn() and isinstance(current, dict) and current.get("pid") == owner_pid()
                and process.alive(owner_pid(), current.get("started")) and _HEX64.match(str(current.get("secret", "")))):
            return None      # another worker of the same start; anywhere else, every call is a start of its own
        host = isinstance(current, dict) and current.get("host")
        if host and host != socket.gethostname():
            logger.warning("Agents: " + OTHER_COMPUTER, host)
        url = local_url(config)
        record = {"instance": instance, "url": url, "port": urlsplit(url).port, "pid": owner_pid(),
                  "started": datetime.now(timezone.utc).isoformat(), "secret": secrets.token_hex(32),
                  "host": socket.gethostname()}      # for a sentence to a program on another computer that shares this folder
        door = entrance and entrance.local_url()
        if door:
            record.update(entrance=door, server_key=entrance.fingerprint, versions=versions.offered(config))
        atomic_store.write_json(str(path), record, mode=0o600)
        for name in (HANDSHAKE_FILE, TOKENS_FILE):
            atomic_store.write_json(str(run_dir(config) / name), {"tokens": []} if name == TOKENS_FILE else dict(_EMPTY), mode=0o600)
    if owner_pid() == os.getpid():
        atexit.register(stop_run, config, instance)
    return None


_HEX64 = re.compile(wire.HEX64_PATTERN)


VIEWS_MARK = "views.pid"


def start_views(config):
    """The run directory for kept views (login on or off): it exists, is checked, and holds no view of an earlier run. Once per start,
    like the run file (a recycled gunicorn worker must not empty it). Returns the problem that leaves agent features off, or None."""
    problem = prepare_run_dir(config)
    if problem:
        return problem
    from . import grants, key_grants, levels, limits, nonces, pages, renders, store, views
    mark = str(run_dir(config) / VIEWS_MARK)
    with atomic_store.locked(mark):             # the workers of one start come together
        if under_gunicorn() and _holder(config) == (owner_pid(), True):
            return None
        problem = another_start(config)             # one that came in since it was asked
        if problem:
            return problem
        views.drop_all(config)
        limits.clear(config)        # the counts belong to one start
        levels.drop_all(config)     # no level outlives the server that gave it
        remove_open_files(config)   # and so do the files that opened a page of an earlier run
        try:
            renders.restarted(config)
        except (OSError, ValueError, atomic_store.LockTimeout) as error:
            logger.error("Agents: the drawings that wait could not be written: %s", type(error).__name__)
            return Problem("AnnZarro could not write down that the drawings asked for before this start wait for the user", advice="Look whether the disk is full, then start AnnZarro again")
        pages.restarted(config)
        nonces.start(config)
        if any(g["status"] == "pending" and g.get("key") for g in store.read(config)["grants"].values()):
            store.update(config, lambda data: key_grants.restarted(data, grants.clock()))
        older = store.read(config)["grants"] and store.update(config, lambda data: grants.end_older(data, grants.clock()))
        if older:
            logger.warning("Agents: %d agents that were allowed by an AnnZarro before 0.10 were ended. Connect them again.", older)
        atomic_store.write_json(mark, {"pid": owner_pid(), "started": datetime.now(timezone.utc).isoformat()}, mode=0o600)
    if owner_pid() == os.getpid():
        atexit.register(stop_views, config)
    return None


def stop_views(config, pid=None) -> None:
    """A clean stop: no view stays on disk. The files of another start are left alone; ``pid`` as in :func:`stop_run`."""
    from . import identity, levels, limits, nonces, views
    if _holder(config)[0] != (owner_pid() if pid is None else pid):
        return
    views.drop_all(config)
    limits.clear(config)
    levels.drop_all(config)
    remove_open_files(config)
    nonces.stop(config)
    for name in (VIEWS_MARK, identity.KNOWN_FILE):
        try:
            os.unlink(run_dir(config) / name)
        except OSError:
            pass


def stop_run(config, instance, pid=None) -> None:
    """A clean stop: the run file and every token go. A crash leaves the file, whose secret belongs to no running server.
    ``pid`` is the owner the run file names, for the caller that knows it: a gunicorn master is the owner, but ``owner_pid()`` there
    is its parent's pid (it answers for workers)."""
    stop_views(config, pid)
    path = run_file(config, instance)
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
        if current.get("pid") != (owner_pid() if pid is None else pid):
            return       # a newer start owns it
        os.unlink(path)
    except (OSError, ValueError):
        return
    for name in (HANDSHAKE_FILE, TOKENS_FILE):
        try:
            os.unlink(run_dir(config) / name)
        except OSError:
            pass


def read_run(config, instance):
    """The run file's record, or None (not written, unreadable, not ours, or another start's)."""
    try:
        record = json.loads(run_file(config, instance).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("instance") != instance or not _HEX64.match(str(record.get("secret", ""))):
        return None
    return record


def mac(run, *fields) -> str:
    """HMAC-SHA256 (lower-case hex) over the fields joined by one 0x00 byte, keyed by the run file's secret."""
    return hmac.new(bytes.fromhex(run["secret"]), wire.FIELD_SEP.join(fields).encode("utf-8"), "sha256").hexdigest()


def _now() -> float:
    return time.time()


def _iso(when: float) -> str:
    return datetime.fromtimestamp(when, timezone.utc).isoformat()


def _handshake(config, mutate):
    return atomic_store.update_json(str(run_dir(config) / HANDSHAKE_FILE), mutate, default=dict(_EMPTY), form=forms.HANDSHAKE)


def _prune(data, now):
    for table in ("nonces", "keys"):
        data[table] = {k: v for k, v in data.setdefault(table, {}).items() if v > now}
    data.pop("attempts", None)


def valid_nonce(text) -> bool:
    return isinstance(text, str) and bool(_HEX32.match(text))


def server_nonce(run) -> str:
    """32 hex: 8 random, 8 of the time, 16 of a MAC over both under the run's secret. Nothing is stored for it."""
    body = secrets.token_hex(4) + format(int(_now()), "08x")
    return body + mac(run, "nonce", body)[:16]


def _nonce_expires(run, nonce):
    """When this server's own, unexpired nonce ends; None for any other text."""
    if not valid_nonce(nonce) or not hmac.compare_digest(mac(run, "nonce", nonce[:16])[:16], nonce[16:]):
        return None
    expires = int(nonce[8:16], 16) + NONCE_TTL_S
    return expires if expires > _now() else None


def _use_nonce(config, nonce, expires) -> bool:
    """Record a nonce whose proof verified; False when it was used before (a replayed proof)."""
    def use(data):
        _prune(data, _now())
        if nonce in data["nonces"]:
            return False
        data["nonces"][nonce] = expires
        return True
    return _handshake(config, use)


def hello(config, instance, client_nonce):
    """Step 1 to 2 of the handshake: ``{"instance", "nonce", "proof"}``, or an error code ('no_run_file', 'bad_nonce'). Writes nothing."""
    run = read_run(config, instance)
    if run is None:
        return "no_run_file"
    if not valid_nonce(client_nonce):
        return "bad_nonce"
    return {"instance": instance, "nonce": server_nonce(run), "proof": mac(run, wire.LABEL_SERVER, instance, client_nonce)}


def client_proof_ok(config, instance, nonce, proof, purpose) -> bool:
    """Step 3: the client proves it knows the secret for this server nonce and this purpose. A proof that verifies spends the nonce; one
    that does not writes nothing (an HMAC-SHA256 is not found by trying)."""
    run = read_run(config, instance)
    if run is None or not isinstance(proof, str):
        return False
    expires = _nonce_expires(run, nonce)
    if expires is None or not hmac.compare_digest(mac(run, wire.LABEL_CLIENT, instance, nonce, purpose).encode(), proof.encode("utf-8", "replace")):
        return False
    return _use_nonce(config, nonce, expires)


def same_secret(config, instance, run) -> bool:
    """Whether the run secret is still that of ``run``, which was read before a proof: New key may have ended it since."""
    now = read_run(config, instance)
    return bool(run and now and run["secret"] == now["secret"])


# ---- unlock keys ------------------------------------------------------------------------------------------------------------

def make_unlock_key(config):
    """A one-time key (128 bits, 5 minutes) for a page: ``(key, expires as an ISO time)``. Only its hash is kept."""
    key = secrets.token_hex(16)
    expires = _now() + KEY_TTL_S

    def add(data):
        _prune(data, _now())
        data["keys"][_digest(key)] = expires
    _handshake(config, add)
    return key, _iso(expires)


def exchange_key(config, key):
    """The page's key for an owner token: ``("ok", token)`` or ``("invalid", None)``. A key works once; a wrong one changes nothing. The key
    goes and the token is made in one step against :func:`lock`."""
    remove_open_files(config, older_than=KEY_TTL_S)          # a file whose five minutes are over
    digest = _digest(key) if isinstance(key, str) and len(key) <= 200 and key.isascii() else None
    try:
        held = atomic_store.read_json(str(run_dir(config) / HANDSHAKE_FILE), dict(_EMPTY), forms.HANDSHAKE)
    except ValueError:
        held = {}
    if digest is None or digest not in held.get("keys", {}):
        return "invalid", None

    def spend(data):
        _prune(data, _now())
        return issue_token(config) if data["keys"].pop(digest, None) is not None else None
    token = _handshake(config, spend)
    if token is None:
        return "invalid", None
    remove_open_files(config)                                  # the key is spent: the file that carried it has no use
    return "ok", token


def lock(config) -> None:
    """Lock: every owner token ends, and every unlock key made before it, so that an unlock still on its way finds its key gone."""
    path = str(run_dir(config) / HANDSHAKE_FILE)
    with atomic_store.locked(path):
        clear_tokens(config)
        try:
            data = atomic_store.read_json(path, dict(_EMPTY), forms.HANDSHAKE)
        except ValueError:
            data = None                                        # no key is found in such a file
        if data and data.get("keys"):
            atomic_store.write_json(path, {**data, "keys": {}})
    remove_open_files(config)                                  # the keys they carried are gone


OPEN_PREFIX = "open-"
LOCKED_SENTENCE = "This page opens locked. Run `annzarro agent unlock` and paste the key into the page."
UNLOCK_OFF = ("`annzarro agent unlock` does not work while `agent.entrance` is off: only the browser tab that `annzarro start` opens is "
              "unlocked. To unlock other pages, turn `agent.entrance` on and start AnnZarro again.")


def unlock_off(config) -> bool:
    """Whether no command gives a key for a page: the command goes to the address for agents only."""
    return not config.get("auth_enabled", False) and not settings.setting(config, "agent.entrance")


def _open_files(config):
    try:
        return [p for p in run_dir(config).iterdir() if p.name.startswith(OPEN_PREFIX) and p.name.endswith(".html")]
    except OSError:
        return []


def remove_open_files(config, older_than=None) -> None:
    """Remove the files ``annzarro start`` made for the browser: all of them, or those older than ``older_than`` seconds."""
    for path in _open_files(config):
        try:
            if older_than is None or _now() - path.stat().st_mtime > older_than:
                os.unlink(path)
        except OSError:
            pass


_OPEN_KEYS = {}          # file name -> the key it carries, in the process that made it (``annzarro start``)


def discard_open_file(config, path) -> None:
    """The browser did not take the file: it goes, with the one key it carried and no other (``annzarro agent unlock`` may have made one)."""
    key = _OPEN_KEYS.pop(Path(path).name, None)
    try:
        os.unlink(path)
    except OSError:
        pass
    if key:
        forget_key(config, key)


def forget_key(config, key) -> None:
    _handshake(config, lambda data: data["keys"].pop(_digest(key), None))


def unlock_file(config, address):
    """The file the browser is opened on (M2-CONTRACT 3e, 2): ``<run dir>/open-<16 hex>.html``, created exclusively, 0600, a fixed page that
    sends the browser on to ``<address>#owner=<key>``. The key is never an argument of any program: the browser is given the file. The file
    goes when the key is spent, after its 5 minutes, at stop and at the next start. Returns its path, or None where no key can be made
    for the browser (no run file, a run directory that refuses the write): then no key exists."""
    from html import escape
    from .instance import instance_id
    if read_run(config, instance_id(config)) is None:
        return None
    key, _ = make_unlock_key(config)
    target = escape(f"{address}#owner={key}", quote=True)
    page = ('<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="refresh" content="0; url={target}"><title>AnnZarro</title></head>'
            f'<body><p><a href="{target}">Open AnnZarro</a></p></body></html>')
    path = run_dir(config) / f"{OPEN_PREFIX}{secrets.token_hex(8)}.html"
    try:
        descriptor = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(page)
    except OSError:
        forget_key(config, key)
        try:
            os.unlink(path)
        except OSError:
            pass
        return None
    _OPEN_KEYS[path.name] = key
    import threading
    timer = threading.Timer(KEY_TTL_S + 1, remove_open_files, args=(config, KEY_TTL_S))
    timer.daemon = True
    timer.start()
    return path
