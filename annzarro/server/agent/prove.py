"""``POST <root>/api/v1/agent/prove`` (amendment 5, Part A): the server proves, on the connection a client is about to send its token on,
that it is the AnnZarro the token belongs to.

In ``{"grant", "nonce"}`` (a nonce of 32 lowercase hex characters the client made for this connection); out ``{"instance", "proof"}`` with
``proof = HMAC-SHA256(K, "grant\0" + instance + "\0" + grant + "\0" + nonce)`` in hex, ``K`` the grant's proof key. For a grant that is
unknown, ended, expired or has no key (made before this existed, or bound to an MCP session id) the answer has the same shape, computed
with a key made at random at start, so the route does not say which grants exist. 30 requests a minute per address.

The route allows or refuses nothing by address: whether a client may rely on it over plain loopback is the client's rule (Q-A5-1), and
changing that rule is one condition there, not here.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from flask import current_app, jsonify, request

from . import grants, guard, limits, store

NONCE = re.compile(r"^[0-9a-f]{32}$")
PER_MINUTE = 30
_DECOY = secrets.token_bytes(32)


def proof_of(key: bytes, instance: str, grant: str, nonce: str) -> str:
    return hmac.new(key, "\0".join(("grant", instance, grant, nonce)).encode("utf-8"), hashlib.sha256).hexdigest()


def prove():
    if not limits.take_address("prove:" + (request.remote_addr or ""), PER_MINUTE):
        return guard.refuse("rate_limited", 429)
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    gid, nonce = body.get("grant"), body.get("nonce")
    if not isinstance(gid, str) or len(gid) > 64 or not isinstance(nonce, str) or not NONCE.match(nonce):
        return guard.refuse("bad_request", 400)
    instance = current_app.extensions["annzarro_agent"].instance
    grant = store.read(current_app.config)["grants"].get(gid)
    key = None
    if grant is not None and grants.live(grant, grants.clock()) and isinstance(grant.get("proof_key"), str):
        key = bytes.fromhex(grant["proof_key"])
    reply = jsonify({"instance": instance, "proof": proof_of(key if key is not None else _DECOY, instance, gid, nonce)})
    reply.headers["Cache-Control"] = "no-store"
    return reply


def add_to(bp):
    bp.add_url_rule("/api/v1/agent/prove", "prove", guard.open_route(prove), methods=["POST"])
