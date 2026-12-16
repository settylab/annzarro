"""Review round 3 of the grids and groups families (M3b lane 10): the round-3 `n_no_value` change (M2) under every `outside`, B1 on one normaliser path.

Expected numbers come from numpy on the fixture's ``measure`` column (40 NaN, 3 +inf, 2700 zeros), and from where the product's engine puts a
non-finite value (core/cell_groups.py `_prepare_binned`: a cell with no level goes to the left-out slabs only when the axis is a count plot's,
`outside` is exclude, the method is equal_width/equal_count/log and the edges are not degenerate; otherwise it is in the @na level).
"""
import json
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.evaluators import _grouping_page as gp
from annzarro.agent.plotspec.evaluators import _normalize as nm
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.numbers_helpers import number, run

CASES = json.loads((Path(__file__).resolve().parents[2] / "data" / "review2_grouping_cases.json").read_text(encoding="utf-8"))
G = {"type": "cell-group", "key": "cell-grouping-g"}


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review3_grids_groups") / "store.zarr")


def answer(path, configs):
    return run(cs.panel_set("review3", configs), path, strict=False)


def measure(data):
    return data.obs["measure"].to_numpy(dtype=np.float64)


def test_a_grouping_of_a_column_with_infinities_holds_them_in_its_na_group(path, data):
    """A grouping clamps (the page's GROUPING_PROFILE): +inf has no bin and is in the @na group with the NaN cells; nothing is above the range."""
    v = measure(data)
    expected_na = int((~np.isfinite(v)).sum())
    assert expected_na == 43
    g = {"id": "cell-grouping-g", "version": 1, "partitionings": [{"source": cs.obs("measure"), "binning": {"method": "equal_width", "bins": 4}}]}
    a = answer(path, {"cell-grouping-g": g, "cell-count-c": {"id": "cell-count-c", "version": 1, "mode": "bar", "x": {"source": G}}})
    bars = number(a, "cell-count-c#draw", "bar.height", "values")
    assert bars["by"] == "server" and bars["value"][-1] == expected_na                  # the @na bar the page draws
    got = {k: number(a, "cell-grouping-g#factor:0", "bin.equal_width", k)["value"] for k in ("n_no_value", "n_above")}
    assert got == {"n_no_value": expected_na, "n_above": 0}, got


@pytest.mark.parametrize("method,bins", [("equal_width", 5), ("equal_count", None), ("log", 5)])
def test_a_count_axis_that_clamps_holds_the_infinities_in_its_na_level(path, data, method, bins):
    """Under `outside: clamp` the grid gives +inf no level and no left-out slab: it is in @na; n_above (the clamped count) is the finite cells only."""
    v = measure(data)
    no_bin = ~np.isfinite(v) | ((v <= 0) if method == "log" else False)
    expected_na = int(no_bin.sum())
    b = {"method": method, "outside": "clamp", **({"bins": bins} if bins else {})}
    a = answer(path, {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": {"source": cs.obs("measure"), "binning": b}}})
    assert number(a, "cell-count-a#counts", "grid.counts", "counts")["value"][-1] == expected_na
    got = {k: number(a, "cell-count-a#factor:x", f"bin.{method}", k)["value"] for k in ("n_no_value", "n_above")}
    assert got == {"n_no_value": expected_na, "n_above": 0}, got


def test_a_count_axis_that_excludes_leaves_the_infinities_out_above(path, data):
    """Control: under the Count's default `outside: exclude` +inf is left out above the range (the round-3 change holds here)."""
    v = measure(data)
    a = answer(path, {"cell-count-a": {"id": "cell-count-a", "version": 1, "mode": "histogram", "x": {"source": cs.obs("measure"), "binning": {"method": "equal_count"}}}})
    assert number(a, "cell-count-a#counts", "grid.counts", "counts")["value"][-1] == int(np.isnan(v).sum())
    got = {k: number(a, "cell-count-a#factor:x", "bin.equal_count", k)["value"] for k in ("n_no_value", "n_above")}
    assert got == {"n_no_value": int(np.isnan(v).sum()), "n_above": int(np.isposinf(v).sum())}, got


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_raw_entry_and_the_context_path_read_a_grouping_alike(case):
    """B1: page_of(raw) and the production path (Context.config's config_of, then _page_of) are one normaliser; normalising twice changes nothing."""
    once = nm.config_of("cell-grouping-g", case["raw"])
    assert nm.config_of("cell-grouping-g", once) == once
    try:
        raw = gp.page_of(case["raw"], case["reply"]["groups"], case["reply"]["partitionings"])
    except Exception as e:                                                               # noqa: BLE001 the same refusal on both paths
        with pytest.raises(type(e)):
            gp._page_of(once, case["reply"]["groups"], case["reply"]["partitionings"])
        return
    assert raw == gp._page_of(once, case["reply"]["groups"], case["reply"]["partitionings"]) == case["expected"]
