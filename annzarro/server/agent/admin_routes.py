"""The administrator's view of agents (amendment 1, "the grants of all users on the Users page (revoke only)"; M2-CONTRACT 3, C9):
``GET /api/v1/admin/agents``, ``POST /api/v1/admin/agents/<id>/revoke`` and ``POST /api/v1/admin/agents/new-key``, behind the existing admin guard (its re-authentication window
and CSRF included). Registered only where agents are on. An administrator can end any grant and see who has one; they cannot allow
anything, read a view or see a token: no token material is ever in an answer."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, session

from annzarro.server.admin.guard import require_admin

from . import activity, grants, guard, proposals, store, views


def _row(grant, paused):
    row = grants.public(grant, paused, config=current_app.config)
    row["user"] = grant["user"][5:] if grant["user"].startswith("user:") else None      # None: the owner of a server without login
    return row


def _no_bearer():
    """An administrator's request is a page request: the session authenticates it and a bearer token is refused, as on every page route."""
    return guard.refuse("bearer_not_accepted", 403) if guard._bearer_sent() else None


@require_admin
def list_agents():
    refused = _no_bearer()
    if refused is not None:
        return refused
    data = store.read(current_app.config)
    now = grants.clock()
    rows = [_row(g, bool(data["paused"].get(g["user"]))) for g in sorted(data["grants"].values(), key=lambda g: g["created_ts"])
            if not grants.is_request(g) and (grants.live(g, now) or now < g["expires_ts"] + 86400)]
    return jsonify({"agents": rows})


@require_admin
def revoke_agent(gid):
    refused = _no_bearer()
    if refused is not None:
        return refused
    config = current_app.config

    def run(data):
        grant = data["grants"].get(gid) if isinstance(gid, str) else None
        if grant is None or grants.is_request(grant):
            raise grants.GrantError("not_found", 404)
        grants.revoke(data, grant["user"], gid)
        return dict(grant)
    try:
        ended = store.update(config, run)
    except grants.GrantError as error:
        return guard.refuse(error.code, error.status)
    views.drop(config, ended["user"])
    proposals.end_for_grant(config, gid)
    activity.record(config, user=ended["user"], text=activity.phrase('An administrator revoked "{name}".', name=ended["name"]),
                    action="agent.admin_revoke", grant=gid, agent=ended["name"], via="web", address=request.remote_addr,
                    actor=session.get("user_id"))
    return jsonify(_row(ended, False))


@require_admin
def new_key():
    """A new key for AnnZarro: every agent of every user has to be connected again."""
    refused = _no_bearer()
    if refused is not None:
        return refused
    from .request_routes import make_new_key
    return make_new_key(current_app.config, current_app.extensions["annzarro_agent"].instance, grants.user_key(session.get("user_id")))


def add_to(app):
    bp = Blueprint("admin_agents", __name__)
    bp.add_url_rule("/api/v1/admin/agents", "list", list_agents, methods=["GET"])
    bp.add_url_rule("/api/v1/admin/agents/<gid>/revoke", "revoke", revoke_agent, methods=["POST"])
    bp.add_url_rule("/api/v1/admin/agents/new-key", "new_key", new_key, methods=["POST"])
    app.register_blueprint(bp)
