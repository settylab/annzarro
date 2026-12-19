"""Review probes, rounds 6 and 7 (local only): cell names without Values (ruling J4b)."""
import json
import re
import logging

import pytest

from annzarro.agent.check import DatasetFacts, check_panel_set
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

# The cut-prefix and fragment probes of this file asked for redaction of a document the caller passes; per ruling J4b-r2 (a) a passed document is not
# redacted, so each is replaced by a stored-set test of the same assertion in test_redact_stored.py.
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
