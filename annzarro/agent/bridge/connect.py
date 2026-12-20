"""``agent connect`` (with a code, or ``--local``) and ``agent unlock``: what each saves and prints."""
from __future__ import annotations

import json
import math
import socket
import time
from typing import Optional

from annzarro.agent import wire
from annzarro.agent.bridge import local, mcp_stdio, tokens, transport
from annzarro.agent.bridge.reach import PLAIN_HTTP_MESSAGE, check_reach
from annzarro.agent.bridge.sentences import unknown_host
from annzarro.agent.bridge.transport import StepError
from annzarro.utils.plain_http import UNDECLARED_PROXY, UNDECLARED_PROXY_MESSAGE

PAIR_PATH = wire.PAIR_PATH


class ConnectError(Exception):
    pass


def normalise_code(code: str) -> str:
    c = (code or "").strip().upper()
    plain = c.replace("-", "")
    if len(plain) != wire.PAIRING_LENGTH or not set(c) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"):
        raise ValueError("That is not a pairing code. A code has 16 letters and digits in four groups.")
    return "-".join(plain[n:n + 4] for n in range(0, wire.PAIRING_LENGTH, 4))


CODE_NOT_SENT_ON_LOOPBACK = ("The code was not sent: this connection is to plain loopback and the server cannot prove itself "
                             "without its run file. Run this on the machine where AnnZarro runs, or use its https address.")
LOCAL_INSTEAD = "Use `annzarro agent connect --local`: it needs no code."
SIGN_IN_NO_LOCAL = ("This AnnZarro has sign-in, so `--local` does not apply. Use the pairing code from its Agents panel, with "
                    "the HTTPS or network address in the Connect text.")
SIGN_IN_NO_UNLOCK = "This AnnZarro has sign-in, so there is nothing to unlock: sign in on its page."


RETRY_429_S = 60.0   # M2-CONTRACT 3h item 7: a flood on loopback delays pairing, so the bridge waits it out
RETRY_PAUSE_S = (1.0, 10.0)


def refusal(url: str, run_file_readable: bool, proxy: Optional[str] = None) -> Optional[str]:
    """The sentence for why ``connect_with_code`` would send no code to ``url``, or None when it would.

    Plain HTTP beyond loopback is decided by the server: ``check_reach`` goes on only where its ``hello`` says the request came over
    plain HTTP and pairing is open, which is a server with sign-in (operator ruling, item 13).

    Pure: the one place the rule lives, shared by ``connect_with_code`` and by the test that feeds it every command the
    Connect prompt prints (M2-CONTRACT 3h item 8; red-team M14).
    """
    target = transport.parse_url(url)
    if target.scheme == "http" and target.is_loopback and proxy:
        return PLAIN_HTTP_MESSAGE  # a proxy hop is plain text: "loopback" would be the proxy's
    if target.scheme == "http" and target.is_loopback:
        if run_file_readable:
            return LOCAL_INSTEAD
        if not mcp_stdio.PROVE_ON_LOOPBACK:  # Q8 (b): a token would never be sent from here, so no code is spent
            return CODE_NOT_SENT_ON_LOOPBACK
    return None


def would_send(url: str, run_file_readable: bool, proxy: Optional[str] = None) -> bool:
    """Whether ``agent connect URL`` would send the code at all (``run_file_readable``: this user can read the instance's run file)."""
    return refusal(url, run_file_readable, proxy) is None


def _pause(answer: "transport.Answer") -> float:
    try:
        wait = float(answer.headers.get("retry-after", ""))
    except ValueError:
        wait = RETRY_PAUSE_S[0]
    if math.isnan(wait):  # "nan" would pass max() and end the retries at once
        wait = RETRY_PAUSE_S[0]
    return min(max(wait, RETRY_PAUSE_S[0]), RETRY_PAUSE_S[1])


def connect_with_code(url: str, instance: str, code: str, name: str, proxy: Optional[str] = None,
                      ca_file: Optional[str] = None, pin: Optional[str] = None, home: Optional[str] = None,
                      env=None, state_dir: Optional[str] = None, sleep=time.sleep, clock=time.monotonic) -> dict:
    """Check first (the code is sent only to the instance the Connect text names), then pair and save the token.

    On plain loopback, where this user can read the run file of that instance, the code is refused: ``--local``
    proves the server both ways and needs no code (amendment 5 Part A). A ``429`` is retried for up to a minute, each
    time on a connection that proves the server again (a refused try never touches the code).
    """
    code = normalise_code(code)
    why = refusal(url, local.find_run_file(state_dir, instance) is not None, proxy)
    if why:
        raise ConnectError(why)
    deadline = clock() + RETRY_429_S
    while True:
        reach = check_reach(url, instance, proxy=proxy, ca_file=ca_file, pin=pin, env=env, keep_open=True)
        if not reach.ok:
            raise ConnectError(reach.message)
        conn = reach.connection
        try:
            try:
                ans = conn.request("POST", PAIR_PATH, json.dumps({"code": code, "name": name}).encode("utf-8"))
            except StepError as e:
                raise ConnectError(e.message) from None
            if ans.status == 429 and clock() + _pause(ans) <= deadline:
                pause = _pause(ans)
            else:
                pause = None
                data = ans.json()
                if ans.status != 200 or not isinstance(data, dict):
                    err = transport.error_word(data.get("error")) if isinstance(data, dict) else None
                    if err == "unknown_host":
                        raise ConnectError(unknown_host(conn.target.url, asked_only=False).text)
                    if isinstance(data, dict) and data.get("reason") == UNDECLARED_PROXY:
                        raise ConnectError(UNDECLARED_PROXY_MESSAGE)
                    if ans.status == 429:
                        raise ConnectError("AnnZarro is limiting how often pairing codes are tried from this address and "
                                           "did not accept this one in time. Try again in a minute.")
                    raise ConnectError(f"The server did not accept the code ({ans.status}{': ' + err if err else ''}). "
                                       f"Ask the user for a new one.")
                # the instance that answered the pairing must be the one that passed the check
                if data.get("instance") != reach.instance or not isinstance(data.get("token"), str):
                    raise ConnectError("The server's answer did not match the instance that was checked; nothing was saved.")
                record = {"url": conn.target.url, "instance": reach.instance, "pin": conn.pin, "ca": ca_file,
                          "token": data["token"], "grant": data.get("grant"), "name": name}
                path = tokens.save(record, home)
                over_http = data.get("transport") == "http"
                undeclared = data.get("transport_reason") == UNDECLARED_PROXY
        finally:
            conn.close()
        if pause is None:
            return {"path": str(path), "instance": reach.instance, "status": data.get("status", "pending"),
                    "plain_http": over_http, "undeclared_proxy": undeclared}
        sleep(pause)


def _run_file(state_dir: str, instance: Optional[str], sign_in_message: str) -> "local.RunFile":
    """The run file; where there is none because the server has sign-in (it writes none then), the sentence says that."""
    try:
        return local.read_run_file(state_dir, instance)
    except local.LocalError:
        if local.has_sign_in(state_dir):
            raise ConnectError(sign_in_message) from None
        raise


def connect_local(state_dir: str, name: str, instance: Optional[str] = None, home: Optional[str] = None) -> dict:
    run = _run_file(state_dir, instance, SIGN_IN_NO_LOCAL)
    with local.LocalSession(run, by_page=True) as session:       # it answers with a token, which the entrance does not take
        session.verify_server()
        data = session.connect(name)
        record = {"url": run.url, "instance": run.instance, "pin": None, "ca": None, "token": data["token"],
                  "grant": data.get("grant"), "name": name}
        path = tokens.save(record, home)
    return {"path": str(path), "instance": run.instance, "status": data.get("status", "pending")}


def unlock(state_dir: str, instance: Optional[str] = None) -> dict:
    run = _run_file(state_dir, instance, SIGN_IN_NO_UNLOCK)
    with local.LocalSession(run) as session:
        session.verify_server()
        data = session.unlock_key()
        data["port"] = run.port  # which listener the key belongs to: the page it is pasted into must reach this port (red-team M3)
        data["machine"] = socket.gethostname()
        return data
