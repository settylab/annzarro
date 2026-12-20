"""Whether an agent may go on with the protection version it uses: one function, for the entrance and for the signed way (contract 0.10.0, 8.2
and 8.3).

**It protects nothing against the agent**, which writes the list itself. Against somebody on the way the list is protected by the connection:
by TLS at the entrance, by the agent's signature on the page's port."""
from __future__ import annotations

from annzarro.agent import version1, versions
from annzarro.server.policy import agents as settings


def offered(config) -> list:
    """The versions agents may use here, the oldest first."""
    least = settings.setting(config, "agent.min_version")
    return [version for version in versions.KNOWN if version >= least]


def refusal(config, said=None):
    """``(status, payload)`` where this request is refused for its version, else None. ``said``: the list the agent sent; without one it has
    the version it uses and no other.

    ``400 bad_request``: what it sent is no list. ``426 use_version``: ``version`` is the better one both sides have, or null where the agent
    has nothing that is taken here."""
    used, here = version1.NUMBER, offered(config)
    try:
        theirs = versions.read(said) if said else (used,)
    except ValueError:
        return 400, {"error": "bad_request"}
    better = versions.better(used, here, theirs)
    if better is None and used in here and used in theirs:
        return None
    return 426, {"error": "use_version", "version": better, "versions": here, "min_version": settings.setting(config, "agent.min_version")}
