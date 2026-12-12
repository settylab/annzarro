"""The agent interface of the server (design 0.10.0, amendments 1 to 4; M2 contract).

``register(app, config)`` is called by ``create_app`` only when ``policy.agents.enabled(config)``: with ``agent.connections`` off
nothing here is imported into the URL map, no file is written, and ``hello`` is a plain 404. Routes are in the blueprint ``agent`` (the
route-reach test classifies by that name and by the ``/mcp`` prefix).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from flask import Blueprint, current_app, jsonify, request

from . import guard
from .instance import instance_id

logger = logging.getLogger(__name__)

PROTOCOL = 1
API = "/api/v1/agent"


@dataclass
class AgentState:
    """What the agent interface keeps on the app (``app.extensions['annzarro_agent']``)."""
    instance: str


def state() -> AgentState:
    return current_app.extensions["annzarro_agent"]


def root() -> str:
    """The path prefix the app is mounted under, as the browser sees it ('' at the root)."""
    return request.script_root or ""


def _answer_hello():
    response = jsonify({"annzarro": True, "instance": state().instance, "mcp": root() + "/mcp",
                        "pairing": guard.pairing_state(), "protocol": PROTOCOL})
    response.headers["Cache-Control"] = "no-store"     # the answer depends on how this request came
    return response


def _finish(response):
    """Every agent answer carries the instance id and no CORS header (an agent is not a browser)."""
    endpoint = request.endpoint or ""
    if endpoint.startswith("agent."):
        for name in [h for h in response.headers.keys() if h.lower().startswith("access-control-")]:
            del response.headers[name]
        guard.add_instance_header(response)
    return response


def register(app, config) -> None:
    """Register the agent blueprint and its hooks on ``app``. Called once, from ``create_app``, when agents are on."""
    app.extensions["annzarro_agent"] = AgentState(instance=instance_id(config))
    bp = Blueprint("agent", __name__)
    bp.add_url_rule(f"{API}/hello", "hello", guard.open_route(_answer_hello), methods=["GET"])
    app.register_blueprint(bp)
    # Flask runs after-request hooks last-registered first. This one must run after every other (CORS adds its headers in one that is
    # registered before it), so it goes to the front of the list.
    app.after_request_funcs.setdefault(None, []).insert(0, _finish)
    logger.info("Agent connections are on (instance %s).", app.extensions["annzarro_agent"].instance[:8])
