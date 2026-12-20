"""What AnnZarro says of itself to an agent that knows protection versions. It is the entrance's answer to ``GET hello``, and nothing in it
depends on the listener, so the page's side can give the same one."""
from __future__ import annotations

import ssl

from flask import jsonify

from annzarro.server.policy import agents as settings

VERSIONS = [settings.PROTECTION_VERSION]


def has_hybrid() -> bool:
    """Whether this Python's OpenSSL has the post-quantum key exchange."""
    return ssl.OPENSSL_VERSION_INFO >= (3, 5)


def answer(config, instance):
    """Nothing secret. ``nonce`` and ``agent`` get their values with pairing by request code."""
    response = jsonify({"annzarro": True, "instance": instance, "versions": VERSIONS, "min_version": settings.setting(config, "agent.min_version"),
                        "hybrid": has_hybrid(), "sign_in": bool(config.get("auth_enabled", False)), "next_key": None, "nonce": None, "agent": None})
    response.headers["Cache-Control"] = "no-store"
    return response
