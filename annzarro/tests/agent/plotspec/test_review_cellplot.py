"""Review of M3b lane 10, family cellplot (evaluators/subset.py, evaluators/cellplot.py): independent checks and finding reproductions.

The checks compute every expected number by hand in numpy from the store's arrays and the product's own ``core.subset.resolve``; no evaluator
or reference function of the family is called for an expectation. Tests named ``test_finding_*`` reproduce a review finding: they hold what the
page draws and FAIL on the head under review.
"""
import json
import math
import time

import numpy as np
import pytest

from annzarro.agent.plotspec import evaluate as ev
from annzarro.agent.plotspec.evaluators import cellplot
from annzarro.core import get_reader
from annzarro.core import subset as cell_subset
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

SUBSET = {"n": 1100, "seed": 9001, "where": [{"col": "signed", "op": ">", "value": -0.3}], "balance": "population"}


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review_cellplot") / "store.zarr")


def product_rows(path, body):
    resolved = cell_subset.resolve(get_reader(str(path)), str(path), json.dumps(body), None, client=None, low=False)
    return None if resolved is None else np.sort(np.asarray(resolved.indices, dtype=np.int64))


def got(answer, element, rule, output):
    return nh.number(answer, element, rule, output)


def f32(x):
    return float(np.float32(x))


# ------------------------------------------------------------------------------------------------ check 1: real subset (where + balance) into a log colour with both hide rules

def log_measure_doc():
    plot = {"id": "cell-plot-a", **cs.umap(color={"type": "obs", "key": "measure", "log": True}), "hideNaN": True, "hideOutliers": True,
            "colorMax": 50, "colorRangeUnits": "data", "sortByColor": True}
    return cs.panel_set("review_log", {"cell-plot-a": plot}, subset=dict(SUBSET))


def test_subset_where_balance_feeds_a_log_colour_with_both_hide_rules(path, data):
    rows = product_rows(path, SUBSET)
    assert rows is not None and 0 < rows.size <= SUBSET["n"]
    answer = nh.run(log_measure_doc(), path)                                    # every evaluator real, the subset's too
    eligible = int(np.count_nonzero(data.obs["signed"].to_numpy() > -0.3))
    assert got(answer, "view#subset", "subset.rank", "rows") == nh.held("cells:int64", rows)
    assert got(answer, "view#subset", "subset.rank", "taken") == nh.held("int", rows.size)
    assert got(answer, "view#subset", "subset.rank", "eligible") == nh.held("int", eligible)
    # the page's numbers, by hand over the shown cells
    c = data.obs["measure"].to_numpy(dtype=np.float32)[rows].astype(np.float64)
    pos = c[(c > 0) & (c < np.inf)]
    floor = float(pos.min())
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.where(np.isnan(c), np.nan, np.where(c > floor, np.log10(np.where(c > floor, c, 1.0)), math.log10(floor)))
    xy = data.obsm["X_umap"][rows]
    assert np.isfinite(xy).all()
    valid = ~np.isnan(v)
    cmin, cmax = float(np.nanmin(v)), math.log10(50)
    inside = np.isnan(v) | ((v >= cmin) & (v <= cmax))
    mask = valid & inside
    assert np.count_nonzero(~valid) > 0 and np.count_nonzero(~inside) > 0                     # both rules bite in this subset
    counts = {"drawn": int(mask.sum()), "no_xyz": 0, "no_color": int((~valid).sum()), "outliers": int((valid & ~inside).sum()),
              "color_nan": int((~valid).sum()), "color_outliers": int((~inside).sum())}
    for k, n in counts.items():
        assert got(answer, "cell-plot-a#mask", "points.drop", k) == nh.held("int", n), k
    assert got(answer, "cell-plot-a#color", "color.log10", "floor") == nh.held("float32", floor)
    drawn = v[mask]
    lo, hi = float(drawn[np.isfinite(drawn)].min()), cmax                       # first load: the typed Max kept, the Min from the drawn points
    assert got(answer, "cell-plot-a#colorScale", "color.domain", "lo") == nh.held("float32", lo)
    assert got(answer, "cell-plot-a#colorScale", "color.domain", "hi") == nh.held("float32", hi)
    key = np.where(np.isfinite(drawn), np.clip((drawn - lo) / (hi - lo), 0.0, 1.0), -np.inf)
    order = np.argsort(key, kind="stable").astype(np.int64)
    assert got(answer, "cell-plot-a#draw", "draw.order", "order") == nh.held("cells:int64", order)


# ------------------------------------------------------------------------------------------------ check 2: a table filter without remove (grey points)

def grey_doc(colour="measure"):
    table = {"id": "cell-table-a", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cs.rows_where("population", "group_b")}
    plot = {"id": "cell-plot-b", **cs.umap(color={"type": "obs", "key": colour}), "tableFilter": "cell-table-a",
            "removeNonTableEntries": False, "hideNaN": True}
    return cs.panel_set("review_grey", {"cell-table-a": table, "cell-plot-b": plot})


def test_grey_points_counts_and_table_rows(path, data):
    answer = nh.run(grey_doc(), path)
    pop = data.obs["population"].astype(str).to_numpy()
    c = data.obs["measure"].to_numpy(dtype=np.float32).astype(np.float64)
    table = pop == "group_b"
    assert got(answer, "cell-table-a#filter", "table.filter", "rows") == nh.held("cells:int64", np.flatnonzero(table))
    assert got(answer, "cell-plot-b#rows", "table.filter", "passing") == nh.held("int", int(table.sum()))
    nan_in_table = int(np.count_nonzero(table & np.isnan(c)))
    assert nan_in_table > 0
    assert got(answer, "cell-plot-b#mask", "points.drop", "drawn") == nh.held("int", st.N_OBS - nan_in_table)
    assert got(answer, "cell-plot-b#mask", "points.drop", "no_color") == nh.held("int", nan_in_table)
    assert got(answer, "cell-plot-b#mask", "points.drop", "color_nan") == nh.held("int", nan_in_table)   # createFilterMask: table entities only


def test_finding_grey_points_are_in_the_colour_range(path, data):
    """plot-make.js table branch: updateColorSliderUI(container, filteredData, ...) and filteredData holds the grey points (no remove)."""
    answer = nh.run(grey_doc("signed"), path)                                   # signed: no NaN, the table's range is inside the others'
    pop = data.obs["population"].astype(str).to_numpy()
    c = data.obs["signed"].to_numpy(dtype=np.float32).astype(np.float64)
    drawn = ~((pop == "group_b") & np.isnan(c))
    finite = c[drawn & np.isfinite(c)]
    lo, hi = float(finite.min()), float(finite.max())
    table_only = c[(pop == "group_b") & np.isfinite(c)]
    assert (lo, hi) != (float(table_only.min()), float(table_only.max()))       # the case tells the two apart
    assert got(answer, "cell-plot-b#colorScale", "color.domain", "lo") == nh.held("float32", lo)
    assert got(answer, "cell-plot-b#colorScale", "color.domain", "hi") == nh.held("float32", hi)


# ------------------------------------------------------------------------------------------------ findings: the subset's part, groups turned off, a level named nan, large mode

def test_finding_groups_turned_off_are_not_drawn(path):
    """utils/group-shown-codes.js hiddenCells + plot-make.js offMask: a group that is off is not drawn. ``only`` with no key turns every
    group off (group-visible.js ownOffOf), so at most the cells in no group can be drawn."""
    doc = cs.panel_set("review_off", {
        "cell-grouping-b": {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": cs.obs("with_na")}],
                            "visible": {"mode": "only", "keys": []}},
        "cell-plot-c": {"id": "cell-plot-c", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-b"})}})
    answer = nh.run(doc, path)
    made = got(answer, "cell-plot-c#mask", "points.drop", "drawn")
    assert made.get("why") is not None or made["value"] <= 900, made


def _axes(panel):
    umap = {"slot": "obsm", "key": "X_umap", "axis": "cells"}
    return {f"{panel}#x": {"panel": panel, "aspect": "x", "inputs": [], "steps": [], "source": {**umap, "column": "0"}},
            f"{panel}#y": {"panel": panel, "aspect": "y", "inputs": [], "steps": [], "source": {**umap, "column": "1"}}}


def _mask_node(panel, **flags):
    step = {"rule": "points.drop@1", "hide_nan": False, "hide_outliers": False, "min": None, "max": None, **flags}
    return {"panel": panel, "aspect": "mask", "inputs": [f"{panel}#color"], "steps": [step]}


def test_finding_a_category_level_named_nan_is_hidden_by_hide_nan(path, data, monkeypatch):
    """The page holds a category colour as level text; isMissingCategory reads 'nan' and '' as missing (plot-make-helper.js)."""
    nodes = {**_axes("p"), "p#color": {"panel": "p", "aspect": "color", "inputs": [], "steps": [],
                                       "source": {"slot": "obs", "key": "population", "axis": "cells"}},
             "p#mask": _mask_node("p", hide_nan=True)}
    ctx = ev.Context({"nodes": nodes, "order": list(nodes)}, {}, lambda: (get_reader(str(path)), str(path)), time.monotonic)
    ctx.rows = None  # every cell: no subset step in this case
    real = ctx.read_source

    def read(source, rows="shown"):
        col = real(source, rows)
        if source.get("key") == "population":
            return ev.Column(col.values, "category", ["group_a", "nan", "group_c"])          # the level group_b written as the text nan
        return col
    monkeypatch.setattr(ctx, "read_source", read)
    made = ev.EVALUATORS["points.drop"](ctx, "p#mask", nodes["p#mask"], nodes["p#mask"]["steps"][0])
    n_nan = int(np.count_nonzero(data.obs["population"].astype(str).to_numpy() == "group_b"))
    assert made["no_color"] == n_nan and made["drawn"] == st.N_OBS - n_nan, made


def test_finding_large_mode_colour_range_is_over_all_cells(path, monkeypatch):
    """large-plot.js numeric colour: lo/hi over every cell (no coordinate test), above largePlotPoints() (1,000,000 by default)."""
    n = 1_000_001
    x = np.zeros(n, dtype=np.float32)
    y = np.zeros(n, dtype=np.float32)
    colour = np.linspace(0.0, 1.0, n, dtype=np.float32)
    x[-1] = np.nan                                                                # the greatest colour has no x: small mode leaves it out
    nodes = {**_axes("p"), "p#color": {"panel": "p", "aspect": "color", "inputs": [], "steps": [],
                                       "source": {"slot": "obs", "key": "c", "axis": "cells"}},
             "p#colorScale": {"panel": "p", "aspect": "colorScale", "inputs": [], "steps": [
                 {"rule": "color.domain@1", "min": None, "max": None, "units": None, "locked": False, "center": False, "hide_outliers": False}]}}
    ctx = ev.Context({"nodes": nodes, "order": list(nodes)}, {}, lambda: (None, None), time.monotonic)
    ctx.rows = None  # every cell: no subset step in this case
    ctx.rows = np.arange(n, dtype=np.int64)
    columns = {"0": x, "1": y, None: colour}
    monkeypatch.setattr(ctx, "read_source", lambda source, rows="shown": ev.Column(columns[source.get("column")], "number", []))
    try:
        made = ev.EVALUATORS["color.domain"](ctx, "p#colorScale", nodes["p#colorScale"], nodes["p#colorScale"]["steps"][0])
    except ev.Refused:
        return                                                                    # refusing is a right answer too
    assert made["hi"] == float(colour.max()), made
