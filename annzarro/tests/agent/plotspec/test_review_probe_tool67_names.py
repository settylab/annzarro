"""Review probes, rounds 6 and 7 (local only): cell names without Values (ruling J4b)."""
import json
import re
import logging

import pytest

from annzarro.agent.check import DatasetFacts, check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

REAL = "cell_0042"                                   # a name of the test store
LONG = "SAMPLE03_PATIENT12_AAACCTGAGAAACCAT-1"      # a merged-dataset style name, longer than 30 characters
CONCAT = [f"AAACCTGAGAAAC{t}-1-0" for t in ("CAT", "CGC", "CTA", "GAG", "GCC", "GTG")]   # the scanpy concat form, 20 characters


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.WARNING)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("probe67") / "plot.zarr")


@pytest.fixture
def more_names(monkeypatch):
    real = DatasetFacts.names

    def names(self, entity):
        found = real(self, entity)
        return None if found is None or entity != "cells" else set(found) | {LONG, *CONCAT}
    monkeypatch.setattr(DatasetFacts, "names", names)


def _doc(**more):
    return cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), **more}})


def _texts(store, doc):
    return (json.dumps(plot_spec(store, doc, values=False), ensure_ascii=False),
            json.dumps(check_panel_set(store, doc, values=False).as_dict(), ensure_ascii=False))


def test_a_cell_name_cut_at_thirty_in_a_subset_value_leaves_no_prefix(store, more_names):
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": [LONG]}]}
    answer, checked = _texts(store, doc)
    assert LONG[:20] not in checked, "check: the name's first 29 characters stand in subset_values_not_in_dataset"
    assert LONG[:20] not in answer, "plot_spec: the name's first 29 characters stand in subset_values_not_in_dataset"


def test_cell_names_joined_and_cut_at_the_value_limit_leave_no_prefix(store, more_names):
    doc = _doc()
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": CONCAT}]}
    answer, checked = _texts(store, doc)
    for text in (checked, answer):
        assert "AAACCTGAGAA" not in text, "a name cut at the 100-character limit of a finding's value stands as its prefix"


def test_a_cell_name_cut_at_the_value_limit_of_a_wrong_typed_value_leaves_no_prefix(store, more_names):
    answer, checked = _texts(store, _doc(title=["x" * 80 + " " + LONG]))
    assert LONG[:15] not in checked and LONG[:15] not in answer


@pytest.mark.parametrize("where", ["title", "subset"])
def test_without_values_the_answer_does_not_tell_a_cell_name_from_other_text(store, where):
    """Q15 (a) and J4b: no membership answer. An agent passes the document itself, so what comes back must not depend on whether a string
    it wrote is a cell name of the dataset."""
    def ask(guess):
        doc = _doc(title=guess) if where == "title" else _doc()
        if where == "subset":
            doc["view"]["subset"] = {"where": [{"col": "_index", "op": "in", "values": [guess]}]}
        answer, checked = _texts(store, doc)
        strip = lambda text: re.sub(r"\"document_sha256\": \"[0-9a-f]+\"", "", text).replace(guess, "GUESS")   # the hash of the document differs by design
        return strip(answer), strip(checked)
    assert ask(REAL) == ask("cell_9999"), "the label <cell name> answers whether a guessed name is a cell of the dataset"


@pytest.mark.parametrize("where", ["searchText", "index_contains"])
def test_a_fragment_of_a_cell_name_typed_to_find_cells_is_withheld(store, more_names, where):
    """Round 5 withheld a search box and a condition on the cell names by position; the value rule of round 7 sees only whole names, so the
    part of a name a user typed to find cells (here the sample and patient part) is repeated."""
    fragment = "SAMPLE03_PATIENT12"
    if where == "searchText":
        doc = cm.panel_set("p", {"cell-table-a": {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchText": fragment}})
    else:
        doc = _doc()
        doc["view"]["subset"] = {"where": [{"col": "_index", "op": "contains", "value": fragment}]}
    answer, checked = _texts(store, doc)
    assert fragment not in answer and fragment not in checked
