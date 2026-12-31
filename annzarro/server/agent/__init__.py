"""The agent interface of the server (design 0.10.0, amendments 1 to 4; M2 contract).

``register(app, config)`` is called by ``create_app`` only when ``policy.agents.enabled(config)``: with ``agent.connections`` off
nothing here is imported into the URL map, no file is written, and ``hello`` is a plain 404. Routes are in the blueprint ``agent`` (the
route-reach test classifies by that name and by the ``/mcp`` prefix).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from flask import Blueprint, current_app, jsonify, request

from annzarro.agent import wire
from annzarro.server import listeners
from annzarro.server.policy import agents as agent_settings

from . import guard, hello, owner
from .instance import instance_id

logger = logging.getLogger(__name__)

PROTOCOL = 1
API = wire.API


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
    if listeners.on_entrance(request.environ):
        from . import certificates
        shown = request.environ.get(listeners.PEER_CERT)
        return hello.answer(current_app.config, app_state().instance, shown and certificates.key_in(shown), request.args.get("invite"))
    if listeners.SIGNED in request.environ:
        return hello.answer(current_app.config, app_state().instance, request.environ[listeners.SIGNED].key, request.args.get("invite"))
    response = jsonify({"annzarro": True, "instance": app_state().instance, "mcp": root() + wire.MCP_PATH,
                        "protocol": PROTOCOL,
                        **({"visitors": True} if agent_settings.visitors_on(current_app.config) else {}),
                        **({"unlock": False} if owner.unlock_off(current_app.config) else {})})
    response.headers["Cache-Control"] = "no-store"
    return response


def _finish(response):
    """Every agent answer carries the instance id and no CORS header (an agent is not a browser)."""
    endpoint = request.endpoint or ""
    if endpoint.startswith("agent."):
        for name in [h for h in response.headers.keys() if h.lower().startswith("access-control-")]:
            del response.headers[name]
        guard.add_instance_header(response)
    return response


NO_SIGN_IN = "This AnnZarro has no sign-in. Other users of this machine can open it and see its data. "
UNLOCK = "Agents work only in a browser tab you unlocked: run `annzarro agent unlock` and paste the key into the page."


def ready(config, login_off):
    """Everything that is looked at before a start opens or writes anything for agents: ``(instance, None)``, or ``(None, problem)``."""
    wrong = agent_settings.entrance_problems(config)
    if wrong:
        return None, owner.Problem("; ".join(wrong))
    problem = owner.permission_problem(config)     # the run directory exists whenever agents are on (kept views live there), login on too
    if problem:
        return None, problem
    if login_off:
        # without sign-in the run file names an address this server holds, or agents stay off (3h item 3)
        taken = (config.get(listeners.KEY) or {}).get("taken")
        if taken:
            return None, owner.Problem(f"{' and '.join(taken)} is held by another program",
                                       advice="Stop that program, or start AnnZarro on another port")
        if owner.run_host(config) is None:
            return None, owner.Problem(f"AnnZarro holds no address that programs on this machine can trust (it listens on "
                                       f"{config.get('host')})",
                                       advice="Start it with `annzarro start` or `annzarro serve`, or bind a loopback address")
    problem = owner.prepare_run_dir(config)     # closed before anything in it is believed
    if problem:
        return None, problem
    from . import unreadable
    problem = unreadable.at_start(config)
    if problem:
        return None, problem
    instance = instance_id(config)
    # asked before anything is emptied or written: the other start's views, tokens and counts are left alone
    problem = owner.another_start(config)
    return (None, problem) if problem else (instance, None)


def _key_alone(config, instance):
    """AnnZarro's key without an entrance: agents that sign what they send need it too. Returns the problem that keeps agents off, or None."""
    from . import identity
    try:
        identity.prepare(config, instance)
    except identity.IdentityError as error:
        return error.problem
    return None


def _start(app, config, login_off):
    """Make the run directory, the key, the entrance and, without sign-in, the run file; returns the problem that leaves agents off, or None."""
    instance, problem = ready(config, login_off)
    if problem:
        return problem
    opens = config.get(listeners.SERVES_ENTRANCE) and agent_settings.setting(config, "agent.entrance")
    if opens:
        from . import entrance
        problem = entrance.prepare(app, config, instance)
    else:
        problem = _key_alone(config, instance)
    opened = app.extensions.get("annzarro_agent_entrance")             # none where it is off or could not be had
    problem = problem or owner.start_views(config) or (owner.start_run(config, instance, opened) if login_off else None)
    if problem:
        if opened:
            app.extensions.pop("annzarro_agent_entrance").close()
        return problem
    app.extensions["annzarro_agent"] = AgentState(instance=instance)
    return None


#: ``app.extensions`` key: the :class:`owner.Problem` that keeps agents off although they are switched on
PROBLEM = "annzarro_agent_problem"


def register(app, config) -> None:
    """Register the agent blueprint and its hooks on ``app``. Called once, from ``create_app``, when agents are on.

    With login off the run file is needed (owner proof). Where something keeps agents off (the state directory is not safe, the port is
    another program's, ...) the server logs why, starts with agent features off and lets the page ask why (:mod:`cannot_start`). It
    never changes the mode of the state directory."""
    problems = agent_settings.lifetime_problems(config)     # a desktop or embedded start has no configuration check before this
    if problems:
        raise ValueError("; ".join(problems))
    login_off = not config.get("auth_enabled", False)
    if config.get("_no_agent_run"):
        # a process that only starts the server in the background: the child sets agents up, and its terminal is not the user's
        problem = owner.permission_problem(config)
        if problem:
            logger.warning("Agent features are off: %s", problem)
        return
    problem = _start(app, config, login_off)
    if problem:
        logger.warning("Agent features are off: %s", problem)
        app.extensions[PROBLEM] = problem
        from . import cannot_start
        cannot_start.add_to(app)
        return
    if login_off and not agent_settings.visitors_on(config):
        logger.warning(NO_SIGN_IN + (owner.UNLOCK_OFF if owner.unlock_off(config) else UNLOCK))
    instance = app.extensions["annzarro_agent"].instance
    from . import pairing
    if pairing.kdf()["name"] != "scrypt":
        logger.warning("Agents: this Python has no hashlib.scrypt; pairing codes are kept as %s hashes.", pairing.kdf()["name"])
    bp = Blueprint("agent", __name__)
    bp.add_url_rule(wire.HELLO_PATH, "hello", guard.open_route(_answer_hello), methods=["GET"])
    from . import stage
    stage.add_to(bp)
    from . import collect, guide, mcp, page_routes, pair, proposal_routes, reach, render_routes, request_routes
    from . import guide_routes, guide_tools, proposal_tools  # noqa: F401  (the tools register themselves)
    render_routes.add_to(bp)
    proposal_routes.add_to(bp)
    guide_routes.add_to(bp)
    page_routes.add_to(bp)
    request_routes.add_to(bp)
    collect.add_to(bp)
    guide.add_to(bp)
    pair.add_to(bp)
    mcp.add_to(bp)
    from . import visitor_routes
    visitor_routes.start(bp, config)
    if login_off:
        from . import owner_routes
        owner_routes.add_to(bp)
    if reach.desktop():
        from . import desktop
        desktop.add_to(bp, config, instance)
    app.register_blueprint(bp)
    from . import admin_routes, unreadable
    admin_routes.add_to(app)
    unreadable.add_to(app)
    from annzarro.server import one_person
    app.before_request_funcs.setdefault(None, []).insert(0, one_person.notice)     # first: a request another hook refuses shows its proxy too
    # Flask runs after-request hooks last-registered first. This one must run after every other (CORS adds its headers in one that is
    # registered before it), so it goes to the front of the list.
    app.after_request_funcs.setdefault(None, []).insert(0, _finish)
    logger.info("Agent connections are on (instance %s).", instance[:8])
    if config.get("proxy_count", 0) and not agent_settings.setting(config, "agent.public_url"):
        logger.info("Agents: behind the declared proxy, agents can connect by this machine's name or an IP address only. "
                    "Set agent.public_url to the address agents should use.")
