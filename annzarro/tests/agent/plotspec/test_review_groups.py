"""Review of the families groups and scores (M3b lane 10): independent checks, not the lane's fixtures or configurations.

Expected values come from the raw fixture data (pandas category codes, the dense matrices of ``store.make_data``) through the reference
functions (``reference/groups.py`` ``group_cells``, ``reference/scores.py`` ``gene_score``/``resolve_genes``), never through the
evaluator, ``requests.py`` or the product's grouping. Every case runs the whole path (``evaluate``) on a subset of the document's own
(n 2500, seed 7), not the lane's subset.
"""
import logging
import pathlib

import numpy as np
import pytest

from annzarro.agent.plotspec import bounds
from annzarro.agent.plotspec.reference import groups as RG
from annzarro.agent.plotspec.reference import scores as RS
from annzarro.agent.plotspec.reference.bins import array_sha256
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SUB_N, SUB_SEED = 2500, 7
ROWS = st.fixture_subset(SUB_N, SUB_SEED)
SUBSET = {"n": SUB_N, "seed": SUB_SEED}


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return str(st.make_store(tmp_path_factory.mktemp("review") / "store.zarr"))


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def outputs(answer, element, rule):
    made = answer["nodes"][element].get("numbers") or {}
    key = next((k for k in made if k.partition("@")[0] == rule), None)
    assert key is not None, f"{element} holds no numbers of {rule}: {sorted(made)}"
    return made[key]


def grouping_doc(partitionings, small=None, subset=SUBSET, **extra):
    grouping = {"id": "cell-grouping-r", "version": 1, "partitionings": partitionings, **({"small": small} if small else {}), **extra}
    plot = {"id": "cell-plot-r", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-r"})}
    return cs.panel_set("review-groups", {"cell-grouping-r": grouping, "cell-plot-r": plot}, subset)


def factor(data, key):
    """(codes, level names) of a categorical obs column from pandas: the category's position, -1 for a missing value."""
    col = data.obs[key]
    return col.cat.codes.to_numpy().astype(np.int64), [str(c) for c in col.cat.categories]


# ------------------------------------------------------------------------------------------------ groups.build


def test_two_factors_hidden_small_groups_on_the_subset(path, data):
    """population x rare over the subset, small threshold 300 hidden: the singleton and the small rare groups leave their cells in no group."""
    doc = grouping_doc([{"source": cs.obs("population")}, {"source": cs.obs("rare")}], {"threshold": 300, "mode": "hide"})
    answer = nh.run(doc, path)
    got = outputs(answer, "cell-grouping-r#groups", "groups.build")
    pairs = [factor(data, "population"), factor(data, "rare")]
    mask = np.zeros(st.N_OBS, dtype=bool)
    mask[ROWS] = True
    want = RG.group_cells([c for c, _ in pairs], [n for _, n in pairs], small={"threshold": 300, "mode": "hide"}, mask=mask)
    assert want["n_small"] > 0 and want["cells_grouped"] < SUB_N                       # the case is about something
    assert got["groups"] == nh.held("text[]", want["groups"])
    assert got["sizes"] == nh.held("int[]", want["sizes"])
    assert got["cells_grouped"] == nh.held("int", want["cells_grouped"])
    assert got["codes"] == nh.held("cells:int32", want["codes"])
    assert got["codes"]["value"]["n"] == SUB_N


def test_three_hundred_groups_are_cut_at_256_and_the_codes_hashed(path, data):
    """One factor of 300 levels over every cell: 300 groups, the list cut at 256 with its total, the codes a hash of int32."""
    doc = grouping_doc([{"source": cs.obs("levels300")}], subset=None)
    answer = nh.run(doc, path)
    got = outputs(answer, "cell-grouping-r#groups", "groups.build")
    codes, names = factor(data, "levels300")
    assert got["groups"]["total"] == 300 and got["groups"]["truncated"] is True
    assert got["groups"]["value"] == names[:256]
    assert got["sizes"]["value"] == [30] * 256 and got["sizes"]["total"] == 300
    assert got["cells_grouped"]["value"] == st.N_OBS
    assert got["codes"]["value"] == {"n": st.N_OBS, "sha256": array_sha256(codes.astype(np.int32), "int32")}
    assert bounds.never_listed(got["codes"])


def test_every_declared_output_of_groups_build_has_a_value_or_a_why(path, data):
    """The registry declares n_small and n_small_cells for groups.build: the answer holds a value or a reason for each."""
    from annzarro.agent import facts
    declared = set(facts.rules()["groups.build"]["outputs"])
    doc = grouping_doc([{"source": cs.obs("population")}, {"source": cs.obs("rare")}], {"threshold": 300, "mode": "hide"})
    got = outputs(nh.run(doc, path), "cell-grouping-r#groups", "groups.build")
    assert declared - set(got) == set(), f"declared outputs with neither a value nor a why: {sorted(declared - set(got))}"


# ------------------------------------------------------------------------------------------------ signature.genes and score.*


def sig_doc(**panels):
    return cs.panel_set("review-scores", panels, SUBSET)


def cols(names):
    found, _, _ = RS.resolve_genes(st.GENES, names, [])
    return [found[n] for n in names if n in found]


def test_control_adjusted_with_down_genes_seed_11_on_the_subset(path, data):
    """control_adjusted, up and down, seed 11, bins 4, controls 2: approx {n, min, max} with no hash, within the tolerance of the reference."""
    up, down = st.GENES[20:26], st.GENES[30:33]
    doc = sig_doc(**{"gene-signature-r": cs.signature("gene-signature-r", up, down, method="control_adjusted", seed=11, bins=4, controls=2)})
    answer = nh.run(doc, path)
    got = outputs(answer, "gene-signature-r#score", "score.control_adjusted")
    want = RS.gene_score(data.x, cols(up), cols(down), "control_adjusted", rows=ROWS, seed=11, bins=4, controls=2)
    other = RS.gene_score(data.x, cols(up), cols(down), "control_adjusted", rows=ROWS, seed=12, bins=4, controls=2)
    assert not np.allclose(want, other, equal_nan=True)                                # the seed matters on this case
    value = got["score"]["value"]
    assert got["score"]["by"] == "server" and "sha256" not in value and value["n"] == SUB_N
    scale = float(np.nanmax(np.abs(want)))
    assert abs(value["min"] - float(np.nanmin(want))) <= 1e-6 * scale
    assert abs(value["max"] - float(np.nanmax(want))) <= 1e-6 * scale
    assert got["genes_found"]["value"] == len(up) + len(down)
    ctrl_up = RS.control_genes(RS.detection_rate(data.x), cols(up), 11, 4, 2)
    ctrl_down = RS.control_genes(RS.detection_rate(data.x), cols(down), 11, 4, 2)
    assert got["controls_used"]["value"] == ctrl_up.size + ctrl_down.size


def test_fraction_of_total_on_x_with_a_non_finite_gene_is_exact(path, data):
    """fraction_of_total of X (not counts) with the gene holding a NaN: identical float32, so the hash of the reference's array."""
    up = [st.SIGNATURE["non_finite"], *st.GENES[25:29]]
    doc = sig_doc(**{"gene-signature-r": cs.signature("gene-signature-r", up, method="fraction_of_total")})
    got = outputs(nh.run(doc, path), "gene-signature-r#score", "score.fraction_of_total")
    want = RS.gene_score(data.x, cols(up), [], "fraction_of_total", rows=ROWS)
    assert got["score"] == nh.held("cells:float32", want)
    assert "sha256" in got["score"]["value"]


def test_mean_side_weighting_exact(path, data):
    up, down = st.GENES[2:5], st.GENES[33:36]
    doc = sig_doc(**{"gene-signature-r": cs.signature("gene-signature-r", up, down, method="mean", down_weight="side")})
    got = outputs(nh.run(doc, path), "gene-signature-r#score", "score.mean")
    want = RS.gene_score(data.x, cols(up), cols(down), "mean", rows=ROWS, down_weight="side")
    assert got["score"] == nh.held("cells:float32", want)


def test_a_signature_of_absent_genes_is_refused_with_the_product_reason(path):
    doc = sig_doc(**{"gene-signature-r": cs.signature("gene-signature-r", ["nope_1", "nope_2"], method="mean")})
    answer = nh.run(doc, path)
    genes = outputs(answer, "gene-signature-r#genes", "signature.genes")
    assert (genes["found"]["value"], genes["missing"]["value"], genes["duplicated"]["value"]) == (0, 2, 0)
    score = outputs(answer, "gene-signature-r#score", "score.mean")
    assert score["score"] == {"value": None, "why": "refused", "reason": "no_gene_present"}


@pytest.fixture(scope="module")
def dup_path(tmp_path_factory):
    """The fixture with a repeated gene name: column 30 is named gene_02 too (gene_31 is gone)."""
    d = st.build_data(st.SEED)
    d.var_names = list(d.var_names)
    d.var_names[30] = "gene_02"
    return str(st._write_store(tmp_path_factory.mktemp("dup") / "store.zarr", "csc", d))


def test_genes_counts_with_a_repeated_name(dup_path, data):
    names = ["gene_02", "gene_31", "gene_05"]
    doc = sig_doc(**{"gene-signature-r": cs.signature("gene-signature-r", names, method="sum")})
    answer = nh.run(doc, dup_path)
    var = list(st.GENES)
    var[30] = "gene_02"
    found, missing, duplicated = RS.resolve_genes(var, names, [])
    genes = outputs(answer, "gene-signature-r#genes", "signature.genes")
    assert (genes["found"]["value"], genes["missing"]["value"], genes["duplicated"]["value"]) == (len(found), len(missing), len(duplicated)) == (2, 1, 1)
    score = outputs(answer, "gene-signature-r#score", "score.sum")
    want = RS.gene_score(data.x, [found[n] for n in names if n in found], [], "sum", rows=ROWS)  # the first column of a repeated name
    assert score["score"] == nh.held("cells:float32", want)
