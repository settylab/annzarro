"""A score is a property of the data, not of how the store lays it out.

Two ways it was not: control genes were chosen by the number of STORED entries on a sparse store (so explicit zeros,
which a tool that zeroes values in place leaves behind, changed the controls) and by the number of non-zero values on
a dense one; and a CSR store's per-cell totals came from the difference of a running sum, which one very large value
swamped for every cell after it.
"""
import itertools

import numpy as np
import pytest

from annzarro.core import gene_score as gs
from annzarro.core import get_reader
from annzarro.tests.core.gene_score_store import BACKENDS, LAYOUTS, make_store, wide_matrix, wide_names

SPARSE = ("csc", "csr")


def run(path, recipe):
    reader = get_reader(path)
    p = gs.plan(reader, path, gs.parse_recipe(recipe))
    result = None
    for kind, payload in gs.compute(p):
        if kind != "progress":
            result = payload
    return result


def suffix(backend):
    return "zarr" if backend == "zarr" else "h5ad"


@pytest.fixture(scope="module")
def wide(tmp_path_factory):
    base = tmp_path_factory.mktemp("layout")
    x, names = wide_matrix(), wide_names()
    signature = [names[i] for i in (5, 40, 300, 700, 1200)]
    recipe = {"genes": signature, "method": "control_adjusted", "seed": 0}
    out = {}
    for backend in BACKENDS:
        out[backend, "dense"] = make_store(base / f"dense.{suffix(backend)}", x, "dense", backend, var_names=names)
        for layout in SPARSE:
            out[backend, layout, "clean"] = make_store(base / f"{layout}_clean.{suffix(backend)}", x, layout, backend,
                                                        var_names=names)
            out[backend, layout, "zeros"] = make_store(base / f"{layout}_zeros.{suffix(backend)}", x, layout, backend,
                                                        var_names=names, stored_zeros=0.5)
    return out, recipe


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, SPARSE)))
def test_explicit_stored_zeros_change_neither_the_controls_nor_the_scores(wide, backend, layout):
    stores, recipe = wide
    want = run(stores[backend, "dense"], recipe)
    clean = run(stores[backend, layout, "clean"], recipe)
    zeros = run(stores[backend, layout, "zeros"], recipe)
    assert want.controls and list(want.controls) == list(clean.controls)
    assert list(zeros.controls) == list(want.controls)
    np.testing.assert_allclose(zeros.values, want.values, rtol=1e-6, atol=1e-6)
    np.testing.assert_array_equal(zeros.values, clean.values)


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, SPARSE)))
def test_the_detection_rate_counts_non_zero_values_not_stored_entries(wide, backend, layout):
    stores, _ = wide
    x = wide_matrix()
    path = stores[backend, layout, "zeros"]
    with gs.open_source(get_reader(path), path, "X") as source:
        np.testing.assert_allclose(source.column_stat("detection"), (x != 0).mean(axis=0), rtol=0, atol=1e-12)


# --- the per-cell totals ---------------------------------------------------------------------------------------

def extreme_matrix():
    x = wide_matrix()[:, :40].copy()
    x[10, 0] = 1e37                      # one cell's huge value: a running sum keeps nothing of the cells after it
    x[[3, 4, 120, 199], :] = 0.0         # cells with nothing stored
    return x


@pytest.fixture(scope="module")
def extreme(tmp_path_factory):
    base = tmp_path_factory.mktemp("extreme")
    x, names = extreme_matrix(), wide_names()[:40]
    return x, {(b, l): make_store(base / f"{l}.{suffix(b)}", x, l, b, var_names=names)
               for b, l in itertools.product(BACKENDS, LAYOUTS)}


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, LAYOUTS)))
def test_a_very_large_value_leaves_the_totals_of_other_cells_alone(extreme, backend, layout):
    x, stores = extreme
    path = stores[backend, layout]
    with gs.open_source(get_reader(path), path, "X") as source:
        totals = source.row_totals()
    np.testing.assert_allclose(totals, x.astype(np.float64).sum(axis=1), rtol=1e-12, atol=0)


@pytest.mark.parametrize("backend,layout", list(itertools.product(BACKENDS, LAYOUTS)))
def test_the_share_of_the_total_is_finite_and_the_same_on_every_layout(extreme, backend, layout):
    x, stores = extreme
    names = wide_names()[:40]
    recipe = {"genes": [names[0], names[7]], "method": "fraction_of_total"}
    want = run(stores["zarr", "dense"], recipe).values
    got = run(stores[backend, layout], recipe).values
    assert np.isfinite(got[~np.isin(np.arange(len(got)), [3, 4, 120, 199])]).all()
    np.testing.assert_allclose(got, want, rtol=1e-5, atol=1e-9, equal_nan=True)
