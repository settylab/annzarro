"""``POST collect`` and ``POST local/connect`` with a key (contract 0.10.0, 6.3 step 4 and 6.4).

An agent proves itself by a signature in the body and by nothing else. **Without a valid signature the answer is ``waiting``, whatever the
key**, before anything is looked up. With one, six questions are asked in their order and the first that fits answers; only the second, a
request the user pasted, writes. So a caller who was not allowed can neither write here nor learn whether a key is known.

:func:`answer` is the whole of it for either listener; the entrance's route also waits a moment for the user (:func:`_view`). The page's side
listens on the same route: what is answered there is signed on its way out (:mod:`.signed_way`), and it waits only for a key whose code the user
pasted, in the room that all waits share, since its threads are the page's too."""
from __future__ import annotations

import base64
import logging
import threading
import time
from contextlib import contextmanager
from typing import NamedTuple, Optional

from flask import current_app, g, jsonify, request

from annzarro.agent import keys, messages, wire
from annzarro.server import client_gone, listeners
from annzarro.server.policy import agents as settings

from . import (activity, certificates, grants, guard, identity, key_check, key_grants, levels, limits, nonces, owner, pages, proposals, signed_way,
               store, tokens, versions, views)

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
    if door not in signed_way.doors(config) or wire.FIELD_SEP in nonce or not nonce.isascii():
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
        return Collected(401, {"error": "nonce_refused"}, message, nonce)
    if way == wire.WAY_PAGE and signed_way.off(config, shown_way):
        return Collected(403, {"error": signed_way.OFF}, message, nonce)
    wrong = versions.refusal(config)            # nobody connects with a version that every later request would be refused for
    if wrong:
        return Collected(*wrong, message, nonce)
    return _told(config, key, invite, body["name"], way, address, shown_way, message, nonce)


def _told(config, key, invite, name, way, address, shown_way, message, nonce) -> Collected:
    """The six questions, for a signature that verified."""
    now, data = grants.clock(), store.read(config)
    grant = key_check.live(config, key)
    if grant is None and not grants.own_name(grants.clean_name(name)):
        _end_refused(config, key, invite)
        return Collected(400, {"error": "name_refused"}, message, nonce)
    if grant is None and _collectable(config, data, key, invite, now):
        grant = _collect(config, key, invite, name, shown_way, address, nonce)
        data = store.read(config)
    if grant is not None:
        return _allowed(config, key, grant, way, message, nonce)
    status, why = key_grants.question(data, key, invite, now)
    return Collected(200, {"status": status, **({"why": why} if why else {})}, message, nonce)


def _end_refused(config, key, invite) -> None:
    """What the user pasted for this key ends with the refusal of its name: it holds no place, and they can paste the same code once more."""
    if key_grants.collectable(store.read(config), key, invite, grants.clock()) is None:
        return

    def run(data):
        now = grants.clock()
        row = key_grants.collectable(data, key, invite, now)
        if row is not None:
            grants.move(data, row, "request_timeout", now, why="name_refused")
    store.update(config, run)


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


@contextmanager
def _place_at_the_entrance(config, key, invite):
    """Whether one more question may wait there."""
    given = _held.acquire(blocking=False)
    try:
        yield given
    finally:
        if given:
            _held.release()


@contextmanager
def _place_on_the_page_side(config, key, invite):
    """The same beside the page: only a key whose code the user pasted waits, and as one of the waits that ``limits.wait_room`` counts."""
    row, taken = key_grants.pasted(store.read(config), key, invite, grants.clock()), None
    if row is not None:
        try:
            taken = limits.begin_wait(config, row["id"], row["user"])
        except limits.Unavailable:
            pass
    try:
        yield taken == "given"
    finally:
        if taken == "given":
            limits.end_wait(config, row["id"], taken)


def _view():
    """A signed question that gets ``waiting`` is held a while: the user may be pasting. Not by a worker that stops: the agent asks again, and
    the next one answers."""
    signed = request.environ.get(listeners.SIGNED)
    if signed is None and not listeners.on_entrance(request.environ):
        return guard.refuse("not_found", 404)
    way, place = (wire.WAY_PAGE, _place_on_the_page_side) if signed else (wire.WAY_ENTRANCE, _place_at_the_entrance)
    config, instance, shown_way = current_app.config, current_app.extensions["annzarro_agent"].instance, guard.way_in_use()
    body, address = guard.body(guard.PROOF_BODY), request.remote_addr or ""
    found = answer(config, instance, body, way, address, shown_way)
    if signed:
        signed.message, signed.nonce = found.message, found.nonce
    if found.message is None or found.payload != WAITING or HOLD_S <= 0:
        return _reply(found)
    key, invite, _ = _signed(config, instance, body, way)
    with place(config, key, invite) as given:
        opened = current_app.extensions.get("annzarro_agent_entrance")
        gone = client_gone.probe_of(request.environ) if client_gone.enabled(config) else None
        end = time.monotonic() + HOLD_S
        while given and time.monotonic() < end and not (gone and gone()) and not getattr(opened, "closed", False) and not settings.turned_off(config):
            time.sleep(HOLD_POLL_S)
            data, now = store.read(config), grants.clock()
            if (key_check.live(config, key) or _collectable(config, data, key, invite, now)
                    or key_grants.question(data, key, invite, now)[0] != "waiting"):
                # the signature was made in time: what it asks is answered now, whatever the nonce's age
                return _reply(_told(config, key, invite, body["name"], way, address, shown_way, found.message, found.nonce))
    return _reply(found)


def local_connect():
    """``POST local/connect``, on the entrance: a program that proves it can read the run file asks for an agent with its key. No code and no
    token: the user presses Allow, and the agent collects."""
    body, config, address = guard.body(guard.PROOF_BODY), current_app.config, request.remote_addr or ""
    instance = current_app.extensions["annzarro_agent"].instance
    proven = owner.read_run(config, instance)
    if not owner.client_proof_ok(config, instance, body.get("nonce"), body.get("proof"), wire.PURPOSE_CONNECT):
        return guard.refuse("bad_proof", 403)
    sent = _key_sent(body.get("key"))
    if sent is None:
        return guard.refuse("bad_key", 400)
    name = grants.clean_name(body.get("name")) if isinstance(body.get("name"), str) else ""

    def run(data):
        if not owner.same_secret(config, instance, proven):          # under the store's lock: New key ends what was stored before it looks
            raise grants.GrantError("bad_proof", 403)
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
    return jsonify({"grant": row["id"], "status": status, "instance": instance})


def add_to(bp):
    bp.add_url_rule(wire.COLLECT_PATH, "collect", guard.open_route(_view, browser=False), methods=["POST"])
