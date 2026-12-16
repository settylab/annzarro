"""``withdraw_proposal`` of a grant that is not allowed says the words it always said (they must not mention an Allow button the user
never offered: a denied, revoked or ended agent is not waiting for one)."""
import pytest

from annzarro.server.agent import grants, limits, proposal_tools, tools
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import call

WORDS = "The user has not allowed this agent."


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


@pytest.mark.parametrize("status", ["pending", "denied", "revoked", "expired"])
def test_withdraw_of_a_grant_that_is_not_allowed_says_the_old_words(status):
    ctx = tools.Context({}, {"id": "g", "user": "owner", "status": status, "paused": False, "datasets": [], "name": "n"}, False, "")
    with pytest.raises(tools.ToolError) as refused:
        proposal_tools.withdraw_proposal(ctx, {"proposal": "x"})
    assert (refused.value.code, refused.value.message, refused.value.status) == ("not_allowed", WORDS, None)


def test_withdraw_through_the_server_for_a_denied_grant_is_refused_before_the_tool(tmp_path):
    """An ended grant's token is refused 401 by the guard and never reaches the tool: the words above are held by the handler cases, and
    only a pending grant reaches them through the server (see the next test)."""
    app = make_world(tmp_path, auth=False)
    page, client = Page(app), app.test_client()
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/deny").status_code == 200
    answered = call(client, token, "withdraw_proposal", {"proposal": "x"})
    assert not isinstance(answered, tuple) and answered.status_code == 401


def test_withdraw_through_the_server_for_a_pending_grant_says_the_old_words(tmp_path):
    app = make_world(tmp_path, auth=False)
    page, client = Page(app), app.test_client()
    token, _ = page.pair()
    payload, is_error = call(client, token, "withdraw_proposal", {"proposal": "x"})
    assert is_error and payload["error"] == "not_allowed" and payload["message"] == WORDS, payload
