"""``POST /api/v1/agent/pair``: a program without the helper gives the one-time code of a hosted https site and gets a token
(``guard.hosted_site``). The grant is **pending**: the token opens nothing but ``whoami`` until the user allows it in the page.
"""
from __future__ import annotations

from flask import current_app, jsonify, request

from annzarro.agent import wire

from . import activity, grants, guard, limits, pairing, store, tokens


def _announce(user, grant):
    activity.record(current_app.config, user=user, text=activity.phrase('"{name}" asked to connect again; its earlier request was dropped.' if grant.get("replaced") else
                                                               '"{name}" asked to connect.', name=grant["name"]),
                    action="agent.pair", grant=grant["id"], agent=grant["name"], via="agent", address=request.remote_addr,
                    detail={"how": "code"})


def redeem(config, code, name, address, *, session=False, secret=None):
    """Spend ``code`` and make a pending grant of the user it belongs to: ``(None, grant, token, None)``, or
    ``(reason, None, None, wait)`` with ``reason`` one of ``rate_limited`` (``wait`` seconds), ``invalid_code`` and ``too_many_agents``.
    The one place the HTTP route and the MCP ``pair`` tool both go through, so the code's limits cannot differ between them.

    Only the code a try finds limits it (``pairing.look``), the slow hash runs outside the store's lock, and only a right code writes."""
    seen = store.read(config)
    try:
        holder, found, wait = pairing.look(config, seen, code, grants.clock())
    except limits.Unavailable:
        wait = limits.WINDOW_S      # a try that cannot be counted is refused, like any other call
    if wait is not None:
        return "rate_limited", None, None, wait
    account = seen.get("code_accounts", {}).get(holder)
    if holder is None or not tokens.account_current(config, holder, account):
        return "invalid_code", None, None, None

    def run(data):
        now = grants.clock()
        user, entry = pairing.redeem(data, found, now)
        if user is None:
            return "invalid_code", None, None, None
        grant, token = grants.create(data, user, name, address, now, session=session, secret=secret, via="code",
                                     code_made=entry.get("made_ts"), account=account)
        return None, dict(grant), token, None
    try:
        return store.update(config, run)
    except grants.GrantError as error:
        return error.code, None, None, None


PAIR_BODY = 16 * 1024      # chosen: far above a code and a name, far below the server's request cap


def pair():
    body = guard.body(PAIR_BODY)             # two short strings, from a caller who has proved nothing yet
    name = grants.clean_name(body.get("name")) if isinstance(body.get("name"), str) else ""
    if not name:
        return guard.refuse("name_required", 400)
    if not grants.own_name(name):
        return guard.refuse("name_refused", 400)
    failure, grant, token, wait = redeem(current_app.config, body.get("code"), name, request.remote_addr or "")
    if failure == "rate_limited":
        reply = guard.refuse(failure, 429)
        reply.headers["Retry-After"] = str(wait)
        return reply
    if failure:
        return guard.refuse(failure, 403)
    _announce(grant["user"], grant)
    return jsonify({"token": token, "grant": grant["id"], "instance": current_app.extensions["annzarro_agent"].instance, "status": "pending"})


def add_to(bp):
    bp.add_url_rule(wire.PAIR_PATH, "pair", guard.agent_guard(pair, token=False), methods=["POST"])

