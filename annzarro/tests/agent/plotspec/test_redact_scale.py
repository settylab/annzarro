"""Redaction without Values at the most names the check reads (``check.NAMES_CAP``, 3,000,000): the cost is the stored document's, not the set's.
The names are synthetic and injected where the check reads them (``DatasetFacts.names``); the zarr store stays the small test store.
The numbers are printed (seconds, MB) so a run's log carries them."""
import json
import logging
import time
import tracemalloc
import warnings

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
    message = (f"redact-scale: {N_NAMES:,} names, {len({len(n) for n in big})} distinct lengths: redaction {cold:.2f} s cold, "
               f"{timer.seconds:.2f} s warm (traced run); peak added memory of one plot_spec {megabytes:.1f} MB (tracemalloc, names already held)")
    with capsys.disabled():
        print("\n" + message)
    warnings.warn(message, stacklevel=1)                                          # the warnings summary reaches the log of a run with workers
    assert cold < SECONDS_BOUND, f"the redaction took {cold:.2f} s"
    assert megabytes < MEGABYTES_BOUND, f"one plot_spec added {megabytes:.1f} MB at its peak"


# ------------------------------------------------------------------------------------------------ many distinct lengths

MANY_NAMES = 1_000_000                              # chosen
MANY_LENGTHS = 300                                  # chosen: names of 5 to 304 characters
DOCUMENT_CHARS = 64 * 1024                          # chosen: the size of a document the tools take
ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"


def test_a_64_kilobyte_document_is_scanned_for_a_million_names_of_three_hundred_lengths_in_under_two_seconds():
    import random
    rng = random.Random(20261217)                   # chosen
    names = set()
    while len(names) < MANY_NAMES:
        names.add("".join(rng.choices(ALPHABET, k=5 + len(names) % MANY_LENGTHS)))
    assert len({len(n) for n in names}) == MANY_LENGTHS
    planted = [sorted(names, key=len)[i] for i in (7, 400_000, 999_000)]
    text = "".join(rng.choices(ALPHABET + "  ", k=DOCUMENT_CHARS))
    text = text[:1000] + planted[0] + text[1000:30000] + planted[1] + text[30000:60000] + planted[2] + text[60000:]
    start = time.perf_counter()
    hits = redact_module.find_names([text], names)
    seconds = time.perf_counter() - start
    warnings.warn(f"redact-scale: {MANY_NAMES:,} names of {MANY_LENGTHS} lengths, a {len(text) // 1024} KB document: {seconds:.2f} s (index built included)",
                  stacklevel=1)
    assert set(planted) <= hits, "a planted name was not found"
    assert seconds < SECONDS_BOUND, f"the scan took {seconds:.2f} s"


def _naive(s, names, lengths):
    """Every leftmost-longest match, trying every length at every position (what the scan did before the index)."""
    out, i = [], 0
    while i < len(s):
        for size in lengths:
            if i + size <= len(s) and s[i:i + size] in names:
                out.append((i, i + size))
                i += size
                break
        else:
            i += 1
    return out


def _random_case(rng, alphabet, lengths_wanted):
    names = {"".join(rng.choices(alphabet, k=rng.choice(lengths_wanted))) for _ in range(rng.randint(5, 60))}
    pieces = [rng.choice(sorted(names)) if rng.random() < 0.3 else "".join(rng.choices(alphabet + " ", k=rng.randint(0, 6))) for _ in range(rng.randint(1, 30))]
    return names, "".join(pieces)


def test_the_scan_with_the_index_finds_what_the_scan_of_every_length_finds(monkeypatch):
    import random
    monkeypatch.setattr(redact_module, "PREFIX_INDEX_LENGTHS", 8)         # chosen: the index of heads is used from twelve lengths on, which a small fuzz reaches
    rng = random.Random(5)                          # chosen
    many = list(range(4, 16))                       # twelve lengths: past PREFIX_INDEX_LENGTHS, so the index of heads is used
    used = 0
    for _ in range(400):                            # chosen
        names, text = _random_case(rng, "ab_", many)                # chosen: a small alphabet, so heads repeat and names overlap
        index = redact_module.LengthIndex(names)
        used += index.heads is not None
        assert list(redact_module.scan(text, names, index)) == _naive(text, names, index.lengths), (sorted(names), text)
    assert used > 100, "the fuzz has to reach the indexed path"


def test_the_equivalence_test_sees_a_head_left_out_of_the_index(monkeypatch):
    """Control: an index that forgets the head of a name must make the scan miss it, and the comparison above must notice."""
    monkeypatch.setattr(redact_module, "PREFIX_INDEX_LENGTHS", 8)
    names = {"ijklmnopqrstuvwxyz"[:k] for k in range(4, 16)}              # twelve lengths, one head
    index = redact_module.LengthIndex(names)
    slot = hash("ijkl") & redact_module._HEAD_MASK
    assert sum(index.heads) == 1 and index.heads[slot] == 1
    text = "xxijklmnopqrstuvwxx"
    assert list(redact_module.scan(text, names, index)) == _naive(text, names, index.lengths) != []
    index.heads[slot] = 0
    assert list(redact_module.scan(text, names, index)) != _naive(text, names, index.lengths)


def test_the_head_filter_has_a_fixed_size_and_a_collision_changes_no_match(monkeypatch):
    """The filter is 2**24 bytes whatever the heads; with the mask cut to 4 bits nearly every head collides, and the matches are still those of
    trying every length at every position (a collision only costs a try)."""
    import random
    monkeypatch.setattr(redact_module, "PREFIX_INDEX_LENGTHS", 8)
    assert len(redact_module.LengthIndex({"x" * k for k in range(4, 16)}).heads) == 2 ** 24
    monkeypatch.setattr(redact_module, "_HEAD_MASK", 15)                  # chosen: 16 slots
    rng = random.Random(11)                         # chosen
    for _ in range(200):                            # chosen
        names, text = _random_case(rng, "abcdefg_", list(range(4, 16)))
        index = redact_module.LengthIndex(names)
        assert index.heads is None or (len(index.heads) == 2 ** 24 and sum(index.heads) <= 16)
        assert list(redact_module.scan(text, names, index)) == _naive(text, names, index.lengths), (sorted(names), text)
