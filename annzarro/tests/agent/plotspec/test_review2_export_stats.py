"""Review round 2 of the export, family stats (scores and the Cell-Gene statistics). Probes, not lane tests.

``test_finding_*`` assert what the page does; each fails on the head under review where it names a defect. ``test_check_*`` are independent
checks that pass when the lane's fix holds. The page side of every score comparison is the product's ``gene_score`` plan and compute on the
recipe the page's ``normalizeRecipe`` (static/js/utils/gene-signature.js) gives for the stored configuration (read with node by the reviewer).
"""
import copy
import re

import numpy as np
import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.adapters import stats as STATS
from annzarro.agent.plotspec.build import build
from annzarro.agent.plotspec.reference import stats as S
from annzarro.core import get_reader
from annzarro.core import gene_score as gs
from annzarro.core import subset as product_subset
from annzarro.tests.agent.plotspec import adapter_util as au
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_adapters_stats import M_A, M_C, SITE, SIZES
from annzarro.tests.agent.plotspec.test_export import needs_run, run

G = st.GENES
UP = G[0:6]


def spec_of(document):
    return build(document, dataset={"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR})


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review2_stats_store") / "plot.zarr"))


def product(store_path, rows=None, genes=UP, down=(), **recipe):
    full = {"genes": sorted(set(genes)), "down": sorted(set(down) - set(genes)), "input": "X", "method": "zscore_mean", **recipe}
    plan = gs.plan(get_reader(store_path), store_path, gs.parse_recipe(full))
    return np.asarray([p for k, p in gs.compute(plan, rows) if k == "result"][-1].values, dtype=np.float64)


def as_scores(value):
    assert value is not None, "the script gives no score"
    assert isinstance(value, list) and not any(isinstance(v, (dict, list)) for v in value), "the score node holds no score: %r" % (str(value)[:120],)
    return np.asarray([np.nan if v is None else v for v in value], dtype=np.float64)


def run_set(configs, tmp_path, store_path, subset=None):
    spec = spec_of(cm.panel_set("review2", configs, subset=subset))
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0, done.stderr[-2000:]
    return spec, numbers, done


# --- the recipe: stored values near the fix (checks) -----------------------------------------------------------------------------------------

#: stored extra keys -> the recipe normalizeRecipe gives (node, static/js/utils/gene-signature.js at f4b38d0aa)
NEAR = {
    "clip_text": (dict(clip="5"), dict(clip=10)),
    "no_clip_key": ("drop:clip", dict(clip=10)),
    "bins_0": (dict(method="control_adjusted", bins=0, controls=3, seed=1), dict(method="control_adjusted", bins=25, controls=3, seed=1)),
    "bins_neg": (dict(method="control_adjusted", bins=-4, controls=3, seed=1), dict(method="control_adjusted", bins=25, controls=3, seed=1)),
    "controls_huge": (dict(method="control_adjusted", bins=4, controls=10 ** 9, seed=1), dict(method="control_adjusted", bins=4, controls=50, seed=1)),
    "controls_1000": (dict(method="control_adjusted", bins=4, controls=1000, seed=1), dict(method="control_adjusted", bins=4, controls=1000, seed=1)),
    "seed_neg": (dict(method="control_adjusted", bins=4, controls=3, seed=-7), dict(method="control_adjusted", bins=4, controls=3, seed=None)),
    "seed_float_whole": (dict(method="control_adjusted", bins=4, controls=3, seed=4.0), dict(method="control_adjusted", bins=4, controls=3, seed=4)),
    "down_weight_bad": (dict(down=G[8:10], down_weight="sides"), dict(down_weight="gene")),
    "gene_on_both_sides": (dict(down=G[3:9]), dict()),
    "input_null": (dict(input=None), dict()),
}


@needs_run
def test_check_stored_recipe_values_near_the_fix_score_as_the_page(tmp_path, store_path):
    configs = {}
    for key, (stored, _) in NEAR.items():
        stored = {} if stored == "drop:clip" else dict(stored)
        down = stored.pop("down", ())
        configs[f"gene-signature-{key}"] = cm.signature(f"gene-signature-{key}", UP, down, **stored)
        if NEAR[key][0] == "drop:clip":
            configs[f"gene-signature-{key}"].pop("clip", None)
    _, numbers, _ = run_set(configs, tmp_path, store_path)
    bad = {}
    for key, (stored, page) in NEAR.items():
        down = () if stored == "drop:clip" else stored.get("down", ())
        mine, theirs = as_scores(numbers[f"gene-signature-{key}#score"]), product(store_path, down=down, **page)
        if not (mine.shape == theirs.shape and np.allclose(mine, theirs, atol=1e-6, equal_nan=True)):
            bad[key] = (mine[:3].tolist(), theirs[:3].tolist())
    assert bad == {}


# --- the recipe: the method and the layer of an older link (finding N1) -------------------------------------------------------------------------

#: (stored extra keys, keys removed, the recipe normalizeRecipe gives); each scored by the page, none stopped
OLD_LINKS = {
    "layers_no_input": (dict(method="mean", layers=["counts"]), ["input"], dict(method="mean", input="counts")),
    "offered_and_method": (dict(method="mean", offered=["sum", "fraction_of_total"]), [], dict(method="sum")),
    "offered_no_method": (dict(offered=["fraction_of_total"]), ["method"], dict(method="fraction_of_total")),
    "method_alias_detected": (dict(method="detected", detect_above=0.5), [], dict(method="zscore_mean", detect_above=0.5)),
    "method_unknown": (dict(method="nonsense"), [], dict(method="zscore_mean")),
    "method_missing": (dict(), ["method"], dict(method="zscore_mean")),
}


@needs_run
@pytest.mark.parametrize("key", sorted(OLD_LINKS))
def test_finding_an_older_links_method_and_layer_are_read_as_the_page_reads_them_or_stopped(key, tmp_path, store_path):
    stored, dropped, page = OLD_LINKS[key]
    config = cm.signature("gene-signature-s", UP, **stored)
    for name in dropped:
        config.pop(name)
    spec, numbers, done = run_set({"gene-signature-s": config}, tmp_path, store_path)
    value = numbers["gene-signature-s#score"]
    if value is None:
        assert 'not computed: "gene-signature-s#score"' in done.stderr      # an honest stop is acceptable
        return
    mine, theirs = as_scores(value), product(store_path, **page)
    assert np.allclose(mine, theirs, atol=1e-6, equal_nan=True), (spec["nodes"]["gene-signature-s#score"], mine[:3].tolist(), theirs[:3].tolist())


# --- the rows of a score (findings 8 and 11) ------------------------------------------------------------------------------------------------------

SUBSETS = {
    "n_seed": {"n": 2500, "seed": 5},
    "part": {"n": 2000, "seed": 3, "part": 2},
}
STOPPED_SUBSETS = {
    "where": {"where": [{"col": "population", "op": "in", "values": ["group_a"]}]},
    "where_and_n": {"n": 500, "seed": 2, "where": [{"col": "population", "op": "in", "values": ["group_b"]}]},
    "balance": {"n": 900, "seed": 1, "balance": "population"},
}


@needs_run
@pytest.mark.parametrize("key", sorted(SUBSETS))
def test_check_a_score_under_a_seeded_or_stepped_subset_scores_the_pages_cells(key, tmp_path, store_path):
    subset = SUBSETS[key]
    spec, numbers, _ = run_set({"gene-signature-s": cm.signature("gene-signature-s", UP, G[8:10])}, tmp_path, store_path, subset=dict(subset))
    assert "view#subset" in spec["nodes"]["gene-signature-s#score"]["inputs"]
    rows, _ = product_subset.select_indices(st.N_OBS, product_subset.parse_spec(dict(subset)), lambda name: [])
    assert numbers["view#subset"] == rows.tolist()
    mine, theirs = as_scores(numbers["gene-signature-s#score"]), product(store_path, rows=rows, down=G[8:10])
    assert mine.shape == theirs.shape == (len(rows),) and np.allclose(mine, theirs, atol=1e-6, equal_nan=True)


@needs_run
@pytest.mark.parametrize("key", sorted(STOPPED_SUBSETS))
def test_check_a_score_under_a_where_or_balanced_subset_is_a_named_stop_never_every_cell(key, tmp_path, store_path):
    _, numbers, done = run_set({"gene-signature-s": cm.signature("gene-signature-s", UP)}, tmp_path, store_path, subset=dict(STOPPED_SUBSETS[key]))
    assert numbers["gene-signature-s#score"] is None
    assert 'not computed: "gene-signature-s#score" (rows not computed)' in done.stderr


@needs_run
def test_check_a_seed_beyond_a_double_is_a_named_stop(tmp_path, store_path):
    config = cm.signature("gene-signature-s", UP, method="control_adjusted", seed=2 ** 53 + 1, bins=4, controls=3)
    _, numbers, done = run_set({"gene-signature-s": config}, tmp_path, store_path)
    assert numbers["gene-signature-s#score"] is None and 'not computed: "gene-signature-s#score" (SeedBeyondDouble)' in done.stderr


# --- the header and the size (finding 10) ---------------------------------------------------------------------------------------------------------

@needs_run
def test_check_every_code_node_of_dots_signature_without_a_value_is_named_and_the_header_counts_code_lines(tmp_path, store_path):
    case = next(c for c in cm.CASES if c["name"] == "dots_signature")
    spec = spec_of(case["document"])
    text = adapters.full_script(spec)
    assert len(text.encode("utf-8")) <= export.MAX_SCRIPT_BYTES
    code = [eval(x) for x in re.findall(r"^out\[(.*?)\] = _run\(", text, re.M)]
    assert "# code nodes: %d" % len(code) in text
    for node_id, node in spec["nodes"].items():
        if any(str(s.get("rule", "")).startswith(adapters.UNFED) for s in node.get("steps") or []):
            assert node_id not in code
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store_path)
    assert done.returncode == 0
    for node_id in code:
        if numbers[node_id] is None:
            assert f'not computed: "{node_id}"' in done.stderr, node_id


def test_check_bar_split_is_export_too_large_at_the_default_and_whole_at_its_own_size():
    case = next(c for c in cm.CASES if c["name"] == "bar_split")
    spec = spec_of(case["document"])
    full = adapters.full_script(spec, limit=10 ** 9)
    size = len(full.encode("utf-8"))
    assert size > export.MAX_SCRIPT_BYTES
    with pytest.raises(export.ExportTooLarge):
        adapters.full_script(spec)
    with pytest.raises(export.ExportTooLarge):
        adapters.full_script(spec, limit=size - 1)
    assert adapters.full_script(spec, limit=size) == full


# --- the Cell-Gene stops on built specifications (finding 13) ----------------------------------------------------------------------------------

def built_variant(change):
    document = copy.deepcopy(next(c for c in cm.CASES if c["name"] == "dots_signature")["document"])
    configs = document["view"]["layout"]["panelConfigs"]
    configs["cell-grouping-g"]["partitionings"][0].pop("unticked")
    change(configs)
    return build(document, site=SITE)


def stops_of(spec, node_id="cell-gene-a#matrix"):
    node = spec["nodes"][node_id]
    ctx = au.make_ctx(S, node=node, aspects=[i.split("#", 1)[1] for i in node["inputs"]], spec=spec)
    out = {}
    for step in node["steps"]:
        try:
            STATS.ADAPTERS[step["rule"]](ctx["refs"].get("group_statistic"), None, step, [{"sizes": SIZES}, {"moments": [M_A]}, {"moments": [M_C]}], ctx)
            out[step["rule"]] = None
        except Exception as error:
            out[step["rule"]] = type(error).__name__
    return out


def test_check_built_grouping_threshold_and_z_scale_stops():
    detect = built_variant(lambda c: c["cell-grouping-g"].update(detect_above=1.0))
    assert stops_of(detect)["stat.fraction_of_cells@1"] == "GroupingThreshold"
    assert stops_of(detect)["stat.mean@1"] is None
    clip = built_variant(lambda c: (c["cell-grouping-g"].update(clip=2.0), c["cell-gene-a"].update(color={"stat": "zscore_mean", "layer": "X"}, scale="none")))
    assert stops_of(clip)["stat.zscore_mean@1"] == "GroupingThreshold"
    z = built_variant(lambda c: c["cell-gene-a"].update(color={"stat": "zscore_mean", "layer": "X"}))
    assert stops_of(z)["scale.z_groups@1"] == "ZScaleUnderZScore"
    plain = built_variant(lambda c: None)
    assert set(stops_of(plain).values()) == {None}


def test_finding_a_group_switched_off_by_an_older_override_stops_the_statistics_themselves():
    """Latent (NOTE): the groups node stops (OffByOverride), so today no moments reach the matrix; the stats adapters do not check it."""
    spec = built_variant(lambda c: c["cell-grouping-g"].update(groupOverrides=[{"key": ["c:group_a"], "off": True}]))
    assert any(stops_of(spec).values()), stops_of(spec)


# --- a line that is no failure says so (notes of the main review) ----------------------------------------------------------------------------------

def not_computed(done):
    return [line for line in done.stderr.splitlines() if line.startswith("not computed: ")]


@needs_run
def test_a_categorical_colours_scale_says_it_has_no_range_and_a_numeric_colours_scale_prints_no_line(tmp_path, store_path):
    lines = {}
    for name, color in (("categorical", cm.obs("population")), ("numeric", {"type": "layer", "key": "X", "column": UP[0]})):
        spec = spec_of(cm.panel_set("r", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color=color)}}))
        (tmp_path / name).mkdir()
        done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path / name, "--numbers", "x", store=store_path)
        assert done.returncode == 0
        lines[name] = [x for x in not_computed(done) if "view#focus.gene" not in x]
    assert lines["numeric"] == []
    assert lines["categorical"] == ['not computed: "cell-plot-a#colorScale" (the colour is categories or none: it has no range)']


@needs_run
def test_an_unset_focus_gene_says_no_focus_is_set_and_a_mask_that_stops_still_says_why(tmp_path, store_path):
    case = next(c for c in cm.CASES if c["name"] == "embedding_gene")
    spec = spec_of(case["document"])
    assert "view#focus.gene" in spec["order"]
    done, numbers, _ = run(adapters.full_script(spec, limit=10 ** 8), tmp_path, "--numbers", "x", store=store_path)
    assert numbers["view#focus.gene"] is None
    assert 'not computed: "view#focus.gene" (no focus is set)' in done.stderr
    assert 'not computed: "view#focus.gene" (no value)' not in done.stderr
    (tmp_path / "b").mkdir()
    stopped = spec_of(cm.panel_set("r", {"cell-plot-a": {"id": "cell-plot-a", **cm.umap(color=cm.obs("population"))}}, subset={"where": [{"col": "population", "op": "in", "values": ["group_a"]}]}))
    done, numbers, _ = run(adapters.full_script(stopped, limit=10 ** 8), tmp_path / "b", "--numbers", "x", store=store_path)
    assert 'not computed: "cell-plot-a#colorScale" (rows not computed)' in done.stderr
