"""The route-reach test skeleton (design 0.10.0, amendment 1, "What a token reaches"; HANDOVER section 3).

M2 asserts "a token reaches only /mcp, and the page routes refuse a bearer token". M1 has no agent route, so what is asserted here is
the walk and its classification, and the half that is true already and must stay true: with the agent set empty (switch off, and in
M1 also on), the rest of the app answers a request that carries a bearer token exactly as it answers one that does not. The helpers
are in ``route_reach.py``.
"""
import types

import pytest

from annzarro.tests.server.admin_helpers import make_app
from annzarro.tests.server.route_reach import AGENT_PREFIX, agent_rules, classify, concrete, rest_rules


def rule(path, endpoint="x"):
    return types.SimpleNamespace(rule=path, endpoint=endpoint)


@pytest.mark.parametrize("path,endpoint,kind", [
    ("/mcp", "mcp_endpoint", "agent"),
    ("/mcp/", "mcp_endpoint", "agent"),
    ("/mcp/stream", "anything", "agent"),
    ("/pairing/start", "agent.pair_start", "agent"),
    ("/mcpx", "mcpx", "rest"),
    ("/mcp-notes", "notes", "rest"),
    ("/api/v1/mcp", "api_mcp", "rest"),
    ("/api/v1/sessions/save", "save_session", "rest"),
    ("/admin", "admin.page", "rest"),
    ("/agentless", "agentless", "rest"),
    ("/static/<path:filename>", "static", "rest"),
    ("/x", "agents_list", "rest"),
])
def test_the_classification_goes_by_the_path_and_the_blueprint_only(path, endpoint, kind):
    assert classify(rule(path, endpoint)) == kind


def test_the_prefix_is_the_one_address_a_token_may_reach():
    assert AGENT_PREFIX == "/mcp"


def test_every_route_of_the_app_is_in_exactly_one_set(tmp_path):
    app = make_app(tmp_path)
    everything = list(app.url_map.iter_rules())
    agent, rest = agent_rules(app), rest_rules(app)
    assert len(everything) > 100, "the walk saw the application's routes"
    assert len(agent) + len(rest) == len(everything)
    assert {r.endpoint for r in agent}.isdisjoint({r.endpoint for r in rest})


@pytest.mark.parametrize("switch", [{}, {"agent": {"connections": False}}, {"agent": {"connections": True}}])
def test_the_agent_set_is_empty_in_m1(tmp_path, switch):
    """Off, nothing is registered. On, M1 still registers nothing (the connection is M2's); M2 changes the on case to
    ``{r.rule for r in agent_rules(app)}`` equals the documented set."""
    assert agent_rules(make_app(tmp_path, **switch)) == []


def test_the_rest_of_the_app_ignores_a_bearer_token(tmp_path):
    """The half of "the rest of the app ignores bearer tokens" that holds before there are tokens: a GET with an Authorization header
    is answered as the same GET without it, on every route that is not the agent's, signed out (so a bearer that was honoured
    would show as a different answer)."""
    app = make_app(tmp_path)
    plain, bearer = app.test_client(), app.test_client()
    checked = 0
    for r in rest_rules(app):
        if "GET" not in r.methods:
            continue
        path = concrete(r)
        without = plain.get(path)
        with_token = bearer.get(path, headers={"Authorization": "Bearer az_test_token_not_a_secret"})
        assert (with_token.status_code, with_token.headers.get("Location")) == (without.status_code, without.headers.get("Location")), path
        checked += 1
    assert checked > 50
