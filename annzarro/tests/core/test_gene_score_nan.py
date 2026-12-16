"""A NaN value is left out, never counted as zero or as detected, on every layout and in every statistic.

A value that is not stored in a sparse matrix is a zero (it counts in every denominator and adds nothing to a sum);
only a stored NaN, a dense NaN, or a NaN read back from a dense array's fill value is left out.
"""
import itertools
import json
import os

import numpy as np
import pytest

from annzarro.core import gene_score as gs
from annzarro.core import get_reader
from annzarro.tests.core.gene_score_store import BACKENDS, LAYOUTS, make_store, wide_matrix, wide_names

NAMES = wide_names()
SIGNATURE = [5, 40, 300, 700, 1200]
RECIPE = {"genes": [NAMES[i] for i in SIGNATURE], "method": "control_adjusted", "seed": 0}


def nan_matrix():
    x = wide_matrix().astype(np.float32)
    rng = np.random.default_rng(11)
    for gene in (5, 40, 300, 900, 1000):                      # genes with scattered NaNs, in and out of the signature
        x[rng.random(x.shape[0]) < 0.3, gene] = np.nan
    x[:, 1100] = np.nan                                       # a gene that is NaN everywhere
    x[3, 900] = np.inf                                        # an infinity is detected (and is no value of a mean)
    x[4, 901] = -np.inf
    x[[10, 11], :] = np.nan                                   # two cells with nothing
    return x


def suffix(backend):
    return "zarr" if backend == "zarr" else "h5ad"


def ref_detection(x):
    x = np.asarray(x, dtype=np.float64)
    has = ~np.isnan(x)
    n = has.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, (has & (x != 0)).sum(axis=0) / np.maximum(n, 1), np.nan)


def ref_mean(x):
    x = np.asarray(x, dtype=np.float64)
    finite = np.isfinite(x)
    n = finite.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, np.where(finite, x, 0).sum(axis=0) / np.maximum(n, 1), np.nan)


def run(path, recipe):
    reader = get_reader(path)
    p = gs.plan(reader, path, gs.parse_recipe(recipe))
    out = None
    for kind, payload in gs.compute(p):
        if kind == "result":
            out = payload
    return out


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    base = tmp_path_factory.mktemp("nan")
    x = nan_matrix()
    return x, {(b, l): make_store(base / f"{l}.{suffix(b)}", x, l, b, var_names=NAMES)
               for b, l in itertools.product(BACKENDS, LAYOUTS)}


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, LAYOUTS)))
def test_detection_and_mean_leave_nan_out_on_every_layout(stores, backend, layout):
    x, paths = stores
    path = paths[backend, layout]
    with gs.open_source(get_reader(path), path, "X") as source:
        np.testing.assert_allclose(source.column_stat("detection"), ref_detection(x), rtol=0, atol=1e-12, equal_nan=True)
        np.testing.assert_allclose(source.column_stat("mean"), ref_mean(x), rtol=1e-6, equal_nan=True)


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, LAYOUTS)))
def test_controls_and_scores_with_nan_are_the_same_on_every_layout(stores, backend, layout):
    x, paths = stores
    want_controls, _ = gs._side_controls(ref_detection(x), gs.parse_recipe(RECIPE), SIGNATURE, [])
    got = run(paths[backend, layout], RECIPE)
    assert list(got.controls) == sorted(want_controls) and want_controls
    reference = run(paths["zarr", "dense"], RECIPE)
    np.testing.assert_allclose(got.values, reference.values, rtol=1e-6, atol=1e-6, equal_nan=True)
    with np.errstate(invalid="ignore"):
        ref = np.nanmean(x[:, SIGNATURE].astype(np.float64), axis=1) - np.nanmean(x[:, want_controls].astype(np.float64), axis=1)
    ok = np.isfinite(ref)
    np.testing.assert_allclose(got.values[ok], ref[ok], rtol=1e-5, atol=1e-5)


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, LAYOUTS)))
def test_row_totals_and_the_share_of_the_total_leave_nan_out(stores, backend, layout):
    x, paths = stores
    path = paths[backend, layout]
    want = np.where(np.isfinite(x), x, 0).astype(np.float64).sum(axis=1)
    with gs.open_source(get_reader(path), path, "X") as source:
        np.testing.assert_allclose(source.row_totals(), want, rtol=1e-12)
    recipe = {"genes": [NAMES[i] for i in (5, 40, 300)], "method": "fraction_of_total"}
    got = run(path, recipe).values
    sig = np.nansum(x[:, [5, 40, 300]].astype(np.float64), axis=1)
    has = np.isfinite(x[:, [5, 40, 300]]).any(axis=1)         # a cell with no value for any signature gene has no score
    with np.errstate(invalid="ignore", divide="ignore"):
        ref = np.where(has & (want > 0), 100 * sig / want, np.nan)
    ok = np.isfinite(ref)
    np.testing.assert_allclose(got[ok], ref[ok], rtol=1e-5, atol=1e-9)
    assert not np.isfinite(got[~ok & ~(has & (want == 0))]).any()


def test_a_dense_array_with_a_nan_fill_value_and_unwritten_chunks_equals_the_same_data_written(tmp_path):
    x = nan_matrix()
    x[64:128, :] = np.nan                                     # the second row block: whole chunks that are never written
    written = make_store(tmp_path / "written.zarr", x, "dense", "zarr", var_names=NAMES)
    stand_in = x.copy()
    stand_in[64:128, :] = 1.0                                 # a block that is not the fill value, so its chunk file exists to remove
    unwritten = make_store(tmp_path / "unwritten.zarr", stand_in, "dense", "zarr", var_names=NAMES)
    meta = os.path.join(unwritten, "X", ".zarray")
    doc = json.load(open(meta))
    doc["fill_value"] = "NaN"
    json.dump(doc, open(meta, "w"))
    os.remove(os.path.join(unwritten, "X", "1.0"))
    from annzarro.tests.zarr_compat import consolidate
    consolidate(unwritten)
    with gs.open_source(get_reader(unwritten), unwritten, "X") as a, gs.open_source(get_reader(written), written, "X") as b:
        for kind in ("detection", "mean"):
            np.testing.assert_allclose(a.column_stat(kind), b.column_stat(kind), rtol=0, atol=1e-12, equal_nan=True)
        np.testing.assert_array_equal(a.row_totals(), b.row_totals())
    for recipe in (RECIPE, {"genes": [NAMES[5], NAMES[300]], "method": "fraction_of_total"}):
        r_a, r_b = run(unwritten, recipe), run(written, recipe)
        np.testing.assert_allclose(r_a.values, r_b.values, rtol=1e-6, atol=1e-9, equal_nan=True)
        assert r_a.controls == r_b.controls


@pytest.mark.parametrize("backend,layout", [(b, l) for b in BACKENDS for l in ("csc", "csr")])
def test_a_value_that_is_not_stored_stays_a_zero(tmp_path, backend, layout):
    """A sparse gene with few stored entries has the mean and detection rate of the dense array with explicit zeros."""
    x = np.zeros((200, 8), dtype=np.float32)
    x[[3, 90], 1] = [2.0, 4.0]
    x[7, 2] = 5.0
    x[:, 3] = np.arange(200) % 2
    dense = make_store(tmp_path / f"d.{suffix(backend)}", x, "dense", backend)
    sparse = make_store(tmp_path / f"s.{suffix(backend)}", x, layout, backend)
    with gs.open_source(get_reader(dense), dense, "X") as d, gs.open_source(get_reader(sparse), sparse, "X") as s:
        for kind in ("detection", "mean"):
            np.testing.assert_allclose(s.column_stat(kind), d.column_stat(kind), rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.column_stat("detection")[:4], [0, 2 / 200, 1 / 200, 0.5], atol=1e-12)
        np.testing.assert_allclose(s.column_stat("mean")[1], 6.0 / 200, rtol=1e-6)
