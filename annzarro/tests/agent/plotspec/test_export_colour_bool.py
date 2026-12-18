"""A boolean obsm or layer colour: the page draws it as numbers (plot-make.js:623, :771 set ``dataType = 'numerical'`` for these sources, never
``inferValueType``), so the script reads it as numbers too. An obs or var bool column stays categories (``inferValueType``: 80% booleans)."""
import numpy as np
import pandas as pd
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.adapters import page as P
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference.page import drawn_points
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec.test_export import needs_run, run

N, NV = 600, 4
DATASET = {"name": "bool_colour", "n_obs": N, "n_var": NV}
IDX = np.arange(N)
BOOL_OBSM = np.stack([IDX % 3 == 0, IDX % 2 == 0], axis=1)
BOOL_LAYER = np.stack([IDX % 5 == 0] * NV, axis=1)
UMAP = np.random.default_rng(5).normal(size=(N, 2))


def test_an_untagged_bool_array_is_numerical_and_a_tagged_one_is_not():
    assert P._numeric(np.array([True, False, True])) is True
    assert P._numeric(np.array([1.5, 2.0])) is True and P._numeric(np.array([1, 2])) is True
    tagged = type("Shown", (np.ndarray,), {})(shape=(3,), dtype=bool)
    tagged[:] = [True, False, True]
    tagged.shown = np.array([True, False, True])
    assert P._numeric(tagged) is False


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    import anndata
    obs = pd.DataFrame({"flag": IDX % 3 == 0}, index=[f"c{i}" for i in range(N)])
    var = pd.DataFrame({"v": np.arange(NV, dtype=float)}, index=[f"g{i}" for i in range(NV)])
    adata = anndata.AnnData(X=np.random.default_rng(6).normal(size=(N, NV)).astype(np.float32), obs=obs, var=var,
                            obsm={"X_umap": UMAP, "X_b": BOOL_OBSM}, layers={"Lb": BOOL_LAYER})
    path = str(tmp_path_factory.mktemp("bool_colour") / "b.zarr")
    adata.write_zarr(path)
    back = anndata.read_zarr(path)
    assert back.obsm["X_b"].dtype.kind == "b" and back.layers["Lb"].dtype.kind == "b"
    return path


def numbers_of(colour, tmp_path, store, **extra):
    configs = {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color=colour), **extra}}
    spec = build(cm.panel_set("rb", configs), dataset=DATASET)
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 7), tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return numbers, done


@needs_run
@pytest.mark.parametrize("colour,values", [({"type": "obsm", "key": "X_b", "column": "0"}, BOOL_OBSM[:, 0]),
                                           ({"type": "obsm", "key": "X_b", "column": "1"}, BOOL_OBSM[:, 1]),
                                           ({"type": "layer", "key": "Lb", "column": "g0"}, BOOL_LAYER[:, 0])], ids=["obsm_0", "obsm_1", "layer"])
@pytest.mark.parametrize("extra", [{"hideOutliers": True, "colorMin": 0.5, "colorMax": 1.5}, {"hideNaN": True}], ids=["window", "nan"])
def test_finding_a_bool_obsm_or_layer_colour_is_read_as_numbers_by_the_page(tmp_path, store, colour, values, extra):
    """With a window 0.5..1.5 the numerical reading keeps only the True cells (the categorical one keeps all)."""
    numbers, done = numbers_of(colour, tmp_path, store, **extra)
    want = drawn_points(UMAP[:, 0], UMAP[:, 1], None, values.astype(np.float64), "numerical", extra.get("hideNaN", False),
                        extra.get("hideOutliers", False), extra.get("colorMin"), extra.get("colorMax"))["drawn"]
    assert numbers["cell-plot-a#mask"]["drawn"] == want, (numbers["cell-plot-a#mask"]["drawn"], want, done.stderr[-400:])
    assert numbers["cell-plot-a#colorScale"] is not None, done.stderr[-400:]
