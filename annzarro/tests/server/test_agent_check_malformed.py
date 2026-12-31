"""``check_panel_set`` answers a malformed set with findings, not an internal error (the loop test never reads a value the first tiers refuse)."""
import pytest

from annzarro.server.agent import limits, proposal_tools, tools  # noqa: F401  (proposal_tools registers its tools)
from annzarro.tests.agent.test_check_reference_chains import MALFORMED
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_the_check_tool_refuses_a_malformed_set_with_findings(tmp_path, monkeypatch, name):
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    app = make_world(tmp_path, auth=False)
    page, client = Page(app, "alice"), app.test_client()
    token, _ = allowed(page, datasets=("a.zarr",), see_view=True)
    payload, is_error = call(client, token, "check_panel_set", {"dataset": "a.zarr", "set": MALFORMED[name]})
    assert not is_error, payload
    assert payload["ok"] is False and payload["counts"]["error"] >= 1
    assert "wrong_type" in {f["code"] for f in payload["findings"]}
