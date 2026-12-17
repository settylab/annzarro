"""Redaction without Values at the most names the check reads (``check.NAMES_CAP``, 3,000,000): the cost is the stored document's, not the set's.
The names are synthetic and injected where the check reads them (``DatasetFacts.names``); the zarr store stays the small test store.
The numbers are printed (seconds, MB) so a run's log carries them."""
import json
import logging
import time
import tracemalloc

import pytest

from annzarro.agent import check as check_module
from annzarro.agent.check import DatasetFacts
from annzarro.agent.plotspec import redact as redact_module
from annzarro.agent.plotspec.answer import plot_spec
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as store_module

N_NAMES = check_module.NAMES_CAP                    # 3,000,000
BARCODE_BASES = "ACGT"
BARCODE_LENGTH = 16                                 # chosen: a 10x-style barcode, then "-1"
OTHER_LENGTHS = range(5, 65)                        # chosen: lengths of the "few thousand" names that are not barcodes
OTHER_PER_LENGTH = 50                               # chosen: 60 lengths x 50 names = 3,000 other names
SECONDS_BOUND = 2.0                                 # the brief's bound for the redaction itself
MEGABYTES_BOUND = 600                               # the brief's bound for the memory it adds


def _barcode(i: int) -> str:
    digits = []
    for _ in range(BARCODE_LENGTH):
        i, r = divmod(i, 4)
        digits.append(BARCODE_BASES[r])
    return "".join(digits) + "-1"


def synthetic_names(n: int = N_NAMES) -> set:
    """``n`` names: barcode-like of one length (18 characters), and 3,000 of other lengths (chosen mix)."""
    others = {f"o{k}_{j}".ljust(k, "x") for k in OTHER_LENGTHS for j in range(OTHER_PER_LENGTH)}      # k characters each (k >= 5)
    names = {_barcode(i) for i in range(n - len(others))}
    names |= others
    return names


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def big():
    names = synthetic_names()
    assert len(names) == N_NAMES and len({len(n) for n in names}) > 3     # barcode-like plus a few thousand of other lengths
    return names


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return store_module.make_store(tmp_path_factory.mktemp("scale") / "plot.zarr")


def _doc(planted):
    doc = cm.panel_set("p", {"cell-plot-1": {"id": "cell-plot-1", **cm.umap(), "title": [planted[0]]}})
    doc["view"]["subset"] = {"where": [{"col": "population", "op": "in", "values": [planted[1]]}]}
    return doc


class Timer:
    """The seconds spent in the scan of the stored document and in the redaction (the work between the names in hand and the redacted answer)."""

    def __init__(self, monkeypatch):
        self.seconds = 0.0
        scan = redact_module.stored_table
        monkeypatch.setattr(redact_module, "stored_table", self._timed(scan))
        if hasattr(redact_module, "redactor"):                                   # one redactor for the call, applied to each tree
            make = redact_module.redactor
            monkeypatch.setattr(redact_module, "redactor", lambda *a, **k: self._timed(make(*a, **k)))
        else:                                                                    # earlier code: ``redact`` for each tree
            monkeypatch.setattr(redact_module, "redact", self._timed(redact_module.redact))

    def _timed(self, function):
        def run(*args, **kwargs):
            start = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                self.seconds += time.perf_counter() - start
        return run


def test_one_plot_spec_without_values_at_three_million_names_costs_seconds_and_megabytes_of_the_document(big, store, monkeypatch, capsys):
    real = DatasetFacts.names
    monkeypatch.setattr(DatasetFacts, "names", lambda self, entity: big if entity == "cells" else real(self, entity))
    planted = (_barcode(1_234_567), next(n for n in sorted(big, key=len) if len(n) == 40))
    ref = store_module.store_set(store, _doc(planted))
    timer = Timer(monkeypatch)
    answer = plot_spec(store, ref, values=False)                                  # cold: the lengths of the set are found here
    cold = timer.seconds
    text = json.dumps(answer, ensure_ascii=False)
    assert all(p not in text for p in planted), "a name of the set stands in the answer"
    assert "<cell name>" in text
    timer.seconds = 0.0
    tracemalloc.start()
    try:
        plot_spec(store, ref, values=False)                                       # warm: the set and its lengths are held by the test and the cache
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    megabytes = peak / 2 ** 20
    with capsys.disabled():
        print(f"\nredact-scale: {N_NAMES:,} names, {len({len(n) for n in big})} distinct lengths: redaction {cold:.2f} s cold, "
              f"{timer.seconds:.2f} s warm (traced run); peak added memory of one plot_spec {megabytes:.1f} MB (tracemalloc, names already held)")
    assert cold < SECONDS_BOUND, f"the redaction took {cold:.2f} s"
    assert megabytes < MEGABYTES_BOUND, f"one plot_spec added {megabytes:.1f} MB at its peak"
