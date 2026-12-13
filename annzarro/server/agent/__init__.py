"""The agent interface of the server (design 0.10.0, amendments 1 to 4; M2 contract).

``register(app, config)`` is called by ``create_app`` only when ``policy.agents.enabled(config)``: with ``agent.connections`` off
nothing here is imported into the URL map, no file is written, and ``hello`` is a plain 404. Routes are in the blueprint ``agent`` (the
route-reach test classifies by that name and by the ``/mcp`` prefix).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from flask import Blueprint, current_app, jsonify, request

from annzarro.server import listeners

from . import guard, owner
from .instance import instance_id

logger = logging.getLogger(__name__)

PROTOCOL = 1
API = "/api/v1/agent"


@dataclass
class AgentState:
    """What the agent interface keeps on the app (``app.extensions['annzarro_agent']``)."""
    instance: str


def app_state() -> AgentState:
    return current_app.extensions["annzarro_agent"]


def root() -> str:
    """The path prefix the app is mounted under, as the browser sees it ('' at the root)."""
    return request.script_root or ""


def _answer_hello():
    response = jsonify({"annzarro": True, "instance": app_state().instance, "mcp": root() + "/mcp",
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


NO_SIGN_IN = ("This AnnZarro has no sign-in. Other users of this machine can open it and see its data. Agents work only in a browser tab "
              "you unlocked: run `annzarro agent unlock` and paste the key into the page.")


def register(app, config) -> None:
    """Register the agent blueprint and its hooks on ``app``. Called once, from ``create_app``, when agents are on.

    With login off the run file is needed (owner proof): if the state directory is not safe to hold it, the server logs why and starts
    with agent features off (nothing is registered or written). It never repairs the permissions."""
    from annzarro.server.policy import agents as agent_settings
    problems = agent_settings.lifetime_problems(config)     # a desktop or embedded start has no configuration check before this
    if problems:
        raise ValueError("; ".join(problems))
    login_off = not config.get("auth_enabled", False)
    if config.get("_no_agent_run"):
        return                       # a process that only starts the server in the background: the child sets agents up
    problem = owner.permission_problem(config)     # the run directory exists whenever agents are on (kept views live there), login on too
    if problem:
        logger.warning("Agent features are off: %s.", problem)
        return
    if login_off:
        # without sign-in the run file names an address this server holds, or agents stay off (3h item 3)
        taken = (config.get(listeners.KEY) or {}).get("taken")
        if taken:
            logger.warning("Agent features are off: %s is held by another program.", " and ".join(taken))
            return
        if owner.run_host(config) is None:
            logger.warning("Agent features are off: this server holds no address that programs on this machine can trust (host %s). "
                           "Start it with `annzarro start` or `annzarro serve`, or bind a loopback address.", config.get("host"))
            return
    instance = instance_id(config)
    # asked before anything is emptied or written: the other start's views, tokens and counts are left alone
    problem = owner.another_start(config, instance) if login_off else None
    if problem:
        logger.warning("Agent features are off: %s.", problem)
        return
    problem = owner.start_views(config)
    if problem:
        logger.warning("Agent features are off: %s.", problem)
        return
    if login_off:
        problem = owner.start_run(config, instance)
        if problem:
            logger.warning("Agent features are off: %s.", problem)
            return
        logger.warning(NO_SIGN_IN)
    from . import pairing
    if pairing.kdf()["name"] != "scrypt":
        logger.warning("Agents: this Python has no hashlib.scrypt; pairing codes are kept as %s hashes.", pairing.kdf()["name"])
    app.extensions["annzarro_agent"] = AgentState(instance=instance)
    bp = Blueprint("agent", __name__)
    bp.add_url_rule(f"{API}/hello", "hello", guard.open_route(_answer_hello), methods=["GET"])
    from . import stage
    stage.add_to(bp)
    from . import mcp, page_routes, pair, proposal_routes, prove, reach, render_routes
    from . import proposal_tools  # noqa: F401  (registers its tools)
    render_routes.add_to(bp)
    proposal_routes.add_to(bp)
    page_routes.add_to(bp)
    pair.add_to(bp)
    mcp.add_to(bp)
    prove.add_to(bp)
    if login_off:
        from . import owner_routes
        owner_routes.add_to(bp)
        pair.add_local(bp)
    if reach.desktop():
        from . import desktop
        desktop.add_to(bp, config, instance)
    app.register_blueprint(bp)
    from . import admin_routes
    admin_routes.add_to(app)
    # Flask runs after-request hooks last-registered first. This one must run after every other (CORS adds its headers in one that is
    # registered before it), so it goes to the front of the list.
    app.after_request_funcs.setdefault(None, []).insert(0, _finish)
    logger.info("Agent connections are on (instance %s).", app.extensions["annzarro_agent"].instance[:8])
    from annzarro.server.policy import agents as agent_settings
    if config.get("proxy_count", 0) and not agent_settings.setting(config, "agent.public_url"):
        logger.info("Agents: behind the declared proxy, agents can connect by this machine's name or an IP address only. "
                    "Set agent.public_url to the address agents should use.")
