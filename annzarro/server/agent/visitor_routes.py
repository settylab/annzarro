"""Visitors' requests (contract 0.10.0, 3.2): ``POST visitor`` gives a browser its secret, and :func:`admit` is the proof of a visitor on the
page's routes (:func:`.guard.page_guard`). Where ``agent.visitors`` is off the route is not registered and the header is not read.

The secret is taken over plain HTTP too, as a sign-in cookie is: a server without sign-in on a network is what visitors are for, and the secret
opens nothing that a page without one is not served, but the visitor's own agents. The owner token stays refused there."""
from __future__ import annotations

import logging

from flask import current_app, g, jsonify, request

from annzarro.agent import wire
from annzarro.server import atomic_store, csrf
from annzarro.server.policy import agents as settings

from . import activity, grants, guard, guides, levels, pages, proposals, renders, store, views, visitors

logger = logging.getLogger(__name__)

HEADER = wire.VISITOR_HEADER
STARTED = "Every visitor of this AnnZarro can connect agents (`agent.visitors`)."
WHY = "The visitor left."


def _foreign():
    """The refusal of a request that a page of another origin made, or that came under a name this server does not know; else None."""
    refused = guard._refused_host()
    return refused if refused is not None else None if csrf.origin_ok() else guard.refuse("browser_request", 403)


def admit(allowed):
    """The proof of a visitor, for a request without an owner token: the refusal, or None with the visitor in ``g.agent_key``. ``allowed``: whether the
    route is a visitor's at all."""
    refused = _foreign()
    if refused is not None:
        return refused
    config, now = current_app.config, grants.clock()
    data = store.read(config)
    user = visitors.find(data, request.headers.get(HEADER), now)
    if user is None:
        return guard.refuse("locked", 403)
    if not allowed:
        return guard.refuse("owner_only", 403)
    if not visitors.seen_lately(data, user, now):
        try:
            store.update(config, lambda data: visitors.seen(data, user, now))
            tidy(config)
        except (OSError, atomic_store.LockTimeout) as error:
            logger.warning("Agents: that a visitor was seen cannot be written: %s", type(error).__name__)
    g.agent_user, g.agent_key = None, user
    return None


def make():
    refused = _foreign()
    if refused is not None:
        return refused
    config = current_app.config
    most = settings.setting(config, "agent.max_visitors")
    try:
        secret = store.update(config, lambda data: visitors.make(data, most, grants.clock(), lambda user: pages.any_open(config, user)))
    except grants.GrantError as error:
        return guard.refuse(error.code, error.status)
    tidy(config)
    reply = jsonify({"visitor": secret})
    reply.headers["Cache-Control"] = "no-store"
    return reply


def tidy(config) -> None:
    """Remove the files' parts of visitors who left: their views, drawings, proposals, pages and activity. The audit log keeps its own."""
    left = store.read(config).get("visitors_left")
    if not left:
        return
    left = list(left)
    for user in left:
        views.drop(config, user)
        renders.end_user(config, user, WHY, forget=True)
        proposals.forget_user(config, user)
        guides.forget_user(config, user)
        activity.forget(config, user)
        pages.close(config, user)
    levels.sweep(config)

    def done(data):
        data["visitors_left"] = [user for user in data.get("visitors_left", []) if user not in left]
        if not data["visitors_left"]:
            del data["visitors_left"]
    store.update(config, done)


def start(bp, config) -> None:
    """At a start: the route, where visitors are on; else whatever an earlier start with them on left is ended."""
    if settings.visitors_on(config):
        logger.warning(STARTED)
        bp.add_url_rule(f"{wire.API}/visitor", "visitor", guard.open_route(make), methods=["POST"])
    elif any(grants.is_visitor(row["user"]) for row in store.read(config)["grants"].values()) or store.read(config).get("visitors"):
        store.update(config, lambda data: visitors.end_all(data, grants.clock()))
    tidy(config)
