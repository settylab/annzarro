"""Without Values no cell name stands in any answer for the documents of the docs (the corpus of ``test_spec_reads_every_key``)."""
import json
import logging
import re

import pytest

from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.plotspec.redact import cell_names
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_spec_reads_every_key import MIN_DOCUMENTS, corpus

BARCODE = re.compile(r"[ACGT]{12,}-\d+")                 # the names the documents carry: 10x barcodes
STORE_NAME = re.compile(r"cell_\d{4}")                   # the names of the test store


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("redactcorpus") / "plot.zarr")


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


def test_no_obs_name_stands_in_any_answer_without_values(store):
    documents = corpus()
    assert len(documents) >= MIN_DOCUMENTS
    leaks, with_names = {}, 0
    for name, document in documents:
        held = cell_names(document)
        with_names += bool(held)
        text = json.dumps(plot_spec(store, document, values=False), ensure_ascii=False)
        found = sorted({m for m in BARCODE.findall(text) + STORE_NAME.findall(text)} | {n for n in held if len(n) >= 8 and n in text})
        if found:
            leaks[name] = found[:3]
    assert leaks == {}
    assert with_names >= 1, "the corpus holds a document that names a cell, or this test checks nothing"


def test_the_corpus_documents_that_name_cells_are_the_ones_that_held_a_barcode():
    """Control: the barcode pattern finds names in the documents themselves, and the name set holds each of them."""
    held = {}
    for name, document in corpus():
        raw = set(BARCODE.findall(json.dumps(document)))
        if raw:
            held[name] = raw - {m for n in cell_names(document) for m in BARCODE.findall(n)}
    assert held, "no document of the corpus carries a barcode: the control is empty"
    assert {k: v for k, v in held.items() if v} == {}
