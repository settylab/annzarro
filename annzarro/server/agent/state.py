"""``GET state``: everything the page needs in one answer, with an ``ETag`` computed from the user's own rows (M2-CONTRACT 3, 3a).

The drawing lane adds ``renders`` and ``drawn``, proposals add ``proposals``, through ``PROVIDERS`` (each ``fn(config, user) -> list``, ``renders`` with the page's load) and the user's rows of its own
stores through ``STAMPS`` (each ``fn(config, user) -> anything``), so that a change of theirs changes the tag.
"""
from __future__ import annotations

import hashlib
import json

from flask import request

from annzarro.server import access
from annzarro.server.policy import agents as settings
from . import activity, every, grants, key_grants, levels, owner, pairing, quiet, reach, store, views
from .instance import instance_id

PROVIDERS = {"renders": lambda config, user, load: [], "drawn": lambda config, user: [], "proposals": lambda config, user: [],
             "guides": lambda config, user: []}
STAMPS = []
TAIL = 20


def _login_off(config) -> bool:
    return not config.get("auth_enabled", False)


def _local_connect(config) -> bool:
    return _login_off(config) and owner.read_run(config, instance_id(config)) is not None


def etag(config, user, instance, token=None, page=None, against=None) -> str:
    """A tag from what the answer is made of: this page's own rows of the grant store, the live code, the user, and the user's rows of the
    other stores, and what the rows are held ``against``: the dataset the page has open, which of the user's are that one, and the folders
    that the datasets' names are cut by. Never the stamp of a file: all users share it, and a request pasted in another page must not be noticed here."""
    now, levelled = grants.clock(), levels.stamp(config, user)          # first: it records the end of a level that lapsed
    others = [stamp(config, user) for stamp in STAMPS]
    data = store.read(config)
    code = pairing.current(data, user, now)
    parts = [grants.listed(config, data, user, now, page), key_grants.requests_for(config, data, user, page), grants.user_version(data, user),
             activity.of(config, user, limit=TAIL), instance, user, code and code["expires_ts"], data["paused"].get(user, False), quiet.told(data, user, now),
             views.held(config, user), settings.setting(config, "agent.values"), every.offered(config, user), levelled, _unlock(config, token), others, against, _of_visitors(config, data, user)]
    return '"' + hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()[:32] + '"'


def _of_visitors(config, data, user):
    """How many agents visitors have here, those that ask with them: for the owner, who can end them. No name and nobody's id."""
    if user != grants.OWNER or not settings.visitors_on(config):
        return None
    return sum(grants.is_visitor(g["user"]) and g["status"] in ("awaited", "pending", "allowed") for g in data["grants"].values())


def _unlock(config, token):
    """``{"expires", "idle_s"}`` of the asking page's owner token, or None (sign-in on, or no token)."""
    if token is None or not _login_off(config):
        return None
    expires = owner.expiry_of(config, token)
    return None if expires is None else {"expires": grants.iso(expires), "idle_s": owner.idle_s(config)}


def _of_page(data, rows, page) -> list:
    """What an agent asks for shows in its own page (contract 0.10.0, 3.4): without the rows of an agent with a key that belongs to another
    page. A page that does not say which it is gets them all."""
    def elsewhere(row):
        grant = data["grants"].get(row.get("grant")) or {}
        return bool(grant.get("key")) and grant.get("page") != page
    return rows if page is None else [row for row in rows if not elsewhere(row)]


def build(config, user, token=None, page=None, load=None) -> dict:
    now = grants.clock()
    data = store.read(config)
    paused = bool(data["paused"].get(user, False))
    code = pairing.current(data, user, now)
    public_url, note = settings.setting(config, "agent.public_url"), settings.setting(config, "agent.reach_note")
    visitor = grants.is_visitor(user)
    local = not visitor and _local_connect(config)
    unlock = _unlock(config, token)
    provided = {"renders": _of_page(data, PROVIDERS["renders"](config, user, load), page),
                **{key: _of_page(data, PROVIDERS[key](config, user), page) for key in ("drawn", "proposals", "guides")}}
    others = _of_visitors(config, data, user)
    tail, _ = activity.of(config, user, limit=TAIL)        # read last: what the providers end is recorded
    return {**({"owner": unlock} if unlock else {}),
        "policy": {"images": settings.setting(config, "agent.images"), "values": settings.setting(config, "agent.values"),
                   "every_dataset": every.offered(config, user),
                   **({"every_of_all_users": True} if user.startswith("user:") and access.is_admin(user[5:]) else {}),
                   "public_url": public_url or None, "reach_note": note or None, "reach": reach.facts(config, local_connect=local, visitor=visitor),
                   **({"visitors": True} if settings.visitors_on(config) else {})},
        "view_held": views.held(config, user),         # false: the page that has a seeing grant sends its view again
        "login": not _login_off(config),
        "owner_warning": _login_off(config) and not reach.desktop() and not visitor,
        **({"visitor": True} if visitor else {}),
        **({} if others is None else {"visitors_agents": others}),
        "version": grants.user_version(data, user),
        "grants": grants.listed(config, data, user, now, page),
        "requests": key_grants.requests_for(config, data, user, page),
        "pairing": None if code is None else {"live": True, "expires": grants.iso(code["expires_ts"])},      # the code is shown once
        **provided,
        "activity_tail": tail,
        "paused": paused,
        "quiet": quiet.told(data, user, now),         # Later on the notice of what waits
    }
