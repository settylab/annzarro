"""The cellgene evaluators against the real pipeline (M3b lane 10): an independent check of the numbers, and the cases where the page draws another number.

The expected numbers are made here without the evaluator: the moments from the product's own grouping request with features
(``core/cell_groups`` ``parse_request``, ``core/group_features`` ``plan`` and ``compute``), the statistics, scalings and one-row steps from the
product's port ``core/group_statistics``, the colour range by the page's rule (``draw.js colourRange`` with ``options.js styleOf``'s centre) written
out in numpy. Unlike the lane's tests nothing is stood in: the real ``groups.build`` and ``subset.rank`` evaluators run.

The ``test_page_*`` tests hold the evaluator to what the page draws where a review found that it did not: each passes when the evaluator gives the
page's number or says why it gives none. ``MUTATIONS`` at the end: each fix has a change that makes one of these tests fail.
"""
import json
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.core import cell_groups as cg
from annzarro.core import get_reader
from annzarro.core import group_features as gf
from annzarro.core import group_statistics as core
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.numbers_helpers import held, number, run

UP = st.SIGNATURE["up"]
POP = cs.obs("population")
GROUPING = "cell-grouping-r"


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review_cellgene") / "store.zarr")


@pytest.fixture(scope="module")
def reader(path):
    return get_reader(str(path))


def grouping(threshold=None, rest=None, unticked=("c:group_c",), **more):
    part = {"source": POP, "unticked": list(unticked), **({"rest": rest} if rest else {})}
    return {"id": GROUPING, "version": 1, "partitionings": [part], **({"detect_above": threshold} if threshold is not None else {}), **more}


def plot(panel_id, sections, axis=None, **config):
    return {"id": panel_id, "version": 1, "mode": "dots", "cellAxis": {"type": "cell-group", "key": GROUPING, **(axis or {})},
            "sections": sections, **config}


def document(name, plots, grouping_config, subset=None, **more):
    return cs.case(name, {GROUPING: grouping_config, **more, **plots}, ["signature_up_down"], subset=subset)["document"]


def moments(reader, path, grouping_config, features, rows=None):
    """``(sizes, [features, groups, 5])`` of the product's grouping request with ``features`` over ``rows``."""
    parts = grouping_config["partitionings"]
    body = {"shape": "grouping", "partitionings": parts, "features": [{"id": f"x{i}", **f} for i, f in enumerate(features)]}
    plan = gf.plan(reader, str(path), cg.parse_request(body))
    result = None
    for event, payload in gf.compute(plan, rows):
        if event == "result":
            result = payload
    assert result is not None and result.refused is None
    assert [f["status"] for f in result.features] == ["ok"] * len(features)
    return np.array([g["n"] for g in result.grouping.groups], dtype=np.float64), np.asarray(result.feature_moments, dtype=np.float64)


def gene(name, layer, above):
    return {"kind": "gene", "name": name, "layer": layer, "detect_above": above}


def page_range(values, rows, G, lo_set=None, hi_set=None, center=None):
    """draw.js ``colourRange`` over ``rows`` of the displayed matrix."""
    m = np.asarray(values, dtype=np.float64).reshape(-1, G)[rows]
    finite = m[np.isfinite(m)]
    lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (np.inf, -np.inf)
    lo = lo_set if lo_set is not None else lo
    hi = hi_set if hi_set is not None else hi
    if not (np.isfinite(lo) and np.isfinite(hi)):
        lo, hi = 0.0, 1.0
    if center is not None:
        half = max(abs(hi - center), abs(center - lo))
        lo, hi = center - half, center + half
    return (lo, hi) if hi > lo else (lo - 0.5, lo + 0.5)


def f32(x):
    return float(np.float32(x))


# ------------------------------------------------------------------------------------------------ the independent check

SECTION = UP[:4]
SINGLE = "gene_25"
THRESHOLD = 1.0                     # the grouping's own detect_above: the colour's mean of expressing cells takes it (X is log1p of counts:
                                    # 1.0 lies between log1p(1) and log1p(2), so it changes which cells express; 0.5 would not)


def independent_document():
    sig = {"gene-signature-r": cs.signature("gene-signature-r", SECTION)}
    sections = [{"source": "gene-signature-r", "rows": "both"}, {"gene": SINGLE}]
    plots = {
        "cell-gene-r1": plot("cell-gene-r1", sections, color={"stat": "mean_expressing", "layer": "X"},
                             size={"stat": "fraction_of_cells", "layer": "counts", "detect_above": 1}, scale="z_pooled"),
        "cell-gene-r2": plot("cell-gene-r2", sections, color={"stat": "mean_expressing", "layer": "X"}, colorScale="RdBu",
                             limits=[None, 2.0], center=0.5),
    }
    return document("review_cellgene", plots, grouping(THRESHOLD, rest="exclude"), subset={"n": st.SUBSET_N, "seed": st.SUBSET_SEED}, **sig)


def test_independent_moments_statistics_z_pooled_and_range(path, reader):
    """Subset on, a grouping of two groups (one unticked, rest excluded) with its own threshold, mean of expressing cells under z_pooled."""
    answer = run(independent_document(), path)
    rows = st.fixture_subset(st.SUBSET_N, st.SUBSET_SEED)
    genes = SECTION + [SINGLE]
    sizes, m = moments(reader, path, grouping(THRESHOLD, rest="exclude"),
                       [gene(g, "X", THRESHOLD) for g in genes] + [gene(g, "counts", 1) for g in genes], rows)
    G = len(sizes)
    assert G == 2
    assert number(answer, f"{GROUPING}#groups", "groups.build", "sizes")["value"] == [int(s) for s in sizes]
    colour = [core.statistic_column("mean_expressing", m[i], G, sizes) for i in range(5)]
    size = [core.statistic_column("fraction_of_cells", m[5 + i], G, sizes) for i in range(5)]
    one_row = core.combine_rows("rows_mean", "mean_expressing", [m[i] for i in range(4)], G)
    for panel in ("cell-gene-r1", "cell-gene-r2"):
        assert number(answer, f"{panel}#matrix", "stat.mean_expressing", "values") == held("float64[]", np.ravel(colour)), panel
        assert number(answer, f"{panel}#set", "row.mean_expressing", "values") == held("float64[]", one_row), panel
    assert number(answer, "cell-gene-r1#matrix", "stat.fraction_of_cells", "values") == held("float64[]", np.ravel(size))
    # z_pooled: the rows in the page's order (the section's genes, its one row, the single gene); the one row has no moments of its own
    raw = np.vstack([colour[:4], [one_row], colour[4:]]).reshape(-1)
    refs = [core.pooled_reference(m[i]) for i in range(4)] + [core.across_groups(raw, 4, G)] + [core.pooled_reference(m[4])]
    scaled = core.scale(raw, 6, G, "z_pooled", refs)
    finite = scaled[np.isfinite(scaled)]
    out = "cell-gene-r1#matrix"
    assert number(answer, out, "scale.z_pooled", "lo")["value"] == f32(finite.min())
    assert number(answer, out, "scale.z_pooled", "hi")["value"] == f32(finite.max())
    assert number(answer, out, "scale.z_pooled", "pooled_mean") == held("float64[]", [r[0] for r in refs])
    assert number(answer, out, "scale.z_pooled", "pooled_sd") == held("float64[]", [r[1] for r in refs])
    # the colour range of r2: RdBu picked, so the stored Center applies; Max 2; every row is on the genes' bar (the one row shares its quantity)
    lo, hi = page_range(raw, list(range(6)), G, None, 2.0, 0.5)
    got = number(answer, "cell-gene-r2#range", "cellgene.range", "lo")["value"], number(answer, "cell-gene-r2#range", "cellgene.range", "hi")["value"]
    assert got == (f32(lo), f32(hi))


# ------------------------------------------------------------------------------------------------ where the page draws another number

def _given_or_why(out):
    return out.get("why") is not None


def test_page_centre_is_ignored_on_a_non_diverging_map(path, reader):
    """options.js styleOf: a stored Center applies only on a diverging map; the default map of the mean is Reds, so the page draws min..max."""
    plots = {"cell-gene-c1": plot("cell-gene-c1", [{"gene": g} for g in UP[:3]], color={"stat": "mean", "layer": "X"}, center=0.2)}
    answer = run(document("review_centre", plots, grouping()), path)
    sizes, m = moments(reader, path, grouping(), [gene(g, "X", 0) for g in UP[:3]])
    raw = np.ravel([core.statistic_column("mean", m[i], len(sizes), sizes) for i in range(3)])
    lo, hi = page_range(raw, [0, 1, 2], len(sizes))
    got = number(answer, "cell-gene-c1#range", "cellgene.range", "lo"), number(answer, "cell-gene-c1#range", "cellgene.range", "hi")
    assert _given_or_why(got[0]) or (got[0]["value"], got[1]["value"]) == (f32(lo), f32(hi))


def test_page_centres_a_z_scaling_on_zero(path, reader):
    """options.js styleOf: under a z Scale with no map picked and no Center stored the page centres the colour range on 0."""
    plots = {"cell-gene-c2": plot("cell-gene-c2", [{"gene": g} for g in UP[:3]], color={"stat": "mean", "layer": "X"}, scale="z_groups",
                                  limits=[None, 1.0])}
    answer = run(document("review_zcentre", plots, grouping()), path)
    sizes, m = moments(reader, path, grouping(), [gene(g, "X", 0) for g in UP[:3]])
    G = len(sizes)
    raw = np.ravel([core.statistic_column("mean", m[i], G, sizes) for i in range(3)])
    lo, hi = page_range(core.scale(raw, 3, G, "z_groups"), [0, 1, 2], G, None, 1.0, 0.0)
    got = number(answer, "cell-gene-c2#range", "cellgene.range", "lo"), number(answer, "cell-gene-c2#range", "cellgene.range", "hi")
    assert _given_or_why(got[0]) or (got[0]["value"], got[1]["value"]) == (f32(lo), f32(hi))


def test_page_drops_a_z_scale_under_zscore_mean(path):
    """sections.js normalize (scalingGrade): under z-score mean a stored z Scale is deleted, the colour is drawn unscaled, and the signed
    statistic centres the range on 0 (options.js styleOf). Max 5: the page's range is (-5, 5)."""
    plots = {"cell-gene-zz": plot("cell-gene-zz", [{"gene": g} for g in UP[:3]], color={"stat": "zscore_mean", "layer": "X"}, scale="z_groups",
                                  limits=[None, 5])}
    answer = run(document("review_zz", plots, grouping()), path)
    raw = np.array(number(answer, "cell-gene-zz#matrix", "stat.zscore_mean", "values")["value"], dtype=np.float64)
    lo = number(answer, "cell-gene-zz#matrix", "scale.z_groups", "lo")
    hi = number(answer, "cell-gene-zz#matrix", "scale.z_groups", "hi")
    assert _given_or_why(lo) or (lo["value"], hi["value"]) == (f32(raw.min()), f32(raw.max())), (lo, hi)
    got = number(answer, "cell-gene-zz#range", "cellgene.range", "lo"), number(answer, "cell-gene-zz#range", "cellgene.range", "hi")
    assert _given_or_why(got[0]) or (got[0]["value"], got[1]["value"]) == (-5.0, 5.0), got


def _turned_off(path, reader, name, grouping_config, axis):
    """mean_vs_rest of two genes when group_a is not drawn: the page narrows the reply to the groups that are on (drawn-groups.js)."""
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": UP[0]}, {"gene": UP[1]}], axis=axis, color={"stat": "mean_vs_rest", "layer": "X"})}
    answer = run(document(name, plots, grouping_config), path)
    sizes, m = moments(reader, path, grouping_config, [gene(g, "X", 0) for g in UP[:2]])
    assert len(sizes) == 3                                          # group_a, group_b, group_c
    on = [1, 2]                                                     # group_b and group_c
    narrowed = np.ravel([core.statistic_column("mean_vs_rest", m[i][on], len(on), sizes[on]) for i in range(2)])
    out = number(answer, "cell-gene-o#matrix", "stat.mean_vs_rest", "values")
    assert _given_or_why(out) or out == held("float64[]", narrowed), out


def test_page_leaves_out_a_group_the_grouping_hides(path, reader):
    """``visible`` of the grouping (a display field, never sent) turns group_a off for every plot that uses it."""
    _turned_off(path, reader, "review_visible", grouping(unticked=(), visible={"mode": "except", "keys": [["c:group_a"]]}), None)


def test_page_leaves_out_a_group_the_plot_unticks(path, reader):
    """The plot's own Choose levels (``cellAxis.unticked``) turns group_a off for this plot."""
    _turned_off(path, reader, "review_plot_unticked", grouping(unticked=()), {"unticked": ["c:group_a"]})


def _box_lists(monkeypatch):
    """The registry as it declares a box's numbers once it gives one entry for each box: a list of each scalar output."""
    from annzarro.agent.plotspec import evaluate
    from annzarro.agent.plotspec.evaluators import cellgene
    real = facts.rules

    def rules():
        registry = real()
        for name, out in registry["cellgene.boxes"]["outputs"].items():
            if name in cellgene._BOX_NUMBERS and not out["kind"].endswith("[]"):
                out["kind"] += "[]"
        return registry
    monkeypatch.setattr(facts, "rules", rules)


def _one_group():
    return grouping(rest="exclude", unticked=("c:group_b", "c:group_c"))


def test_page_holds_a_run_of_single_genes_in_one_section(path):
    """sections.js planFeatures: consecutive single genes are ONE section (``runStart``), so group_genes has one box per group over all three."""
    sections = [{"gene": UP[0]}, {"gene": UP[1]}, {"gene": UP[2]}]
    plots = {"cell-gene-b": plot("cell-gene-b", sections, mode="box", boxes="group_genes", color={"stat": "mean", "layer": "X"})}
    answer = run(document("page_boxes_run", plots, _one_group()), path)
    assert number(answer, "cell-gene-b#boxes", "cellgene.boxes", "n")["value"] == 3


def _two_sections():
    more = {"gene-signature-a": cs.signature("gene-signature-a", UP[:3], ()), "gene-signature-b": cs.signature("gene-signature-b", UP[3:5], ())}
    sections = [{"source": "gene-signature-a", "rows": "genes"}, {"source": "gene-signature-b", "rows": "genes"}]
    plots = {"cell-gene-b": plot("cell-gene-b", sections, mode="box", boxes="group_genes", color={"stat": "mean", "layer": "X"})}
    return document("page_boxes_sections", plots, _one_group(), **more)


def test_page_makes_a_box_per_section_and_group(path, monkeypatch):
    """box-summary.js boxesOf ``group_genes``: one box per section and group. One group and two sections are two boxes (of 3 and 2 values):
    the registry's scalar outputs have no place for them, a list declaration has one entry each."""
    answer = run(_two_sections(), path)
    assert number(answer, f"{GROUPING}#groups", "groups.build", "groups")["value"] == ["group_a"]
    out = number(answer, "cell-gene-b#boxes", "cellgene.boxes", "n")
    assert out["value"] is None and out["why"] == "refused", out          # two boxes of 3 and 2 values; never one box of n=5
    _box_lists(monkeypatch)
    out = number(run(_two_sections(), path), "cell-gene-b#boxes", "cellgene.boxes", "n")
    assert out["value"] == [3, 2], out


def test_page_every_declared_output_is_given_or_says_why(path):
    """design 11: each output a rule declares is a number or says why. Boxes over cells, several boxes, a 3D height statistic."""
    sections = [{"gene": UP[0]}, {"gene": UP[1]}]
    plots = {"cell-gene-w1": plot("cell-gene-w1", sections, mode="box", boxes="gene_cells", color={"stat": "mean", "layer": "X"}),
             "cell-gene-w2": plot("cell-gene-w2", sections, mode="box", boxes="gene_groups", color={"stat": "mean", "layer": "X"}),
             "cell-gene-w3": plot("cell-gene-w3", sections, view="3d", height={"stat": "sd", "layer": "X"}, color={"stat": "mean", "layer": "X"})}
    answer = run(document("review_absent", plots, grouping()), path)
    registry = facts.rules()
    missing = []
    for node_id, node in answer["nodes"].items():
        if not node_id.startswith("cell-gene-w"):
            continue
        made = node.get("numbers") or {}
        for step in node.get("steps") or []:
            rule = step["rule"].partition("@")[0]
            for name, out in (registry.get(rule) or {}).get("outputs", {}).items():
                if out.get("by") == "page":
                    continue
                if name not in (made.get(step["rule"]) or {}):
                    missing.append((node_id, rule, name))
    assert not missing, missing[:12]


# ------------------------------------------------------------------------------------------------ the page's settings, held to the page

VECTORS = Path(__file__).resolve().parents[2] / "data" / "cell_gene_settings_vectors.json"


def test_the_ports_of_the_normaliser_and_the_style_equal_the_page():
    """``_scaling_of`` and ``_centre_of`` against tests/js/cell-gene-settings-vectors.test.mjs, which writes what ``normalizeCellGene`` and
    ``barSettings`` make of each configuration."""
    from annzarro.agent.plotspec import evaluate
    from annzarro.agent.plotspec.evaluators import cellgene
    from annzarro.agent.plotspec.evaluators import _normalize
    cases = json.loads(VECTORS.read_text())["cases"]
    assert len(cases) == 350
    assert any(c["config"].get("colorScale") == "Bluered" and c["center"] is not None for c in cases)
    assert any(c["config"]["color"]["stat"] == "pct_expressing" and c["center"] == 0.2 for c in cases)          # an old id is an unknown one: its style is read
    for case in cases:
        config = _normalize.normalize_cell_gene(case["config"])             # the raw stored configuration, normalised as the page does first
        color = cellgene._statistic(config["color"])
        scaling = cellgene._scaling_of(config)
        assert (scaling, cellgene._centre_of(config, color, scaling)) == (case["scale"], case["center"]), config


# ------------------------------------------------------------------------------------------------ groups the page does not draw

def _says_why(out):
    return out.get("value") is None and out.get("why") == "refused" and out.get("reason") == "groups_turned_off"


@pytest.mark.parametrize("name, grouping_config, axis", [
    ("visible, only", grouping(unticked=(), visible={"mode": "only", "keys": [["c:group_b"]]}), None),
    ("an 0.8.2 entry's off", grouping(unticked=(), groupOverrides=[{"name": "A", "key": ["c:group_a"], "off": True}]), None),
    ("unticked on the plot", grouping(unticked=()), {"unticked": ["c:group_a"]}),
    ("fixed on the plot", grouping(unticked=()), {"fixed": True, "ticked": ["c:group_b"]}),
    ("an older link's levels", grouping(unticked=()), {"levels": ["c:group_b"]}),
])
def test_a_group_turned_off_in_any_stored_way_is_refused(path, name, grouping_config, axis):
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": UP[0]}], axis=axis, color={"stat": "mean_vs_rest", "layer": "X"})}
    answer = run(document("off_" + name.split()[0], plots, grouping_config), path)
    assert _says_why(number(answer, "cell-gene-o#matrix", "stat.mean_vs_rest", "values")), name


def test_a_group_turned_off_in_an_upstream_grouping_is_refused(path):
    """An inner grouping's level that is off turns off every group of this one that has it (grouping-order.js ``offBy``)."""
    inner = {"id": "cell-grouping-in", "version": 1, "partitionings": [{"source": POP}], "visible": {"mode": "except", "keys": [["c:group_a"]]}}
    outer = {"id": GROUPING, "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": "cell-grouping-in"}}]}
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": UP[0]}], color={"stat": "mean", "layer": "X"})}
    answer = run(document("off_upstream", plots, outer, **{"cell-grouping-in": inner}), path)
    assert _says_why(number(answer, "cell-gene-o#matrix", "stat.mean", "values"))


def test_a_grouping_with_every_group_on_is_not_refused(path):
    """The refusal is for a group turned off: ``ticked`` alone (the default mode), an empty ``except`` list and the server's own ``unticked`` are on."""
    axis = {"ticked": ["c:group_a"]}
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": UP[0]}], axis=axis, color={"stat": "mean", "layer": "X"})}
    answer = run(document("off_none", plots, grouping(visible={"mode": "except", "keys": []})), path)
    assert number(answer, "cell-gene-o#matrix", "stat.mean", "values")["value"] is not None


def test_an_off_entry_the_page_ignores_is_not_refused(path):
    """normalizeGrouping keeps an 0.8.2 ``off`` only on an entry with a name (``groupOverrides`` entries without one are dropped): the page draws every group."""
    plots = {"cell-gene-o": plot("cell-gene-o", [{"gene": UP[0]}], color={"stat": "mean", "layer": "X"})}
    answer = run(document("off_nameless", plots, grouping(unticked=(), groupOverrides=[{"key": ["c:group_a"], "off": True}])), path)
    assert number(answer, "cell-gene-o#matrix", "stat.mean", "values")["value"] is not None


# ------------------------------------------------------------------------------------------------ the page's scaling and range

def test_a_z_scale_under_zscore_mean_has_no_drawn_number(path):
    """The page deletes the Scale, so ``scale.z_groups`` says why and the range is that of the unscaled values, centred on 0 (Max 5: -5..5)."""
    plots = {"cell-gene-zz": plot("cell-gene-zz", [{"gene": g} for g in UP[:3]], color={"stat": "zscore_mean", "layer": "X"}, scale="z_groups",
                                  limits=[None, 5])}
    answer = run(document("scale_dropped", plots, grouping()), path)
    out = number(answer, "cell-gene-zz#matrix", "scale.z_groups", "lo")
    assert out["value"] is None and out["why"] == "refused" and out["reason"] == "scale_not_drawn", out


@pytest.mark.parametrize("channel", ["color", "size"])
def test_an_old_statistic_id_has_no_number(path, channel):
    """The page no longer reads the old id: no matrix number stands under it or under the statistic it once meant."""
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": UP[0]}], **{channel: {"stat": "pct_expressing", "layer": "X"}})}
    answer = run(document("old_id", plots, grouping()), path)
    made = answer["nodes"]["cell-gene-p#matrix"].get("numbers") or {}
    assert not [rule for rule in made if "expressing" in rule or "fraction" in rule], made


def test_the_colour_range_holds_the_one_row_sections_on_the_genes_quantity(path):
    """draw.js colourRange over the rows that share the genes' bar: a one-row section on the same quantity (the share expressing ANY gene, at least
    each gene's share) sets the top of the range."""
    sig = {"gene-signature-m": cs.signature("gene-signature-m", UP[:4], ())}
    plots = {"cell-gene-r": plot("cell-gene-r", [{"source": "gene-signature-m", "rows": "both"}], color={"stat": "fraction_of_cells", "layer": "X"},
                                 limits=[0, None])}
    answer = run(document("range_set", plots, grouping(), **sig), path)
    genes = np.asarray(number(answer, "cell-gene-r#matrix", "stat.fraction_of_cells", "values")["value"])
    one = np.asarray(number(answer, "cell-gene-r#set", "row.fraction_of_cells", "values")["value"])
    assert one.max() > genes.max()                                   # the case has a set row above every gene row
    assert number(answer, "cell-gene-r#range", "cellgene.range", "hi")["value"] == float(np.float32(one.max()))


# ------------------------------------------------------------------------------------------------ the mutations: each must fail a test

def _case_names():
    return ["centre", "z_scale", "groups_off", "boxes", "range_rows", "threshold"]


def test_a_mutation_fails_a_test(path, reader, monkeypatch):
    """Each fix of the family is undone in turn; the named test then fails on its assertion."""
    from annzarro.agent.plotspec import evaluate
    from annzarro.agent.plotspec.evaluators import cellgene

    def fails(test, *args):
        with pytest.raises(AssertionError):
            test(*args)

    with monkeypatch.context() as mp:                                                  # the stored Center applied as it is
        mp.setattr(cellgene, "_centre_of", lambda config, color, scaling: config.get("center") if cellgene._is_number(config.get("center")) else None)
        fails(test_page_centre_is_ignored_on_a_non_diverging_map, path, reader)
        fails(test_the_ports_of_the_normaliser_and_the_style_equal_the_page)
    with monkeypatch.context() as mp:                                                  # the raw `scale`, a z Scale under zscore_mean kept
        mp.setattr(cellgene, "_scaling_of", lambda config: config.get("scale") if config.get("scale") in cellgene.stats_ref.SCALINGS else "none")
        real = evaluate._normalize.config_of
        mp.setattr(evaluate._normalize, "config_of",                                       # the page's normaliser deletes that scale: put it back
                   lambda panel, stored: {**real(panel, stored), **({"scale": stored["scale"]} if "scale" in (stored or {}) else {})})
        fails(test_a_z_scale_under_zscore_mean_has_no_drawn_number, path)
    with monkeypatch.context() as mp:                                                  # Bluered not a diverging map
        mp.setattr(cellgene, "_DIVERGING", ("RdBu", "Picnic"))
        fails(test_the_ports_of_the_normaliser_and_the_style_equal_the_page)
    with monkeypatch.context() as mp:                                                  # every group of the groups node is drawn
        mp.setattr(cellgene, "_refuse_groups_off", lambda ctx, config, grouping_panel: None)
        fails(test_page_leaves_out_a_group_the_grouping_hides, path, reader)
        fails(test_page_leaves_out_a_group_the_plot_unticks, path, reader)
        fails(test_a_group_turned_off_in_an_upstream_grouping_is_refused, path)
    with monkeypatch.context() as mp:                                                  # the cell axis' own choice is not read
        mp.setattr(cellgene, "_axis_turns_off", lambda axis: False)
        fails(test_page_leaves_out_a_group_the_plot_unticks, path, reader)
    with monkeypatch.context() as mp:                                                  # a run of single genes is not one section
        mp.setattr(cellgene, "_section_of", lambda entries: list(range(len(entries))))
        fails(test_page_holds_a_run_of_single_genes_in_one_section, path)
    with monkeypatch.context() as mp:                                                  # one box over every row of every section
        mp.setattr(cellgene, "_section_of", lambda entries: [0] * len(entries))
        fails(test_page_makes_a_box_per_section_and_group, path, monkeypatch)
    with monkeypatch.context() as mp:                                                  # the set rows left out of the range
        real = cellgene.page_ref.color_range
        mp.setattr(cellgene.page_ref, "color_range", lambda values, rows=None, *a: real(values, [r for r in (rows or []) if r < 4], *a))
        fails(test_the_colour_range_holds_the_one_row_sections_on_the_genes_quantity, path)
    with monkeypatch.context() as mp:                                                  # the grouping's threshold ignored
        mp.setattr(cellgene, "_threshold_of", lambda fields: 0)
        fails(test_independent_moments_statistics_z_pooled_and_range, path, reader)
