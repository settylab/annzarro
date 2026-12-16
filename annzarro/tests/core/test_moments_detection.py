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


@pytest.fixture(params=["csc", "csr"])
def store(tmp_path, request):
    path = make_store(tmp_path / "s.zarr", wide_matrix(), request.param, var_names=wide_names(), stored_zeros=0.3)
    age(path)
    return path


def test_a_second_score_knows_its_controls_at_plan_time_and_reads_nothing_to_bin(store):
    first, a = score(store)
    assert first.controls is None and first.stat_entries > 0
    second, b = score(store)
    assert second.controls is not None and second.stat_entries == 0
    assert second.entries < first.entries
    assert list(a.controls) == list(b.controls)
    np.testing.assert_array_equal(a.values, b.values)


def test_the_kept_figures_are_the_non_zero_rate(store):
    score(store)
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
        score(path)
        got = kept(path)
        has = ~np.isnan(x)
        with np.errstate(invalid="ignore", divide="ignore"):
            want = np.where(has.any(axis=0), (has & (x != 0)).sum(axis=0) / np.maximum(has.sum(axis=0), 1), np.nan)
        np.testing.assert_allclose(got, want, rtol=0, atol=1e-12, equal_nan=True)
        assert np.isnan(got[4]) and got[5] > 0 and got[6] > 0


def test_a_changed_chunk_makes_the_kept_figures_unused(store):
    score(store)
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


def test_a_stopped_pass_keeps_nothing(store):
    reader = get_reader(store)
    with pytest.raises(gs.ScoreCancelled):
        mc.detection_counted(reader, store, "X", lambda: None, should_stop=lambda: True)
    assert mc.detection_kept(reader, store, "X") is None


def test_a_failure_in_the_cache_is_a_miss_not_an_error(store, monkeypatch):
    monkeypatch.setattr(mc, "open_layer", lambda *a, **k: (_ for _ in ()).throw(OSError("no listing")))
    plan, result = score(store)
    assert result.values is not None and plan.controls is None


def test_the_admin_cache_reset_removes_the_kept_figures(store):
    score(store)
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
