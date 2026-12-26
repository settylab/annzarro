"""The bound of ``plot_spec``'s answer holds in what is SENT (the tool's JSON-RPC body, the command's printed text), and the errors past the
check's per-code cap are counted through every cut. Synthetic data only (the plot-spec test store)."""
import json
import logging
import os
from types import SimpleNamespace

import pytest

from annzarro.agent import check as check_module
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module

ASTRAL = "\U0001d4c1"
BROKEN = case_module.umap(color={"type": "obs", "key": "no_such_column"})      # one error of the check


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("answer_measure") / "plot.zarr")


def umaps(n, suffix=""):
    configs = {f"cell-plot-{i}{suffix}": {"id": f"cell-plot-{i}{suffix}", **case_module.umap()} for i in range(n)}
    configs["cell-plot-broken"] = {"id": "cell-plot-broken", **BROKEN}
    return case_module.panel_set("p", configs)


def tool_call(store, monkeypatch, document):
    """``tools.plot_spec`` as the tool runs it (the grant and scope helpers stood in), and the reply body ``mcp._tool_result`` sends for it."""
    from annzarro.server.agent import datasets, mcp, tools
    monkeypatch.setattr(tools, "_need_allowed", lambda ctx: None)
    monkeypatch.setattr(tools, "_in_scope", lambda ctx, args: store)
    monkeypatch.setattr(tools, "_log", lambda *a, **k: None)
    monkeypatch.setattr(datasets, "values_allowed", lambda *a: True)
    ctx = SimpleNamespace(config={"data_dir": os.path.dirname(store)}, grant={"id": "g", "datasets": ["plot.zarr"], "scopes": {}}, dataset="plot.zarr",
                          user_name=None, user="u")          # a real grant, so ``for_agent`` runs in the measure and in the reply (round 9)
    answer = tools.plot_spec(ctx, {"set": document, "numbers": False})
    return answer, mcp._tool_result(1, answer, ctx=ctx).get_data()


@pytest.mark.parametrize("n, suffix, cut", [(400, "-" + ASTRAL * 400, True), (80, "", True), (20, "", False)],      # sizes chosen: the first two are over the bound as sent
                         ids=["400-astral", "80-plain", "20-plain"])
def test_the_tool_answer_on_the_wire_is_at_most_the_bound(store, monkeypatch, n, suffix, cut):
    """Replaces ``test_tool_result_on_the_wire_is_at_most_the_bound`` (which sent the library's answer: the answer goes out twice by design, so
    only the tool, measuring as it sends, can hold the bound). The control keeps that old assertion's setup: the library's answer is over as sent."""
    from annzarro.server.agent import mcp
    document = umaps(n, suffix)
    library = plot_spec(store, document, numbers=False)
    if cut:
        assert answer_module._size(library) <= MAX_ANSWER_BYTES < mcp.wire_size(library)                # control: the library's measure does not bound the wire
    answer, body = tool_call(store, monkeypatch, document)
    assert len(body) <= MAX_ANSWER_BYTES, len(body)
    sent = json.loads(body)["result"]["structuredContent"]
    assert bool(sent["truncated"] or sent.get("left_out")) is cut                                      # the answer says it was cut
    assert any(f.get("level") == "error" for f in sent["findings"]), sent["findings"]                  # the broken panel's error stays


def test_the_measure_of_the_wire_never_under_counts():
    """``wire_size`` is the body of the reply with the margin added: at least the real body, and not more than the margin above it."""
    import flask
    from annzarro.server.agent import mcp
    payloads = {"plain": {"a": "x" * 1000, "n": [1, 2.5, None, True]}, "astral": {"a": ASTRAL * 500}, "escapes": {"q": '"' * 300 + "\\" * 300 + "\n\t"},
                "surrogate": {"a": "pop\ud800", "b": ["\udfff"]}, "nested": {"a": [{"b": [{"c": {"d": [1, [2, [3, {"e": "é"}]]]}}]}]}}
    with flask.Flask("measure").app_context():
        for name, payload in payloads.items():
            for rid in (1, "x" * 200, None):
                body = mcp._tool_result(rid, payload).get_data()
                size = mcp.wire_size(payload)
                assert len(body) <= size <= len(body) + mcp.WIRE_MARGIN + 4, (name, len(body), size)


@pytest.mark.parametrize("measure", ["size", "wire", "printed"])
def test_the_minimal_answer_fits_each_measure(measure):
    from annzarro import panel_sets_command
    from annzarro.server.agent import mcp
    count = {"size": answer_module._size, "wire": mcp.wire_size, "printed": panel_sets_command._size_printed}[measure]
    assert count(answer_module._minimal(10 ** 6)) <= MAX_ANSWER_BYTES


def test_the_measure_is_kept_for_one_call_only(store):
    plot_spec(store, umaps(1), numbers=False, measure=lambda answer: 1)
    assert answer_module._MEASURE.get() is answer_module._size


def cli_out(store, tmp_path, monkeypatch, capsys, document):
    from annzarro import panel_sets_command as cmd
    monkeypatch.setattr(cmd, "_site_of", lambda config: None)
    path = tmp_path / "set.json"
    path.write_text(json.dumps(document))
    cmd.spec_command(type("A", (), {"dataset": store, "panel_set": str(path), "panel": None, "no_numbers": True})())
    return capsys.readouterr().out


def test_the_command_prints_what_it_measured_for_astral_names(store, tmp_path, monkeypatch, capsys):
    """An astral character is 4 bytes of UTF-8 as printed (``ensure_ascii=False``): the bytes printed are the bytes ``_size_printed`` counts of the
    answer it printed. (The answer cleans an id to a short text, so this set is not over the bound: the cut case is the next test.)"""
    from annzarro import panel_sets_command
    out = cli_out(store, tmp_path, monkeypatch, capsys, umaps(60, "-" + ASTRAL * 100))          # chosen
    assert ASTRAL in out
    assert len(out.encode("utf-8")) == panel_sets_command._size_printed(json.loads(out)) <= MAX_ANSWER_BYTES


def test_the_command_cut_answer_says_so_and_keeps_its_errors(store, tmp_path, monkeypatch, capsys):
    out = cli_out(store, tmp_path, monkeypatch, capsys, umaps(120))                          # chosen: 120 plain panels print to over 256 KiB
    assert len(out.encode("utf-8")) <= MAX_ANSWER_BYTES
    answer = json.loads(out)
    assert answer["truncated"] or answer.get("left_out")
    assert any(f.get("level") == "error" for f in answer["findings"])


# ---- the errors past the per-code cap -------------------------------------------------------------------------------------------

def _answer(findings):
    return {"nodes": {}, "graph": [], "order": [], "rules": {}, "cycles": [], "set": {"name": "s"}, "truncated": False, "numbers": {"status": "off"},
            "findings": findings}


def _errors(n=25, code="field_missing"):
    return [check_module.finding("error", code, "m" * 300, value=f"v{i}") for i in range(n)]


def test_the_note_of_the_check_says_how_many_it_left_out():
    result = check_module.CheckResult()
    for item in _errors(30):
        result.add(item)
    result.close()
    note = [f for f in result.findings if f["code"] == "findings_truncated"][0]
    assert note["value"] == "field_missing" and note["count"] == 5
    builder = [check_module.finding("error", "field_missing", "m", path=f"/p{i}") for i in range(15)]        # other paths: not the check's own
    merged = answer_module._merge_findings(_errors(25), builder)
    assert [f["count"] for f in merged if f["code"] == "findings_truncated"] == [15]


def test_the_error_count_adds_what_the_note_left_out():
    note = check_module.finding("note", "findings_truncated", "975 more findings with this code are not listed.", value="field_missing", count=975)
    assert answer_module._error_count(_answer(_errors() + [note])) == 1000
    old = {**note}
    old.pop("count")
    assert answer_module._error_count(_answer(_errors() + [old])) == 1000                      # a note without ``count``: the number in its message
    warned = check_module.finding("note", "findings_truncated", "975 more findings with this code are not listed.", value="unknown_key", count=975)
    assert answer_module._error_count(_answer(_errors() + [warned])) == 25                      # the code of that note has no error: not counted


def test_the_cut_of_the_lesser_findings_keeps_the_count_of_errors():
    note = check_module.finding("note", "findings_truncated", "975 more findings with this code are not listed.", value="field_missing", count=975)
    warnings = [check_module.finding("warning", "unknown_key", "w" * 900, value=f"k{i}") for i in range(300)]
    done = answer_module._finish(_answer(_errors() + warnings + [note]))
    assert done["errors_total"] == 1000 and answer_module._error_count(done) == 1000


def test_the_minimal_answer_has_the_full_count_of_errors():
    note = check_module.finding("note", "findings_truncated", "975 more findings with this code are not listed.", value="field_missing", count=975)
    answer = _answer(_errors() + [note])
    answer["status"] = "x" * (2 * MAX_ANSWER_BYTES)                 # protected, so no cut makes the answer fit: the fixed minimal answer
    done = answer_module._finish(answer)
    assert done["errors_total"] == 1000
    assert "1000" in [f for f in done["findings"] if f["code"] == "errors_not_listed"][0]["message"]
