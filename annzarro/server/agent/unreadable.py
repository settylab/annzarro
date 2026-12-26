"""A file of the agents' state that cannot be read: cut short by a full disk, edited by hand, or put back by another user. AnnZarro runs, no agent works, the file is left as it
is, and whoever may read paths of this computer is told which one it is."""
from __future__ import annotations

import logging
import os
import time

from flask import current_app, jsonify, request

from annzarro.agent import wire
from annzarro.server import atomic_store

logger = logging.getLogger(__name__)

SAY_AGAIN_S = 600          # chosen: an open page asks every few seconds
STATE = f"{wire.API}/state"      # what the page asks: only its answer names the file
_said = {}                 # {path: when the log last named it}


def problem(path):
    from . import owner
    return owner.Problem(f"AnnZarro cannot read {path}",
                         advice="The file was left as it is. Put back a copy of it that is whole, or make it readable for the user AnnZarro runs as, or move it "
                                "away: then what it held is gone, and agents it named have to be connected again")


def _kept(config) -> dict:
    """``{path: (the key of its rows, what holds them)}`` of the files that no start makes anew."""
    from . import activity, guides, proposals, renders, store
    return {store.path(config): ("grants", dict), proposals._path(config): ("proposals", dict), guides._path(config): ("guides", dict),
            renders._path(config): ("requests", dict), activity.path(config): ("records", list)}


def _look(path, key, form) -> None:
    """Raise what keeps the file from being what it should be."""
    rows = atomic_store.read_json(path, {}).get(key, form())
    if not isinstance(rows, form) or not all(isinstance(row, dict) for row in (rows.values() if form is dict else rows)):
        raise TypeError(key)


def at_start(config):
    """The problem with the first of the agents' files that is there and does not hold what it should, or None. Whatever reading one raises, AnnZarro
    starts."""
    from . import store
    looks = [(path, lambda path=path, rows=rows: _look(path, *rows)) for path, rows in _kept(config).items()]
    for path, look in [*looks, (store.path(config), lambda: store.read(config))]:        # the start itself works with every row of the grants
        try:
            look()
        except Exception as error:
            logger.error("Agents: %s cannot be used: %s", path, type(error).__name__)
            return problem(path)
    return None


def _ours(name):
    """The file of the agents that ``name``, of an error of the system, is, or None."""
    if not isinstance(name, str):
        return None
    return next((path for path in _kept(current_app.config) if os.path.realpath(path) == os.path.realpath(name)), None)


def _answer(error):
    from . import cannot_start
    where = error.path if isinstance(error, atomic_store.Unreadable) else _ours(error.filename)
    if where is None or not request.path.startswith((wire.API + "/", wire.MCP_PATH)):
        raise error
    now, found = time.monotonic(), problem(where)
    if now - _said.get(where, -SAY_AGAIN_S) >= SAY_AGAIN_S:
        _said[where] = now
        logger.error("Agents: no agent works: %s", found)
    more = {"reason": found.reason, "advice": found.advice} if request.path == STATE and cannot_start.may_read_paths() else {}
    response = jsonify({"error": "state_unreadable", "message": "AnnZarro cannot read a file of its own, so no agent works now. Tell the user: Agents in AnnZarro says more.",
                        **more})
    response.headers["Cache-Control"] = "no-store"
    return response, 503


def add_to(app) -> None:
    app.register_error_handler(atomic_store.Unreadable, _answer)
    app.register_error_handler(OSError, _answer)          # one of these files is there and may not be read; any other error goes on as it was
