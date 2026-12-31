"""Review probes, round 9, area B (local only): input-side redaction and structure by position, stored sets without Values. Synthetic names only.
A test named ``test_defect_...`` fails on its defect assertion at 9067ab435; every other test is a probe that is expected to pass."""
import json
import logging

import pytest

import annzarro
from annzarro.agent.check import DatasetFacts, check_panel_set
from annzarro.agent.plotspec.answer import STRUCTURE_TOP, plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

LONG = "SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1"      # 37 characters
PLANT = []


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.WARNING)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe9b") / "plot.zarr")


@pytest.fixture
def planted(monkeypatch):
    real = DatasetFacts.names

    def names(self, entity):
        found = real(self, entity)
        return None if found is None or entity != "cells" else set(found) | set(PLANT)
    monkeypatch.setattr(DatasetFacts, "names", names)

    def plant(*names_):
        PLANT[:] = list(names_)
    yield plant
    PLANT[:] = []


@pytest.fixture
def free(monkeypatch):
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


def _both(store, document):
    ref = store_module.store_set(store, document)
    return plot_spec(store, ref, values=False), check_panel_set(store, ref, values=False).as_dict()


def _texts(store, document):
    return tuple(json.dumps(x, ensure_ascii=False) for x in _both(store, document))


def _pieces(name, text, k=6):
    return sorted({name[i:i + k] for i in range(len(name) - k + 1) if name[i:i + k] in text})


# ---- 1. display sites: render (renders.py / render_tools.py) ------------------------------------------------------------------------------------

@pytest.fixture
def render_world(tmp_path, monkeypatch, planted):
    from annzarro.server.agent import grants, render_tools, renders
    from annzarro.tests.server.agent_helpers import Page, make_world
    from annzarro.tests.server.test_agent_renders import Env
    app = make_world(tmp_path, auth=False)
    e = Env(app, Page(app))
    monkeypatch.setattr(renders, "clock", lambda: e.now)
    monkeypatch.setattr(grants, "clock", lambda: e.now)
    monkeypatch.setattr(render_tools, "resolve_set", lambda config, user, real, value: value)
    planted(LONG)
    with app.app_context():
        yield e, tmp_path


def _queue(e, tmp_path, titles):
    """A stored set of two plots with ``titles``, queued by an agent without Values: the render reply."""
    from annzarro.server.agent import render_tools
    from annzarro.tests.server.test_agent_renders import document
    doc = document("cell-plot-a", "cell-plot-b")
    for pid, title in zip(("cell-plot-a", "cell-plot-b"), titles):
        doc["view"]["layout"]["panelConfigs"][pid]["title"] = title
    ref = store_module.store_set(tmp_path / "data" / "a.zarr", doc)
    gid = e.agent()                                          # images ask, values off (Env.agent default)
    out = render_tools.render(e.app.config, e.user, None, e.grant(gid), {"dataset": "a.zarr", "set": ref, "reason": "To look."})
    assert "id" in out, f"precondition: the drawing is queued: {out}"
    return gid, out


def test_the_render_reply_keeps_a_stored_titles_cell_name_out(render_world):
    """Control: the render reply itself passes through the check's redaction (render_tools.py:84-86)."""
    e, tmp_path = render_world
    _, out = _queue(e, tmp_path, [f"Plots of {LONG}", "plain"])
    assert LONG not in json.dumps(out) and "<cell name>" in json.dumps(out)


@pytest.mark.parametrize("call", ["get_render", "cancel_render"])
def test_defect_a_follow_up_render_call_returns_the_stored_titles_cell_name(render_world, call):
    """render_tools.get_render (:137) and cancel_render (:195) return renders.shown(config, req): req["panels"] holds the titles as
    renders.plots_of wrote them from the STORED document (renders.py:313), and nothing redacts them. NEXT_AFTER_RENDER tells the agent to call
    get_render next, so the name comes back on the very next call."""
    from annzarro.server.agent import render_tools
    e, tmp_path = render_world
    gid, out = _queue(e, tmp_path, [f"Plots of {LONG}", "plain"])
    again = getattr(render_tools, call)(e.app.config, e.user, e.grant(gid), out["id"])
    assert LONG not in json.dumps(again), f"{call} returns the stored set's cell name to an agent without Values"


def test_defect_the_render_reply_cuts_a_title_before_it_is_redacted(render_world):
    """renders.plots_of cuts each title at 100 (label(title, 100), renders.py:313) before the reply's output-pass redaction: the cut name is no
    longer the name, so its first 8 characters stand (the round-8 major 1 class, at a site the input side does not cover)."""
    e, tmp_path = render_world
    _, out = _queue(e, tmp_path, ["plain", "x" * 90 + " " + LONG])
    assert _pieces(LONG, json.dumps(out), 5) == [], "the name's first characters stand before the ellipsis in the render reply"


# ---- 2. the input side: cuts, escaping, keys (expected to pass) ------------------------------------------------------------------------------

CUTS = (30, 40, 64, 100, 200, 400)


@pytest.mark.parametrize("cut", CUTS)
def test_a_name_cut_inside_a_wrong_typed_title_is_withheld(store, planted, cut):
    planted(LONG)
    for text in _texts(store, _doc(title=["x" * (cut - 6) + " " + LONG])):
        assert _pieces(LONG, text, 5) == []


@pytest.mark.parametrize("cut", CUTS)
def test_a_name_cut_inside_the_joined_gone_values_is_withheld(store, planted, cut):
    planted(LONG)
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": ["y" * (cut - 8), [LONG], LONG]}]}
    for text in _texts(store, doc):
        assert _pieces(LONG, text, 5) == []


@pytest.mark.parametrize("cut", CUTS)
def test_free_text_mode_a_text_cut_inside_a_wrong_typed_title_is_withheld(store, free, cut):
    for text in _texts(store, _doc(title=["x" * (cut - 6) + " " + LONG])):
        assert _pieces(LONG, text, 5) == []


def test_a_name_with_a_quote_a_backslash_a_control_and_an_astral_character_inside_a_list_is_withheld(store, planted):
    name = 'Q"0042\\PAT\u0007IENT12\U0001D4C1end'
    planted(name)
    for text in _texts(store, _doc(title=["x", name])):
        assert "PAT" not in text and "IENT12" not in text and "\U0001D4C1end" not in text


def test_a_name_as_a_dict_key_inside_a_value_is_withheld(store, planted):
    planted(LONG)
    for text in _texts(store, _doc(title={LONG: 1, "z": [LONG]})):
        assert _pieces(LONG, text, 5) == []


def test_free_text_mode_a_dict_key_inside_a_value_is_withheld(store, free):
    for text in _texts(store, _doc(title={LONG: 1})):
        assert _pieces(LONG, text, 5) == []


def test_a_numeric_looking_name_is_withheld(store, planted):
    planted("12345678")
    for text in _texts(store, _doc(title=["12345678", 5])):
        assert "12345678" not in text


def test_placeholder_text_in_the_document_puts_back_no_held_value(store, planted):
    """keeping_structure holds fields as "\\x00N\\x00": a document string of that form is cleaned (label: a space; escaped: \\u0000) first."""
    planted(LONG)
    doc = _doc(title=["\x000\x00", "\x001\x00"])
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": ["\x000\x00", LONG]}]}
    answer, checked = _both(store, doc)
    held = [json.dumps(answer.get(k), sort_keys=True) for k in STRUCTURE_TOP]
    values = answer["view"]["subset"]["where"][0]["values"]
    assert all(isinstance(v, str) and json.dumps(v) not in held for v in values), values
    assert "\x00" not in json.dumps(answer, ensure_ascii=False) and "\x00" not in json.dumps(checked, ensure_ascii=False)


# ---- 3. structure by position ----------------------------------------------------------------------------------------------------------------------

def test_defect_a_cell_named_like_an_obs_column_rewrites_the_column_where_it_is_structure(store, planted):
    """A cell named exactly like the listed obs column ``levels70``: the node's source.key keeps it (answer.py:70, structure), but the same
    column is rewritten in view.subset.where[].col, in the table column's aspect ``column:levels70`` (answer.py:69: an aspect with ':' is not
    structure) and in the element ids, the graph and the order. The answer contradicts itself (source.key ``levels70`` under the element
    ``cell-table-a#column:<cell name>``), which tells the agent that ``levels70`` is a cell name, and the condition no longer names its column."""
    planted("levels70")
    cfg = {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(color={"type": "obs", "key": "levels70"})},
           "cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "levels70"}], "searchBuilderEnabled": True}}
    doc = cm.panel_set("p", cfg, subset={"where": [{"col": "levels70", "op": "in", "values": ["level_03"]}]})
    answer, _ = _both(store, doc)
    assert answer["nodes"]["cell-plot-1#color"]["source"]["key"] == "levels70", "control: the source key is kept as structure"
    assert answer["view"]["subset"]["where"][0]["col"] == "levels70", "the subset condition's column is rewritten"
    assert "cell-table-a#column:levels70" in answer["nodes"], sorted(answer["nodes"])


def test_defect_a_cell_named_like_a_word_of_a_rule_rewrites_the_rules_text(store, planted):
    """``rules`` is copied from the registry (answer.py:647-648) but is not held by keeping_structure (STRUCTURE_TOP, answer.py:60): the output
    pass scans its ``math`` text (over 200 characters, so not a protected word) and a cell named ``colour`` that the document holds rewrites it."""
    planted("colour")
    answer, _ = _both(store, _doc(title="colour"))
    assert "<cell name>" not in json.dumps(answer["rules"]), [r for r, v in answer["rules"].items() if "<cell name>" in json.dumps(v)]


def test_defect_a_cell_name_inside_an_aspect_word_rewrites_the_element_ids(store, planted):
    """A cell named ``core`` (4 characters, so matched inside any string) that the document holds: the element ``gene-signature-a#score`` is
    written ``gene-signature-a#s<cell name>``; the aspect part of an element id is what the code writes, not the document."""
    planted("core")
    case = next(c for c in cm.CASES if c["name"] == "signature_score")
    doc = json.loads(json.dumps(case["document"]))
    first = next(iter(doc["view"]["layout"]["panelConfigs"].values()))
    first["title"] = "core"
    answer, _ = _both(store, doc)
    bad = [n for n in answer["nodes"] if "#s<cell name>" in n]
    assert bad == [], bad


def test_defect_a_short_cell_name_stands_in_a_findings_path_while_its_value_is_redacted(store, planted):
    """clean(path) (check.py:226) redacts the whole JSON pointer; a name under SUBSTRING_MIN (4) characters matches whole strings only, so the
    key ``B12`` stands in the path ``/view/layout/panelConfigs/cell-plot-1/B12`` while the same finding's ``value`` is ``<cell name>``: the
    name in clear, and the pair says it is a cell name."""
    planted("B12")
    answer, checked = _both(store, cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), "B12": 1}}))
    for out in (answer, checked):
        found = [f for f in out["findings"] if f.get("code") == "unknown_key"]
        assert found and found[0]["value"] == "<cell name>", "control: the value is redacted"
        assert "B12" not in found[0]["path"], found[0]["path"]


def test_integer_cell_names_keep_the_embedding_columns(store, planted):
    planted(*[str(i) for i in range(9000)])
    answer, _ = _both(store, _doc())
    assert answer["nodes"]["cell-plot-1#x"]["source"]["column"] == "0" and answer["nodes"]["cell-plot-1#y"]["source"]["column"] == "1"


def test_defect_integer_cell_names_rewrite_a_four_digit_embedding_column(store, planted):
    """_DIMENSION is 1 to 3 digits (answer.py:61): with cells named 0..n-1, the column ``1000`` of an embedding is written ``<cell name>``."""
    planted(*[str(i) for i in range(9000)])
    answer, _ = _both(store, _doc(z={"type": "obsm", "key": "X_umap", "column": "1000"}))
    assert answer["nodes"]["cell-plot-1#z"]["source"]["column"] == "1000"


@pytest.mark.parametrize("name", ["1", "cell", "plot", "x", "umap", "1.0", annzarro.__version__, "0.10.0", "annzarro.plot-spec"])
def test_a_cell_named_like_a_held_field_does_not_rewrite_it(store, planted, name):
    planted(name)
    answer, _ = _both(store, _doc(title=[name, "t"]))
    ref = store_module.store_set(store, _doc(title=[name, "t"]))
    full = plot_spec(store, ref, values=True, numbers=False)
    for key in ("spec", "version", "annzarro", "document_sha256"):
        assert answer[key] == full[key], key
    assert answer["nodes"]["cell-plot-1#x"]["source"] == full["nodes"]["cell-plot-1#x"]["source"]


def test_numeric_names_in_a_subset_do_not_rewrite_the_document_sha256(store, planted):
    names = [str(i) for i in range(1000, 10000)]
    planted(*names)
    for i in range(60):
        doc = _doc(title=f"t{i}")
        doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": names[:50]}]}
        ref = store_module.store_set(store, doc)
        full = plot_spec(store, ref, values=True, numbers=False)["document_sha256"]
        if any(full[j:j + 4] in names[:50] for j in range(len(full) - 3)):
            break
    else:
        pytest.skip("no title gave a sha256 holding one of the names")
    assert plot_spec(store, ref, values=False, numbers=False)["document_sha256"] == full
