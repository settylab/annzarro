"""``annzarro mcp --connect URL``: a stdio MCP server that forwards every message to ``<URL>/mcp``.

The saved token goes only in the ``Authorization`` header of a request to the recorded URL, over a connection whose
instance (and certificate pin) was checked first. A redirect is never followed, so the token cannot be sent to the
host a sign-in wall names. Messages are newline-delimited JSON-RPC 2.0, as MCP's stdio transport defines.
"""
from __future__ import annotations

import json
import sys
from typing import Optional, TextIO

from annzarro.agent.bridge import figures, tokens
from annzarro.agent.bridge.reach import HELLO_PATH
from annzarro.agent.bridge.transport import Connection, StepError

MCP_PATH = "/mcp"
ERR_BRIDGE = -32000


def _error(msg_id, text: str, code: int = ERR_BRIDGE) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": text}}


class Forwarder:
    def __init__(self, record: dict, proxy: Optional[str] = None, env=None, home: Optional[str] = None):
        self.record = record
        self.home, self._calls = home, 0
        self.proxy, self.env = proxy, env
        self.conn: Optional[Connection] = None

    def _open(self) -> Connection:
        """Open, then prove it is the recorded instance, before any token is sent."""
        rec = self.record
        conn = Connection(rec["url"], proxy=self.proxy, ca_file=rec.get("ca"), pin=rec.get("pin"), env=self.env)
        try:
            conn.open()
            ans = conn.request("GET", HELLO_PATH)
        except StepError:
            conn.close()
            raise
        body = ans.json() if ans.status == 200 else None
        if not (isinstance(body, dict) and body.get("annzarro") is True and body.get("instance") == rec["instance"]):
            conn.close()
            raise StepError("The server at the saved address is not the AnnZarro this token was made for "
                            f"({rec['instance'][:8]}). The token was not sent.")
        return conn

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def forward(self, message: dict) -> Optional[dict]:
        """The server's answer to one JSON-RPC message, or None for a notification the server accepted."""
        msg_id = message.get("id") if isinstance(message, dict) else None
        needs_answer = isinstance(message, dict) and "id" in message and "method" in message
        body = json.dumps(message).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.record['token']}", "Accept": "application/json"}
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self.conn = self._open()
                ans = self.conn.request("POST", MCP_PATH, body, headers)
                break
            except StepError as e:
                self.close()
                if attempt == 1 or not e.message.startswith("The connection"):
                    return _error(msg_id, e.message) if needs_answer else None
        else:  # pragma: no cover
            return None
        if ans.headers.get("x-annzarro-instance") not in (None, self.record["instance"]):
            self.close()
            return _error(msg_id, "The answer came from another AnnZarro instance; it was dropped.") if needs_answer else None
        if 300 <= ans.status < 400:
            return _error(msg_id, "The server redirected /mcp (a sign-in page in front of AnnZarro?). The bridge "
                                  "never follows a redirect with the token.") if needs_answer else None
        if ans.status in (202, 204) and not ans.body:
            return None
        if ans.status in (401, 403):
            err = (ans.json() or {}).get("error") if isinstance(ans.json(), dict) else None
            return _error(msg_id, f"AnnZarro refused the token ({ans.status}{': ' + str(err) if err else ''}). "
                                  f"It may have been revoked or expired; connect again.") if needs_answer else None
        parsed = ans.json()
        if parsed is None:
            return _error(msg_id, f"AnnZarro answered {ans.status} without a JSON message.") if needs_answer else None
        if isinstance(message, dict) and message.get("method") == "tools/call" and isinstance(parsed, dict) and isinstance(parsed.get("result"), dict):
            figures.localise(parsed["result"], self._read_resource, self.record["instance"], self.home)
        return parsed

    def _read_resource(self, uri: str) -> Optional[dict]:
        """The server's answer to a standard MCP ``resources/read`` of ``uri`` (a figure the answer named), sent like any other message."""
        self._calls += 1
        return self.forward({"jsonrpc": "2.0", "id": f"bridge-{self._calls}", "method": "resources/read", "params": {"uri": uri}})


def serve(record: dict, stdin: TextIO = None, stdout: TextIO = None, proxy: Optional[str] = None, env=None, home: Optional[str] = None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    fw = Forwarder(record, proxy=proxy, env=env, home=home)
    try:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                out = _error(None, "Parse error", -32700)
            else:
                out = fw.forward(message)
            if out is not None:
                stdout.write(json.dumps(out, separators=(",", ":")) + "\n")
                stdout.flush()
    finally:
        fw.close()
    return 0


def run(url: str, instance: Optional[str] = None, proxy: Optional[str] = None, home: Optional[str] = None) -> int:
    record = tokens.load(instance, home) if instance else tokens.find_by_url(url, home)
    if record["url"].rstrip("/") != url.rstrip("/"):
        raise tokens.TokenFileError(f"The saved connection {record['instance'][:8]} is for {record['url']}, not {url}.")
    return serve(record, proxy=proxy, home=home)
