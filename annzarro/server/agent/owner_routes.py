"""The routes of owner proof (amendment 4), registered only when login is off: with login on the session is the proof.

``POST local/hello``, ``POST local/unlock`` and ``POST local/connect`` answer a program on the server's machine that proves it can read
the run file (M2-CONTRACT 4a). ``POST owner`` gives a page an owner token for a one-time key; ``DELETE owner`` (the panel's Lock) ends the
token the request carries. None of them can allow an agent.
"""
from __future__ import annotations

from flask import current_app, jsonify, request

from . import activity, grants, guard, limits, owner, views, app_state


def _json_object():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


HELLO_PER_MINUTE = 30


def local_hello():
    try:       # each call stores two nonces and rewrites the file
        within = limits.take_address(current_app.config, limits.address_key("local-hello", request.remote_addr), HELLO_PER_MINUTE)
    except limits.Unavailable:
        return guard.refuse("unavailable", 503)
    if not within:
        return guard.refuse("rate_limited", 429)
    outcome = owner.hello(current_app.config, app_state().instance, _json_object().get("nonce"))
    if isinstance(outcome, str):
        return guard.refuse(outcome, 404 if outcome == "no_run_file" else 400)
    return jsonify(outcome)


def local_unlock():
    body = _json_object()
    if not owner.client_proof_ok(current_app.config, app_state().instance, body.get("nonce"), body.get("proof"), "unlock"):
        return guard.refuse("bad_proof", 403)
    key, expires = owner.make_unlock_key(current_app.config)
    return jsonify({"key": key, "expires": expires})


def exchange():
    outcome, value = owner.exchange_key(current_app.config, _json_object().get("key"), request.remote_addr or "")
    if outcome == "limited":
        reply = guard.refuse("rate_limited", 429)
        reply.headers["Retry-After"] = str(value)
        return reply
    if outcome != "ok":
        return guard.refuse("invalid_key", 403)
    activity.record(current_app.config, user=grants.OWNER, text="You unlocked a page.", action="agent.owner_unlock",
                    address=request.remote_addr)       # never the key or the token
    return jsonify({"token": value, "instance": app_state().instance})


def lock():
    """Lock: the token this request carries ends at once (a copy of it is as dead as the page's)."""
    owner.revoke_token(current_app.config, request.headers.get(owner.HEADER))
    views.drop(current_app.config, grants.OWNER)      # a page that is locked uploads no more
    activity.record(current_app.config, user=grants.OWNER, text="You locked a page.", action="agent.owner_lock", address=request.remote_addr)
    return jsonify({"locked": True})


def add_to(bp):
    base = "/api/v1/agent"
    bp.add_url_rule(f"{base}/local/hello", "local_hello", guard.open_route(local_hello, proof=True), methods=["POST"])
    bp.add_url_rule(f"{base}/local/unlock", "local_unlock", guard.open_route(local_unlock, proof=True), methods=["POST"])
    bp.add_url_rule(f"{base}/owner", "owner_exchange", guard.open_route(exchange, proof=True), methods=["POST"])
    bp.add_url_rule(f"{base}/owner", "owner_lock", guard.page_guard(lock), methods=["DELETE"])
