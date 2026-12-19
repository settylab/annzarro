"""Grants and tokens (amendment 1 "Who is who", amendment 3 scopes). Pure operations on the store's dict, so that a route can compose
several in one locked update; ``store.update`` is where they run.

A grant ties one agent to one user. The user key is ``user:<name>`` where login is on and ``owner`` where it is off (one agent user).
Only the SHA-256 of a token is stored. A token opens ``/mcp`` only; the user's decisions are made by page routes only.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timezone

from annzarro.agent.wire import PROOF_MESSAGE  # noqa: F401  (its old home: ``grants.PROOF_MESSAGE``)

from . import levels

#: At most this many agents per user (amendment 1, limits).
MAX_AGENTS = 5
TOKEN_DAYS = 30           # absolute lifetime (amendment 1, question 12)
IDLE_DAYS = 7             # unused for this long ends it
SESSION_HOURS = 12        # a grant made by the bare ``pair`` tool (it has no MCP session to end with, so this cap is its end)
TOUCH_S = 30              # "last used" is written at most this often per grant
NAME_CHARS = 40
SEEN_S = 60               # an address recorded this recently is not written again
MAX_SEEN = 16             # addresses remembered per grant for that (chosen)
STATUSES = ("pending", "allowed", "denied", "revoked")
IMAGE_SCOPES = ("off", "ask", "on")
OWNER = "owner"

clock = time.time          # tests move the clock here


class GrantError(Exception):
    """A refusal with a code (an ``error`` string of the API) and an HTTP status."""

    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def user_key(name) -> str:
    return OWNER if name is None else f"user:{name}"


def fits_mode(config, user) -> bool:
    """Whether a grant or code of ``user`` belongs to this server's login mode: a signed-in user's with sign-in, the owner's without.
    One made under the other mode is refused, and only listed for revoking (M2-CONTRACT 3h, L4)."""
    return user.startswith("user:") if config.get("auth_enabled", False) else user == OWNER


def iso(when):
    return None if when is None else datetime.fromtimestamp(when, timezone.utc).isoformat()


def clean_name(text) -> str:
    """The name an agent gave itself: at most ``NAME_CHARS`` characters of printable ASCII without ``"'`<>\\``; any other character is
    ``?`` (M2-CONTRACT 3h item 8). A name is a label a program gives itself, and this one rule ends look-alike letters, invisible
    fillers and quote break-outs."""
    kept = "".join(c if " " <= c <= "~" and c not in NOT_IN_A_NAME else "?" for c in str(text)[:1000])
    return " ".join(kept.split())[:NAME_CHARS].strip()


NOT_IN_A_NAME = "\"'`<>\\"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()




def proof_key(token: str) -> str:
    """``K``: what both sides derive from a token so that a server can prove it knows the grant (amendment 5, Part A). It is not the
    token and does not open ``/mcp``; the server keeps it, never the token."""
    return hmac.new(token.encode("utf-8"), PROOF_MESSAGE, hashlib.sha256).hexdigest()


def new_token() -> str:
    return "azagt_" + base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


def live(grant, now) -> bool:
    """Whether the grant's token may still be used: not ended, not past its lifetime, not idle too long."""
    if grant["status"] not in ("pending", "allowed"):
        return False
    if now >= grant["expires_ts"]:
        return False
    return now < (grant.get("last_used_ts") or grant["created_ts"]) + grant.get("idle_s", IDLE_DAYS * 86400)


def mark_plain_http(grant, now, max_s, idle_s):
    """The grant went over plain HTTP (beyond loopback), at its making or at a use: from this moment it has the shorter lifetimes,
    ``max_s`` counted from now and ``idle_s`` unused. Sticky: a later use over HTTPS gives nothing back, and the end never moves later."""
    if grant.get("http_since_ts") is not None:
        return
    grant["http_since_ts"], grant["normal_expires_ts"] = now, grant["expires_ts"]
    apply_http_limits(grant, max_s, idle_s)


def apply_http_limits(grant, max_s, idle_s):
    """The settings' ``max_s`` and ``idle_s`` on a marked grant (again at every start, so a changed setting holds for old grants)."""
    grant["idle_s"] = min(idle_s, IDLE_DAYS * 86400)
    grant["expires_ts"] = min(grant["normal_expires_ts"], grant["http_since_ts"] + max_s)


_LOOK_ALIKE = str.maketrans({"I": "l", "1": "l", "|": "l", "0": "o"})


def _alike(name) -> str:
    """``name`` with the glyphs that are easily read for one another made equal: ``I l 1 |``, ``O 0`` and ``rn m``."""
    return name.translate(_LOOK_ALIKE).replace("rn", "m").casefold()


def same_name_as(data, grant, now):
    """The id of an older pending or allowed agent of the same user with this name, or None. Case and spaces are set aside, and so
    is the difference between characters a sans-serif font draws alike (``_alike``)."""
    def keys(entry):
        name = " ".join(str(entry["name"]).split())
        return name.casefold(), _alike(name)
    mine = keys(grant)
    older = [g for g in data["grants"].values()
             if g["user"] == grant["user"] and g["id"] != grant["id"] and live(g, now) and any(a == b for a, b in zip(keys(g), mine))
             and (g["status"] == "allowed" or g["created_ts"] <= grant["created_ts"])]
    older.sort(key=lambda g: (g["status"] != "allowed", g["created_ts"]))
    return older[0]["id"] if older else None


def public(grant, user_paused=False, data=None, config=None) -> dict:
    """The grant as the page sees it (M2-CONTRACT section 3a): no token hash, no internal clocks. A pending one also says how the agent
    came (``via``, ``code_made``) and, with ``data`` (the store), which other agent of the user it is named like (``same_name_as``)."""
    out = {"id": grant["id"], "name": grant["name"], "status": grant["status"], "created": iso(grant["created_ts"]),
            "last_used": iso(grant.get("last_used_ts")), "last_address": grant.get("last_address"),
            "datasets": list(grant["datasets"]), **levels.of(config, grant), "see_view": bool(grant["see_view"]),
            "scopes": {d: dict(s) for d, s in grant["scopes"].items()}, "paused": bool(grant["paused"] or user_paused),
            "expires": iso(grant["expires_ts"])}
    if grant.get("http_since_ts") is not None:        # from the grant's record, whatever address the page itself uses
        out["plain_http"] = True
    if data is not None and grant["status"] == "pending":       # the page's row; the administrator's list has none of the three
        out["via"], out["code_made"] = grant.get("via"), iso(grant.get("code_made_ts"))
        out["same_name_as"] = same_name_as(data, grant, clock())
    return out


def user_grants(data, user, now=None):
    """The user's grants that are still of interest: live ones, and ended ones for a day (so the panel can say what happened)."""
    now = clock() if now is None else now
    return sorted((g for g in data["grants"].values() if g["user"] == user and (live(g, now) or now < g["expires_ts"] + 86400)),
                  key=lambda g: g["created_ts"])


def create(data, user, name, address, now, *, session=False, secret=None, via=None, code_made=None, account=None, plain_http=None):
    """A pending grant and its token, or with ``secret`` (an MCP session id) bound to that instead and no token (``None``).
    ``GrantError('too_many_agents', 403)`` at the limit.

    ``plain_http`` is ``(max_s, idle_s)`` where the request that asks came over plain HTTP, else None.

    A request that came from an agent's program (``via``) replaces the pending one of the same name from the same address: it is the
    same agent asking again, and its saved token is the new one. ``grant["replaced"]`` says how many ended."""
    if secret is not None and token_hash(secret) in data["tokens"]:
        raise GrantError("already_paired", 409)
    again = [g for g in data["grants"].values() if via is not None and g["user"] == user and g["status"] == "pending"
             and g["name"] == name and g.get("made_from") == address and g.get("account") == account]     # a later account of the name is another
    agents = [g for g in data["grants"].values() if g["user"] == user and live(g, now) and g not in again]
    if len(agents) >= MAX_AGENTS:
        raise GrantError("too_many_agents", 403)
    for older in again:
        older["status"] = "denied"
        data["tokens"].pop(older["token_hash"], None)
    token = secret if secret is not None else new_token()
    gid = secrets.token_hex(8)
    lifetime = SESSION_HOURS * 3600 if session else TOKEN_DAYS * 86400
    data["grants"][gid] = {"id": gid, "user": user, "name": name, "status": "pending", "created_ts": now, "last_used_ts": None,
                           "last_address": address, "datasets": [], "see_view": False, "scopes": {}, "paused": False,
                           "expires_ts": now + lifetime, "token_hash": token_hash(token), "session": bool(session) or secret is not None,
                           "proof_key": None if secret is not None else proof_key(token), "via": via, "code_made_ts": code_made,
                           "account": account, "made_from": address, "replaced": len(again)}
    if plain_http is not None:
        mark_plain_http(data["grants"][gid], now, *plain_http)
    data["tokens"][token_hash(token)] = gid
    _forget_dead(data, now)
    return data["grants"][gid], (None if secret is not None else token)


def _forget_dead(data, now):
    """Drop grants a week past their end, and token index entries of ended grants."""
    for gid in [g for g, v in data["grants"].items() if now > v["expires_ts"] + 7 * 86400]:
        data["tokens"].pop(data["grants"][gid]["token_hash"], None)
        del data["grants"][gid]
    for h in [h for h, gid in data["tokens"].items() if gid not in data["grants"] or data["grants"][gid]["status"] in ("denied", "revoked")]:
        del data["tokens"][h]


def find(data, token, now):
    """The live grant a bearer token belongs to, or None."""
    gid = data["tokens"].get(token_hash(token))
    grant = data["grants"].get(gid) if gid else None
    return grant if grant is not None and live(grant, now) else None


def owned(data, user, gid):
    """The user's own grant ``gid``; anyone else's is as if it did not exist (404)."""
    grant = data["grants"].get(gid) if isinstance(gid, str) else None
    if grant is None or grant["user"] != user:
        raise GrantError("not_found", 404)
    return grant


CAP_RANK = {"off": 0, "ask": 1, "on": 2}


def default_images(images_cap="on"):
    """What a dataset starts with at Allow: ``ask`` (each drawing shows the consent card), or ``off`` under the cap ``off``."""
    return "ask" if CAP_RANK[images_cap] >= CAP_RANK["ask"] else "off"


def allow(data, user, gid, datasets, see_view, now, images_cap="on", called=None):
    """``called``: ``{dataset: the name the agent is told}`` at this moment; a dataset the user loses has no name of its own any more."""
    grant = owned(data, user, gid)
    if grant["status"] != "pending" or not live(grant, now):
        raise GrantError("not_pending", 409)
    grant.update(status="allowed", datasets=list(datasets), see_view=bool(see_view),
                 scopes={d: {"images": default_images(images_cap), "values": False} for d in datasets}, called=dict(called or {}))
    return grant


def deny(data, user, gid, now):
    grant = owned(data, user, gid)
    if grant["status"] != "pending":
        raise GrantError("not_pending", 409)
    grant["status"] = "denied"
    data["tokens"].pop(grant["token_hash"], None)
    return grant


def revoke(data, user, gid):
    grant = owned(data, user, gid)
    if grant["status"] in ("denied", "revoked"):
        raise GrantError("already_ended", 409)
    grant["status"] = "revoked"
    data["tokens"].pop(grant["token_hash"], None)
    return grant


def set_paused(data, user, gid, paused):
    grant = owned(data, user, gid)
    if grant["status"] not in ("pending", "allowed"):
        raise GrantError("already_ended", 409)
    grant["paused"] = bool(paused)
    return grant


def set_scope(data, user, gid, dataset, images=None, values=None, *, images_cap="on", values_on=False):
    """The user's choice for one dataset of an allowed grant. ``images_cap`` is ``agent.images`` (``on`` lets the user choose any,
    ``ask`` refuses ``on``, ``off`` refuses all but ``off``); ``values`` can be turned on only where ``agent.values`` is on."""
    grant = owned(data, user, gid)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if dataset not in grant["scopes"]:
        raise GrantError("dataset_not_in_grant", 404)
    scope = grant["scopes"][dataset]
    if images is not None:
        if images not in IMAGE_SCOPES:
            raise GrantError("bad_images", 400)
        if CAP_RANK[images] > CAP_RANK[images_cap]:
            raise GrantError("images_not_offered", 403)
        scope["images"] = images
    if values is not None:
        if not isinstance(values, bool):
            raise GrantError("bad_values", 400)
        if values and not values_on:
            raise GrantError("values_not_offered", 403)
        scope["values"] = values
    return grant


def add_dataset(data, user, gid, dataset, *, images_cap="on", most, called=None):
    """One more dataset for an allowed grant, at what Allow would have given it: Images ask (off under that cap), Values off."""
    grant = owned(data, user, gid)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if len(grant["datasets"]) >= most:
        raise GrantError("too_many_datasets", 403)
    grant["datasets"].append(dataset)
    if called is not None:
        grant.setdefault("called", {})[dataset] = called
    grant["scopes"][dataset] = {"images": default_images(images_cap), "values": False}
    return grant


def set_see_view(data, user, gid, see_view):
    """The row's tick after Allow (``scope`` with ``{"see_view"}`` alone)."""
    grant = owned(data, user, gid)
    if grant["status"] != "allowed":
        raise GrantError("not_allowed", 409)
    if not isinstance(see_view, bool):
        raise GrantError("bad_see_view", 400)
    grant["see_view"] = see_view
    return grant


def _seen(grant, now) -> dict:
    return {a: t for a, t in (grant.get("seen") or {}).items() if now - t < SEEN_S}


def needs_touch(grant, address, now) -> bool:
    """Whether a use of this grant is worth writing: its last use is old, or this address was not recorded in the last minute. A caller
    that alternates addresses therefore writes once a minute for each, and at most ``MAX_SEEN`` of them."""
    if now - (grant.get("last_used_ts") or 0) >= TOUCH_S:
        return True
    seen = _seen(grant, now)
    return address not in seen and len(seen) < MAX_SEEN


def touch(grant, address, now):
    grant["last_used_ts"], grant["last_address"] = now, address
    seen = _seen(grant, now)
    if address in seen or len(seen) < MAX_SEEN:
        seen[address] = now
    grant["seen"] = seen
