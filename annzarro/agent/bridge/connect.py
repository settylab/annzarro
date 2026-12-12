"""``agent connect`` (with a code, or ``--local``) and ``agent unlock``: what each saves and prints."""
from __future__ import annotations

import json
from typing import Optional

from annzarro.agent.bridge import local, mcp_stdio, tokens, transport
from annzarro.agent.bridge.reach import PLAIN_HTTP_MESSAGE, check_reach, unknown_host_message
from annzarro.agent.bridge.transport import StepError

PAIR_PATH = "/api/v1/agent/pair"


class ConnectError(Exception):
    pass


def normalise_code(code: str) -> str:
    c = (code or "").strip().upper()
    plain = c.replace("-", "")
    if len(plain) != 8 or not set(c) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"):
        raise ValueError("The pairing code is 8 characters, shown as XXXX-XXXX.")
    return f"{plain[:4]}-{plain[4:]}"


CODE_NOT_SENT_ON_LOOPBACK = ("The code was not sent: this connection is to plain loopback and the server cannot prove itself "
                             "without its run file. Run this on the machine where AnnZarro runs, or use its https address.")
LOCAL_INSTEAD = "Use `annzarro agent connect --local`: it needs no code."


def connect_with_code(url: str, instance: str, code: str, name: str, proxy: Optional[str] = None,
                      ca_file: Optional[str] = None, pin: Optional[str] = None, home: Optional[str] = None,
                      env=None, state_dir: Optional[str] = None) -> dict:
    """Check first (the code is sent only to the instance the Connect text names), then pair and save the token.

    On plain loopback, where this user can read the run file of that instance, the code is refused: ``--local``
    proves the server both ways and needs no code (amendment 5 Part A).
    """
    code = normalise_code(code)
    target = transport.parse_url(url)
    if target.scheme == "http" and (not target.is_loopback or proxy):  # the client applies amendment 1's rule itself
        raise ConnectError(PLAIN_HTTP_MESSAGE)  # (a proxy hop is plain text too: "loopback" would be the proxy's)
    if target.scheme == "http":
        if local.find_run_file(state_dir, instance) is not None:
            raise ConnectError(LOCAL_INSTEAD)
        if not mcp_stdio.PROVE_ON_LOOPBACK:  # Q8 (b): a token would never be sent from here, so no code is spent
            raise ConnectError(CODE_NOT_SENT_ON_LOOPBACK)
    reach = check_reach(url, instance, proxy=proxy, ca_file=ca_file, pin=pin, env=env, keep_open=True)
    if not reach.ok:
        raise ConnectError(reach.message)
    conn = reach.connection
    try:
        try:
            ans = conn.request("POST", PAIR_PATH, json.dumps({"code": code, "name": name}).encode("utf-8"))
        except StepError as e:
            raise ConnectError(e.message) from None
        data = ans.json()
        if ans.status != 200 or not isinstance(data, dict):
            err = transport.error_word(data.get("error")) if isinstance(data, dict) else None
            if err == "unknown_host":
                raise ConnectError(unknown_host_message(conn.target.host))
            raise ConnectError(f"The server did not accept the code ({ans.status}{': ' + err if err else ''}). "
                               f"Ask the user for a new one.")
        # the instance that answered the pairing must be the one that passed the check
        if data.get("instance") != reach.instance or not isinstance(data.get("token"), str):
            raise ConnectError("The server's answer did not match the instance that was checked; nothing was saved.")
        record = {"url": conn.target.url, "instance": reach.instance, "pin": conn.pin, "ca": ca_file,
                  "token": data["token"], "grant": data.get("grant"), "name": name}
        path = tokens.save(record, home)
    finally:
        conn.close()
    return {"path": str(path), "instance": reach.instance, "status": data.get("status", "pending")}


def connect_local(state_dir: str, name: str, instance: Optional[str] = None, home: Optional[str] = None) -> dict:
    run = local.read_run_file(state_dir, instance)
    with local.LocalSession(run) as session:
        session.verify_server()
        data = session.connect(name)
        record = {"url": run.url, "instance": run.instance, "pin": None, "ca": None, "token": data["token"],
                  "grant": data.get("grant"), "name": name}
        path = tokens.save(record, home)
    return {"path": str(path), "instance": run.instance, "status": data.get("status", "pending")}


def unlock(state_dir: str, instance: Optional[str] = None) -> dict:
    run = local.read_run_file(state_dir, instance)
    with local.LocalSession(run) as session:
        session.verify_server()
        return session.unlock_key()
