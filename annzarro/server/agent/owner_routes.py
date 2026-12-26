"""The routes of owner proof (amendment 4), registered only when login is off: with login on the session is the proof.

``POST local/hello``, ``POST local/unlock`` and ``POST local/connect`` answer a program on the server's machine that proves it can read
the run file (M2-CONTRACT 4a), at the entrance; the desktop app's own process asks the first two on the page's port. ``POST owner`` gives a
page an owner token for a one-time key; ``DELETE owner`` (the panel's Lock) ends the token the request carries. None of them can allow an
agent.
"""
from __future__ import annotations

from flask import current_app, g, jsonify, request

from annzarro.agent import wire

from . import activity, collect, grants, guard, levels, owner, views, app_state


def local_hello():
    outcome = owner.hello(current_app.config, app_state().instance, guard.body(guard.PROOF_BODY).get("nonce"))
    if isinstance(outcome, str):
        return guard.refuse(outcome, 404 if outcome == "no_run_file" else 400)
    return jsonify(outcome)


def local_unlock():
    body = guard.body(guard.PROOF_BODY)
    config, instance = current_app.config, app_state().instance
    run = owner.read_run(config, instance)
    if not owner.client_proof_ok(config, instance, body.get("nonce"), body.get("proof"), wire.PURPOSE_UNLOCK):
        return guard.refuse("bad_proof", 403)
    key, expires = owner.make_unlock_key(config)
    if not owner.same_secret(config, instance, run):        # New key came in between, and the proof was made with the secret it ended
        owner.forget_key(config, key)
        return guard.refuse("bad_proof", 403)
    return jsonify({"key": key, "expires": expires})


def exchange():
    outcome, value = owner.exchange_key(current_app.config, guard.body(guard.PROOF_BODY).get("key"))
    if outcome != "ok":
        return guard.refuse("invalid_key", 403)
    g.agent_page = owner.page_name(value)
    activity.record(current_app.config, user=grants.OWNER, text="You unlocked a page.", action="agent.owner_unlock",
                    address=request.remote_addr)       # never the key or the token
    return jsonify({"token": value, "instance": app_state().instance,
                    "expires": grants.iso(owner.expiry_of(current_app.config, value)), "idle_s": owner.idle_s(current_app.config)})


def lock():
    """Lock: every owner token ends at once, this page's, a copy of it and every other page's (M2-CONTRACT 3h item 3 (e)), with the unlock
    keys made before it and every level; what was still on its way to raise anything is refused (M3 contract 8.6)."""
    owner.lock(current_app.config)
    levels.lock(current_app.config, grants.OWNER)
    views.drop(current_app.config, grants.OWNER)      # a page that is locked uploads no more
    activity.record(current_app.config, user=grants.OWNER, text="You locked a page.", action="agent.owner_lock", address=request.remote_addr)
    return jsonify({"locked": True})


def add_to(bp):
    base = wire.API
    bp.add_url_rule(wire.LOCAL_HELLO_PATH, "local_hello", guard.open_route(local_hello, proof=True, browser=False, local="app"), methods=["POST"])
    bp.add_url_rule(wire.LOCAL_UNLOCK_PATH, "local_unlock", guard.open_route(local_unlock, proof=True, browser=False, local="app"), methods=["POST"])
    bp.add_url_rule(wire.LOCAL_CONNECT_PATH, "local_connect", guard.open_route(collect.local_connect, proof=True, browser=False, local="entrance"),
                    methods=["POST"])
    bp.add_url_rule(f"{base}/owner", "owner_exchange", guard.open_route(exchange, proof=True), methods=["POST"])
    bp.add_url_rule(f"{base}/owner", "owner_lock", guard.page_guard(lock), methods=["DELETE"])
