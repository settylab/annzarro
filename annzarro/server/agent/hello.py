"""What AnnZarro says of itself to an agent that knows protection versions: the answer to ``GET hello`` at the entrance and, signed, on the
page's side (:mod:`.signed_way`). Nothing in it depends on the listener."""
from __future__ import annotations

import re

from flask import jsonify

from annzarro.agent import messages, version1, wire
from annzarro.server.policy import agents as settings

from . import grants, key_change, key_check, key_grants, nonces, store

VERSIONS = [settings.PROTECTION_VERSION]
#: what a caller on the page's side sends to have the answer signed
CHALLENGE = re.compile(wire.HEX32_PATTERN.strip("^$"))


def about(config, key, invite=None):
    """What an allowed agent is told of its own grant, or None for any other key. With ``invite`` also whether that invitation is of the
    grant's user: then the agent is connected already, else a new prompt of another user's."""
    grant = key and key_check.live(config, key)
    if not grant:
        return None
    told = {"grant": grant["id"], "name": grant["name"], "expires": grants.iso(grant["expires_ts"]),
            "page": grants.page_word(config, grant)}
    if invite is not None:
        try:
            told["user"] = key_grants.is_invitation(store.read(config), messages.read_invitation(invite), grants.clock(), user=grant["user"])
        except ValueError:
            told["user"] = False
    return told


def said(config, instance, key=None, invite=None) -> dict:
    """Nothing secret. ``key``: the key the caller has proven, if any."""
    coming = key_change.announced(config)
    return {"annzarro": True, "instance": instance, "versions": VERSIONS, "min_version": settings.setting(config, "agent.min_version"),
            "hybrid": version1.has_hybrid(), "sign_in": bool(config.get("auth_enabled", False)), "next_key": coming and coming.said(), "nonce": nonces.make(config),
            "agent": about(config, key, invite)}


def answer(config, instance, key=None, invite=None):
    response = jsonify(said(config, instance, key, invite))
    response.headers["Cache-Control"] = "no-store"
    return response
