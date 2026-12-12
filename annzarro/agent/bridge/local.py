"""The client half of amendment 4's handshake: ``agent connect --local`` and ``agent unlock``.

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
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from annzarro.agent.bridge import transport
from annzarro.agent.bridge.transport import Connection, StepError

NOT_READABLE = "This AnnZarro was started by another user, or its run file cannot be read."
NOT_THE_SERVER = "This is not the AnnZarro that wrote the file."
_INSTANCE = re.compile(r"^[0-9a-f]{32}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class LocalError(Exception):
    """A failure with a sentence for the agent. Nothing secret is ever in it."""


@dataclass(frozen=True)
class RunFile:
    path: Path
    instance: str
    url: str
    secret: bytes


def proof(key: bytes, *fields: str) -> str:
    return hmac.new(key, b"\0".join(f.encode("utf-8") for f in fields), hashlib.sha256).hexdigest()


def _private(path: Path, directory: bool) -> None:
    st = path.stat()
    limit = 0o700 if directory else 0o600
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & ~limit:
        raise PermissionError(str(path))


def _pid_alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_run_file(state_dir: str, instance: Optional[str] = None) -> RunFile:
    """The run file of the server this user started in ``state_dir``.

    Refuses a file or directory not owned by this user, or open to group or others. Without ``instance`` there must
    be exactly one file whose process is alive.
    """
    run = Path(state_dir).expanduser() / "run"
    try:
        _private(run, True)
        names = sorted(p for p in run.glob("agent-*.json"))
        if instance:
            names = [p for p in names if p.name == f"agent-{instance}.json"]
        found = []
        for p in names:
            _private(p, False)
            data = json.loads(p.read_text(encoding="utf-8"))
            ok = (isinstance(data, dict) and _INSTANCE.match(str(data.get("instance", "")))
                  and p.name == f"agent-{data['instance']}.json" and _HEX64.match(str(data.get("secret", "")))
                  and isinstance(data.get("port"), int))
            if not ok:
                continue
            if instance is None and not _pid_alive(data.get("pid")):
                continue  # a file left by a crash is dead
            found.append((p, data))
    except (OSError, ValueError):
        raise LocalError(NOT_READABLE) from None
    if not found:
        raise LocalError(NOT_READABLE)
    if len(found) > 1:
        raise LocalError("More than one AnnZarro of yours is running here; name one with --instance.")
    p, data = found[0]
    url = str(data.get("url") or "")
    try:
        target = transport.parse_url(url)
        loopback = target.is_loopback
    except ValueError:
        loopback = False
    if not loopback:  # the run file names the server's own address; the client only ever talks to this machine
        url = f"http://127.0.0.1:{data['port']}"
    return RunFile(p, data["instance"], url.rstrip("/"), bytes.fromhex(data["secret"]))


class LocalSession:
    """One verified conversation with the local server."""

    def __init__(self, run: RunFile, ca_file: Optional[str] = None, pin: Optional[str] = None):
        self.run = run
        self.conn = Connection(run.url, proxy=None, ca_file=ca_file, pin=pin, env={})  # never through a proxy
        self.server_nonce: Optional[str] = None

    def close(self) -> None:
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _post(self, path: str, body: dict) -> transport.Answer:
        return self.conn.request("POST", path, json.dumps(body).encode("utf-8"))

    def verify_server(self) -> None:
        """Steps 1 and 2. Raises LocalError unless the server proved it holds the secret."""
        cn = secrets.token_hex(16)
        try:
            ans = self._post("/api/v1/agent/local/hello", {"nonce": cn})
        except StepError as e:
            raise LocalError(f"Nothing answers for the AnnZarro that wrote the run file: {e.message}") from None
        body = ans.json()
        sn = body.get("nonce") if isinstance(body, dict) else None
        ok = (ans.status == 200 and isinstance(body, dict) and isinstance(sn, str) and re.fullmatch(r"[0-9a-f]{32}", sn)
              and body.get("instance") == self.run.instance
              and isinstance(body.get("proof"), str)
              and hmac.compare_digest(body["proof"], proof(self.run.secret, "server", self.run.instance, cn)))
        if not ok:
            self.conn.close()
            raise LocalError(NOT_THE_SERVER)
        self.server_nonce = sn

    def _client_request(self, path: str, purpose: str, extra: Optional[dict] = None) -> dict:
        if self.server_nonce is None:
            raise LocalError(NOT_THE_SERVER)  # never send a client proof to an unverified server
        sn, self.server_nonce = self.server_nonce, None  # single use
        body = {"nonce": sn, "proof": proof(self.run.secret, "client", self.run.instance, sn, purpose)}
        body.update(extra or {})
        try:
            ans = self._post(path, body)
        except StepError as e:
            raise LocalError(e.message) from None
        data = ans.json()
        if ans.status != 200 or not isinstance(data, dict):
            err = data.get("error") if isinstance(data, dict) else None
            raise LocalError(f"The server refused the request ({ans.status}{': ' + str(err) if err else ''}).")
        return data

    def unlock_key(self) -> dict:
        data = self._client_request("/api/v1/agent/local/unlock", "unlock")
        if not isinstance(data.get("key"), str):
            raise LocalError("The server's answer held no unlock key.")
        return data

    def connect(self, name: str) -> dict:
        data = self._client_request("/api/v1/agent/local/connect", "connect", {"name": name})
        if not (isinstance(data.get("token"), str) and data.get("instance") == self.run.instance):
            raise LocalError("The server's answer was not a valid grant.")
        return data
