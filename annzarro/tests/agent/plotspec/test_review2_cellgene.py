"""Round-2 review probes of the cellgene evaluator (M3b lane 10), with data and configurations of their own.

Each ``test_page_*`` passes when the evaluator gives the number the page draws, or says why it gives none. The page's number is derived here
without the evaluator: moments from the product's grouping request (``core/cell_groups``, ``core/group_features``), statistics from
``core/group_statistics``, and the page's rules (normalizeCellGene, levelState, drawnColourRange, boxesOf) written out where stated.
"""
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

GENES = st.GENES
POP = cs.obs("population")
GROUPING = "cell-grouping-v"


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review2_cellgene") / "store.zarr")


@pytest.fixture(scope="module")
def reader(path):
    return get_reader(str(path))


def grouping(**more):
    return {"id": GROUPING, "version": 1, "partitionings": [{"source": POP}], **more}


def plot(panel_id, sections, axis=None, **config):
    return {"id": panel_id, "version": 1, "mode": "dots", "cellAxis": {"type": "cell-group", "key": GROUPING, **(axis or {})},
            "sections": sections, **config}


def document(name, plots, grouping_config, **more):
    return cs.case(name, {GROUPING: grouping_config, **more, **plots}, ["signature_up_down"])["document"]


def moments(reader, path, grouping_config, features):
    body = {"shape": "grouping", "partitionings": grouping_config["partitionings"],
            "features": [{"id": f"x{i}", **f} for i, f in enumerate(features)]}
    plan = gf.plan(reader, str(path), cg.parse_request(body))
    result = None
    for event, payload in gf.compute(plan, None):
        if event == "result":
            result = payload
    assert result is not None and result.refused is None
    return np.array([g["n"] for g in result.grouping.groups], dtype=np.float64), np.asarray(result.feature_moments, dtype=np.float64)


def gene(name, layer, above=0):
    return {"kind": "gene", "name": name, "layer": layer, "detect_above": above}


def f32(x):
    return float(np.float32(x))


def given_or_why(out):
    return out.get("why") is not None


def pair(answer, element):
    lo = number(answer, element, "cellgene.range", "lo")
    hi = number(answer, element, "cellgene.range", "hi")
    return lo, hi


# ------------------------------------------------------------------------------------------------ an old link's statistic id

def test_page_reads_an_old_statistic_id_as_its_new_one(path, reader):
    """sections.js normalizeCellGene -> cleanStatistic: ``pct_expressing`` (an old link's id, STATISTIC_ALIASES in cell-grouping.js) is read
    as ``fraction_of_cells``, and its stored ``limits`` and ``center`` are dropped (13.3, ``oldOf``). Node: normalizeCellGene({color:
    {stat: 'pct_expressing', layer: 'counts'}, limits: [null, 3]}) gives color.stat fraction_of_cells and barSettings {} (no max).
    So the page's genes' bar is min..max of fraction_of_cells over the three genes on counts."""
    genes = GENES[20:23]
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": g} for g in genes], color={"stat": "pct_expressing", "layer": "counts"},
                                 limits=[None, 3])}
    answer = run(document("review2_alias", plots, grouping()), path, strict=False)
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in genes])
    G = len(sizes)
    raw = np.ravel([core.statistic_column("fraction_of_cells", m[i], G, sizes) for i in range(len(genes))])
    lo, hi = pair(answer, "cell-gene-p#range")
    assert given_or_why(lo) or (lo["value"], hi["value"]) == (f32(raw.min()), f32(raw.max())), (lo, hi, raw.min(), raw.max())


def test_page_centres_an_old_statistic_id_under_a_z_scale_on_zero(path, reader):
    """The same old id under z_pooled with a stored Center 1.5 and Max 3: the page drops Center and Max (oldOf), and the z Scale with no map
    picked centres on 0 (styleOf). The range is symmetric about 0 over the z_pooled fraction_of_cells."""
    genes = GENES[20:23]
    plots = {"cell-gene-p": plot("cell-gene-p", [{"gene": g} for g in genes], color={"stat": "pct_expressing", "layer": "counts"},
                                 scale="z_pooled", center=1.5, limits=[None, 3])}
    answer = run(document("review2_alias_z", plots, grouping()), path, strict=False)
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in genes])
    G, R = len(sizes), len(genes)
    raw = np.ravel([core.statistic_column("fraction_of_cells", m[i], G, sizes) for i in range(R)])
    scaled = core.scale(raw, R, G, "z_pooled", [core.pooled_reference(m[i]) for i in range(R)])
    finite = scaled[np.isfinite(scaled)]
    half = max(abs(finite.max()), abs(finite.min()))
    lo, hi = pair(answer, "cell-gene-p#range")
    assert given_or_why(lo) or (lo["value"], hi["value"]) == (f32(-half), f32(half)), (lo, hi, -half, half)


# ------------------------------------------------------------------------------------------------ the Bluered map is diverging

def test_page_centres_a_range_on_the_bluered_map(path, reader):
    """options.js ``DIVERGING_SCALES`` holds Bluered with RdBu and Picnic: a stored Center 0.2 on it applies, so the genes' bar is symmetric about
    0.2 over the mean of three genes on counts."""
    genes = GENES[20:23]
    plots = {"cell-gene-b": plot("cell-gene-b", [{"gene": g} for g in genes], color={"stat": "mean", "layer": "counts"}, colorScale="Bluered",
                                 center=0.2)}
    answer = run(document("review2_bluered", plots, grouping()), path, strict=False)
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in genes])
    raw = np.ravel([core.statistic_column("mean", m[i], len(sizes), sizes) for i in range(len(genes))])
    half = max(abs(raw.max() - 0.2), abs(0.2 - raw.min()))
    lo, hi = pair(answer, "cell-gene-b#range")
    assert given_or_why(lo) is False and (lo["value"], hi["value"]) == (f32(0.2 - half), f32(0.2 + half)), (lo, hi, raw.min(), raw.max())


# ------------------------------------------------------------------------------------------------ an older link's levels beside an empty ticked list

def test_page_reads_levels_when_the_ticked_list_is_empty(path, reader):
    """plot-levels.js axisWithLevels drops an empty (or invalid) ``ticked`` list, so ``levels`` stays and reads as ``ticked`` + ``fixed``
    (levelState). Node: normalizeCellGene({cellAxis: {..., ticked: [], levels: ['c:group_b']}}) -> keptSet = {c:group_b}. The page draws group_b
    and group_c only; mean_vs_rest over those two. The evaluator must give that or refuse (groups_turned_off)."""
    genes = GENES[24:26]
    axis = {"ticked": [], "levels": ["c:group_b", "c:group_c"]}
    plots = {"cell-gene-l": plot("cell-gene-l", [{"gene": g} for g in genes], axis=axis, color={"stat": "mean_vs_rest", "layer": "X"})}
    answer = run(document("review2_levels", plots, grouping()), path, strict=False)
    sizes, m = moments(reader, path, grouping(), [gene(g, "X") for g in genes])
    assert len(sizes) == 3
    on = [1, 2]
    narrowed = np.ravel([core.statistic_column("mean_vs_rest", m[i][on], len(on), sizes[on]) for i in range(len(genes))])
    out = number(answer, "cell-gene-l#matrix", "stat.mean_vs_rest", "values")
    assert given_or_why(out) or out == held("float64[]", narrowed), out


# ------------------------------------------------------------------------------------------------ a plot with no genes' bar

def test_page_range_of_a_plot_whose_only_rows_have_their_own_bar(path, reader):
    """draw.js colourBars: unscaled, a one-row section under Sum (rows_sum) has a quantity of its own, so it gets its own bar, which takes no
    Min, Max or Center; drawnColourRange then reads ``bars[0]`` (there is no genes' bar). With Max 50 stored, the page's range is the set row's own
    min..max. The evaluator must give that, or say why."""
    sig_genes = GENES[26:29]
    more = {"gene-signature-s": cs.signature("gene-signature-s", sig_genes, ())}
    plots = {"cell-gene-s": plot("cell-gene-s", [{"source": "gene-signature-s", "rows": "set"}], color={"stat": "sum", "layer": "counts"},
                                 limits=[None, 50])}
    answer = run(document("review2_ownbar", plots, grouping(), **more), path, strict=False)
    sizes, m = moments(reader, path, grouping(), [gene(g, "counts") for g in sig_genes])
    G = len(sizes)
    one = core.combine_rows("rows_sum", "sum", [m[i] for i in range(len(sig_genes))], G)
    one = np.asarray(one, dtype=np.float64)
    lo, hi = pair(answer, "cell-gene-s#range")
    assert given_or_why(lo) or (lo["value"], hi["value"]) == (f32(np.nanmin(one)), f32(np.nanmax(one))), (lo, hi, one)


# ------------------------------------------------------------------------------------------------ boxes of a mixed run

def _box_lists(monkeypatch):
    from annzarro.agent.plotspec.evaluators import cellgene
    real = facts.rules

    def rules():
        registry = real()
        for name, out in registry["cellgene.boxes"]["outputs"].items():
            if name in cellgene._BOX_NUMBERS and not out["kind"].endswith("[]"):
                out["kind"] += "[]"
        return registry
    monkeypatch.setattr(facts, "rules", rules)


def test_page_boxes_of_single_signature_single_single(path, reader, monkeypatch):
    """box-summary.js boxesOf group_genes, keyed by the row's section index, which planFeatures sets to ``runStart`` for a single gene: the
    sections (single A), (signature of 2), (single B, single C) are three sections. Two groups (group_c unticked server-side) -> six boxes, in
    section order then group order, holding 1, 2, 2 values; the median of each is checked against the matrix."""
    sig_genes = GENES[30:32]
    more = {"gene-signature-m": cs.signature("gene-signature-m", sig_genes, ())}
    singles = [GENES[33], GENES[34], GENES[35]]
    sections = [{"gene": singles[0]}, {"source": "gene-signature-m", "rows": "genes"}, {"gene": singles[1]}, {"gene": singles[2]}]
    g_config = {"id": GROUPING, "version": 1, "partitionings": [{"source": POP, "unticked": ["c:group_c"], "rest": "exclude"}]}
    plots = {"cell-gene-b": plot("cell-gene-b", sections, mode="box", boxes="group_genes", color={"stat": "mean", "layer": "X"})}
    _box_lists(monkeypatch)
    answer = run(document("review2_boxes", plots, g_config, **more), path, strict=False)
    order = [singles[0], *sig_genes, singles[1], singles[2]]
    sizes, m = moments(reader, path, g_config, [gene(g, "X") for g in order])
    G = len(sizes)
    assert G == 2
    table = np.vstack([core.statistic_column("mean", m[i], G, sizes) for i in range(len(order))])
    blocks = [[0], [1, 2], [3, 4]]
    n = [len(b) for b in blocks for _ in range(G)]
    medians = [float(np.median(table[b, g])) for b in blocks for g in range(G)]
    got_n = number(answer, "cell-gene-b#boxes", "cellgene.boxes", "n")
    assert given_or_why(got_n) or got_n["value"] == n, got_n
    got_m = number(answer, "cell-gene-b#boxes", "cellgene.boxes", "median")
    assert given_or_why(got_m) or np.allclose(got_m["value"], medians), (got_m, medians)
