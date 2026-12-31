"""From an agent's key to its grant: asked at every request, in whichever worker, on the entrance by the key of the certificate (contract
0.10.0, 7.1) and on the page's side by the key that verified the signature (7.3). Revoke, Pause and the grant's ends are the grant's, so they
hold from the next request on."""
from __future__ import annotations

import logging
from typing import NamedTuple, Optional

from . import grants, key_grants, store, tokens

logger = logging.getLogger(__name__)

#: the ways an agent can be connected, as its row and the page name them
ENCRYPTED, HTTP, SITE_HTTPS = grants.ENCRYPTED, "http", "https"


class Refused(NamedTuple):
    code: str
    why: Optional[str] = None       # of ``ended``: one of ``grants.REASONS``


def live(config, key):
    """The key's live, allowed grant as it stands (read only), or None. Writes nothing."""
    grant = key_grants.allowed(store.read(config), key, grants.clock())
    return grant if grant is not None and tokens.account_current(config, grant["user"], grant.get("account")) else None


def of_key(config, key, address, way):
    """``(grant, None)``: a copy of the key's grant, allowed or pending, whose use and way are recorded; or ``(None, Refused)``."""
    now, data = grants.clock(), store.read(config)
    grant = live(config, key)
    if grant is None:
        rows = key_grants.rows_of(data, key)
        asking = next((g for g in rows if g["status"] in ("awaited", "pending") and not g.get("dead")), None)
        if asking is not None:
            return None, Refused("not_allowed")
        over = key_grants.ended(rows)
        if over is not None:
            return None, Refused("ended", over["ended_by"])
        # its account is gone or has another password, and nothing could write that down
        return None, Refused("ended", "removed") if rows else Refused("unknown_agent")
    if grant["way"] == way and "shown" not in grant and not grants.needs_touch(grant, address, now):
        return dict(grant), None

    def use(data):
        mine = key_grants.allowed(data, key, now)
        if mine is None:
            return None
        grants.touch(mine, address, now)
        if mine.pop("shown", address) != address:
            mine["told"] = {"what": "connected", "at": now}
        if mine["way"] == ENCRYPTED != way:
            mine["told"] = {"what": "readable", "at": now}           # the page says so again
        mine["way"] = way
        return dict(mine)
    used = store.update(config, use)
    return (used, None) if used else (None, Refused("ended", "removed"))


def answered(config, gid) -> None:
    """The user has answered a request of this agent. The line that says it was allowed goes; a card that asks something stays.
    The answer has counted and is recorded by now, so what fails here is logged alone: the line stays a while longer."""
    def read(row):
        return ((row or {}).get("told") or {}).get("what") == "allowed"

    def run(data):
        if read(data["grants"].get(gid)):
            del data["grants"][gid]["told"]
    try:
        if read(store.read(config)["grants"].get(gid)):
            store.update(config, run)
    except Exception as error:
        logger.warning("Agents: the line of an allowed agent stays: %s", error)
