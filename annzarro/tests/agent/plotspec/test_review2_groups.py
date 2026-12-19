"""Round-2 review of the families groups and scores (M3b lane 10): independent cases, not the lane's nor round 1's.

Expected values come from pandas counts of the fixture data and the reference ``gene_score``; the page's reading of a stored number is
``float(int)`` (``JSON.parse`` holds every number as a double). Subset ``{n: 4000, seed: 23}`` (neither the lane's nor round 1's).
"""
import logging

import numpy as np
import pytest

from annzarro.agent.plotspec.reference import scores as RS
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SUB_N, SUB_SEED = 4000, 23
ROWS = st.fixture_subset(SUB_N, SUB_SEED)
SUBSET = {"n": SUB_N, "seed": SUB_SEED}
CA_GENES = st.GENES[20:26]


@pytest.fixture(autouse=True)
def _quiet():
    previous = logging.root.manager.disable
    logging.disable(logging.INFO)
    yield
    logging.disable(previous)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return str(st.make_store(tmp_path_factory.mktemp("review2") / "store.zarr"))


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def outputs(answer, element, rule):
    made = answer["nodes"][element].get("numbers") or {}
    key = next((k for k in made if k.partition("@")[0] == rule), None)
    assert key is not None, f"{element} holds no numbers of {rule}: {sorted(made)}"
    return made[key]


def grouping_doc(partitionings, small=None, subset=SUBSET, extra=None):
    grouping = {"id": "cell-grouping-q", "version": 1, "partitionings": partitionings, **({"small": small} if small else {})}
    plot = {"id": "cell-plot-q", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-q"})}
    return cs.panel_set("review2-groups", {"cell-grouping-q": grouping, "cell-plot-q": plot, **(extra or {})}, subset)


def pandas_small(data, key, threshold, rows):
    """(n_small, n_small_cells) of one categorical factor from pandas: occupied levels with fewer cells than ``threshold`` (a missing value is
    a level of its own, ``@na``, in the product)."""
    col = data.obs[key].iloc[rows] if rows is not None else data.obs[key]
    counts = col.value_counts(dropna=False)
    counts = counts[counts > 0]
    small = counts[counts < threshold]
    return int(small.size), int(small.sum())


# ------------------------------------------------------------------------------------------------ groups: n_small, n_small_cells

@pytest.mark.parametrize("key,threshold,mode,subset", [
    ("levels70", 58, "hide", SUBSET), ("levels70", 58, "collect", SUBSET), ("levels70", 58, "keep", SUBSET),
    ("rare", 2, "keep", None), ("with_na", 1000, "collect", SUBSET)])
def test_small_counts_equal_pandas(path, data, key, threshold, mode, subset):
    answer = nh.run(grouping_doc([{"source": cs.obs(key)}], {"threshold": threshold, "mode": mode}, subset=subset), path)
    out = outputs(answer, "cell-grouping-q#groups", "groups.build")
    n_small, n_cells = pandas_small(data, key, threshold, ROWS if subset else None)
    assert n_small > 0, "the case must have small groups"
    assert out["n_small"]["value"] == n_small and out["n_small"]["by"] == "server", out["n_small"]
    assert out["n_small_cells"]["value"] == n_cells, out["n_small_cells"]
    shown = len(ROWS) if subset else st.N_OBS
    grouped = shown - (n_cells if mode == "hide" else 0)
    assert out["cells_grouped"]["value"] == grouped
    if mode == "collect":
        assert out["groups"]["value"][-1] == "@small"


# ------------------------------------------------------------------------------------------------ the page's cleaning, end to end

DIRTY = {"id": "gene-signature-q", "title": "q", "genes": [st.GENES[22], "", st.GENES[20], st.GENES[22], 7, st.GENES[24]],
         "down": [st.GENES[24], st.GENES[30]], "method": "mean", "input": "X", "clip": "abc", "seed": 2.0, "bins": 9.0,
         "controls": 0, "detect_above": -1, "down_weight": "both", "version": 1}
CLEAN = {"id": "gene-signature-q", "title": "q", "genes": [st.GENES[20], st.GENES[22], st.GENES[24]], "down": [st.GENES[30]],
         "method": "mean", "input": "X", "bins": 9, "version": 1}


def score_factor_doc(signature):
    part = {"source": {"type": "gene-score", "key": "gene-signature-q", "column": "mean", "layer": "X"},
            "binning": {"method": "equal_width", "bins": 4}}
    return grouping_doc([part, {"source": cs.obs("population")}], {"threshold": 40, "mode": "collect"},
                        extra={"gene-signature-q": signature})


def test_a_dirty_signature_factor_groups_as_its_clean_form(path):
    # strict=False: the factor element's bin.equal_width (grids family) raises KeyError 'source' on a gene-score factor (failed, not this family's)
    dirty = outputs(nh.run(score_factor_doc(DIRTY), path, strict=False), "cell-grouping-q#groups", "groups.build")
    clean = outputs(nh.run(score_factor_doc(CLEAN), path, strict=False), "cell-grouping-q#groups", "groups.build")
    assert dirty == clean
    assert clean["codes"]["by"] == "server" and clean["n_small"]["by"] == "server"


def test_a_dirty_signature_scores_as_its_clean_form(path):
    dirty = cs.panel_set("r2s", {"gene-signature-q": {**DIRTY, "method": "control_adjusted"}}, SUBSET)
    clean = cs.panel_set("r2s", {"gene-signature-q": {**CLEAN, "method": "control_adjusted", "seed": 2}}, SUBSET)
    a = outputs(nh.run(dirty, path), "gene-signature-q#score", "score.control_adjusted")
    b = outputs(nh.run(clean, path), "gene-signature-q#score", "score.control_adjusted")
    assert a == b and b["score"]["by"] == "server"


# ------------------------------------------------------------------------------------------------ a seed past 2^53

def ca_doc(seed):
    sig = cs.signature("gene-signature-s", CA_GENES, method="control_adjusted", seed=seed, bins=7, controls=4)
    return cs.panel_set("r2seed", {"gene-signature-s": sig}, SUBSET)


def ref_minmax(data, seed):
    cols = [st.GENES.index(g) for g in CA_GENES]
    v = RS.gene_score(data.x, cols, [], "control_adjusted", rows=ROWS, seed=seed, bins=7, controls=4)
    return float(np.nanmin(v)), float(np.nanmax(v))


def test_a_seed_past_2_53_is_the_one_the_page_reads(path, data):
    stored = 2 ** 53 + 1
    page_seed = int(float(stored))                       # JSON.parse: 9007199254740992
    assert page_seed != stored
    want, other = ref_minmax(data, page_seed), ref_minmax(data, stored)
    assert want != other, "the two seeds must draw different controls for the case to mean anything"
    got = outputs(nh.run(ca_doc(stored), path), "gene-signature-s#score", "score.control_adjusted")["score"]
    assert got["by"] == "server"
    v = got["value"]
    assert (v["min"], v["max"]) == pytest.approx(want, rel=1e-6), f"score of seed {stored} (page reads {page_seed}): {v}, page's {want}, stored's {other}"


def test_a_seed_the_page_rounds_to_2_63_is_refused(path):
    """The page reads 2^63 - 1 as 2^63 and the route answers bad_seed: no number."""
    got = outputs(nh.run(ca_doc(2 ** 63 - 1), path), "gene-signature-s#score", "score.control_adjusted")["score"]
    assert got.get("value") is None and got.get("why") == "refused", got


def test_a_score_factor_is_scored_on_the_layer_the_source_names(path):
    """``scoreUpstream``: ``input: source.layer || base.input``; a signature stored on X, grouped on counts, is the one stored on counts."""
    def doc(stored_input):
        part = {"source": {"type": "gene-score", "key": "gene-signature-q", "column": "sum", "layer": "counts"},
                "binning": {"method": "equal_count", "bins": 5}}
        sig = cs.signature("gene-signature-q", st.GENES[20:24], method="mean", input=stored_input)
        return grouping_doc([part], {"threshold": 10, "mode": "keep"}, extra={"gene-signature-q": sig})
    on_x = outputs(nh.run(doc("X"), path, strict=False), "cell-grouping-q#groups", "groups.build")
    on_counts = outputs(nh.run(doc("counts"), path, strict=False), "cell-grouping-q#groups", "groups.build")
    assert on_counts["codes"]["by"] == "server"
    assert on_x == on_counts
