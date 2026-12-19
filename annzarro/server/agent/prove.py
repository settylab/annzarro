"""``POST <root>/api/v1/agent/prove`` (amendment 5, Part A): the server proves, on the connection a client is about to send its token on,
that it is the AnnZarro the token belongs to.

In ``{"grant", "nonce"}`` (a nonce of 32 lowercase hex characters the client made for this connection); out ``{"instance", "proof"}`` with
``proof = HMAC-SHA256(K, "grant\0" + instance + "\0" + grant + "\0" + nonce)`` in hex, ``K`` the grant's proof key. For a grant that is
unknown, ended, expired or has no key (made before this existed, or bound to an MCP session id) the answer has the same shape, computed
with a key made at random at start, so the route does not say which grants exist. There is no rate limit (M2-CONTRACT 3h
item 7): a request costs one HMAC and writes nothing. A request a browser made, or one for a name this server does not answer to, is
refused (``guard.open_route``), and the body is at most 4 KiB.

The route allows or refuses nothing by address: whether a client may rely on it over plain loopback is the client's rule (Q-A5-1), and
changing that rule is one condition there, not here.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets

from flask import current_app, jsonify, request

from annzarro.agent import wire

from . import grants, guard, owner, store, tokens

NONCE = re.compile(wire.HEX32_PATTERN)
DECOY_FILE = "prove-decoy.key"       # made once per start, removed with the rest of the run directory's state (limits.clear)


def _decoy_key(config, gid: str) -> bytes:
    """The key a grant that does not exist (or has ended) answers with. It is derived from one secret the workers share, a 0600 file in
    the run directory made once, so every worker gives the same proof for the same ``(grant, nonce)`` as it would for a live grant and
    two requests cannot tell the two apart. Without a usable file the secret is this process's own (one worker alone is still consistent)."""
    global _PROCESS_SECRET
    path = owner.run_dir(config) / DECOY_FILE
    secret = None
    try:
        secret = bytes.fromhex(path.read_text().strip())
    except (OSError, ValueError):
        temporary = path.with_name(f".{DECOY_FILE}.{secrets.token_hex(4)}")
        try:       # written whole under a temporary name and linked into place: a reader never sees a half-written secret
            descriptor = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w") as handle:
                handle.write(secrets.token_hex(32))
            os.link(str(temporary), str(path))
        except OSError:
            pass                      # linked by another worker a moment ago, or no run directory
        finally:
            try:
                os.unlink(temporary)
            except OSError:
                pass
        try:
            secret = bytes.fromhex(path.read_text().strip())
        except (OSError, ValueError):
            secret = None
    if not secret or len(secret) != 32:
        _PROCESS_SECRET = _PROCESS_SECRET or secrets.token_bytes(32)
        secret = _PROCESS_SECRET
    return hmac.new(secret, ("annzarro prove decoy v1\0" + gid).encode("utf-8"), hashlib.sha256).digest()


_PROCESS_SECRET = None


def proof_of(key: bytes, instance: str, grant: str, nonce: str) -> str:
    return hmac.new(key, wire.FIELD_SEP.join(("grant", instance, grant, nonce)).encode("utf-8"), hashlib.sha256).hexdigest()


def prove():
    body = guard.body(guard.PROOF_BODY)
    gid, nonce = body.get("grant"), body.get("nonce")
    if not isinstance(gid, str) or len(gid) > 64 or not isinstance(nonce, str) or not NONCE.match(nonce):
        return guard.refuse("bad_request", 400)
    instance = current_app.extensions["annzarro_agent"].instance
    grant = store.read(current_app.config)["grants"].get(gid)
    key = None
    if (grant is not None and grants.live(grant, grants.clock()) and isinstance(grant.get("proof_key"), str)
            and tokens.account_current(current_app.config, grant["user"], grant.get("account"))):
        key = bytes.fromhex(grant["proof_key"])
    reply = jsonify({"instance": instance, "proof": proof_of(key if key is not None else _decoy_key(current_app.config, gid), instance, gid, nonce)})
    reply.headers["Cache-Control"] = "no-store"
    return reply


def add_to(bp):
    bp.add_url_rule(wire.PROVE_PATH, "prove", guard.open_route(prove, host=True, browser=False), methods=["POST"])
