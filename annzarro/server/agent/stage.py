"""The stage document of the agents' drawing lane (amendment 3): ``GET <root>/agent/stage?dataset_path=...``.

It is the app's own page with a stage flag, nothing more: the page that holds a claimed drawing frames it, and the first script of the document
(static/js/stage/stage-mode.js) refuses to run unless that is so and switches persistence off. The route is the only document any route of
this server lets be framed, and only by this origin (``frame-ancestors 'self'``); every other page keeps ``'none'``. It is behind the page
guard, so with login on it needs the session and with login off the owner token (a page that holds one loads it with a request of its own,
agents/stage-host.js, since a frame's own navigation cannot carry a header). It exists only where agents are on.
"""
from __future__ import annotations

from flask import current_app

from . import guard

ROUTE = "/agent/stage"


def _stage():
    response = current_app.extensions["annzarro_render_index"](stage=True)
    return response


def add_to(bp) -> None:
    bp.add_url_rule(ROUTE, "stage", guard.page_guard(_stage, visitors=True), methods=["GET"])
