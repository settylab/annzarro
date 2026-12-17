"""Without Values no cell name of the dataset stands in any answer for the documents of the docs (the corpus of ``test_spec_reads_every_key``).
The names come from the dataset (``DatasetFacts.names("cells")``), not from the document; the barcodes the documents themselves carry are not the
store's names, so only the store's own are looked for."""
import json
import logging
import re

import pytest

from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec.test_spec_reads_every_key import MIN_DOCUMENTS, corpus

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
    leaks = {}
    for name, document in documents:
        found = sorted(set(STORE_NAME.findall(json.dumps(plot_spec(store, document, values=False), ensure_ascii=False))))
        if found:
            leaks[name] = found[:3]
    assert leaks == {}
