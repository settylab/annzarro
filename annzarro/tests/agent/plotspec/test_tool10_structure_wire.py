"""Round 10, area C (structure by position and the wire): each test fails on the code of round 9 (9067ab435) and holds now. Synthetic names only."""
import json

import pytest

from annzarro.agent.describe import NOT_FINITE, dumps, finite
from annzarro.agent.plotspec.answer import _clean
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_review_probe_tool9_input import _both, _doc, _quiet, planted, store  # noqa: F401


def test_two_keys_that_read_alike_once_redacted_keep_both_values():
    shown = lambda s: "<cell name>" if s.startswith("cell_") else s            # noqa: E731
    out = _clean({"cell_0001": "a", "cell_0002": "b", "other": "c"}, shown=shown)
    assert sorted(out.values()) == ["a", "b", "c"] and len(out) == 3, out
    assert "<cell name>" in out and "<cell name>~2" in out


def test_a_cell_named_like_a_word_of_the_panel_type_leaves_the_panel_type_of_an_id(store, planted):
    """A control (it held at 9067ab435 too): the position-aware ids must not break it."""
    planted("plot")
    answer, checked = _both(store, cm.panel_set("p", {"cell-plot-b": {"id": "cell-plot-b", **cm.umap(title="plot")}}))
    assert "cell-plot-b#x" in answer["nodes"], sorted(answer["nodes"])
    assert answer["nodes"]["cell-plot-b#x"]["panel"] == "cell-plot-b"
    assert all(f["panel"] in (None, "cell-plot-b") or "<cell name>" in f["panel"] for f in answer["findings"])


def test_a_cell_named_like_a_word_of_a_not_captured_reason_leaves_the_reason(store, planted):
    planted("capture")
    answer, _ = _both(store, _doc(title="capture"))
    reasons = [n["why"] for v in answer["nodes"].values() for n in v.get("not_captured", [])]
    assert reasons and all("<cell name>" not in r for r in reasons), reasons


def test_a_cell_named_view_leaves_the_views_own_element_ids(store, planted):
    """A control (it held at 9067ab435 too)."""
    planted("view")
    answer, _ = _both(store, cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap()}}, subset={"n": 100}))
    assert "view#subset" in json.dumps(answer["order"]) and any("view#subset" in v.get("inputs", []) for v in answer["nodes"].values())


def test_an_integer_cell_name_does_not_rewrite_a_tile_ids_last_segment(store, planted):
    """A control: a cell named ``1`` leaves ``cell-plot-1`` (the type is held only where the id was damaged, never by parts)."""
    planted(*[str(i) for i in range(9000)])
    answer, _ = _both(store, _doc())
    assert "cell-plot-1#x" in answer["nodes"], sorted(answer["nodes"])


def test_a_digit_column_of_an_unlisted_entry_is_data(store, planted):
    # (held as data before as well: a control for the narrowed rule)
    """The dimension number is structure only where the entry reads a listed embedding: a made-up key with a column of digits is redacted like text."""
    planted("1000")
    answer, _ = _both(store, _doc(z={"type": "obsm", "key": "X_made_up", "column": "1000"}))
    assert answer["nodes"]["cell-plot-1#z"]["source"]["column"] == "<cell name>"


def test_the_path_of_a_finding_is_redacted_by_segment(store, planted):
    planted("B12")
    for out in _both(store, cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), "B12": 1}})):
        found = [f for f in out["findings"] if f.get("code") == "unknown_key"]
        assert found and found[0]["path"].endswith("/<cell name>") and "B12" not in found[0]["path"], found[0]["path"]


# ---- the wire --------------------------------------------------------------------------------------------------------------------------

def test_finite_changes_only_what_is_not_a_finite_number():
    data = {"a": [1, float("nan"), {"b": float("inf")}], "c": -float("inf"), "d": 1.5, "e": "x"}
    assert finite(data) == {"a": [1, NOT_FINITE, {"b": NOT_FINITE}], "c": NOT_FINITE, "d": 1.5, "e": "x"}
    clean = {"a": [1, 2.5]}
    assert finite(clean) is clean, "nothing is copied when nothing is wrong"


def test_dumps_never_writes_nan():
    assert json.loads(dumps({"x": float("nan")})) == {"x": NOT_FINITE}
    with pytest.raises(ValueError):
        json.dumps({1: float("nan")}, allow_nan=False)             # control: the guard itself refuses


def test_the_command_line_prints_json_for_a_non_finite_number():
    from annzarro import panel_sets_command
    text = panel_sets_command._render({"findings": [{"value": float("nan")}], "x": [float("inf")]}).decode("utf-8")
    assert json.loads(text, parse_constant=lambda c: pytest.fail(f"{c} printed")) == {"findings": [{"value": NOT_FINITE}], "x": [NOT_FINITE]}


def test_a_source_entry_with_a_key_that_is_no_text_is_not_structure():
    """A list or object where the key stands (a document's wrong-typed value that reaches a source) is no embedding and must not be looked up (unhashable)."""
    from annzarro.agent.plotspec.answer import _structural
    assert _structural("column", "1000", {"X_umap"}, {"slot": "obsm", "key": ["X_umap"], "column": "1000"}) is False
    assert _structural("column", "1000", {"X_umap"}, {"slot": "obsm", "key": {"a": 1}, "column": "1000"}) is False
    assert _structural("column", "1000", {"X_umap"}, {"slot": "obsm", "key": "X_umap", "column": "1000"}) is True


def test_a_whole_string_redaction_writes_the_panel_id_as_one_label():
    """Free text is redacted by whole strings: the id ``cell-plot-zq`` is one label, and the type is not put back before a rest the table does not know."""
    from annzarro.agent.plotspec.answer import _shown_panel
    table = {"cell-plot-zq": "<free text 1>"}
    assert _shown_panel("cell-plot-zq", lambda s: table.get(s, s)) == "<free text 1>"
