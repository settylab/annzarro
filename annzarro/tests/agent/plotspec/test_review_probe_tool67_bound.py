"""Review probes (tool rounds 6 and 7: the answer's bound) of ``plot_spec`` at 71fe222e0. Each test asserts the correct behaviour and FAILS on
the defect it names; setup runs before any ``try`` so a failure reads as the defect. Synthetic data only (the plot-spec test store)."""
import json
import logging

import pytest

from annzarro.agent import check as check_module
from annzarro.agent.plotspec import answer as answer_module
from annzarro.agent.plotspec.answer import MAX_ANSWER_BYTES, plot_spec
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe_tool67_bound") / "plot.zarr")


def umaps(n, suffix=""):
    return case_module.panel_set("p", {f"cell-plot-{i}{suffix}": {"id": f"cell-plot-{i}{suffix}", **case_module.umap()} for i in range(n)})


def test_cli_spec_prints_at_most_the_bound(store, monkeypatch, capsys, tmp_path):
    """panel_sets_command.py:155 prints ``indent=2``; ``_size`` measures compact JSON. 80 plain umap panels: 176 KB measured, 291 KB printed."""
    from annzarro import panel_sets_command as cmd
    monkeypatch.setattr(cmd, "_site_of", lambda config: None)
    path = tmp_path / "set.json"
    path.write_text(json.dumps(umaps(80)))
    args = type("A", (), {"dataset": store, "panel_set": str(path), "panel": None, "no_numbers": True})()
    cmd.spec_command(args)
    out = capsys.readouterr().out
    assert answer_module._size(json.loads(out)) <= MAX_ANSWER_BYTES             # control: the library's measure holds
    assert len(out.encode("utf-8")) <= MAX_ANSWER_BYTES, len(out.encode("utf-8"))


def test_tool_result_on_the_wire_is_at_most_the_bound(store):
    """mcp.py:39 and :47 send the payload twice (text with ", " separators, then structuredContent) through Flask's ensure_ascii jsonify.
    400 panels with astral ids: the answer measures 65 KB, the JSON-RPC body is 340 KB."""
    import flask
    from annzarro.server.agent import mcp
    answer = plot_spec(store, umaps(400, "-" + "\U0001d4c1" * 400), numbers=False)
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES                      # control
    with flask.Flask("probe").app_context():
        body = mcp._tool_result(1, answer).get_data()
    assert len(body) <= MAX_ANSWER_BYTES, len(body)


def test_a_lone_surrogate_in_a_column_name_does_not_raise(store):
    """evaluate.py:204 calls its own unguarded ``_size`` (evaluate.py:415): UnicodeEncodeError escapes plot_spec (the tool answers ``failed``)."""
    document = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", **case_module.umap(color={"type": "obs", "key": "pop\ud800"})}})
    try:
        answer = plot_spec(store, document, numbers=True, values=True)
    except UnicodeEncodeError as error:
        pytest.fail(f"plot_spec raised {error!r}")
    assert answer_module._size(answer) <= MAX_ANSWER_BYTES


def test_a_cell_named_findings_does_not_break_the_answer(store, monkeypatch):
    """Without Values the redactor renames the check's own keys (redact.py renames every dict key): ``as_dict`` comes back without
    ``findings`` and answer.py:486 raises KeyError, for every set of such a dataset."""
    original = check_module.DatasetFacts.names
    monkeypatch.setattr(check_module.DatasetFacts, "names",
                        lambda self, axis: (set(original(self, axis) or ()) | {"findings"}) if axis == "cells" else original(self, axis))
    try:
        answer = plot_spec(store, umaps(1), numbers=False, values=False)
    except KeyError as error:
        pytest.fail(f"plot_spec raised KeyError {error}")
    assert isinstance(answer.get("findings"), list)


def test_free_text_findings_does_not_break_the_answer(store, monkeypatch):
    """Names unreadable (over NAMES_CAP): a set whose panel title is ``findings`` makes ``_keeping_note`` (check.py:1106) raise KeyError."""
    monkeypatch.setattr(check_module.DatasetFacts, "names", lambda self, axis: None)
    document = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", "title": "findings", **case_module.umap()}})
    try:
        answer = plot_spec(store, document, numbers=False, values=False)
    except KeyError as error:
        pytest.fail(f"plot_spec raised KeyError {error}")
    assert isinstance(answer.get("findings"), list)


def test_free_text_error_keeps_the_error_level(store, monkeypatch):
    """Names unreadable: a panel title ``error`` makes every finding's ``level`` ``<free text N>``: the answer (and ``_error_count``) holds no error."""
    monkeypatch.setattr(check_module.DatasetFacts, "names", lambda self, axis: None)
    document = case_module.panel_set("p", {"cell-plot-a": {"id": "cell-plot-a", "title": "error",
                                                            **case_module.umap(color={"type": "obs", "key": "no_such_column"})}})
    answer = plot_spec(store, document, numbers=False, values=False)
    assert answer_module._error_count(answer) >= 1, sorted({f.get("level") for f in answer["findings"]})


def test_a_cut_keeps_the_count_of_errors_past_the_per_code_cap():
    """_cut_lesser_findings (answer.py:285) drops the ``findings_truncated`` note that counts errors past the cap of 25; ``errors_total`` is not
    set: 1,000 errors read as 25."""
    errors = [check_module.finding("error", "field_missing", "m" * 300, value=f"v{i}") for i in range(25)]
    note = check_module.finding("note", "findings_truncated", "975 more findings with this code are not listed.", value="field_missing")
    warnings = [check_module.finding("warning", "unknown_key", "w" * 900, value=f"k{i}") for i in range(300)]
    answer = {"nodes": {}, "graph": [], "order": [], "rules": {}, "cycles": [], "set": {"name": "s"}, "truncated": False,
              "numbers": {"status": "off"}, "findings": errors + warnings + [note]}
    done = answer_module._finish(answer)
    kept_note = any(f.get("code") == "findings_truncated" and f.get("value") == "field_missing" for f in done["findings"])
    assert kept_note or done.get("errors_total") == 1000, (done.get("errors_total"), done.get("left_out"))
