"""What the page is told where agents are switched on and could not start (registered only then).

``GET <root>/api/v1/agent/cannot-start``
    ``{"cannot_start": true}``, and ``reason``, ``fix`` and ``advice`` for who may read a path of this machine: with sign-in an
    administrator, without it a request from this machine itself. 404 on a server whose agents started or are off.
"""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from annzarro.server import permissions

from . import guard

ROUTE = "/api/v1/agent/cannot-start"
#: a blueprint of its own: where agents could not start there is no agent interface (no ``agent`` blueprint, no agent route)
NAME = "agents_blocked"


def _this_machine() -> bool:
    """A request from a loopback address that no proxy carried (behind a proxy the peer is the proxy)."""
    return (not current_app.config.get("proxy_count", 0) and not guard._proxy_headers()
            and guard.is_loopback(request.remote_addr))


def _cannot_start():
    from . import PROBLEM
    if guard._bearer_sent():
        return guard.refuse("bearer_not_accepted", 403)
    if not guard.host_known(current_app.config, request.host):
        return guard.refuse("unknown_host", 403)
    login = current_app.config.get("auth_enabled", False)
    user, is_admin = permissions.current_user() if login else (None, False)
    if login and not user:
        return guard.refuse("login_required", 401)
    answer = {"cannot_start": True}
    if is_admin if login else _this_machine():
        problem = current_app.extensions[PROBLEM]
        answer.update(reason=problem.reason, fix=problem.fix, advice=problem.advice)
    response = jsonify(answer)
    response.headers["Cache-Control"] = "no-store"
    return response


def _no_cors(response):
    if (request.endpoint or "").startswith(f"{NAME}."):
        for name in [h for h in response.headers.keys() if h.lower().startswith("access-control-")]:
            del response.headers[name]
    return response


def add_to(app) -> None:
    bp = Blueprint(NAME, __name__)
    bp.add_url_rule(ROUTE, "cannot_start", guard.own_checks(_cannot_start), methods=["GET"])
    app.register_blueprint(bp)
    app.after_request_funcs.setdefault(None, []).insert(0, _no_cors)     # as agent._finish: after CORS added its headers
