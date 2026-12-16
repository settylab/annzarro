"""The detection rate of a sparse store is counted once and kept (core/detection_cache.py)."""
import os
import time

import numpy as np
import pytest

from annzarro.core import detection_cache as dc
from annzarro.core import gene_score as gs
from annzarro.core import get_reader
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


@pytest.fixture
def store(tmp_path):
    path = make_store(tmp_path / "s.zarr", wide_matrix(), "csc", var_names=wide_names(), stored_zeros=0.3)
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
    kept = dc.lookup(get_reader(store), store, "X")
    np.testing.assert_allclose(kept, (wide_matrix() != 0).mean(axis=0), rtol=0, atol=1e-12)


def test_a_changed_chunk_makes_the_kept_figures_unused(store):
    score(store)
    assert dc.lookup(get_reader(store), store, "X") is not None
    chunk = next(os.path.join(d, f) for d, _, fs in os.walk(os.path.join(store, "X", "data")) for f in fs if not f.startswith("."))
    with open(chunk, "r+b") as f:
        f.seek(0, os.SEEK_END)
    os.utime(chunk, (time.time() - 30, time.time() - 30))           # a rewrite that restores nothing but moves the stamp
    assert dc.lookup(get_reader(store), store, "X") is None
    plan, _ = score(store)
    assert plan.controls is None


def test_a_store_written_a_moment_ago_is_not_kept(tmp_path):
    path = make_store(tmp_path / "fresh.zarr", wide_matrix(), "csc", var_names=wide_names())
    score(path)
    assert dc.lookup(get_reader(path), path, "X") is None


def test_a_stopped_count_keeps_nothing(store):
    reader = get_reader(store)

    def stop():
        raise gs.ScoreCancelled()
    with pytest.raises(gs.ScoreCancelled):
        dc.counted(reader, store, "X", stop)
    assert dc.lookup(reader, store, "X") is None


def test_a_failure_in_the_cache_is_a_miss_not_an_error(store, monkeypatch):
    monkeypatch.setattr(dc.mc, "open_layer", lambda *a, **k: (_ for _ in ()).throw(OSError("no listing")))
    plan, result = score(store)
    assert result.values is not None and plan.controls is None


def test_the_admin_cache_reset_removes_the_kept_figures(store):
    score(store)
    from annzarro.core import moments_cache as mc
    mc.clear(store)
    assert dc.lookup(get_reader(store), store, "X") is None
