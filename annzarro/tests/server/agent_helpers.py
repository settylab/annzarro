"""Shared setup of the agent interface tests (design 0.10.0, M2 contract): an app with agents on and a state directory of its own,
and probe routes behind each guard, so that a guard is tested on its own whatever routes the lane has built so far."""
import os

from flask import g, jsonify, session

from annzarro.server.agent import guard
from annzarro.server.agent import owner
from annzarro.tests.server.admin_helpers import make_app

BEARER = "azagt_" + "A" * 43
OTHER_SITE = "https://evil.example"


def state_dir_of(tmp_path):
    path = tmp_path / "state"
    if not path.exists():
        path.mkdir(mode=0o700, parents=True)
        os.chmod(path, 0o700)
    return path


def make_agent_app(tmp_path, auth=False, probes=False, **config):
    """An app with ``agent.connections`` on and ``state_dir`` under ``tmp_path``. ``probes`` adds one route per guard
    (``/mcp/_probe`` behind ``agent_guard``, ``/api/v1/agent/_probe_page`` behind ``page_guard``, ``_probe_proof`` behind
    ``open_route(proof=True)``)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    config.setdefault("state_dir", str(state_dir_of(tmp_path)))
    config.setdefault("agent", {"connections": True})
    app = make_app(tmp_path, auth=auth, **config)
    if probes:
        def agent_view():
            return jsonify({"bearer": g.agent_bearer, "session_user": session.get("user_id")})

        def page_view():
            return jsonify({"user": g.agent_user})
        def proof_view():
            return jsonify({"ok": True})
        app.add_url_rule("/api/v1/agent/_probe_proof", "agent.probe_proof", guard.open_route(proof_view, proof=True), methods=["POST"])
        app.add_url_rule("/mcp/_probe", "agent.probe_agent", guard.agent_guard(agent_view), methods=["GET", "POST"])
        app.add_url_rule("/api/v1/agent/_probe_page", "agent.probe_page", guard.page_guard(page_view), methods=["GET", "POST"])
    return app


def owner_headers(app):
    """Headers of an unlocked page: a fresh owner token (the key exchange is tested with its own route)."""
    assert owner.prepare_run_dir(app.config) is None
    return {owner.HEADER: owner.issue_token(app.config)}
