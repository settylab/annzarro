"""``POST /api/v1/agent/pair`` (agent side) and ``POST local/connect`` (the owner proof's pairing without a code).

Both make a **pending** grant: the token opens nothing but ``whoami`` until the user allows it in the page.
"""
from __future__ import annotations

from flask import current_app, jsonify, request

from . import activity, grants, guard, pairing, store, owner

BASE = "/api/v1/agent"


def _body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _answer(grant, token):
    return jsonify({"token": token, "grant": grant["id"], "instance": current_app.extensions["annzarro_agent"].instance,
                    "status": "pending"})


def _announce(user, grant, how):
    activity.record(current_app.config, user=user, text=activity.phrase('"{name}" asked to connect.', name=grant["name"]),
                    action="agent.pair", grant=grant["id"], agent=grant["name"], via="agent", address=request.remote_addr,
                    detail={"how": how})


def redeem(config, code, name, address, *, session=False, secret=None):
    """Spend ``code`` and make a pending grant of the user it belongs to: ``(None, grant, token)`` or ``(reason, None, None)`` with
    ``reason`` one of ``rate_limited``, ``invalid_code`` and ``too_many_agents``. The one place the HTTP route and the MCP ``pair`` tool
    both go through, so the code's limits cannot differ between them."""
    def run(data):
        now = grants.clock()
        user, failure = pairing.redeem(data, code, address, now)
        if failure:
            return failure, None, None       # returned, not raised: the wrong try must be written
        grant, token = grants.create(data, user, name, address, now, session=session, secret=secret)
        return None, dict(grant), token
    try:
        return store.update(config, run)
    except grants.GrantError as error:
        return error.code, None, None


def pair():
    body = _body()
    name = grants.clean_name(body.get("name")) if isinstance(body.get("name"), str) else ""
    if not name:
        return guard.refuse("name_required", 400)
    failure, grant, token = redeem(current_app.config, body.get("code"), name, request.remote_addr or "")
    if failure:
        return guard.refuse(failure, 429 if failure == "rate_limited" else 403)
    _announce(grant["user"], grant, "code")
    return _answer(grant, token)


def local_connect():
    """The same-user agent of ``annzarro agent connect --local``: proof of the run file instead of a code; still pending."""
    config = current_app.config
    body = _body()
    if not owner.client_proof_ok(config, current_app.extensions["annzarro_agent"].instance, body.get("nonce"), body.get("proof"), "connect"):
        return guard.refuse("bad_proof", 403)
    name = grants.clean_name(body.get("name")) if isinstance(body.get("name"), str) else ""
    name = name or "Local agent"

    def run(data):
        grant, token = grants.create(data, grants.OWNER, name, request.remote_addr or "", grants.clock())
        return dict(grant), token
    try:
        grant, token = store.update(config, run)
    except grants.GrantError as error:
        return guard.refuse(error.code, error.status)
    _announce(grants.OWNER, grant, "local")
    return _answer(grant, token)


def add_to(bp):
    bp.add_url_rule(f"{BASE}/pair", "pair", guard.agent_guard(pair, token=False), methods=["POST"])


def add_local(bp):
    bp.add_url_rule(f"{BASE}/local/connect", "local_connect", guard.open_route(local_connect, proof=True), methods=["POST"])
