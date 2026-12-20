"""``annzarro mcp --connect URL``: a stdio MCP server that forwards every message to ``<URL>/mcp``.

The saved token goes only in the ``Authorization`` header of a request to the recorded URL, over a connection whose
instance (and certificate pin) was checked first. A redirect is never followed, so the token cannot be sent to the
host a sign-in wall names. Messages are newline-delimited JSON-RPC 2.0, as MCP's stdio transport defines.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import sys
from typing import Optional, TextIO

from annzarro.agent.bridge import figures, local, tokens
from annzarro.agent.bridge.reach import HELLO_PATH
from annzarro.agent.bridge.sentences import unknown_host
from annzarro.agent.bridge.transport import Connection, StepError, error_word, parse_url
from annzarro.agent.wire import INSTANCE_HEADER, MCP_PATH, PROOF_MESSAGE, PROVE_PATH  # noqa: F401  (old homes of these names)
from annzarro.core.user_error import UserFacingError
from annzarro.utils.plain_http import UNDECLARED_PROXY, UNDECLARED_PROXY_MESSAGE

logger = logging.getLogger(__name__)

ERR_BRIDGE = -32000


def rpc_error(msg_id, text: str, code: int = ERR_BRIDGE) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": text}}


# Amendment 5 table, row "loopback, no readable run file": the grant proof (``prove``) is built, and QUESTIONS Q8 decides
# whether it may be used. Meanwhile (b): no token goes over plain loopback without a run file. Choosing (a) is this one
# condition (a deliberate change to a security default: needs the operator's answer first). Before flipping it:
# ``transport._connect_direct`` must refuse a "loopback" target (``localhost``, ``*.localhost``) whose resolved addresses
# are not all loopback (review M2-bridgefix-2 N3), since a name is trusted today without asking what it resolves to.
PROVE_ON_LOOPBACK = False

NOT_PAIRED_WITH = ("The program at `{url}` is not the AnnZarro this agent was paired with. The token was not sent. "
                   "Tell the user.")
NO_PROOF_ON_LOOPBACK = ("The token was not sent: this connection is to plain loopback, and the bridge cannot read the "
                        "run file of that AnnZarro, so it cannot tell the server from another program holding the "
                        "port. Run the agent on the computer where AnnZarro runs, as the user who started it, or "
                        "ask the user to serve AnnZarro over HTTPS. Tell the user.")
NO_PROOF_OVER_HTTP = ("The token was not sent: the address is plain HTTP beyond this computer, and this AnnZarro does "
                      "not take agents over it. Use HTTPS. Tell the user.")
NOT_PROVED_OVER_HTTP = ("The token was not sent: the program at `{url}` could not prove that it is the AnnZarro holding this "
                        "connection. The connection may have ended (revoked or expired); connect again. Tell the user.")
CANNOT_PROVE = "Pair again: this record cannot prove its server."


def proof_key(token: str) -> bytes:
    """K of amendment 5: HMAC-SHA256(key = the token's text, message = "annzarro server proof v1"), as raw bytes."""
    return hmac.new(token.encode("utf-8"), PROOF_MESSAGE, hashlib.sha256).digest()


class Forwarder:
    def __init__(self, record: dict, proxy: Optional[str] = None, env=None, state_dir: Optional[str] = None,
                 home: Optional[str] = None):
        self.record = record
        self.home, self._calls = home, 0
        self.proxy, self.env = proxy, env
        self.state_dir = state_dir
        self.conn: Optional[Connection] = None

    def _open(self) -> Connection:
        """Open a connection whose far end has proved, on that same connection, that it is this record's AnnZarro.

        The token is sent on the connection this returns and on no other (amendment 5 Part A).
        """
        try:
            return self._open_proved()
        except UserFacingError as e:  # a record this build would not have written (e.g. a pin on an http:// address)
            raise StepError(f"The saved connection cannot be used: {e}") from None
        except ValueError as e:
            logger.warning("The saved connection cannot be used: %s", e)
            raise StepError("The saved connection cannot be used. Connect again.") from None

    def _open_proved(self) -> Connection:
        rec = self.record
        target = parse_url(rec["url"])
        if target.scheme == "https":  # the certificate is the proof (system authorities, --ca, or the pin), then the id
            return self._open_remote()
        if not target.is_loopback:
            return self._open_plain_http()
        run = local.find_run_file(self.state_dir, rec["instance"])
        if run is not None:  # the run file wins: its address, not the record's, and the two-way handshake
            return self._open_with_run_file(run)
        if PROVE_ON_LOOPBACK:
            if self.proxy:  # only this path dials the record's address, and a proxy hop is plain text
                raise StepError(NO_PROOF_OVER_HTTP)
            return self._open_with_prove()
        raise StepError(NO_PROOF_ON_LOOPBACK)

    def _open_plain_http(self) -> Connection:
        """Plain HTTP beyond this computer: only to a server that says it takes it (sign-in on), and only after it has shown, on this
        connection, that it holds this grant (``prove``): a program that took the port after a restart is handed no token."""
        rec = self.record
        conn = Connection(rec["url"], proxy=self.proxy, env=self.env)
        try:
            conn.open()
            hello = self._check_hello(conn)
            if hello.get("pairing") != "open" or hello.get("transport") != "http":
                raise StepError(NO_PROOF_OVER_HTTP)
            self._check_proof(conn, NOT_PROVED_OVER_HTTP)
        except StepError:
            conn.close()
            raise
        return conn

    def _open_remote(self) -> Connection:
        rec = self.record
        conn = Connection(rec["url"], proxy=self.proxy, ca_file=rec.get("ca"), pin=rec.get("pin"), env=self.env)
        try:
            conn.open()
            self._check_hello(conn)
        except StepError:
            conn.close()
            raise
        return conn

    def _check_hello(self, conn: Connection) -> dict:
        ans = conn.request("GET", HELLO_PATH)
        body = ans.json() if ans.status == 200 else None
        if not (isinstance(body, dict) and body.get("annzarro") is True and body.get("instance") == self.record["instance"]):
            raise StepError("The server at the saved address is not the AnnZarro this token was made for "
                            f"({self.record['instance'][:8]}). The token was not sent.")
        return body

    def _open_with_run_file(self, run: local.RunFile) -> Connection:
        session = local.LocalSession(run, by_page=True)       # the token that follows on this connection is for the page's side
        try:
            session.verify_server()
        except local.LocalError as e:
            session.close()
            raise StepError(NOT_PAIRED_WITH.format(url=self.record["url"]) if isinstance(e, local.NotTheServer) else str(e)) from None
        return session.conn

    def _open_with_prove(self) -> Connection:
        rec = self.record
        if not isinstance(rec.get("grant"), str) or not rec.get("grant"):
            raise StepError(CANNOT_PROVE)
        conn = Connection(rec["url"], proxy=self.proxy, ca_file=rec.get("ca"), pin=rec.get("pin"), env=self.env)
        try:
            conn.open()
            self._check_proof(conn, NOT_PAIRED_WITH)
        except StepError:
            conn.close()
            raise
        return conn

    def _check_proof(self, conn: Connection, failed: str) -> None:
        """``prove`` on ``conn``: the far end knows this grant's proof key, or ``failed`` (with the address) stops it."""
        rec = self.record
        grant = rec.get("grant")
        if not isinstance(grant, str) or not grant:
            raise StepError(CANNOT_PROVE)
        nonce = secrets.token_hex(16)
        ans = conn.request("POST", PROVE_PATH, json.dumps({"grant": grant, "nonce": nonce}).encode("utf-8"))
        body = ans.json() if ans.status == 200 else None
        want = local.proof(proof_key(rec["token"]), "grant", rec["instance"], grant, nonce)
        if not (isinstance(body, dict) and body.get("instance") == rec["instance"]
                and isinstance(body.get("proof"), str) and hmac.compare_digest(body["proof"], want)):
            raise StepError(failed.format(url=conn.target.url))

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
        try:
            if self.conn is None or not self.conn.is_alive():  # an ended connection is never reused: a new one proves itself
                self.conn = self._open()
            ans = self.conn.request("POST", MCP_PATH, body, headers)
        except StepError as e:
            self.close()  # a message the server may have received is never sent again (it may have acted on it)
            return rpc_error(msg_id, e.message) if needs_answer else None
        if ans.headers.get(INSTANCE_HEADER.lower()) not in (None, self.record["instance"]):
            self.close()
            return rpc_error(msg_id, "The answer came from another AnnZarro instance; it was dropped.") if needs_answer else None
        if 300 <= ans.status < 400:
            return rpc_error(msg_id, "The server redirected /mcp (a sign-in page in front of AnnZarro?). The bridge "
                                  "never follows a redirect with the token.") if needs_answer else None
        if ans.status in (202, 204) and not ans.body:
            return None
        if ans.status in (401, 403):
            said = ans.json() if isinstance(ans.json(), dict) else {}
            err = error_word(said.get("error"))
            if said.get("reason") == UNDECLARED_PROXY:  # the token is kept: the server's setting is wrong, not the token
                return rpc_error(msg_id, UNDECLARED_PROXY_MESSAGE) if needs_answer else None
            if err == "unknown_host":  # the token file is kept: the name is wrong, not the token
                return rpc_error(msg_id, unknown_host(self.record["url"], asked_only=False).text) if needs_answer else None
            return rpc_error(msg_id, f"AnnZarro refused the token ({ans.status}{': ' + err if err else ''}). "
                                  f"It may have been revoked or expired; connect again.") if needs_answer else None
        parsed = ans.json()
        if parsed is None:
            return rpc_error(msg_id, f"AnnZarro answered {ans.status} without a JSON message.") if needs_answer else None
        if isinstance(message, dict) and message.get("method") == "tools/call" and isinstance(parsed, dict) and isinstance(parsed.get("result"), dict):
            figures.localise(parsed["result"], self._read_resource, self.record["instance"], self.home)
        return parsed

    def _read_resource(self, uri: str) -> Optional[dict]:
        """The server's answer to a standard MCP ``resources/read`` of ``uri`` (a figure the answer named), sent like any other message."""
        self._calls += 1
        return self.forward({"jsonrpc": "2.0", "id": f"bridge-{self._calls}", "method": "resources/read", "params": {"uri": uri}})


def serve(record: dict, stdin: TextIO = None, stdout: TextIO = None, proxy: Optional[str] = None, env=None,
          state_dir: Optional[str] = None, home: Optional[str] = None) -> int:
    return pump(Forwarder(record, proxy=proxy, env=env, state_dir=state_dir, home=home), stdin, stdout)


def pump(fw, stdin: TextIO = None, stdout: TextIO = None) -> int:
    """Every line of ``stdin`` through ``fw.forward`` until it ends."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except (ValueError, RecursionError):  # too deep to parse is a parse error, and the bridge keeps serving (L7)
                out = rpc_error(None, "Parse error", -32700)
            else:
                out = fw.forward(message)
            if out is not None:
                stdout.write(json.dumps(out, separators=(",", ":")) + "\n")
                stdout.flush()
    finally:
        fw.close()
    return 0


def run(url: str, instance: Optional[str] = None, proxy: Optional[str] = None, home: Optional[str] = None,
        state_dir: Optional[str] = None) -> int:
    record = tokens.load(instance, home) if instance else tokens.find_by_url(url, home)
    if record["url"].rstrip("/") != url.rstrip("/"):
        raise tokens.TokenFileError(f"The saved connection {record['instance'][:8]} is for {record['url']}, not {url}.")
    return serve(record, proxy=proxy, state_dir=state_dir, home=home)
