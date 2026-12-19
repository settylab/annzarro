"""``GET state``: everything the page needs in one answer, with an ``ETag`` computed from the stores' stamps (M2-CONTRACT 3, 3a).

The drawing lane adds ``renders`` and ``drawn``, proposals add ``proposals``, through ``PROVIDERS`` (each ``fn(config, user) -> list``) and the stamps of its own
stores through ``STAMPS`` (each ``fn(config) -> anything``), so that a change of theirs changes the tag.
"""
from __future__ import annotations

import hashlib
import json

from flask import request

from annzarro.server.policy import agents as settings
from . import activity, grants, levels, owner, pairing, reach, store, views
from .instance import instance_id

PROVIDERS = {"renders": lambda config, user: [], "drawn": lambda config, user: [], "proposals": lambda config, user: []}
STAMPS = []
TAIL = 20


def _login_off(config) -> bool:
    return not config.get("auth_enabled", False)


def _local_connect(config) -> bool:
    return _login_off(config) and owner.read_run(config, instance_id(config)) is not None


def etag(config, user, instance, token=None) -> str:
    """A tag from what the answer is made of: the grant and activity stores, the live code, how many grants are live, the user."""
    now = grants.clock()
    data = store.read(config)
    parts = [store.stamp(config), activity.stamp(config), instance, user, pairing.current(data, user, now) is not None,
             sum(1 for g in grants.user_grants(data, user, now) if grants.live(g, now)), data["paused"].get(user, False),
             views.held(config, user), levels.stamp(config), _unlock(config, token)]
    parts += [stamp(config) for stamp in STAMPS]
    return '"' + hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()[:32] + '"'


def _unlock(config, token):
    """``{"expires", "idle_s"}`` of the asking page's owner token, or None (sign-in on, or no token)."""
    if token is None or not _login_off(config):
        return None
    expires = owner.expiry_of(config, token)
    return None if expires is None else {"expires": grants.iso(expires), "idle_s": owner.idle_s(config)}


def build(config, user, instance, token=None) -> dict:
    now = grants.clock()
    data = store.read(config)
    paused = bool(data["paused"].get(user, False))
    code = pairing.current(data, user, now)
    public_url, note = settings.setting(config, "agent.public_url"), settings.setting(config, "agent.reach_note")
    local = _local_connect(config)
    unlock = _unlock(config, token)
    provided = {key: PROVIDERS[key](config, user) for key in ("renders", "drawn", "proposals")}
    tail, _ = activity.of(config, user, limit=TAIL)        # read last: what the providers end is recorded
    return {**({"owner": unlock} if unlock else {}),
        "policy": {"images": settings.setting(config, "agent.images"), "values": settings.setting(config, "agent.values"),
                   "public_url": public_url or None, "reach_note": note or None, "reach": reach.facts(config, local_connect=local)},
        "view_held": views.held(config, user),         # false: the page that has a seeing grant sends its view again
        "login": not _login_off(config),
        "owner_warning": _login_off(config) and not reach.desktop(),
        "grants": [grants.public(g, paused, data, config=config) for g in grants.user_grants(data, user, now)],
        "pairing": None if code is None else {"live": True, "expires": grants.iso(code["expires_ts"])},      # the code is shown once
        **provided,
        "activity_tail": tail,
        "paused": paused,
    }
