"""Review probes, round 8, area B (local only): structure kept (J4b-r2 (c)) and cut prefixes, stored sets without Values. Synthetic names only.
Each test fails on its defect assertion at bed56333c."""
import json
import logging

import pytest

from annzarro.agent.check import DatasetFacts, check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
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
    return store_module.make_store(tmp_path_factory.mktemp("probe8b") / "plot.zarr")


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


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


def _texts(store, document):
    ref = store_module.store_set(store, document)
    return (json.dumps(plot_spec(store, ref, values=False), ensure_ascii=False),
            json.dumps(check_panel_set(store, ref, values=False).as_dict(), ensure_ascii=False))


def _pieces(name, text, k=6):
    """The fuzz-like detector: every substring of ``k`` characters or more of ``name`` that stands in ``text``."""
    return sorted({name[i:i + k] for i in range(len(name) - k + 1) if name[i:i + k] in text})


def test_a_name_inside_a_list_value_cut_at_thirty_in_the_middle_of_a_join_is_withheld(store, planted):
    """check.py:1029 cleans each gone value at 30; a list value is JSON-encoded first (check.py:200), so the name is cut at 27 characters
    after '["', and a later value puts the cut in the MIDDLE of the joined text: neither a table form (cut_forms has the 29-character cut)
    nor _trim_cut (end of string only) sees it."""
    planted(LONG)
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": [[LONG], "zz"]}]}
    for text in _texts(store, doc):
        assert _pieces(LONG, text) == [], LONG[:27] + " stands in the answer"


def test_a_name_cut_below_min_prefix_at_the_end_of_a_wrong_typed_value_is_withheld(store, planted):
    """clean() at 100 (check.py:225): the cut leaves the first 7 characters of the name before the ellipsis; MIN_PREFIX (8) keeps them."""
    planted(LONG)
    for text in _texts(store, _doc(title=["x" * 89 + " " + LONG])):
        assert _pieces(LONG, text) == [], "the name's first 7 characters stand before the ellipsis"


def test_a_short_sample_prefix_cut_at_the_end_of_a_join_is_withheld(store, planted):
    """The joined gone values cut at 100: the fifth 22-character name keeps 3 characters, its sample part (P12)."""
    gone = [f"Q{i}_AAACCTGAGAAACCAT-1" for i in range(10, 14)] + ["P12_AAACCTGAGAAACCAT-1"]
    planted(*gone)
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": gone}]}
    _, checked = _texts(store, doc)
    assert "P12…" not in checked, "the last name's sample part stands before the ellipsis"


def test_a_name_with_a_quote_in_a_wrong_typed_value_is_withheld(store, planted):
    """clean() JSON-encodes a list: a quote in the name is written as \\", so the name's text is no longer in the answer as a whole."""
    name = 'cell"0042_PATIENT12'
    planted(name)
    for text in _texts(store, _doc(title=["x", name])):
        assert _pieces(name, text) == [], "the name after its quote stands in the answer"


@pytest.mark.parametrize("where", ["subset_value", "index_typed_to_find"])
def test_a_cell_name_shaped_like_a_rule_id_is_withheld(store, planted, where):
    """is_protected (redact.py:427) protects ANY text matching [a-z_.]+@\\d+, not only the rule ids the registry has."""
    name = "donor_twelve@42"
    planted(name)
    doc = _doc()
    col = "population" if where == "subset_value" else "_index"
    doc["view"]["subset"] = {"where": [{"col": col, "op": "in", "values": [name, "cell_0042"]}]}
    answer, checked = _texts(store, doc)
    assert name not in answer and name not in checked, "a cell name shaped like a rule id stands in clear"


def test_integer_cell_names_do_not_rewrite_the_embedding_columns(store, planted):
    """A dataset whose cells are named 0..n-1 (the pandas default index): the document's obsm columns "0" and "1" are cell names, so the
    answer's x and y source columns become <cell name>: the answer no longer says which columns are plotted."""
    planted(*[str(i) for i in range(9000)])
    ref = store_module.store_set(store, _doc())
    redacted = plot_spec(store, ref, values=False)["nodes"]
    columns = {n: (v.get("source") or {}).get("column") for n, v in redacted.items() if isinstance(v, dict) and isinstance(v.get("source"), dict)}
    assert columns.get("cell-plot-1#x") == "0" and columns.get("cell-plot-1#y") == "1", columns


def test_numeric_cell_names_do_not_rewrite_the_document_sha256(store, planted):
    """Names "1000".."1999" in an _index condition: the 4-digit run 1782 of the document's sha256 is rewritten."""
    names = [str(i) for i in range(1000, 2000)]
    planted(*names)
    doc = _doc(title="t0")
    doc["view"]["subset"] = {"where": [{"col": "_index", "op": "in", "values": names}]}
    ref = store_module.store_set(store, doc)
    full = plot_spec(store, ref, values=True)["document_sha256"]
    assert "1782" in full, "precondition: the sha256 holds a 4-digit run of the names"
    assert plot_spec(store, ref, values=False)["document_sha256"] == full


@pytest.mark.parametrize("key", ["zq_count", "tile_count"])
def test_the_structure_guard_sees_a_new_answer_key(store, monkeypatch, key):
    """Mutation: the answer gains a key that is_protected does not know. ``zq_count`` is the control (the guard fails). ``tile_count`` holds
    'tile', a string every document holds, and the guard skips any key holding a document string of 3 characters or more."""
    from annzarro.tests.agent.plotspec import test_redact_structure as guard
    real = guard.plot_spec
    monkeypatch.setattr(guard, "plot_spec", lambda *a, **k: {**real(*a, **k), key: 1})
    monkeypatch.setattr(guard, "_documents", lambda: [(c["name"], c["document"]) for c in cm.CASES[:3]])
    monkeypatch.setattr(guard, "MIN_DOCUMENTS", 1)
    with pytest.raises(pytest.fail.Exception):
        guard.test_the_protected_words_cover_every_word_the_answers_write(store)


def test_free_text_mode_a_text_inside_a_list_value_cut_at_thirty_mid_join_is_withheld(store, monkeypatch):
    """The fallback (names unreadable): the same JSON-then-30 cut in the middle of the joined gone values."""
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": [[LONG], "zz"]}]}
    for text in _texts(store, doc):
        assert _pieces(LONG, text) == [], "a 27-character cut of the free text stands in the answer"
