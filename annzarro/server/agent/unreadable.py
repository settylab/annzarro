"""A file of the agents' state that cannot be read: cut short by a full disk, or edited by hand. AnnZarro runs, no agent works, the file is left as it
is, and whoever may read paths of this computer is told which one it is."""
from __future__ import annotations

import logging
import time

from flask import jsonify, request

from annzarro.agent import wire
from annzarro.server import atomic_store

logger = logging.getLogger(__name__)

SAY_AGAIN_S = 600          # chosen: an open page asks every few seconds
STATE = f"{wire.API}/state"      # what the page asks: only its answer names the file
_said = {}                 # {path: when the log last named it}


def problem(path):
    from . import owner
    return owner.Problem(f"AnnZarro cannot read {path}",
                         advice="The file was left as it is. Put back a copy of it that is whole, or move it away: then what it held is gone, and agents it named "
                                "have to be connected again")


def at_start(config):
    """The problem with the first file that no start makes anew and that is there and no JSON object, or None."""
    from . import activity, guides, proposals, renders, store
    for path in (store.path(config), proposals._path(config), guides._path(config), renders._path(config), activity.path(config)):
        try:
            whole = isinstance(atomic_store.read_json(path, {}), dict)
        except ValueError:
            whole = False
        if not whole:
            return problem(path)
    return None


def _answer(error):
    from . import cannot_start
    if not request.path.startswith((wire.API + "/", wire.MCP_PATH)):
        raise error
    now, found = time.monotonic(), problem(error.path)
    if now - _said.get(error.path, -SAY_AGAIN_S) >= SAY_AGAIN_S:
        _said[error.path] = now
        logger.error("Agents: no agent works: %s", found)
    more = {"reason": found.reason, "advice": found.advice} if request.path == STATE and cannot_start.may_read_paths() else {}
    response = jsonify({"error": "state_unreadable", "message": "AnnZarro cannot read a file of its own, so no agent works now. Tell the user: Agents in AnnZarro says more.",
                        **more})
    response.headers["Cache-Control"] = "no-store"
    return response, 503


def add_to(app) -> None:
    app.register_error_handler(atomic_store.Unreadable, _answer)
