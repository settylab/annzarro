"""Without Values no cell name stands in any answer for the documents of the docs (the corpus of ``test_spec_reads_every_key``), each stored in the
dataset first: only a stored set is redacted (ruling J4b-r2). A document the store refuses to hold is left out and counted."""
import json
import logging
import re

import pytest

from annzarro.agent.plotspec.answer import plot_spec
from annzarro.agent.check import DatasetFacts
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


def _stored(store, document):
    """``dataset:<name>`` of ``document`` written into the store, or None when the store refuses it."""
    try:
        return store_module.store_set(store, document)
    except Exception:
        return None


def test_no_obs_name_stands_in_any_answer_without_values(store):
    """The names are the dataset's (read, value-based): a name of the store stands in no answer. The barcodes the documents carry are not
    names of this store, so they are not looked for here (the next test withholds them as free text)."""
    documents = corpus()
    assert len(documents) >= MIN_DOCUMENTS
    leaks, kept = {}, 0
    for name, document in documents:
        ref = _stored(store, document)
        if ref is None:
            continue
        kept += 1
        text = json.dumps(plot_spec(store, ref, values=False), ensure_ascii=False)
        found = sorted(set(STORE_NAME.findall(text)))
        if found:
            leaks[name] = found[:3]
    assert leaks == {}
    assert kept >= MIN_DOCUMENTS, f"only {kept} documents could be stored"


def test_no_free_text_stands_in_any_answer_when_the_cell_names_cannot_be_read(store, monkeypatch):
    """The fallback (names over the cap or unreadable): the barcodes the documents carry, and every name of the store, are in no answer."""
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: None)
    leaks, with_barcode, kept = {}, 0, 0
    documents = corpus()
    for name, document in documents:
        ref = _stored(store, document)
        if ref is None:
            continue
        kept += 1
        raw = set(BARCODE.findall(json.dumps(document)))
        with_barcode += bool(raw)
        answer = plot_spec(store, ref, values=False)
        text = json.dumps(answer, ensure_ascii=False)
        found = sorted(raw & set(BARCODE.findall(text)) | set(STORE_NAME.findall(text)))
        if found:
            leaks[name] = found[:3]
    assert leaks == {}
    assert with_barcode >= 1, "the corpus holds a document that names a cell, or this test checks nothing"
    assert kept >= max(MIN_DOCUMENTS, 0.8 * len(documents)), f"only {kept} of {len(documents)} documents could be stored"
