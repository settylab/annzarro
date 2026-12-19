"""The numbers of the Cell-Gene family: ``stat.*``, ``scale.*``, ``row.*`` and ``cellgene.range`` (design-0100-plot-spec.md 11; M3B-PLAN lane 10).

Each number the evaluator gives is held to what the product computes, derived here without the evaluator: the moments come from a
``grouping`` request with ``features`` run through ``core/cell_groups`` and ``core/group_features`` (``parse_request``, ``plan``, ``compute``, as
the route runs them), the statistics, scalings and one-row combinations from ``core/group_statistics`` (the product's port, held equal to the
page), the colour range from numpy. The features of each panel are written out by hand from its configuration, so the planner of the evaluator
is checked against what the page asks for, not against itself.

The groups of the cell axis are another node's output (``groups.build``): here a stand-in evaluator, which runs the product's grouping,
gives them, and another stands in for the subset's rows. Every other node runs as it is.

``MUTATIONS`` at the end: each wrong parameter mapping or wrong rule, applied to the evaluator, fails one of the checks above.
"""
import numpy as np
import pytest

from annzarro.agent import facts
from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import cellgene
from annzarro.agent.plotspec.reference import stats as stats_ref
from annzarro.core import cell_groups as cg
from annzarro.core import get_reader
from annzarro.core import group_features as gf
from annzarro.core import group_statistics as core
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec.numbers_helpers import held, run

UP, DOWN = st.SIGNATURE["up"], st.SIGNATURE["down"]
POP = cs.obs("population")
SUBSET = {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("cellgene") / "store.zarr")


@pytest.fixture(scope="module")
def reader(path):
    return get_reader(str(path))


# ------------------------------------------------------------------------------------------------ stand-ins for other families

def _grouping_of(reader, path, config, rows):
    """The product's grouping of a Cell Grouping panel's stored configuration: ``(names, codes)`` as ``groups.build`` gives them."""
    parts = [{k: p[k] for k in ("source", "unticked", "rest", "levels") if k in p} for p in config["partitionings"]]
    plan = cg.plan(reader, str(path), cg.parse_request({"shape": "grouping", "partitionings": parts}))
    for event, payload in cg.compute(plan, rows):
        if event == "result":
            grouping = payload
    names = [" | ".join(g["key"]) for g in grouping.groups]
    codes = grouping.codes.astype(np.int32)
    codes[codes >= len(names)] = -1
    return names, codes, grouping


@pytest.fixture
def stand_ins(monkeypatch, reader, path):
    """``groups.build`` runs the product's grouping; ``subset.rank`` sets the shown rows when the subset names a size."""
    def groups_build(ctx, node_id, node, step):
        if not node_id.endswith("#groups"):
            return {}
        names, codes, _ = _grouping_of(reader, path, ctx.config(node["panel"]), ctx.rows)
        return {"codes": codes, "groups": names}

    def subset_rank(ctx, node_id, node, step):
        ctx.rows = st.fixture_subset(step["n"], step["seed"]) if step.get("n") else None
        return {}

    monkeypatch.setitem(ev.EVALUATORS, "groups.build", groups_build)
    monkeypatch.setitem(ev.EVALUATORS, "subset.rank", subset_rank)


# ------------------------------------------------------------------------------------------------ what the product computes

def product(reader, path, config, features, rows=None):
    """``(sizes, moments)``: the groups' cell counts and a float64 ``[len(features), groups, 5]``, from the product's own grouping request."""
    parts = [{k: p[k] for k in ("source", "unticked", "rest", "levels") if k in p} for p in config["partitionings"]]
    body = {"shape": "grouping", "partitionings": parts, "features": [{"id": f"f{i}", **f} for i, f in enumerate(features)]}
    plan = gf.plan(reader, str(path), cg.parse_request(body))
    result = None
    for event, payload in gf.compute(plan, rows):
        if event == "result":
            result = payload
    assert result.refused is None
    assert [f["status"] for f in result.features] == ["ok"] * len(features)
    return np.array([g["n"] for g in result.grouping.groups], dtype=np.float64), result.feature_moments


def gene(name, layer="X", above=0, z=None):
    wire = {"kind": "gene", "name": name, "layer": layer, "detect_above": above}
    return {**wire, "detect_above": 0, "transform": "zscore", "clip": z} if z else wire


def score(genes, column, layer, down=(), above=0, **recipe):
    return {"kind": "score", "recipe": {"genes": list(genes), "down": list(down), "version": 1, **recipe}, "column": column, "layer": layer, "above": above}


def column(stat, m, sizes):
    return core.statistic_column(stat, m, len(sizes), sizes)


#: What an output holds on both sides while the registry does not declare it (the rules lane declares the outputs this family adds): such an output is
#: checked once it is declared, with no change here.
UNDECLARED = "undeclared"


def declared(rule, name):
    return name in facts.rules()[rule]["outputs"]


def number(answer, element, rule, name):
    return nh.number(answer, element, rule, name) if declared(rule, name) else UNDECLARED


def expected(rule, name, array):
    """An array as the answer holds the output (the registry's kind: a grid keeps its shape, a list is flat)."""
    if not declared(rule, name):
        return UNDECLARED
    kind = facts.rules()[rule]["outputs"][name]["kind"]
    array = np.asarray(array, dtype=np.float64)
    return held(kind, array if kind == "grid" else array.reshape(-1))


def same_extent(answer, node, rule, array):
    """The ``lo`` and ``hi`` of a scaling are the least and greatest finite scaled value, as float32."""
    lo, hi = extent(array)
    assert (number(answer, node, rule, "lo")["value"], number(answer, node, rule, "hi")["value"]) == (float(np.float32(lo)), float(np.float32(hi)))


def extent(values):
    finite = np.asarray(values)[np.isfinite(values)]
    return float(finite.min()), float(finite.max())


# ------------------------------------------------------------------------------------------------ the documents

def signature(panel_id, genes, down=()):
    return cs.signature(panel_id, genes, down)


def grouping(rest=None):
    part = {"source": POP, "unticked": ["c:group_c"], **({"rest": rest} if rest else {})}
    return {"id": "cell-grouping-g", "version": 1, "partitionings": [part]}


def gene_plot(panel_id, sections, **config):
    return {"id": panel_id, "version": 1, "mode": "dots", "cellAxis": {"type": "cell-group", "key": "cell-grouping-g"}, "sections": sections, **config}


def doc(name, plots, grouping_config=None, subset=None, **configs):
    configs = {"cell-grouping-g": grouping_config or grouping(), **configs, **plots}
    return cs.case(name, configs, ["signature_up_down"], subset=subset)["document"]


def down_document():
    """A signature with down genes under five rules (one panel each), one without, single genes, three scalings and a colour range."""
    sig = {"gene-signature-d": signature("gene-signature-d", UP[:3], DOWN[:2]), "gene-signature-n": signature("gene-signature-n", UP[:3])}
    both_d = [{"source": "gene-signature-d", "rows": "both"}]
    both_n = [{"source": "gene-signature-n", "rows": "both"}, {"gene": "gene_20"}]
    plots = {
        "cell-gene-p1": gene_plot("cell-gene-p1", both_d, color={"stat": "mean", "layer": "X"}, size={"stat": "fraction_of_cells", "layer": "counts"}),
        "cell-gene-p2": gene_plot("cell-gene-p2", both_d, color={"stat": "zscore_mean", "layer": "X"}, size={"stat": "count"}),
        "cell-gene-p3": gene_plot("cell-gene-p3", both_n, color={"stat": "sum", "layer": "X"}, size={"stat": "sd", "layer": "counts"}, scale="group"),
        "cell-gene-p4": gene_plot("cell-gene-p4", both_n, color={"stat": "mean_vs_rest", "layer": "X"},
                                  size={"stat": "mean_expressing", "layer": "counts", "detect_above": 2}, scale="var"),
        "cell-gene-p5": gene_plot("cell-gene-p5", both_d, color={"stat": "mean", "layer": "X"}, size={"stat": "fraction_of_cells", "layer": "counts"},
                                  limits=[-5, None], center=0.2),
    }
    return doc("cellgene_down", plots, **sig)


# ------------------------------------------------------------------------------------------------ the checks (each a function: a mutation runs it)

def check_dots(path, reader):
    """The dots_signature case: five moments, ``z_groups`` and ``z_pooled``, a one-row section, a group turned off."""
    document = next(c["document"] for c in cs.CASES if c["name"] == "dots_signature")
    answer = run(document, path)
    config = document["view"]["layout"]["panelConfigs"]["cell-grouping-g"]
    features = [gene(g) for g in UP] + [gene(g, "counts") for g in UP] + [score(UP[:1], "fraction_of_genes", "counts", detect_above=0.0)]
    sizes, m = product(reader, path, config, features)
    G = len(sizes)
    means = np.array([column("mean", m[i], sizes) for i in range(8)])
    fractions = np.array([column("fraction_of_cells", m[8 + i], sizes) for i in range(8)])
    one_mean = core.combine_rows("rows_mean", "mean", [m[0]], G)                       # the one-row section: the mean of its one gene's means
    one_fraction = column("fraction_of_cells", m[16], sizes)                           # the share expressing any gene: the score's moments
    for panel, scaling in (("cell-gene-a", "z_groups"), ("cell-gene-b", "z_pooled")):
        node = f"{panel}#matrix"
        assert number(answer, node, "stat.mean", "values") == expected("stat.mean", "values", means)
        assert number(answer, node, "stat.fraction_of_cells", "values") == expected("stat.fraction_of_cells", "values", fractions)
        raw = np.vstack([means, one_mean])
        refs = [core.pooled_reference(m[i]) for i in range(8)] + [core.across_groups(raw.reshape(-1), 8, G)]
        scaled = core.scale(raw.reshape(-1), 9, G, scaling, refs if scaling == "z_pooled" else None)
        assert number(answer, node, f"scale.{scaling}", "values") == expected(f"scale.{scaling}", "values", scaled)
        same_extent(answer, node, f"scale.{scaling}", scaled)
        if scaling == "z_pooled":                  # the references of the rows: the genes' pooled mean and SD, the set row's those of its groups
            assert number(answer, node, "scale.z_pooled", "pooled_mean") == expected("scale.z_pooled", "pooled_mean", [r[0] for r in refs])
            assert number(answer, node, "scale.z_pooled", "pooled_sd") == expected("scale.z_pooled", "pooled_sd", [r[1] for r in refs])
        assert number(answer, f"{panel}#set", "row.mean", "values") == expected("row.mean", "values", [one_mean])
        assert number(answer, f"{panel}#set", "row.fraction_of_cells", "values") == expected("row.fraction_of_cells", "values", [one_fraction])
    return answer


def check_down(path, reader):
    """Down genes: a section lists its down genes as rows, a set with down genes reads the signature's mean score; five rules, the scalings."""
    answer = run(down_document(), path)
    config = grouping()["partitionings"]
    config = {"partitionings": config}
    genes_d = UP[:3] + DOWN[:2]
    # p1: mean, fraction_of_cells; the set row is the signature's mean score (down genes), the size the share expressing any up gene
    features = [gene(g) for g in genes_d] + [gene(g, "counts") for g in genes_d] + [
        score(UP[:3], "mean", "X", DOWN[:2]), score(UP[:3], "fraction_of_genes", "counts", detect_above=0.0)]
    sizes, m = product(reader, path, config, features)
    five = range(5)
    assert number(answer, "cell-gene-p1#matrix", "stat.mean", "values") == expected(
        "stat.mean", "values", [column("mean", m[i], sizes) for i in five])
    assert number(answer, "cell-gene-p1#matrix", "stat.fraction_of_cells", "values") == expected(
        "stat.fraction_of_cells", "values", [column("fraction_of_cells", m[5 + i], sizes) for i in five])
    assert number(answer, "cell-gene-p1#set", "row.downMean", "values") == expected("row.downMean", "values", [column("mean", m[10], sizes)])
    assert number(answer, "cell-gene-p1#set", "row.fraction_of_cells", "values") == expected(
        "row.fraction_of_cells", "values", [column("fraction_of_cells", m[11], sizes)])
    # p5: the colour range of the genes' bar: Min -5, Max the data's; the stored Center 0.2 is left out, as the page does on the default map (Reds,
    # not diverging: options.js styleOf)
    raw = np.vstack([[column("mean", m[i], sizes) for i in five], [column("mean", m[10], sizes)]])
    lo, hi = -5.0, float(raw[np.isfinite(raw)].max())
    got = number(answer, "cell-gene-p5#range", "cellgene.range", "lo"), number(answer, "cell-gene-p5#range", "cellgene.range", "hi")
    assert (got[0]["value"], got[1]["value"]) == (float(np.float32(lo)), float(np.float32(hi)))
    # p2: z-score mean: the genes z-scored by the server (clip 10), the set the z-score mean score, the size the groups' cell counts
    features = [gene(g, z=10.0) for g in genes_d] + [score(UP[:3], "zscore_mean", "X", DOWN[:2])]
    sizes, m = product(reader, path, config, features)
    assert number(answer, "cell-gene-p2#matrix", "stat.zscore_mean", "values") == expected(
        "stat.zscore_mean", "values", [column("zscore_mean", m[i], sizes) for i in five])
    assert number(answer, "cell-gene-p2#matrix", "stat.count", "values") == expected("stat.count", "values", [sizes] * 5)
    assert number(answer, "cell-gene-p2#set", "row.zscore_mean", "values") == expected("row.zscore_mean", "values", [column("zscore_mean", m[5], sizes)])
    assert number(answer, "cell-gene-p2#set", "row.count", "values") == expected("row.count", "values", [sizes])
    # p3 and p4: no down genes; a single gene (gene_20) after the section; the up genes combined from their rows
    up3 = UP[:3] + ["gene_20"]
    features = [gene(g) for g in up3] + [gene(g, "counts") for g in up3] + [gene(g, "counts", 2) for g in up3]
    sizes, m = product(reader, path, config, features)
    sums = [column("sum", m[i], sizes) for i in range(4)]
    sds = [column("sd", m[4 + i], sizes) for i in range(4)]
    node = "cell-gene-p3"
    assert number(answer, f"{node}#matrix", "stat.sum", "values") == expected("stat.sum", "values", sums)
    assert number(answer, f"{node}#matrix", "stat.sd", "values") == expected("stat.sd", "values", sds)
    set_sum = core.combine_rows("rows_sum", "sum", [m[i] for i in range(3)], len(sizes))
    set_sd = core.combine_rows("rows_mean", "sd", [m[4 + i] for i in range(3)], len(sizes))
    assert number(answer, f"{node}#set", "row.sum", "values") == expected("row.sum", "values", [set_sum])
    assert number(answer, f"{node}#set", "row.sd", "values") == expected("row.sd", "values", [set_sd])
    raw = np.vstack([sums[:3], [set_sum], sums[3:]])                                       # rows: the section's three genes, its set, the single gene
    scaled = core.scale(raw.reshape(-1), 5, len(sizes), "group")
    assert number(answer, f"{node}#matrix", "scale.group", "values") == expected("scale.group", "values", scaled)
    same_extent(answer, f"{node}#matrix", "scale.group", scaled)
    node = "cell-gene-p4"
    mvr = [column("mean_vs_rest", m[i], sizes) for i in range(4)]
    mex = [column("mean_expressing", m[8 + i], sizes) for i in range(4)]
    assert number(answer, f"{node}#matrix", "stat.mean_vs_rest", "values") == expected("stat.mean_vs_rest", "values", mvr)
    assert number(answer, f"{node}#matrix", "stat.mean_expressing", "values") == expected("stat.mean_expressing", "values", mex)
    set_mvr = core.combine_rows("rows_mean", "mean_vs_rest", [m[i] for i in range(3)], len(sizes))
    set_mex = core.combine_rows("rows_mean", "mean_expressing", [m[8 + i] for i in range(3)], len(sizes))
    assert number(answer, f"{node}#set", "row.mean_vs_rest", "values") == expected("row.mean_vs_rest", "values", [set_mvr])
    assert number(answer, f"{node}#set", "row.mean_expressing", "values") == expected("row.mean_expressing", "values", [set_mex])
    raw = np.vstack([mvr[:3], [set_mvr], mvr[3:]])
    scaled = core.scale(raw.reshape(-1), 5, len(sizes), "var")
    assert number(answer, f"{node}#matrix", "scale.var", "values") == expected("scale.var", "values", scaled)
    same_extent(answer, f"{node}#matrix", "scale.var", scaled)
    return answer


def check_subset(path, reader):
    """A subset: the groups and the moments are those of the shown cells only."""
    plots = {"cell-gene-s": gene_plot("cell-gene-s", [{"gene": "gene_01"}, {"gene": "gene_20"}], color={"stat": "mean", "layer": "X"},
                                      size={"stat": "fraction_of_cells", "layer": "X"}, scale="z_groups")}
    answer = run(doc("cellgene_subset", plots, subset=SUBSET), path)
    rows = st.fixture_subset()
    config = {"partitionings": grouping()["partitionings"]}
    sizes, m = product(reader, path, config, [gene("gene_01"), gene("gene_20")], rows)
    means = [column("mean", m[i], sizes) for i in range(2)]
    assert number(answer, "cell-gene-s#matrix", "stat.mean", "values") == expected("stat.mean", "values", means)
    pooled = core.scale(np.array(means).reshape(-1), 2, len(sizes), "z_groups")
    assert number(answer, "cell-gene-s#matrix", "scale.z_groups", "values") == expected("scale.z_groups", "values", pooled)
    same_extent(answer, "cell-gene-s#matrix", "scale.z_groups", pooled)
    return answer


def check_turned_off(path, reader):
    """Cells of a group turned off (``rest: exclude``) are in no group: the pooled reference is over the grouped cells only."""
    plots = {"cell-gene-z": gene_plot("cell-gene-z", [{"gene": "gene_01"}, {"gene": "gene_02"}], color={"stat": "mean", "layer": "X"}, scale="z_pooled")}
    answer = run(doc("cellgene_off", plots, grouping_config=grouping("exclude")), path)
    config = {"partitionings": grouping("exclude")["partitionings"]}
    sizes, m = product(reader, path, config, [gene("gene_01"), gene("gene_02")])
    assert list(sizes) == [4000.0, 3000.0]                                                    # group_c is in no group
    means = np.array([column("mean", m[i], sizes) for i in range(2)])
    refs = [core.pooled_reference(m[i]) for i in range(2)]
    scaled = core.scale(means.reshape(-1), 2, 2, "z_pooled", refs)
    assert number(answer, "cell-gene-z#matrix", "scale.z_pooled", "values") == expected("scale.z_pooled", "values", scaled)
    same_extent(answer, "cell-gene-z#matrix", "scale.z_pooled", scaled)
    assert number(answer, "cell-gene-z#matrix", "scale.z_pooled", "pooled_mean") == expected("scale.z_pooled", "pooled_mean", [r[0] for r in refs])
    assert number(answer, "cell-gene-z#matrix", "scale.z_pooled", "pooled_sd") == expected("scale.z_pooled", "pooled_sd", [r[1] for r in refs])
    return answer


def _box(values, whisker):
    """The numbers of a box, from numpy alone (linear quantiles, Tukey fences at 1.5 IQR or the range, a population SD)."""
    v = np.sort(np.asarray(values, dtype=np.float64)[np.isfinite(values)])
    q1, median, q3 = np.quantile(v, [0.25, 0.5, 0.75])
    lower, upper = (v[0], v[-1]) if whisker == "range" else (
        min(v[v >= q1 - 1.5 * (q3 - q1)][0], q1), max(v[v <= q3 + 1.5 * (q3 - q1)][-1], q3))
    return {"n": v.size, "n_no_value": len(values) - v.size, "n_zero": int((v == 0).sum()), "n_below": int((v < lower).sum()), "n_above": int((v > upper).sum()),
            "min": v[0], "lower": lower, "q1": q1, "median": median, "q3": q3, "upper": upper, "max": v[-1], "mean": v.mean(), "sd": v.std()}


BOX_GENES = UP[:7] + DOWN[:1]                  # seven up genes and one down gene: in each group one gene is far from the other seven


def boxes_document():
    sections = [{"source": "gene-signature-m", "rows": "genes"}]
    plots = {f"cell-gene-{name}": gene_plot(f"cell-gene-{name}", sections, mode="box", color={"stat": "mean", "layer": "X"}, boxes=boxes,
                                            **({"box": {"whiskers": "range"}} if whiskers else {}))
             for name, boxes, whiskers in (("b1", "gene_groups", False), ("b2", "group_genes", False), ("b3", "group_genes", True))}
    return doc("cellgene_boxes", plots, **{"gene-signature-m": signature("gene-signature-m", UP[:7], DOWN[:1])})


def check_boxes(path, reader):
    """Box mode over the matrix: one box for each row (``gene_groups``) or each group (``group_genes``), whiskers at 1.5 IQR or at the range."""
    answer = run(boxes_document(), path)
    sizes, m = product(reader, path, {"partitionings": grouping()["partitionings"]}, [gene(g) for g in BOX_GENES])
    rows = np.array([column("mean", m[i], sizes) for i in range(len(BOX_GENES))])
    seen = set()
    for panel, lines, whisker in (("b1", rows, 1.5), ("b2", rows.T, 1.5), ("b3", rows.T, "range")):
        boxes = [_box(line, whisker) for line in lines]
        seen |= {(whisker, b["n_below"] + b["n_above"] > 0) for b in boxes}
        for name in cellgene._BOX_NUMBERS[:-1]:
            kind = facts.rules()["cellgene.boxes"]["outputs"][name]["kind"]
            assert number(answer, f"cell-gene-{panel}#boxes", "cellgene.boxes", name) == held(kind, [b[name] for b in boxes]), (panel, name)
    assert seen == {(1.5, False), (1.5, True), ("range", False)}          # the data has outliers at 1.5 IQR, and none at the range


CHECKS = {"dots": check_dots, "down": check_down, "subset": check_subset, "turned_off": check_turned_off, "boxes": check_boxes}


# ------------------------------------------------------------------------------------------------ the tests

@pytest.fixture
def box_lists(monkeypatch):
    """The registry as the rules lane declares a box's numbers once it gives one entry for each box: a list of each scalar output."""
    real = facts.rules

    def rules():
        registry = real()
        for name, out in registry["cellgene.boxes"]["outputs"].items():
            if name in cellgene._BOX_NUMBERS and not out["kind"].endswith("[]"):
                out["kind"] += "[]"
        return registry
    monkeypatch.setattr(facts, "rules", rules)


@pytest.mark.parametrize("name", [n for n in CHECKS if n != "boxes"])
def test_the_numbers_equal_the_products(stand_ins, path, reader, name):
    CHECKS[name](path, reader)


def test_a_plot_of_one_box_gives_its_numbers_as_declared(stand_ins, path, reader):
    """The registry declares a box's numbers as scalars: with one box (one gene over the groups) they are that box's."""
    plots = {"cell-gene-o": gene_plot("cell-gene-o", [{"gene": "gene_01"}], mode="box", color={"stat": "mean", "layer": "X"}, boxes="gene_groups")}
    answer = run(doc("cellgene_one_box", plots), path)
    sizes, m = product(reader, path, {"partitionings": grouping()["partitionings"]}, [gene("gene_01")])
    line = column("mean", m[0], sizes)
    box = _box(line, 1.5)
    for name in cellgene._BOX_NUMBERS[:-1]:
        kind = facts.rules()["cellgene.boxes"]["outputs"][name]["kind"]
        assert number(answer, "cell-gene-o#boxes", "cellgene.boxes", name) == held(kind, box[name]), name
    hist = np.histogram(np.sort(line), bins=256, range=(line.min(), line.max()))[0]
    assert number(answer, "cell-gene-o#boxes", "cellgene.boxes", "hist") == held("int[]", hist)


def test_the_boxes_equal_the_numpy_summary(stand_ins, box_lists, path, reader):
    check_boxes(path, reader)


def test_every_server_output_of_the_family_is_given_or_says_why(stand_ins, path):
    answer = run(down_document(), path)
    seen = 0
    for node_id, node in answer["nodes"].items():
        for rule_at, outputs in (node.get("numbers") or {}).items():
            rule = rule_at.partition("@")[0]
            if not rule.startswith(("stat.", "scale.", "row.", "cellgene.range")):
                continue
            for name, out in outputs.items():
                seen += 1
                assert out.get("value") is not None or out.get("why"), (node_id, rule, name)
                assert out.get("why") != "no_reference", (node_id, rule, name)
    assert seen >= 20


def test_a_node_whose_groups_failed_gives_no_number(path, monkeypatch):
    """Without the groups node's result the matrix says why (the grouping's function is taken away here)."""
    from annzarro.agent.plotspec import evaluate
    monkeypatch.setattr(evaluate, "EVALUATORS", {k: v for k, v in evaluate.EVALUATORS.items() if k != "groups.build"})
    answer = run(down_document(), path)
    out = number(answer, "cell-gene-p1#matrix", "stat.mean", "values")
    assert out["value"] is None and out["why"] == "refused" and out["reason"] == "input_not_ok"


# ------------------------------------------------------------------------------------------------ the mutations: each must fail a check

def _spread_ddof_1(n, s, sumsq):
    mean = s / n
    return float(np.sqrt(max(sumsq - n * mean * mean, 0.0) / (n - 1))) if n > 1 else 0.0


def _rest_includes_the_group(m):
    n_all, sum_all = float(m[:, 0].sum()), float(m[:, 1].sum())
    return np.array([m[g, 1] / m[g, 0] - sum_all / n_all if m[g, 0] >= 1 else np.nan for g in range(m.shape[0])])


def _ignores_the_other_channel(panel, stat, step):
    return next(((n, s) for n, s in zip(cellgene.CHANNELS, (panel.size, panel.color, panel.height)) if s and s["stat"] == stat), None)


def _keeps_cells_of_no_group(original):
    def groups_of(ctx, panel):
        codes, k, grouping_panel = original(ctx, panel)
        return codes, k + 1, grouping_panel                      # the cells in no group become a group: they are pooled
    return groups_of


def _wrong_rows(original):
    """The moments are read over the first cells of the store, not over the subset's rows (the product's own calls, in the check, are not touched)."""
    def moments(ctx, features, codes, k):
        rows = ctx.rows
        ctx.rows = None if rows is None else np.arange(rows.size)
        try:
            return original(ctx, features, codes, k)
        finally:
            ctx.rows = rows
    return moments


def _ignores_limits(original):
    return lambda values, rows=None, color_min=None, color_max=None, center=None: original(values, rows, None, None, center)


def _tukey_only(mp):
    from annzarro.agent.plotspec.reference import rows as rows_ref
    original = rows_ref.box_summary
    mp.setattr(rows_ref, "box_summary", lambda values, whisker=1.5, **kw: original(values, 1.5, **kw))


def _no_down_genes(original):
    def section_genes(genes, down, has_gene):
        return original(genes, [], has_gene)
    return section_genes


@pytest.mark.parametrize("name, check, patch", [
    ("ddof 1", "down", lambda mp: mp.setattr(stats_ref, "_spread_of", _spread_ddof_1)),
    ("the rest includes the group", "down", lambda mp: mp.setattr(stats_ref, "_mean_vs_rest", _rest_includes_the_group)),
    ("the pooled reference over the cells of a group turned off", "turned_off",
     lambda mp: mp.setattr(cellgene, "_groups_of", _keeps_cells_of_no_group(cellgene._groups_of), raising=False)),
    ("the section's down genes ignored", "down", lambda mp: mp.setattr(cellgene, "_section_genes", _no_down_genes(cellgene._section_genes), raising=False)),
    ("the subset left out", "subset", lambda mp: mp.setattr(cellgene, "_moments", _wrong_rows(cellgene._moments), raising=False)),
    ("the colour range ignores Min and Max", "down", lambda mp: mp.setattr(cellgene.page_ref, "color_range", _ignores_limits(cellgene.page_ref.color_range),
                                                                          raising=False)),
    ("the whiskers always at 1.5 IQR", "boxes", _tukey_only),
    ("a statistic step reads the other channel", "down", lambda mp: mp.setattr(cellgene, "_channel_for", _ignores_the_other_channel, raising=False)),
])
def test_a_mutation_fails_a_check(stand_ins, box_lists, path, reader, monkeypatch, name, check, patch):
    CHECKS[check](path, reader)                                   # the check holds before the mutation
    patch(monkeypatch)
    with pytest.raises(AssertionError):
        CHECKS[check](path, reader)
