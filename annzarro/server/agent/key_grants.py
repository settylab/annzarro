"""Agents that prove themselves by a key (contract 0.10.0, sections 6 and 15): invitations, pasted requests, collecting, and the request of an
agent on this computer. Pure operations on the store's dict, as in :mod:`.grants`, whose :func:`grants.move` makes every change of state.

**An invitation** belongs to a user and goes into the prompt; it is public. The agent makes a key and prints a request code, a hash over
invitation and key. **The user pastes the code, and that is the Allow**: a row ``awaited`` is kept with the code, the page, what was allowed
and the user's invitations of that moment. Then the agent signs a ``collect`` with the key; only where key and invitation give a code that
the invitation's own user pasted does the row become that agent's. So a code made in advance, or with another user's invitation, is found
by no ``collect``, and a caller who was not allowed makes the server write nothing.

A row with a key keeps its ``key`` (SHA-384 of the public key, what every request is looked up by), the public key itself (``spki``), its
``page``, the ``way`` of its last request and the ``request`` code it came by. An ended row stays for its reason (:func:`settle`).

A user is an account, the owner or a visitor (:mod:`.visitors`). Here only the clock asks which: a visitor's agents end when the visitor left.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from typing import NamedTuple

from annzarro.agent import messages, wire

from . import grants, machine, pages, visitors

MAX_INVITATIONS = 5         # live ones of a user
INVITATION_S = 3600
INVITATION_REUSE_S = 1800   # with less left than this, the next prompt gets a new one
REQUEST_S = 600             # a pasted request, and a request of an agent on this computer, wait this long
KEEP_ENDED_S = 7 * 86400


class Key(NamedTuple):
    """An agent's public key (SubjectPublicKeyInfo, DER) and what it is looked up by."""
    spki: bytes
    digest: str


def key_of(spki: bytes) -> Key:
    return Key(spki, hashlib.sha384(spki).hexdigest())


# ---- invitations ------------------------------------------------------------------------------------------------------------------

def invitations(data, user, now) -> list:
    """The user's live invitations, oldest first: ``{"invite", "ends_ts"}``."""
    return [i for i in data.get("invitations", {}).get(user, {}).get("live", []) if now < i["ends_ts"]]


def invitation(data, user, account, now) -> dict:
    """The user's newest invitation while it has time enough left, else a new one."""
    live = invitations(data, user, now)
    if not live or live[-1]["ends_ts"] - now <= INVITATION_REUSE_S:
        live.append({"invite": "".join(secrets.choice(wire.PAIRING_ALPHABET) for _ in range(wire.PAIRING_LENGTH)), "ends_ts": now + INVITATION_S})
    data.setdefault("invitations", {})[user] = {"account": account, "live": live[-MAX_INVITATIONS:]}
    return live[-1]


def is_invitation(data, invite, now, user=None) -> bool:
    """Whether ``invite`` is a live invitation, of ``user`` where one is given."""
    users = data.get("invitations", {}) if user is None else (user,)
    return bool(invite) and any(i["invite"] == invite for one in users for i in invitations(data, one, now))


# ---- which rows are whose ---------------------------------------------------------------------------------------------------------

def _has_code(row, code, invites=()) -> bool:
    """Whether the row is of the key behind ``code``: by its code, or, where its key is known, by what the key and an invitation give."""
    if row.get("request") == code:
        return True
    return bool(row.get("spki")) and any(messages.request_code(i, base64.b64decode(row["spki"])) == code for i in invites)


def _of_key(row, key, invite="") -> bool:
    """Whether the row is of ``key``."""
    if row.get("key") == key.digest:
        return True
    return bool(row.get("request")) and any(messages.request_code(i, key.spki) == row["request"] for i in {*row["invites"], *([invite] if invite else [])})


def rows_of(data, key, invite="") -> list:
    return [row for row in data["grants"].values() if _of_key(row, key, invite)]


def allowed(data, key, now):
    """The live, allowed grant of the key, or None. There is one at most: a key that has one is not allowed again."""
    return next((g for g in data["grants"].values() if g.get("key") == key.digest and g["status"] == "allowed" and grants.live(g, now)), None)


def ended(rows):
    """The row that ended last, or None."""
    return max((g for g in rows if g["status"] in ("denied", "revoked")), key=lambda g: g.get("ended_ts") or 0, default=None)


# ---- the paste --------------------------------------------------------------------------------------------------------------------

def _decided(rows) -> int:
    """How often the user decided on these rows. A row that takes the place of others carries it on: a paste pressed before a decision must
    not count after it because the row that remembered the decision is gone."""
    return max((g.get("decided", 0) for g in rows), default=0)


def paste_version(data, user, code, invites=None, now=None) -> str:
    """The version a paste of ``code`` must have seen: the user's, and, where the user has already decided on this key's request, that
    decision's too. So a paste that was on its way while the user took the request back allows nothing."""
    invites = [i["invite"] for i in invitations(data, user, grants.clock() if now is None else now)] if invites is None else invites
    rows = [g for g in data["grants"].values() if g["user"] == user and g["status"] != "allowed" and _has_code(g, code, invites)]
    count = _decided(rows)
    return f"{grants.user_version(data, user)}.{count}" if count else grants.user_version(data, user)


def paste(data, user, account, code, page, given, seen, replaces, now) -> dict:
    """The user pasted ``code`` in ``page`` and allows ``given`` (:func:`grants.given`) to the agent that comes with it. The same code again
    replaces what was pasted before, whole. ``replaces``: the agent that ends when this one comes."""
    live = [i["invite"] for i in invitations(data, user, now)]
    needed = paste_version(data, user, code, live)
    if seen not in ((needed,) if "." in needed else (needed, f"{needed}.0")):          # a row nothing was decided on has the count 0
        raise grants.GrantError(grants.MOVED, 409)
    if not live:
        raise grants.GrantError("no_invitation", 409)
    if replaces is not None and (grants.owned(data, user, replaces)["status"] != "allowed" or not grants.live(data["grants"][replaces], now)):
        raise grants.GrantError("not_found", 404)
    mine = [g for g in data["grants"].values() if g["user"] == user and _has_code(g, code, live)]
    waiting = next((g for g in mine if g["status"] == "awaited"), None)
    asking = next((g for g in mine if g["status"] == "pending"), None)           # the same key asked on this computer: one request, the pasted one
    before = [g for g in (waiting, asking) if g is not None]
    places = grants.places(data, user, now, without=before)
    if places >= grants.MAX_AGENTS and not (replaces and _leaves_alone(data, user, replaces, before)):
        raise grants.GrantError("too_many_agents", 403)
    gid = before[0]["id"] if before else secrets.token_hex(8)
    count = _decided(g for g in mine if g["status"] != "allowed")
    # the agent's first question finds its own grant, so nobody collects a request of an allowed key, not even once that grant has ended
    dead = any(g["status"] == "allowed" and grants.live(g, now) for g in mine)
    met = "awaited" if waiting else "pending" if asking else "ended" if mine else "none"
    for over in [g for g in data["grants"].values() if g["user"] == user and grants.is_request(g) and g["status"] in ("denied", "revoked")]:
        if over in mine:
            del data["grants"][over["id"]]          # this one is its successor, with its count
        elif over["ended_by"] == "page_closed":
            over["told"] = True                     # the user pastes again, so they know
    ends = [i["ends_ts"] for i in invitations(data, user, now)] + ([waiting["invited_until_ts"]] if waiting else [])
    row = {**grants.new_row(gid, user, "", None, now, via="request", account=account), **given, "pasted": True, "dead": dead,
           "status": "awaited" if dead else machine.step(met, "paste", True).state,
           "request": code, "invites": sorted({*live, *(waiting["invites"] if waiting else ())}), "page": page, "pasted_ts": now,
           "request_ends_ts": now + REQUEST_S, "expires_ts": now + REQUEST_S, "invited_until_ts": max(ends), "replaces": replaces,
           "decided": count}
    data["grants"][gid] = row
    return row


def _leaves_alone(data, user, gid, before) -> bool:
    """Whether no other request that waits replaces ``gid`` already."""
    return not any(g["user"] == user and g["status"] == "awaited" and g.get("replaces") == gid and g not in before for g in data["grants"].values())


def shown(data, row, page) -> dict:
    """A pasted request as the page shows it. ``ended`` is why it is over, or None while it waits; ``came``: its agent was there already."""
    return {"id": row["id"], "request": row["request"], "status": "waiting" if row["status"] == "awaited" else "ended", "ended": row.get("ended_by"),
            "came": row["dead"], "here": row["page"] == page, "datasets": list(row["datasets"]), "see_view": row["see_view"],
            "replaces": row["replaces"],
            "expires": grants.iso(row["request_ends_ts"]), "version": grants.version(data, row)}         # also what a paste of this code sends


def _seen_by(config, row, user, page) -> bool:
    """Whether the page ``page`` (None: a page that does not say which it is) is told of the pasted request ``row``. With sign-in every page
    of the user is; without, only the page it was pasted in, and any other while that one is not open. That its page was closed is told to
    one page, the first that opened since."""
    if row.get("ended_by") == "page_closed":
        return not row.get("told") and page is not None and pages.first_since(config, user, row["ended_ts"]) == page
    return user.startswith("user:") or row["page"] == page or row["status"] == "awaited" and not pages.is_open(config, user, row["page"])


def requests_for(config, data, user, page) -> list:
    """The pasted requests ``page`` is told of, oldest first."""
    rows = sorted((r for r in data["grants"].values() if r["user"] == user and grants.is_request(r)), key=lambda r: r["pasted_ts"])
    return [shown(data, r, page) for r in rows if _seen_by(config, r, user, page)]


# ---- the agent asks ----------------------------------------------------------------------------------------------------------------

def collectable(data, key, invite, now):
    """The pasted request this key and invitation give, pasted by the user whose invitation it is; None where nobody did."""
    if not invite:
        return None
    code = messages.request_code(invite, key.spki)
    return next((g for g in data["grants"].values() if g["status"] == "awaited" and not g["dead"] and invite in g["invites"] and g["request"] == code
                 and grants.live(g, now)), None)


def pasted(data, key, invite, now):
    """A pasted request of this key that waits, or None."""
    return next((g for g in rows_of(data, key, invite) if g["status"] == "awaited" and not g["dead"] and grants.live(g, now)), None)


def collect(data, row, key, name, way, address, nonce, now, page_open):
    """The pasted request becomes the agent's grant. Returns ``(grant, the grant it replaced or None)``."""
    grants.move(data, row, "collect", now, page_open=page_open)
    others = [g for g in rows_of(data, key) if g is not row]
    row["decided"] = _decided([row, *(g for g in others if g["user"] == row["user"])])
    for other in others:
        del data["grants"][other["id"]]                  # one key, one row
    old = data["grants"].get(row["replaces"]) if row["replaces"] else None
    if old is not None and grants.live(old, now):
        grants.move(data, old, "replaced", now)
        grants.decided(old)                              # the user's word on it: a paste of its code pressed before does not bring it back
    else:
        old = None
    for gone in ("pasted", "pasted_ts", "request_ends_ts", "invited_until_ts", "dead", "replaces"):
        del row[gone]
    row.update(key=key.digest, spki=base64.b64encode(key.spki).decode("ascii"), name=name, way=way, last_address=address, last_used_ts=now,
               created_ts=now, expires_ts=now + grants.TOKEN_DAYS * 86400, nonce=nonce, told={"what": "connected", "at": now})
    return row, old


def question(data, key, invite, now):
    """What a key that has nothing to collect is told: ``(status, why)``, the questions 3 to 6 of 6.3 step 4 in their order."""
    # a request pasted while this invitation was over can never be collected with it: its end is no answer to who comes with it
    rows = [g for g in rows_of(data, key, invite) if not (invite and grants.is_request(g) and invite not in g["invites"])]
    if any(grants.live(g, now) and (g["status"] == "pending" or g["status"] == "awaited" and not g["dead"] and not invite) for g in rows):
        return "waiting", None
    over = ended(rows)
    if over is not None:
        return "ended", over["ended_by"]
    return ("waiting" if is_invitation(data, invite, now) else "invitation_ended"), None


def ask_here(data, user, key, name, way, address, now):
    """An agent that runs as the user on AnnZarro's computer asks (way A). Returns ``(row, status)``: ``pending`` where the user has to
    answer, in the page or by the paste that waits for this key, else what its grant is (``already``, ``paused``)."""
    grant = allowed(data, key, now)
    if grant is not None:
        told = grants.move(data, grant, "local_connect", now).agent
        return grant, "paused" if data["paused"].get(grant["user"]) else told          # Pause all is the user's, not in the row
    if not grants.own_name(name):
        raise grants.GrantError("name_refused", 400)
    rows = rows_of(data, key)
    waiting = next((g for g in rows if g["status"] == "awaited" and not g["dead"]), None)
    if waiting is not None:
        return waiting, "pending"
    row = next((g for g in rows if g["status"] == "pending"), None)
    if row is None:
        if grants.places(data, user, now) >= grants.MAX_AGENTS:
            raise grants.GrantError("too_many_agents", 403)
        count = _decided(g for g in rows if g["user"] == user)
        for old in rows:
            del data["grants"][old["id"]]
        gid = secrets.token_hex(8)
        row = data["grants"][gid] = {**grants.new_row(gid, user, name, address, now, via="local", account=None),
                                     "status": machine.step("ended" if rows else "none", "local_connect", False).state, "key": key.digest,
                                     "spki": base64.b64encode(key.spki).decode("ascii"), "page": None, "decided": count}
    elif (row["name"], row["way"], row["last_address"]) != (name, way, address):
        grants.decided(row)          # an Allow holds for the agent as it was shown: one pressed at the older question is refused
    row.update(name=name, way=way, last_address=address, request_ends_ts=now + REQUEST_S, expires_ts=now + REQUEST_S)
    return row, "pending"


# ---- its page ----------------------------------------------------------------------------------------------------------------------

def use_here(data, user, gid, page, seen, now):
    """Use here and Move here: the agent belongs to ``page`` from now on. A raise."""
    grant = grants.owned(data, user, gid)
    if not (grant.get("key") or grants.is_request(grant)):
        raise grants.GrantError("not_allowed", 409)              # an agent with a token has no page of its own
    if not grants.live(grant, now):
        raise grants.GrantError(grants.MOVED, 409)
    grants.current(data, grant, seen)
    grants.move(data, grant, "use_here", now, page_open=True)
    grant["page"] = page
    if "pasted_ts" in grant:
        grant["pasted_ts"] = now                                 # a goodbye of the page before ends nothing here
    grants.decided(grant)
    return grant


# ---- what ends by itself, and at once -----------------------------------------------------------------------------------------------

def lock(data, user, now) -> None:
    """Lock: the requests that wait are taken back and every invitation ends."""
    grants.end_requests(data, user, "lock", now)
    data.get("invitations", {}).pop(user, None)


def new_key(data, now) -> list:
    """AnnZarro has a new key: every grant and request of every user ends, every invitation and every pairing code.
    Returns the rows that ended.
    The whole of it, with the pages, is :func:`.levels.new_key`."""
    over = [g for g in data["grants"].values() if g["status"] in ("awaited", "pending", "allowed")]
    for grant in over:
        grants.move(data, grant, "new_key", now)
    for user in {g["user"] for g in over} | set(data.get("invitations", {})):
        grants.user_decided(data, user)
    for given in ("invitations", "code_accounts"):
        data.pop(given, None)
    data["codes"].clear()
    return over


def restarted(data, now) -> None:
    """A start: a request of an agent on this computer was proven by the run secret of the start before."""
    for grant in data["grants"].values():
        if grant["status"] == "pending" and grant.get("key"):
            grants.move(data, grant, "restart", now)


def _due(config, data, grant, now):
    """``(event, when, why)`` that has come for the row without anybody writing it, or None."""
    if grant["status"] == "awaited":
        gone = pages.gone_at(config, grant["user"], grant["page"])
        if gone is not None and grant["pasted_ts"] <= gone < grant["request_ends_ts"]:
            return "page_gone", gone, None
    if grant["status"] in ("awaited", "pending"):
        return ("request_timeout", grant["request_ends_ts"], None) if now >= grant["request_ends_ts"] else None
    left = visitors.leaves_at(data, grant["user"])
    if grant["status"] == "allowed" and left is not None and now >= left and grants.live(grant, left):
        return "expire", left, grants.VISITOR_LEFT
    if grant["status"] == "allowed" and not grants.live(grant, now):
        unused = (grant["last_used_ts"] or grant["created_ts"]) + grants.IDLE_DAYS * 86400
        return ("expire", unused, "unused") if unused < grant["expires_ts"] else ("expire", grant["expires_ts"], None)
    return None


def _forgotten(grant, now) -> bool:
    """Whether an ended row has told its reason long enough: an agent's 7 days; a request's as long as its code could still be used, and at
    least as long as a request waits. A code whose invitations are all over is collected by nobody, so its count may go with it."""
    if grant["status"] not in ("denied", "revoked"):
        return False
    return now >= (max(grant["ended_ts"] + REQUEST_S, grant["invited_until_ts"]) if grants.is_request(grant) else grant["ended_ts"] + KEEP_ENDED_S)


def settle(config, data, now, rows=None) -> dict:
    """The store as the clock and the pages have it: what is due has happened. ``data`` is changed: it is ``config``'s own copy under the
    lock (:func:`.store.update`), or what :func:`settled` made for a reader. ``rows``: the ids to look at, all where it is None."""
    for gid in list(data["grants"]) if rows is None else rows:
        grant = data["grants"][gid]
        if not (grant.get("key") or grants.is_request(grant)):
            continue
        due = _due(config, data, grant, now)
        if due:
            event, when, why = due
            grants.move(data, grant, event, when, why=why)
        if _forgotten(grant, now):
            del data["grants"][gid]
    if rows is None:
        visitors.leave(data, now)
    return data


def settled(config, data, now) -> dict:
    """:func:`settle` for a reader (:func:`.store.read`): ``data`` itself where nothing is due. ``data`` is shared by all readers and what
    is due stays so until somebody writes, so the rows that are due are copied, and nothing else. They are picked once: a page that goes
    a moment later is the next read's."""
    due = [gid for gid, g in data["grants"].items() if (g.get("key") or grants.is_request(g)) and (_due(config, data, g, now) or _forgotten(g, now))]
    if not due:
        return data
    rows = {**data["grants"], **{gid: dict(data["grants"][gid]) for gid in due}}
    return settle(config, {**data, "grants": rows, "tokens": dict(data["tokens"])}, now, due)
