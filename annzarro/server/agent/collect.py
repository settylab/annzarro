"""``POST collect`` and ``POST local/connect`` with a key (contract 0.10.0, 6.3 step 4 and 6.4).

An agent proves itself by a signature in the body and by nothing else. **Without a valid signature the answer is ``waiting``, whatever the
key**, before anything is looked up. With one, six questions are asked in their order and the first that fits answers; only the second, a
request the user pasted, writes. So a caller who was not allowed can neither write here nor learn whether a key is known.

:func:`answer` is the whole of it for either listener; the entrance's route also waits a moment for the user (:func:`_view`). The page's side
gets its own route with the signed answers."""
from __future__ import annotations

import base64
import logging
import threading
import time
from typing import NamedTuple, Optional

from flask import current_app, g, jsonify, request

from annzarro.agent import keys, messages, wire
from annzarro.server import client_gone, listeners

from . import activity, certificates, grants, guard, identity, key_check, key_grants, levels, nonces, owner, pages, proposals, store, tokens, views

logger = logging.getLogger(__name__)

HOLD_S = 25             # how long a signed question that gets ``waiting`` may be held for the user
HOLD_POLL_S = 0.5       # chosen
MAX_HELD = 16           # more than these are answered at once
MAX_NAME = 1000

_held = threading.BoundedSemaphore(MAX_HELD)


class Collected(NamedTuple):
    """``payload`` is the answer's body, with ``status`` its HTTP status. ``message`` is the signed ``collect``, or None where no signature
    verified: such an answer is never signed."""
    status: int
    payload: dict
    message: Optional[bytes] = None
    nonce: Optional[str] = None


WAITING = {"status": "waiting"}


def _key_sent(text):
    """``(key, public key)`` of the body's ``key``, or None."""
    if not isinstance(text, str) or len(text) > 400:
        return None
    try:
        spki = base64.b64decode(text, validate=True)
        return key_grants.key_of(spki), keys.from_spki(spki)
    except ValueError:
        return None


def _signed(config, instance, body, way):
    """``(key, invitation, message)`` where the body is one whole, signed question; else None. Looks at no grant."""
    sent = _key_sent(body.get("key"))
    texts = [body.get(field) for field in ("door", "invite", "nonce", "name", "signature")]
    if sent is None or body.get("way") != way or not all(isinstance(text, str) and len(text) <= MAX_NAME for text in texts):
        return None
    door, invite, nonce, name, signature = texts
    if door != identity.read(config).fingerprint:
        return None
    if invite:
        try:
            invite = messages.read_invitation(invite)
        except ValueError:
            return None
    message = messages.collect_message(door, way, instance, invite, nonce, name)
    return (sent[0], invite, message) if keys.verified(sent[1], message, signature) else None


def answer(config, instance, body, way, address, shown_way) -> Collected:
    """``way``: the word of the listener the request came to, which the agent signs. ``shown_way``: the word of ``key_check`` the page shows."""
    try:
        signed = _signed(config, instance, body, way)
    except identity.IdentityError as error:
        logger.warning("Agents: nobody can connect: %s", error)
        signed = None
    if signed is None:
        return Collected(200, WAITING)
    key, invite, message = signed
    nonce = body["nonce"]
    grant = key_check.live(config, key)
    if not nonces.fresh(config, nonce) or grant is not None and grant.get("nonce") == nonce:
        return Collected(401, {"error": "nonce_refused"}, message)
    return _told(config, key, invite, body["name"], way, address, shown_way, message, nonce)


def _told(config, key, invite, name, way, address, shown_way, message, nonce) -> Collected:
    """The six questions, for a signature that verified."""
    now, data = grants.clock(), store.read(config)
    grant = key_check.live(config, key)
    if grant is None and _collectable(config, data, key, invite, now):
        grant = _collect(config, key, invite, name, shown_way, address, nonce)
        data = store.read(config)
    if grant is not None:
        return _allowed(config, key, grant, way, message, nonce)
    status, why = key_grants.question(data, key, invite, now)
    return Collected(200, {"status": status, **({"why": why} if why else {})}, message, nonce)


def _collectable(config, data, key, invite, now):
    row = key_grants.collectable(data, key, invite, now)
    return row if row is not None and tokens.account_current(config, row["user"], row["account"]) else None


def _collect(config, key, invite, name, way, address, nonce):
    """Under the store's lock: the request is looked for again, and becomes the agent's grant. None where the user took it back just now."""
    name = grants.clean_name(name) or "Agent"

    def run(data):
        now = grants.clock()
        row = _collectable(config, data, key, invite, now)
        if row is None or key_grants.allowed(data, key, now) is not None:
            return None
        grant, old = key_grants.collect(data, row, key, name, way, address, nonce, now, pages.is_open(config, row["user"], row["page"]))
        return dict(grant), old and dict(old)
    done = store.update(config, run)
    if done is None:
        return key_check.live(config, key)
    grant, old = done
    activity.record(config, user=grant["user"], text=activity.phrase('"{name}" connected with the code you pasted.', name=grant["name"]),
                    action="agent.collect", grant=grant["id"], agent=grant["name"], via="agent", address=address,
                    detail={"datasets": len(grant["datasets"]), "see_view": grant["see_view"], "way": way})
    if old:
        from . import render_routes
        proposals.end_for_grant(config, old["id"])
        views.drop(config, old["user"])
        render_routes.stop_drawings(config, old["user"])
        levels.sweep(config)
        activity.record(config, user=old["user"], text=activity.phrase('"{new}" replaced "{name}".', new=grant["name"], name=old["name"]),
                        action="agent.replaced", grant=old["id"], agent=old["name"], via="agent", address=address, detail={"by": grant["id"]})
    return grant


def _allowed(config, key, grant, way, message, nonce):
    user = grant["user"]
    return Collected(200, {
        "status": "allowed", "grant": grant["id"],
        "certificate": certificates.issue(config, key, grant["id"], grant["expires_ts"]) if way == wire.WAY_ENTRANCE else None,
        "expires": grants.iso(grant["expires_ts"]), "user": user[5:] if user.startswith("user:") else None,
        "page": "open" if pages.is_open(config, user, grant["page"]) else "closed"}, message, nonce)


# ---- the routes --------------------------------------------------------------------------------------------------------------------

def _reply(found: Collected):
    response = jsonify(found.payload)
    response.status_code = found.status
    response.headers["Cache-Control"] = "no-store"
    return response


def _view():
    """On the entrance. A signed question that gets ``waiting`` is held a while: the user may be pasting. Not by a worker that stops: the
    agent asks again, and the next one answers."""
    if not listeners.on_entrance(request.environ):
        return guard.refuse("not_found", 404)
    config, instance = current_app.config, current_app.extensions["annzarro_agent"].instance
    body, address = guard.body(guard.PROOF_BODY), request.remote_addr or ""
    found = answer(config, instance, body, wire.WAY_ENTRANCE, address, key_check.ENCRYPTED)
    if found.message is None or found.payload != WAITING or HOLD_S <= 0 or not _held.acquire(blocking=False):
        return _reply(found)
    try:
        opened = current_app.extensions.get("annzarro_agent_entrance")
        gone = client_gone.probe_of(request.environ) if client_gone.enabled(config) else None
        key, invite, _ = _signed(config, instance, body, wire.WAY_ENTRANCE)
        end = time.monotonic() + HOLD_S
        while time.monotonic() < end and not (gone and gone()) and not getattr(opened, "closed", False):
            time.sleep(HOLD_POLL_S)
            data, now = store.read(config), grants.clock()
            if (key_check.live(config, key) or _collectable(config, data, key, invite, now)
                    or key_grants.question(data, key, invite, now)[0] != "waiting"):
                # the signature was made in time: what it asks is answered now, whatever the nonce's age
                return _reply(_told(config, key, invite, body["name"], wire.WAY_ENTRANCE, address, key_check.ENCRYPTED, found.message, found.nonce))
        return _reply(found)
    finally:
        _held.release()


def local_connect(body):
    """``local/connect`` with a ``key``; the caller has proven the run secret. The request has no token: its agent collects."""
    sent = _key_sent(body["key"])
    if sent is None:
        return guard.refuse("bad_key", 400)
    config, address = current_app.config, request.remote_addr or ""
    name = grants.clean_name(body.get("name")) if isinstance(body.get("name"), str) else ""

    def run(data):
        before = set(data["grants"])
        row, status = key_grants.ask_here(data, grants.OWNER, sent[0], name or "Local agent", guard.way_in_use(), address, grants.clock())
        return dict(row), status, row["id"] not in before
    try:
        row, status, new = store.update(config, run)
    except grants.GrantError as error:
        return guard.refuse(error.code, error.status)
    if new:
        activity.record(config, user=grants.OWNER, text=activity.phrase('"{name}" asked to connect.', name=row["name"]), action="agent.pair",
                        grant=row["id"], agent=row["name"], via="agent", address=address, detail={"how": "local"})
    return jsonify({"grant": row["id"], "status": status, "instance": current_app.extensions["annzarro_agent"].instance})


def add_to(bp):
    bp.add_url_rule(wire.COLLECT_PATH, "collect", guard.open_route(_view, browser=False), methods=["POST"])
