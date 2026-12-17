"""With the Values scope off, checking a panel set does not look a focused cell up (M2-CONTRACT 3h, L24): "that cell is not in this
dataset" answers a question about a data value."""
import pytest

from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, on_disk

SET = {"name": "story", "dataset": "a.zarr", "view": {"v": 1, "constants": {"focusedCell": "no-such-cell"}, "layout": {
    "v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}], "panelConfigs": {"cell-plot-a": {"id": "cell-plot-a"}}}}}


def _codes(client, token):
    result = call(client, token, "check_panel_set", {"dataset": "a.zarr", "set": SET})[0]
    assert "findings" in result, result
    return {finding["code"] for finding in result["findings"]}


def test_the_check_tool_looks_a_cell_up_only_with_the_values_scope(tmp_path):
    app = make_world(tmp_path, agent={"connections": True, "values": True})
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    codes = _codes(client, token)
    assert "focus_not_checked" in codes and "focus_not_found" not in codes
    assert page.post(f"grants/{gid}/scope", {"dataset": on_disk(app, "a.zarr"), "values": True}).status_code == 200
    codes = _codes(client, token)
    assert "focus_not_found" in codes and "focus_not_checked" not in codes


@pytest.mark.parametrize("values", [False, True])
def test_render_checks_with_the_same_scope(tmp_path, monkeypatch, values):
    import annzarro.agent.check as check
    app = make_world(tmp_path, agent={"connections": True, "values": True})
    page, client = Page(app), app.test_client()
    token, gid = allowed(page)
    if values:
        assert page.post(f"grants/{gid}/scope", {"dataset": on_disk(app, "a.zarr"), "values": True}).status_code == 200
    seen, real = [], check.check_panel_set

    def spy(*args, **kwargs):
        seen.append(kwargs.get("values"))
        return real(*args, **kwargs)
    monkeypatch.setattr(check, "check_panel_set", spy)
    call(client, token, "render", {"dataset": "a.zarr", "set": SET})
    assert seen == [values]
