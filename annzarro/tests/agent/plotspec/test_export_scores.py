"""The exported script's scores equal the product's on the page's recipe, and a Cell-Gene node the page narrows is not computed (lane 12, round 2).

A stored signature is scored as the page scores it (cleanClip, cleanThreshold, the seed, cleanWhole, cleanDownWeight; ``clip: null`` is "not
clipped"), for the cells the plot shows. The product's ``gene_score`` plan and compute are the other side of each comparison, and the cases
are not the lane's. A Cell-Gene node over a grouping or a cell axis that turns a group off stops, and the script's stderr names the stop.
"""
import copy
import re

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import stats as S
from annzarro.agent.plotspec.reference.scores import gene_score
from annzarro.core import get_reader
from annzarro.core import gene_score as gs
from annzarro.core import group_statistics as cgs
from annzarro.core import subset as product_subset
from annzarro.tests.agent.plotspec import adapter_util as au
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

G = st.GENES
SUBSET = {"n": 2500, "seed": 5}
#: stored signature configurations; each with the recipe the page sends for it (normalizeRecipe / serverRecipe, signature-options.js)
SIGNATURES = {
    "a": (dict(genes=G[2:9], down=G[20:23], clip=1.5, down_weight="side", input="counts"), dict(clip=1.5, down_weight="side", input="counts")),
    "b": (dict(genes=G[15:25], down=G[0:3], method="control_adjusted", seed=11, bins=4, controls=2),
          dict(method="control_adjusted", seed=11, bins=4, controls=2)),
    "c": (dict(genes=G[0:10], method="fraction_of_genes", detect_above=1.2), dict(method="fraction_of_genes", detect_above=1.2)),
    "d": (dict(genes=G[30:36], down=G[36:39]), dict()),
    # what the page cleans: cleanClip (a clip not above 0 is 10), cleanThreshold (below 0 is 0), a seed that is no whole number from 0 is null (0)
    "e": (dict(genes=G[0:6], clip=0), dict(clip=10)),
    "l": (dict(genes=G[0:6], clip=-2), dict(clip=10)),
    "g": (dict(genes=G[0:10], method="fraction_of_genes", detect_above=-1), dict(method="fraction_of_genes", detect_above=0)),
    "n": (dict(genes=G[20:30], method="control_adjusted", seed=3.5, bins=4, controls=2), dict(method="control_adjusted", seed=None, bins=4, controls=2)),
}
INDEPENDENT = ("a", "b", "c", "d")


def spec_of(document, n_obs=st.N_OBS, n_var=st.N_VAR, name="plot_fixture"):
    return build(document, dataset={"name": name, "n_obs": n_obs, "n_var": n_var})


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def scored(tmp_path_factory, store_path):
    """(numbers of the exported script, the product's subset rows) for every signature of SIGNATURES in one panel set under SUBSET."""
    configs = {}
    for key, (stored, _) in SIGNATURES.items():
        stored = dict(stored)
        genes, down = stored.pop("genes"), stored.pop("down", ())
        configs[f"gene-signature-{key}"] = cm.signature(f"gene-signature-{key}", genes, down, **stored)
    spec = spec_of(cm.panel_set("review_scores", configs, subset=dict(SUBSET)))
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path_factory.mktemp("review_scores"), "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    rows, _ = product_subset.select_indices(st.N_OBS, product_subset.parse_spec(dict(SUBSET)), lambda name: [])
    return numbers, rows


def product_score(store_path, key, rows):
    stored, page = SIGNATURES[key]
    recipe = {"genes": sorted(stored["genes"]), "down": sorted(stored.get("down", ())), "input": "X", "method": "zscore_mean", **page}
    plan = gs.plan(get_reader(store_path), store_path, gs.parse_recipe(recipe))
    result = [payload for kind, payload in gs.compute(plan, rows) if kind == "result"][-1]
    return np.asarray(result.values, dtype=np.float64)


def as_floats(values):
    return np.asarray([np.nan if isinstance(v, dict) else v for v in values], dtype=np.float64)


def compare(numbers, store_path, key, rows):
    mine = numbers[f"gene-signature-{key}#score"]
    assert mine is not None, f"{key}: the script gives no score where the page draws one"
    mine, theirs = as_floats(mine), product_score(store_path, key, rows)
    assert mine.shape == theirs.shape
    assert np.allclose(mine, theirs, rtol=1e-6, atol=1e-6, equal_nan=True), (key, mine[:4].tolist(), theirs[:4].tolist())


# --- scores -------------------------------------------------------------------------------------------------------------------------------


@needs_run
@pytest.mark.parametrize("key", INDEPENDENT)
def test_independent_a_score_under_a_subset_equals_the_products_for_the_shown_rows(key, scored, store_path):
    numbers, rows = scored
    assert numbers["view#subset"] == rows.tolist()
    compare(numbers, store_path, key, rows)


@needs_run
@pytest.mark.parametrize("key", ["e", "l"])
def test_a_stored_clip_not_above_0_is_the_pages_clip_of_10(key, scored, store_path):
    numbers, rows = scored
    compare(numbers, store_path, key, rows)


@needs_run
def test_a_negative_detect_above_is_the_pages_0(scored, store_path):
    numbers, rows = scored
    compare(numbers, store_path, "g", rows)


@needs_run
def test_a_seed_that_is_no_whole_number_is_the_pages_default_seed(scored, store_path):
    numbers, rows = scored
    compare(numbers, store_path, "n", rows)


@needs_run
def test_a_stored_clip_of_null_is_not_clipped(tmp_path):
    import anndata
    import pandas as pd
    rng = np.random.default_rng(1)
    x = rng.poisson(1.0, size=(500, 4)).astype("float32")
    x[7, 0] = 400.0                                         # one cell far out: its z-score on g0 is above 10
    path = tmp_path / "outlier.h5ad"
    anndata.AnnData(X=x, obs=pd.DataFrame(index=[f"c{i}" for i in range(500)]), var=pd.DataFrame(index=["g0", "g1", "g2", "g3"])).write_h5ad(path)
    spec = spec_of(cm.panel_set("review_clip_null", {"gene-signature-a": cm.signature("gene-signature-a", ["g0", "g1"], clip=None)}),
                   n_obs=500, n_var=4, name="outlier")
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=path)
    assert done.returncode == 0, done.stderr[-2000:]
    page = gene_score(x, [0, 1], [], "zscore_mean", clip=None).astype(np.float64)     # the page sends clip: null, the product does not clip
    assert page[7] > 10 / 2
    mine = as_floats(numbers["gene-signature-a#score"])
    assert np.allclose(mine, page, rtol=1e-6, atol=1e-6), (mine[7], page[7])


@needs_run
def test_a_node_over_groups_the_page_narrows_is_not_computed_and_the_stderr_names_the_stop(tmp_path, store_path):
    """A grouping that hides a group by ``visible``, a plot that unticks one, a grouping threshold and a z Scale under zscore_mean: every
    statistic, scale and row node is None (no moments reach the script), so none presents a number the page would draw differently."""
    document = copy.deepcopy(next(c for c in cm.CASES if c["name"] == "dots_signature")["document"])
    configs = document["view"]["layout"]["panelConfigs"]
    configs["cell-grouping-g"] = {"id": "cell-grouping-g", "version": 1, "detect_above": 1.0,
                                  "partitionings": [{"source": cm.obs("population")}], "visible": {"mode": "except", "keys": [["c:group_a"]]}}
    configs["cell-gene-a"]["color"] = {"stat": "zscore_mean", "layer": "X"}
    configs["cell-gene-a"]["cellAxis"]["unticked"] = ["c:group_b"]
    configs["cell-gene-b"]["color"] = {"stat": "mean_vs_rest", "layer": "X"}
    spec = spec_of(document)
    text = adapters.full_script(spec, limit=10 ** 8)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    family = [k for k, n in spec["nodes"].items() if any(s["rule"].split(".")[0] in ("stat", "scale", "row") for s in n.get("steps") or [])]
    assert family
    assert {k: numbers[k] for k in family} == {k: None for k in family}
    assert spec["nodes"]["cell-gene-a#axis"]["choice"] == {"unticked": ["c:group_b"]}
    stops = dict(re.findall(r'^not computed: "([^"]+)" \((\w+)\)$', done.stderr, re.MULTILINE))
    assert stops["cell-gene-a#matrix"] == "LevelsChosenOnTheAxis"          # the plot's own unticked level
    assert stops["cell-gene-b#matrix"] == "GroupsTurnedOff"                # the grouping's visible
    assert stops["cell-gene-a#set"] == "LevelsChosenOnTheAxis" and stops["cell-gene-b#set"] == "GroupsTurnedOff"
