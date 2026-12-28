"""The third kind of user (contract 0.10.0, 3.2): a visitor of a server without sign-in, where ``agent.visitors`` is on. Pure operations on
the store's dict, as in :mod:`.grants`; the requests are :mod:`.visitor_routes`.

A visitor is one browser at one site, known by a secret the server gave it, of which only the SHA-256 is kept:
``data["visitors"] = {"visitor:<16 hex>": {"hash", "made_ts", "seen_ts"}}``. Nobody can remove a visitor's agents but the visitor, so both end
``STAY_S`` after one of its pages was last seen. Anybody who reaches the page can become one, so what they can make the server keep is bounded:
the visitors, and the ended rows of all of them together. Where the places are taken, one without an agent makes room. A pasted request is
no agent: it costs nothing, so it holds no place."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

from . import grants

PREFIX = "azvis_"
SECRET = re.compile(r"azvis_[A-Za-z0-9_-]{22}")        # 128 bits
STAY_S = 12 * 3600          # chosen (contract 3.2)
SEEN_WRITE_S = 300          # chosen: being seen is written at most this often, so a stay may end this much early
MAX_ENDED = 200             # chosen: ended rows kept to tell their agents why, of all visitors together


def _hash(secret) -> str:
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


def _rows(data) -> dict:
    return data.get("visitors", {})


def leaves_at(data, user):
    """When this visitor's stay ends, or None where ``user`` is none."""
    row = _rows(data).get(user)
    return None if row is None else row["seen_ts"] + STAY_S


def find(data, secret, now):
    """The user key of the visitor with this secret, or None."""
    if not isinstance(secret, str) or not SECRET.fullmatch(secret):
        return None
    digest = _hash(secret)
    user = grants.VISITOR + digest[:16]
    row = _rows(data).get(user)
    return user if row is not None and hmac.compare_digest(row["hash"], digest) and now < leaves_at(data, user) else None


def seen_lately(data, user, now) -> bool:
    return 0 <= now - _rows(data)[user]["seen_ts"] < SEEN_WRITE_S


def seen(data, user, now) -> None:
    if user in _rows(data):
        _rows(data)[user]["seen_ts"] = now


def make(data, most, now, page_open=lambda user: False) -> str:
    """The secret of a new visitor. ``GrantError('too_many_visitors')`` where ``most`` visitors are kept and all of them have agents."""
    held = _rows(data)
    while len(held) >= most:
        free = [user for user in held if not any(g["user"] == user and g["status"] == "allowed" and grants.live(g, now) for g in data["grants"].values())]
        if not free:
            raise grants.GrantError("too_many_visitors", 403)
        asking = {g["user"] for g in data["grants"].values() if g["status"] == "awaited" and grants.live(g, now)}
        # whoever is in the middle of it goes last: a request that waits, then an open page
        _forget(data, min(free, key=lambda user: (user in asking, page_open(user), held[user]["seen_ts"])))
    secret = PREFIX + base64.urlsafe_b64encode(secrets.token_bytes(16)).rstrip(b"=").decode("ascii")
    digest = _hash(secret)
    data.setdefault("visitors", {})[grants.VISITOR + digest[:16]] = {"hash": digest, "made_ts": now, "seen_ts": now}
    return secret


def _forget(data, user) -> None:
    """Nothing is kept of the visitor but the ended rows that tell their agents why. ``visitors_left`` names whose files are to be removed."""
    del data["visitors"][user]
    for gid in [gid for gid, g in data["grants"].items() if g["user"] == user and grants.is_request(g)]:
        del data["grants"][gid]
    for kept in ("invitations", "paused", "decided", "quiet"):
        data.get(kept, {}).pop(user, None)
    data.setdefault("visitors_left", []).append(user)


def leave(data, now) -> None:
    """Who was not seen for ``STAY_S`` is forgotten; :func:`.key_grants.settle` has ended their agents just before."""
    for user in [user for user in _rows(data) if now >= leaves_at(data, user)]:
        _forget(data, user)
    over = sorted((g for g in data["grants"].values() if grants.is_visitor(g["user"]) and g["status"] in ("denied", "revoked")),
                  key=lambda g: g.get("ended_ts") or 0)
    for grant in over[:-MAX_ENDED]:
        del data["grants"][grant["id"]]


def end_all(data, now) -> None:
    """``agent.visitors`` is off, or there is sign-in now: no visitor is left."""
    for grant in data["grants"].values():
        if grants.is_visitor(grant["user"]) and grant["status"] == "allowed":
            grants.move(data, grant, "expire", now, why=grants.VISITOR_LEFT)
    for user in list(_rows(data)):
        _forget(data, user)
    data.pop("visitors", None)
