"""From a bearer token to a grant: the one place a token is checked (``guard.agent_guard`` calls it for every agent request)."""
from __future__ import annotations

from . import grants, store


def authenticate(config, bearer, address):
    """A copy of the live grant that ``bearer`` belongs to (pending or allowed; never an ended, expired or idle one), or None.
    Its last use and address are written at most every ``grants.TOUCH_S`` seconds."""
    now = grants.clock()
    found = grants.find(store.read(config), bearer, now)
    if found is None:
        return None
    if now - (found.get("last_used_ts") or 0) >= grants.TOUCH_S or found.get("last_address") != address:
        def touch(data):
            current = grants.find(data, bearer, now)
            if current is not None:
                grants.touch(current, address, now)
            return dict(current) if current is not None else None
        return store.update(config, touch)
    return dict(found)
