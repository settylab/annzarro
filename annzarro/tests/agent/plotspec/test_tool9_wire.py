"""Tool round 9, area D: the wire bound after ``for_agent``, a strict-JSON reply, the id cap, a falsy part. Synthetic data only."""
import json

import pytest

from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec.test_review_probe_tool8_wire import data_dir, _keyed, _tool, _handle, _strict  # noqa: F401  (the fixture)


def test_wire_size_with_a_context_counts_the_rewrite_and_covers_the_body(data_dir, monkeypatch):
    """``wire_size(answer, ctx)`` runs ``for_agent`` as ``_tool_result`` does: it is at least the body sent, and larger than the measure without ctx when the
    agent's name of the dataset is longer than its path."""
    from annzarro.server.agent import mcp
    base, real, link = data_dir
    ctx = _tool(monkeypatch, {"data_dir": base}, {"id": "g", "datasets": [link], "scopes": {}}, real, link)
    answer = json.loads(json.dumps(plot_spec(real, _keyed(8, real), numbers=False)))
    body = mcp._tool_result(1, answer, ctx=ctx).get_data()
    assert len(body) > mcp.wire_size(answer) - mcp.WIRE_MARGIN                         # control: the rewrite lengthens the body
    assert len(body) <= mcp.wire_size(answer, ctx)


@pytest.mark.parametrize("key", ["part", "n", "seed"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
def test_a_non_finite_subset_value_is_a_marker_and_the_reply_is_strict_json(data_dir, monkeypatch, key, value):
    from annzarro.server.agent import mcp, tools
    base, real, link = data_dir
    ctx = _tool(monkeypatch, {"data_dir": base}, {"id": "g", "datasets": [link], "scopes": {}}, real, link)
    document = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}}, subset={"n": 3000, "seed": 7, key: value})
    answer = tools.plot_spec(ctx, {"set": json.loads(json.dumps({"set": document}))["set"], "numbers": False})
    assert answer["view"]["subset"][key] == "<not a finite number>"
    _strict(mcp._tool_result(1, answer).get_data())


def test_the_id_of_256_characters_is_answered_and_one_more_is_refused(data_dir, monkeypatch):
    _, real, _ = data_dir
    answer = {"ok": True}
    for rid, status in (("i" * 256, 200), ("i" * 257, 400), (10 ** 300, 400), (123, 200)):
        reply = _handle(monkeypatch, {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": "x", "arguments": {}}}, answer)
        assert reply.status_code == status, (str(rid)[:10], reply.status_code)


@pytest.mark.parametrize("value", [False, "", [], {}], ids=["false", "empty-string", "empty-list", "empty-object"])
def test_a_falsy_part_the_server_refuses_is_written_into_the_step(data_dir, value):
    _, real, _ = data_dir
    answer = plot_spec(real, case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}},
                                                   subset={"n": 3000, "seed": 7, "part": value}), numbers=False)
    assert "part" in answer["view"]["subset"]


@pytest.mark.parametrize("value", [None, 0, 0.0], ids=["null", "zero", "zero-float"])
def test_a_part_that_is_null_or_the_default_stays_absent(data_dir, value):
    _, real, _ = data_dir
    answer = plot_spec(real, case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap()}},
                                                   subset={"n": 3000, "seed": 7, "part": value}), numbers=False)
    assert "part" not in answer["view"]["subset"]
