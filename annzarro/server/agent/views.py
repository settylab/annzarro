"""The user's current view, for ``get_view`` (amendment 1, "What the agent may know about the open view"; M2-CONTRACT 3a, C5).

Kept in the run directory, ``view-<first 16 hex of SHA-256(user key)>.json`` (0600, through ``atomic_store``), because the server runs
several worker processes and a view in one worker's memory would be answered from whichever worker the agent happens to reach: nothing,
or an older view than the user's. At most 1 MiB; dropped after 30 minutes, when the tick is cleared, at revoke, at Pause all, and with
the run directory at start and stop. Never logged. What the page uploads is the applied subset and ``dormant``, a count: the content
of the user's filter intent never reaches the server (design-0100-filter-intent R1).
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import time

from annzarro.server import atomic_store

from . import owner

MAX_BYTES = 1 << 20
TTL_S = 1800
PREFIX = "view-"


def _path(config, user) -> str:
    return str(owner.run_dir(config) / f"{PREFIX}{hashlib.sha256(user.encode('utf-8')).hexdigest()[:16]}.json")


def put(config, user, view, panels, dormant=0) -> bool:
    """Keep the view and ``dormant``; False when it is too large."""
    try:
        size = len(json.dumps({"view": view, "panels": panels}, separators=(",", ":")))
    except (TypeError, ValueError):
        return False
    if size > MAX_BYTES:
        return False
    atomic_store.write_json(_path(config, user), {"user": user, "view": view, "panels": panels, "dormant": dormant, "at": time.time()},
                            mode=0o600)
    return True


def get(config, user):
    """``{"view", "panels", "dormant"}`` as uploaded, or None (nothing sent, or not for 30 minutes)."""
    path = _path(config, user)
    try:
        found = atomic_store.read_json(path, None)
    except (OSError, ValueError):
        return None                       # a damaged file is no view
    if not isinstance(found, dict) or found.get("user") != user or not {"view", "panels", "dormant", "at"} <= set(found):
        return None
    if time.time() - found.get("at", 0) > TTL_S:
        drop(config, user)
        return None
    return {"view": found["view"], "panels": found["panels"], "dormant": found["dormant"]}


def held(config, user) -> bool:
    """Whether the server holds an uploaded view of ``user`` now (the file exists and is younger than its 30 minutes)."""
    return get(config, user) is not None


def drop(config, user) -> None:
    try:
        os.unlink(_path(config, user))
    except OSError:
        pass


def drop_all(config) -> None:
    """Every kept view (the run directory's emptying at start and stop, and Pause all for one user is :func:`drop`)."""
    for path in glob.glob(str(owner.run_dir(config) / f"{PREFIX}*.json")):
        try:
            os.unlink(path)
        except OSError:
            pass
