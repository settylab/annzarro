"""The client half of amendment 4's handshake: ``agent connect --local`` and ``agent unlock``, at AnnZarro's entrance for agents.

The run file holds a per-run secret that is never sent. The client sends a nonce; the server must answer with an
HMAC only its secret can make. The client verifies that **before it sends anything else** and stops with "This is
not the AnnZarro that wrote the file" otherwise. Only then does it send its own proof (single use, 30 seconds).
Wire encoding: M2-CONTRACT section 4a.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import socket
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from annzarro.agent.bridge import transport
from annzarro.agent.bridge.transport import Connection, StepError
from annzarro.utils import process, server_record, windows_access
from annzarro.agent import fingerprint, wire
from annzarro.utils.loopback import is_loopback

NOT_READABLE = "This AnnZarro was started by another user, or it is not running."
NOT_THE_SERVER = "This is not the AnnZarro that wrote the file."
NO_ANSWER = "AnnZarro did not answer at `{address}`. It may be starting or stopping. Try again. Your proof was not sent."
REFUSED = "AnnZarro at `{address}` refused the first question (status {status}). Its log says why. Your proof was not sent."
ELSEWHERE = "This AnnZarro was started on {host}. Run the agent there, or use the prompt from its Agents panel."
NO_ENTRANCE = "This AnnZarro's encrypted entrance for agents is not open (its setting `agent.entrance`), and this command needs it. Nothing was sent."
SIGN_IN_NO_LOCAL = "This AnnZarro has sign-in, so `--local` does not apply. Use the prompt from its Agents panel."
SIGN_IN_NO_UNLOCK = "This AnnZarro has sign-in, so there is nothing to unlock: sign in on its page."
MIN_INSTANCE_CHARS = 8
_INSTANCE = re.compile(wire.HEX32_PATTERN)
_HEX64 = re.compile(wire.HEX64_PATTERN)


class LocalError(Exception):
    """A failure with a sentence for the agent. Nothing secret is ever in it."""


class NotTheServer(LocalError):
    """Something else than the run file's AnnZarro answered: its key, its instance or its proof is another one."""


class NotClosed(LocalError):
    """On Windows: others can open what holds a secret, or it cannot be seen that they cannot. The sentence says what to do."""


NOT_TRUSTED = "The run file names an address this command does not trust (`{url}`). Nothing was sent."


@dataclass(frozen=True)
class RunFile:
    path: Path
    instance: str
    url: str
    secret: bytes
    entrance: Optional[str] = None     # the address for agents, and the fingerprint of the key that must answer there; both or neither
    server_key: Optional[str] = None
    host: Optional[str] = None         # the computer AnnZarro was started on, for one sentence; it decides nothing

    @property
    def port(self) -> int:
        return transport.parse_url(self.url).port


def normalise_instance(value: str) -> str:
    v = (value or "").strip().lower()
    if not MIN_INSTANCE_CHARS <= len(v) <= 32 or not re.fullmatch("[0-9a-f]+", v):
        raise ValueError(f"--instance must be the first {MIN_INSTANCE_CHARS} or more hexadecimal characters of the instance id.")
    return v


def trusted_entrance(url, server_key) -> bool:
    """Whether the run file names an entrance this command may dial: ``https``, a loopback IP literal, and AnnZarro's key."""
    try:
        target = transport.parse_url(url)
        key = fingerprint.read(server_key)
    except (ValueError, TypeError, AttributeError):
        return False
    return (target.scheme == "https" and not target.prefix and is_loopback(target.host.strip("[]"))
            and key.startswith(wire.SERVER_KEY_PREFIX))


def proof(key: bytes, *fields: str) -> str:
    return hmac.new(key, wire.FIELD_SEP.encode("ascii").join(f.encode("utf-8") for f in fields), hashlib.sha256).hexdigest()


def _closed_on_windows(path: Path, writing: bool = False) -> None:
    found = windows_access.problem(path, writing)
    if found:
        raise NotClosed(f"{found.what}. " + (f"Run `{found.command}` in PowerShell or cmd, then try again." if found.command else
                                             "Make it yours alone, then try again." if found.readable else
                                             "Try again the way you did before (as administrator, or not)."))


def _private(path: Path, directory: bool) -> None:
    st = path.stat()
    if not hasattr(os, "getuid"):
        return _closed_on_windows(path)
    # a folder on a shared disk may have the setgid bit of the one above it (2700), which gives nobody access
    if st.st_uid != os.getuid() or st.st_mode & (0o077 if directory else 0o177):
        raise PermissionError(str(path))


def elsewhere(host) -> Optional[str]:
    """The sentence for a file that another computer wrote into a home folder both share, else None. ``host`` is what the file says. It is
    asked only where nothing here proved to be that AnnZarro, and decides nothing else."""
    host = _host_shown(host)
    return ELSEWHERE.format(host=host) if host and host != socket.gethostname() else None


def read_run_file(state_dir: str, instance: Optional[str] = None) -> RunFile:
    """The run file of the server this user started in ``state_dir``.

    Refuses a file or directory not owned by this user, or open to group or others. Only a file whose process is
    alive counts (a crash leaves one behind, and a stale port is never dialled). ``instance`` is the id or its first
    8 to 32 hexadecimal characters (DECISIONS-review D4, M2-CONTRACT 3c item 5): a prefix that fits no live run file,
    or more than one, stops with one sentence and nothing is sent. Without ``instance`` there must be exactly one.
    """
    prefix = normalise_instance(instance) if instance else None
    run = Path(state_dir).expanduser() / "run"
    try:
        _private(run, True)
        found, away = [], []
        for p in sorted(run.glob("agent-*.json")):
            _private(p, False)
            data = json.loads(p.read_text(encoding="utf-8"))
            ok = (isinstance(data, dict) and _INSTANCE.match(str(data.get("instance", "")))
                  and p.name == f"agent-{data['instance']}.json" and _HEX64.match(str(data.get("secret", "")))
                  and isinstance(data.get("port"), int))
            if not ok or prefix is not None and not data["instance"].startswith(prefix):
                continue
            if process.alive(data.get("pid"), data.get("started")):
                found.append((p, data))
            elif elsewhere(data.get("host")):
                away.append(elsewhere(data["host"]))
    except (OSError, ValueError):
        raise LocalError(NOT_READABLE) from None
    if not found and away:
        raise LocalError(away[0])
    if prefix is not None and len(found) != 1:
        raise LocalError(f"No AnnZarro of yours with the instance {prefix} is running here.")
    if not found:
        raise LocalError(NOT_READABLE)
    if len(found) > 1:
        raise LocalError("More than one AnnZarro of yours is running here; name one with --instance.")
    p, data = found[0]
    entrance, server_key = data.get("entrance"), data.get("server_key")
    if (entrance, server_key) != (None, None) and not trusted_entrance(entrance, server_key):      # dialled as written or not at all
        shown = entrance if isinstance(entrance, str) and len(entrance) <= 80 and entrance.isprintable() else "…"
        raise LocalError(NOT_TRUSTED.format(url=shown))
    try:
        url = transport.parse_url(str(data.get("url") or "")).origin          # the page's: it is shown and kept, never dialled
    except ValueError:
        raise LocalError(NOT_READABLE) from None
    return RunFile(p, data["instance"], url, bytes.fromhex(data["secret"]), entrance, server_key, _host_shown(data.get("host")))


def _host_shown(value) -> Optional[str]:
    return value if isinstance(value, str) and 0 < len(value) <= 80 and value.isprintable() else None


def has_sign_in(state_dir: str) -> bool:
    """Whether a live server of yours that runs from ``state_dir`` says it has sign-in (``start``'s record or ``serve``'s)."""
    for name in (server_record.FILE, server_record.SERVE_FILE):
        record = server_record.read(Path(state_dir).expanduser(), name)
        if record and record.get("sign_in") is True and server_record.process_is_mine(record["pid"]):
            return True
    return False


def run_file_or_why(state_dir: str, instance: Optional[str], sign_in_message: str) -> RunFile:
    """The run file; where there is none because the server has sign-in (it writes none then), the sentence says that."""
    try:
        return read_run_file(state_dir, instance)
    except LocalError:
        if has_sign_in(state_dir):
            raise LocalError(sign_in_message) from None
        raise


def unlock(state_dir: str, instance: Optional[str] = None) -> dict:
    """A one-time unlock key for a page of the AnnZarro in ``state_dir``, with the port (the page must reach this listener) and the machine."""
    run = run_file_or_why(state_dir, instance, SIGN_IN_NO_UNLOCK)
    with LocalSession(run) as session:
        session.verify_server()
        return {**session.unlock_key(), "port": run.port, "machine": socket.gethostname()}


def find_run_file(state_dir: Optional[str], instance: str) -> Optional[RunFile]:
    """The live run file of this user's server whose id starts with ``instance``, or None (nothing readable, no match)."""
    if not state_dir:
        return None
    try:
        return read_run_file(state_dir, instance)
    except (LocalError, ValueError):
        return None


class LocalSession:
    """One verified conversation with the local server, at its entrance for agents."""

    def __init__(self, run: RunFile):
        if not run.entrance:
            raise LocalError(NO_ENTRANCE)
        self._use(run)
        self.server_nonce: Optional[str] = None

    def _use(self, run: RunFile) -> None:
        self.run, self.conn = run, Connection(run.entrance, run.server_key)          # never through a proxy

    def _key_has_changed(self) -> bool:
        """Another key answered. AnnZarro writes its new key into the run file before it shows it: the file is read once more, and True where it
        names another key than before."""
        try:
            run = read_run_file(str(self.run.path.parent.parent), self.run.instance)
        except (LocalError, ValueError):
            return False
        if not run.entrance or run.server_key == self.run.server_key:
            return False
        self._use(run)
        return True

    def close(self) -> None:
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _post(self, path: str, body: dict) -> transport.Answer:
        return self.conn.request("POST", path, json.dumps(body).encode("utf-8"))

    def verify_server(self) -> None:
        """Steps 1 and 2, on a connection opened here. Raises LocalError unless the server proved it holds the secret."""
        cn = secrets.token_hex(16)
        self.conn.close()
        self.server_nonce = None
        try:
            try:
                self.conn.open()
            except transport.AnotherKey:
                if not self._key_has_changed():
                    raise
                self.conn.open()
            ans = self._post(wire.LOCAL_HELLO_PATH, {"nonce": cn})
        except transport.AnotherKey:
            raise NotTheServer(f"{NOT_THE_SERVER} Nothing was sent.") from None
        except transport.DoorBusy as e:
            raise LocalError(e.message) from None
        except StepError as e:
            # a certificate or a version that does not fit is an answer, and has a sentence of its own
            raise LocalError(NO_ANSWER.format(address=self.run.entrance) if isinstance(e, transport.ConnectionFailed) else e.message) from None
        try:
            sn = self._proved(ans, cn)
        except LocalError:
            self.conn.close()
            raise
        self.server_nonce = sn

    def _proved(self, ans: transport.Answer, cn: str) -> str:
        """The server's nonce, from an answer to ``local/hello`` that holds the proof over ``cn``. Else the sentence that fits: the
        question was refused, or the answer is another AnnZarro's (its instance or its proof)."""
        body = ans.json() if ans.status == 200 else None
        sn, shown = (body.get("nonce"), body.get("proof")) if isinstance(body, dict) else (None, None)
        if not (isinstance(sn, str) and re.fullmatch(wire.HEX32_PATTERN, sn) and isinstance(shown, str)):
            raise LocalError(REFUSED.format(address=self.run.entrance, status=ans.status))
        right = proof(self.run.secret, wire.LABEL_SERVER, self.run.instance, cn)
        if body.get("instance") != self.run.instance or not hmac.compare_digest(shown.encode("utf-8", "replace"), right.encode("ascii")):
            raise NotTheServer(f"{NOT_THE_SERVER} Your proof was not sent.")
        return sn

    def _open_again(self) -> None:
        """The entrance answers one request for each connection. The next one is to the same key, so it needs no second proof."""
        self.conn.close()
        try:
            self.conn.open()
        except transport.AnotherKey:
            self.server_nonce = None
            if not self._key_has_changed():
                raise NotTheServer(f"{NOT_THE_SERVER} Nothing more was sent.") from None
            self.verify_server()            # the new key proves itself from the start
            self._open_again()
        except StepError as e:
            self.server_nonce = None
            raise LocalError(e.message) from None

    def _client_request(self, path: str, purpose: str, extra: Optional[dict] = None) -> dict:
        if self.server_nonce is None:
            raise NotTheServer(NOT_THE_SERVER)  # never send a client proof to an unverified server
        self._open_again()
        sn, self.server_nonce = self.server_nonce, None  # single use
        body = {"nonce": sn, "proof": proof(self.run.secret, wire.LABEL_CLIENT, self.run.instance, sn, purpose)}
        body.update(extra or {})
        try:
            ans = self._post(path, body)
        except StepError as e:
            raise LocalError(e.message) from None
        data = ans.json()
        if ans.status != 200 or not isinstance(data, dict):
            err = transport.error_word(data.get("error")) if isinstance(data, dict) else None
            raise LocalError(f"The server refused the request ({ans.status}{': ' + err if err else ''}).")
        return data

    def unlock_key(self) -> dict:
        data = self._client_request(wire.LOCAL_UNLOCK_PATH, wire.PURPOSE_UNLOCK)
        if not isinstance(data.get("key"), str):
            raise LocalError("The server's answer held no unlock key.")
        return data

    def connect_key(self, name: str, key: str) -> dict:
        """Ask for an agent with this public key (SubjectPublicKeyInfo, base64). No token comes back: the agent collects."""
        data = self._client_request(wire.LOCAL_CONNECT_PATH, wire.PURPOSE_CONNECT, {"name": name, "key": key})
        if data.get("instance") != self.run.instance or not isinstance(data.get("status"), str):
            raise LocalError("The server's answer was not a valid request.")
        return data
