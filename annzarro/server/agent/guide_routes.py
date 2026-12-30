"""The page routes of a guide (design 0.10.0, F5), behind ``page_guard``: ``POST guides/<id>/start | decline | end``. Only a page decides, and
a guide of another user is "not found". They also feed ``GET state`` (``guides``) and its ETag."""
from __future__ import annotations

from annzarro.agent import wire
from flask import current_app, g, jsonify, request

from . import activity, datasets, guard, guides, key_check, state as state_module
from .shape import Route

BASE = wire.API + "/guides"
MAX_BODY = 1024


def _decided(row, text, action):
    config = current_app.config
    activity.record(config, user=g.agent_key, **activity.about(config, g.agent_key, text, row["dataset"], agent=row["agent"]), action=action,
                    grant=row["grant"], agent=row["agent"], via="web", address=request.remote_addr,
                    detail={"guide": row["id"], "dataset": datasets.audited(row["dataset"])})
    key_check.answered(config, row["grant"])


def _answer(shape, call):
    body = guard.body(MAX_BODY)
    try:
        if shape.refusal(body) is not None:
            raise guides.GuideError("bad_body", 400)
        row = call(shape.clean(body))
    except guides.GuideError as error:
        reply = jsonify({"error": error.code, **error.data})
        reply.status_code = error.status
        return reply
    return jsonify({"status": row["status"]})


def start(gid):
    def run(body):
        row = guides.start(current_app.config, g.agent_key, gid, body["page"], body["dataset"], body["here"])
        _decided(row, 'You started a guide of "{agent}" for {dataset}.', "agent.guide_start")
        return row
    return _answer(guides.START_BODY, run)


def decline(gid):
    def run(body):
        row = guides.decline(current_app.config, g.agent_key, gid)
        _decided(row, 'You declined a guide of "{agent}" for {dataset}.', "agent.guide_decline")
        return row
    return _answer(guides.DECLINE_BODY, run)


def end(gid):
    return _answer(guides.END_BODY, lambda body: guides.end(current_app.config, g.agent_key, gid, body["page"], body["done"]))


ROUTES = (
    Route("guide_start", "POST", "<gid>/start", start, guides.START_BODY),
    Route("guide_decline", "POST", "<gid>/decline", decline, guides.DECLINE_BODY),
    Route("guide_end", "POST", "<gid>/end", end, guides.END_BODY),
)


def add_to(bp):
    page = guard.page_guard(visitors=True)
    for route in ROUTES:
        bp.add_url_rule(f"{BASE}/{route.path}", route.endpoint, page(route.view), methods=[route.method])
    state_module.PROVIDERS["guides"] = guides.cards
    if guides.cards not in state_module.STAMPS:
        state_module.STAMPS.append(guides.cards)
