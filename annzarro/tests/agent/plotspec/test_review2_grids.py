"""Review round 2 of the grids family (M3b lane 10): the port of the page's grouping order and switches, held to the page on RAW stored configs.

The lane's vectors (``grouping_page_vectors.json``) feed the port the recipe AFTER the page's ``normalizeGrouping``; in production the port reads
the stored configuration as it is (``ctx.config``). ``review2_grouping_cases.json`` is written by ``annzarro/tests/js/review2-grouping-cases.mjs``
from the page's own ``normalizeGrouping`` + ``groupingOrder`` over raw configs. Expected numbers of the end-to-end cases come from numpy on the
fixture data, never from the evaluator.

``xfail(strict=True)`` marks a finding: the page draws something else than the answer gives as ``by: server``.
"""
import json
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import _grouping_page as gp
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.numbers_helpers import number, run

CASES = json.loads((Path(__file__).resolve().parents[2] / "data" / "review2_grouping_cases.json").read_text(encoding="utf-8"))
G = {"type": "cell-group", "key": "cell-grouping-g"}
SUBSET = {"n": st.SUBSET_N, "seed": st.SUBSET_SEED}


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_port_on_a_raw_stored_config_gives_what_the_page_gives_or_refuses(case):
    try:
        made = gp.page_of(case["raw"], case["reply"]["groups"], case["reply"]["partitionings"])
    except ev.Refused as e:
        assert e.reason == "needs_page"
        return
    assert made == case["expected"]


# ------------------------------------------------------------------------------------------------------------------------ end to end

@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review2_grids") / "store.zarr")


@pytest.fixture
def shown(monkeypatch):
    def stand_in(ctx, node_id, node, step):
        ctx.rows = st.fixture_subset()
        return {}
    monkeypatch.setitem(ev.EVALUATORS, "subset.rank", stand_in)
    return st.fixture_subset()


def grouping(*cols, **extra):
    return {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": cs.obs(c)} for c in cols], **extra}


def count(**extra):
    return {"id": "cell-count-c", "version": 1, "mode": "bar", "x": {"source": G}, **extra}


def answer(path, configs, subset=None):
    return run(cs.panel_set("review2", configs, subset), path, strict=False)


def with_na_counts(data):
    w = data.obs["with_na"].cat.codes.to_numpy()
    return [int(np.sum(w == k)) for k in (0, 1, 2)] + [int(np.sum(w < 0))]          # group_a, group_b, group_c, @na


def test_an_old_links_entry_off_is_a_group_the_page_leaves_out(path, data):
    a = answer(path, {"cell-grouping-g": grouping("with_na", groupOverrides=[{"name": "group_b", "key": ["c:group_b"], "off": True}]), "cell-count-c": count()})
    n = with_na_counts(data)
    got = number(a, "cell-count-c#draw", "bar.height", "values")
    assert got["value"] == [float(n[0]), float(n[2]), float(n[3])], got


def test_only_with_no_keys_draws_no_bar(path):
    a = answer(path, {"cell-grouping-g": grouping("with_na", visible={"mode": "only"}), "cell-count-c": count()})
    got = number(a, "cell-count-c#draw", "bar.height", "values")
    assert got.get("by") != "server" or got["value"] == [], got


def test_an_unknown_order_rule_with_reverse_keeps_the_default_order(path):
    a = answer(path, {"cell-grouping-g": grouping("with_na", order={"by": "count", "reverse": True}), "cell-count-c": count()})
    got = number(a, "cell-count-c#draw", "order.levels", "order")
    assert got["value"] == [0, 1, 2, 3], got


def test_two_factors_by_size_with_two_groups_off_order_and_shares_over_the_groups_drawn(path, data):
    off = [["c:group_b", "@na"], ["c:group_c", "c:group_a"]]
    a = answer(path, {"cell-grouping-g": grouping("population", "with_na", order={"by": "size"}, visible={"mode": "except", "keys": off}),
                      "cell-count-c": count(value={"kind": "share", "of": "total"})})
    p = ["c:" + str(v) for v in data.obs["population"].astype(str)]
    w = ["@na" if v != v else "c:" + str(v) for v in data.obs["with_na"].astype(object)]
    sizes = {}
    for key in zip(p, w):
        sizes[key] = sizes.get(key, 0) + 1
    drawn = [k for k in sizes if list(k) not in off]
    total = sum(sizes[k] for k in drawn)
    assert total == st.N_OBS - sum(sizes[tuple(k)] for k in off)
    assert len(set(sizes[k] for k in drawn)) == len(drawn)                               # no tie: the order is the sizes'
    expected = ['g:' + json.dumps(list(k), separators=(",", ":")) for k in sorted(drawn, key=lambda k: -sizes[k])]
    assert number(a, "cell-count-c#draw", "order.levels", "levels")["value"] == expected
    got = number(a, "cell-count-c#values", "count.share:total", "shares")
    assert got["by"] == "server" and sorted(got["value"]) == pytest.approx(sorted(sizes[k] / total for k in drawn), rel=1e-12)


def test_a_group_with_no_cell_shown_is_a_zero_bar_last_in_the_default_order(path, data, shown):
    r = data.obs["rare"].cat.codes.to_numpy()[shown]
    n = np.bincount(r, minlength=4)
    assert n[3] == 0                                                                     # the singleton cell is not among the cells shown
    a = answer(path, {"cell-grouping-g": grouping("rare"), "cell-count-c": count()}, SUBSET)
    assert number(a, "cell-count-c#draw", "bar.height", "values")["value"] == [float(v) for v in n]
    assert number(a, "cell-count-c#draw", "order.levels", "levels")["value"][-1] == 'g:["c:singleton"]'


@pytest.mark.parametrize("above", [-0.5, 1.5, "1.5", True])
def test_the_groupings_threshold_as_the_page_sends_it(path, data, above):
    """A negative threshold counts every cell; a string or a boolean is no number (normalizeGrouping drops it): the server's 0."""
    m = {"source": {"type": "layer", "key": "X", "column": "gene_05"}, "stat": "fraction_of_cells"}
    a = answer(path, {"cell-grouping-g": grouping("rare", detect_above=above), "cell-count-c": count(value={"kind": "measure"}, measure=m)})
    x = np.asarray(data.x[:, st.GENES.index("gene_05")], dtype=np.float64).ravel()
    r = data.obs["rare"].cat.codes.to_numpy()
    t = above if isinstance(above, float) else 0.0
    expected = [float(np.mean(x[r == k] > t)) for k in range(4)]
    got = number(a, "cell-count-c#values", "count.stat", "values")
    assert got["by"] == "server" and got["value"] == pytest.approx(expected, rel=1e-12), got


def test_the_cells_with_no_value_of_a_histogram_with_infinities_are_its_na_level(path, data):
    a = answer(path, {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": {"source": cs.obs("measure"), "binning": {"method": "equal_width", "bins": 5}}}})
    v = data.obs["measure"].to_numpy(dtype=np.float64)
    assert np.isinf(v).sum() == 3 and np.isnan(v).sum() == 40
    na_level = number(a, "cell-count-a#counts", "grid.counts", "counts")["value"][-1]
    assert na_level == 40                                                                # the evaluator's own grid: the NaN cells only
    assert number(a, "cell-count-a#factor:x", "bin.equal_width", "n_no_value")["value"] == na_level
    assert number(a, "cell-count-a#factor:x", "bin.equal_width", "n_above")["value"] == 3          # the +inf cells: the page's outside strip


def test_groups_turned_off_are_sent_when_the_grouping_axis_has_more_groups_than_the_cap(path, data):
    """levels300 has 300 groups, over the bar's cap of 200 levels; 150 are off: the page draws the other 150, the product must be told which are off."""
    levels = list(data.obs["levels300"].cat.categories)
    keys = [["c:" + name] for name in levels[:150]]
    a = answer(path, {"cell-grouping-g": grouping("levels300", visible={"mode": "except", "keys": keys}), "cell-count-c": count()})
    codes = data.obs["levels300"].cat.codes.to_numpy()
    expected = [int(np.sum(codes == k)) for k in range(150, 300)]
    got = number(a, "cell-count-c#draw", "bar.height", "values")
    assert got.get("by") == "server" and got["value"] == [float(v) for v in expected], got


def test_a_binning_of_a_gene_score_factor_is_refused_not_a_crash(path):
    """The element of a gene-score factor has no column source (its input is the score node): the answer says so, it does not raise KeyError."""
    part = {"source": {"type": "gene-score", "key": "gene-signature-q", "column": "zscore_mean", "layer": "X"}, "binning": {"method": "equal_width", "bins": 4}}
    a = answer(path, {"gene-signature-q": cs.signature("gene-signature-q", st.SIGNATURE["up"]),
                      "cell-grouping-g": {"id": "cell-grouping-g", "version": 1, "partitionings": [part]}})
    got = number(a, "cell-grouping-g#factor:0", "bin.equal_width", "edges")
    assert got["value"] is None and got["reason"] == "not_supported", got
