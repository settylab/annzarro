"""The administrator's switch (``agent.connections`` in the admin page) while the server runs.

:class:`Gate` stands in front of everything agents and the panel reach, on the page's port and at the entrance. Off, each of these addresses answers as
an unknown one. It looks before a request goes in and again before its answer goes out, so a call under way when agents went off tells nothing."""
from __future__ import annotations

import json

from annzarro.agent import wire
from annzarro.server.policy import agents

NOT_THERE = json.dumps({"error": "Not found"}).encode("ascii") + b"\n"


def _agents_own(path) -> bool:
    return any(path == root or path.startswith(root + "/") for root in (wire.API, wire.MCP_PATH)) or path in ("/agent/stage", "/agent/lane")


def _not_there(start_response):
    start_response("404 NOT FOUND", [("Content-Type", "application/json"), ("Content-Length", str(len(NOT_THERE))), ("Cache-Control", "no-store")])
    return [NOT_THERE]


class Gate:
    def __init__(self, app, inner):
        self.app, self.inner = app, inner

    def __call__(self, environ, start_response):
        if not _agents_own(environ.get("PATH_INFO", "")):
            return self.inner(environ, start_response)
        if agents.turned_off(self.app.config):
            return _not_there(start_response)
        said = []
        body = self.inner(environ, lambda *head: said.append(head))        # Flask says status and headers before it returns the body
        if agents.turned_off(self.app.config):
            if hasattr(body, "close"):
                body.close()
            return _not_there(start_response)
        start_response(*said[-1])
        return body


def quiet(config) -> None:
    """Pause every agent of every user and end all that waits or runs. Called before agents are switched on again: nothing goes on that the user of an
    agent did not start anew."""
    from . import activity, grants, guides, levels, proposals, renders, store, views
    users = {grant["user"] for grant in store.read(config)["grants"].values() if grant["status"] in ("awaited", "pending", "allowed")}
    if not users:
        return

    def pause(data):
        new = [user for user in sorted(users) if not data["paused"].get(user)]
        for user in users:
            grants.set_all_paused(data, user, True)
        return new
    paused = store.update(config, pause)
    for gid in store.read(config)["grants"]:
        proposals.end_for_grant(config, gid)
    for user in users:
        renders.end_user(config, user, WHY)
        guides.current(config, user)
        views.drop(config, user)
    levels.sweep(config)
    for user in paused:
        activity.record(config, user=user, text="An administrator turned agents off. Yours stay paused until you resume them.", action="agent.pause_all")


WHY = "An administrator had turned agents off."
