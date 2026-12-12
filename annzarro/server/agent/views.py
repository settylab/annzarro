"""The user's current view, for ``get_view`` (amendment 1, "What the agent may know about the open view").

Kept in this process's memory only, per user, while a grant with the tick ``see_view`` is active; never written to disk and never
logged. The page uploads it (``PUT view``); ``get_view`` returns exactly what was uploaded, no more. With several workers a worker
only knows what was sent to it, so a ``get_view`` answered by another worker says there is no view yet (a page keeps sending, so it
catches up): the conservative failure, which shows an agent less.
"""
from __future__ import annotations

import json
import threading
import time

MAX_BYTES = 1 << 20
TTL_S = 1800

_lock = threading.Lock()
_views = {}


def put(user, view, panels, dormant=0) -> bool:
    """Keep the view and ``dormant``, the number of filter parts the user keeps for other datasets (a count: their content never reaches
    the server, design-0100-filter-intent R1); False when it is too large."""
    try:
        size = len(json.dumps({"view": view, "panels": panels}, separators=(",", ":")))
    except (TypeError, ValueError):
        return False
    if size > MAX_BYTES:
        return False
    with _lock:
        _views[user] = {"view": view, "panels": panels, "dormant": dormant, "at": time.time()}
    return True


def get(user):
    """``{"view", "panels", "dormant"}`` as uploaded, or None (nothing sent, or not for 30 minutes)."""
    with _lock:
        found = _views.get(user)
        if found is None:
            return None
        if time.time() - found["at"] > TTL_S:
            del _views[user]
            return None
        return {"view": found["view"], "panels": found["panels"], "dormant": found["dormant"]}


def drop(user) -> None:
    with _lock:
        _views.pop(user, None)
