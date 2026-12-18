"""The detection rate of a sparse store comes from the moments file: one pass over the values gives the moments a
z-score of a group needs and the counts a control-adjusted score bins its genes by (core/moments_cache.py)."""
import os
import time

import numpy as np
import pytest

from annzarro.core import gene_score as gs
from annzarro.core import get_reader
from annzarro.core import moments_cache as mc
from annzarro.tests.core.gene_score_store import make_store, wide_matrix, wide_names

RECIPE = {"genes": [wide_names()[i] for i in (5, 40, 300, 700)], "method": "control_adjusted", "seed": 1}


def age(path, seconds=60):
    """Every file of the store last written ``seconds`` ago: past the racy window the cache waits out."""
    then = time.time() - seconds
    for folder, _, names in os.walk(path):
        for name in names:
            os.utime(os.path.join(folder, name), (then, then))


def score(path):
    reader = get_reader(path)
    p = gs.plan(reader, path, gs.parse_recipe(RECIPE))
    out = None
    for kind, payload in gs.compute(p):
        if kind == "result":
            out = payload
    return p, out


def kept(path):
    return mc.detection_kept(get_reader(path), path, "X")


def build(path):
    """The moments pass of a z-score of a group (what builds the file on a row-ordered store)."""
    with mc.open_layer(get_reader(path), path, "X") as layer:
        mc.drain(mc.ensure(layer))


def prime(path):
    """A score, then the moments pass if the score did not leave the file (a row-ordered store counts directly)."""
    score(path)
    if kept(path) is None:
        build(path)


@pytest.fixture(params=["csc", "csr"])
def layout(request):
    return request.param


@pytest.fixture
def store(tmp_path, layout):
    path = make_store(tmp_path / "s.zarr", wide_matrix(), layout, var_names=wide_names(), stored_zeros=0.3)
    age(path)
    return path


def test_a_column_ordered_store_keeps_its_detection_from_the_first_score(tmp_path):
    path = make_store(tmp_path / "c.zarr", wide_matrix(), "csc", var_names=wide_names(), stored_zeros=0.3)
    age(path)
    first, a = score(path)
    assert first.controls is None and first.stat_entries > 0
    second, b = score(path)
    assert second.controls is not None and second.stat_entries == 0 and second.entries < first.entries
    assert list(a.controls) == list(b.controls)
    np.testing.assert_array_equal(a.values, b.values)


def test_a_row_ordered_store_counts_directly_and_leaves_the_moments_pass_to_those_who_need_moments(tmp_path):
    path = make_store(tmp_path / "r.zarr", wide_matrix(), "csr", var_names=wide_names(), stored_zeros=0.3)
    age(path)
    reads = []
    mc._on_block_read = reads.append
    try:
        first, a = score(path)
        assert not reads, "a first score built the moments file"
        assert kept(path) is None and score(path)[0].controls is None
        build(path)                                       # a z-score of a group
        assert reads
        second, b = score(path)
        assert second.controls is not None and second.stat_entries == 0
        assert list(a.controls) == list(b.controls)
        np.testing.assert_array_equal(a.values, b.values)
    finally:
        mc._on_block_read = None


def test_the_kept_figures_are_the_non_zero_rate(store):
    prime(store)
    np.testing.assert_allclose(kept(store), (wide_matrix() != 0).mean(axis=0), rtol=0, atol=1e-12)


def test_nan_is_left_out_and_infinity_is_detected(tmp_path):
    x = wide_matrix().astype(np.float32)
    x[:50, 3] = np.nan
    x[:, 4] = np.nan
    x[7, 5] = np.inf
    x[8, 6] = -np.inf
    for layout in ("csc", "csr"):
        path = make_store(tmp_path / f"{layout}.zarr", x, layout, var_names=wide_names(), stored_zeros=0.2)
        age(path)
        prime(path)
        got = kept(path)
        has = ~np.isnan(x)
        with np.errstate(invalid="ignore", divide="ignore"):
            want = np.where(has.any(axis=0), (has & (x != 0)).sum(axis=0) / np.maximum(has.sum(axis=0), 1), np.nan)
        np.testing.assert_allclose(got, want, rtol=0, atol=1e-12, equal_nan=True)
        assert np.isnan(got[4]) and got[5] > 0 and got[6] > 0


def test_a_changed_chunk_makes_the_kept_figures_unused(store):
    prime(store)
    assert kept(store) is not None
    chunk = next(os.path.join(d, f) for d, _, fs in os.walk(os.path.join(store, "X", "data")) for f in fs if not f.startswith("."))
    os.utime(chunk, (time.time() - 30, time.time() - 30))
    assert kept(store) is None
    plan, _ = score(store)
    assert plan.controls is None


def test_a_store_written_a_moment_ago_is_counted_but_not_kept(tmp_path):
    path = make_store(tmp_path / "fresh.zarr", wide_matrix(), "csc", var_names=wide_names())
    _, result = score(path)
    assert result.values is not None and result.controls
    assert kept(path) is None


def test_a_stopped_pass_keeps_nothing(tmp_path):
    path = make_store(tmp_path / "c.zarr", wide_matrix(), "csc", var_names=wide_names())
    age(path)
    reader = get_reader(path)
    with pytest.raises(gs.ScoreCancelled):
        mc.detection_counted(reader, path, "X", lambda: None, should_stop=lambda: True)
    assert mc.detection_kept(reader, path, "X") is None


def test_a_failure_in_the_cache_is_a_miss_not_an_error(store, monkeypatch):
    monkeypatch.setattr(mc, "open_layer", lambda *a, **k: (_ for _ in ()).throw(OSError("no listing")))
    plan, result = score(store)
    assert result.values is not None and plan.controls is None


def test_the_admin_cache_reset_removes_the_kept_figures(store):
    prime(store)
    mc.clear(store)
    assert kept(store) is None


def test_one_pass_serves_both_the_moments_and_the_detection(store):
    """A z-score of a group builds the file; the control-adjusted score after it reads no value to bin, and the other way."""
    reads = []
    mc._on_block_read = reads.append
    try:
        with mc.open_layer(get_reader(store), store, "X") as layer:
            mc.drain(mc.ensure(layer))
        built = len(reads)
        assert built > 0
        plan, _ = score(store)
        assert plan.controls is not None and plan.stat_entries == 0
        assert len(reads) == built, "binning the genes read the values again"
    finally:
        mc._on_block_read = None
