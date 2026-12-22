"""Round-3 review of M3b lane 10, family cellplot (evaluators/cellplot.py): B1 on raw configs, B2 colour ranges, M1 the site's line.

Every expected number is computed by hand in numpy following the page's JS (plot-make.js createFilterMask and the table branch of createPlot,
panel-ui-update.js updateColorSliderUI / applyCentering / drawLockedRange, array-stats.js lockedColorRange) or by the page's own JS under node;
no evaluator or reference function gives an expectation. ``test_finding_*`` hold what the page draws and FAIL on the head under review.
"""
import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.evaluators import cellplot
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review3_cellplot") / "store.zarr")


def _node(script):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not on PATH")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def _static(rel):
    return (Path(cellplot.__file__).parents[4] / "static" / "js" / rel).resolve().as_uri()


def _col(data, key):
    return nh.as_page(data.obs[key])


def _pop(data):
    return data.obs["population"].astype(str).to_numpy()


# ------------------------------------------------------------------------------------------------ B1: raw 0.8.2 configs end to end

RARE = {"id": "cell-grouping-r", "version": 1, "partitionings": [{"source": cs.obs("rare")}]}


def _rare_doc(grouping, extra=None):
    configs = {"cell-grouping-r": grouping, "cell-plot-r": {"id": "cell-plot-r", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-r"})}}
    configs.update(extra or {})
    return cs.panel_set("review3_b1", configs)


def _drawn_r(answer):
    return nh.number(answer, "cell-plot-r#mask", "points.drop", "drawn")


def test_b1_a_legacy_off_entry_gives_the_number_by_the_server(path, data):
    legacy = {**RARE, "groupOverrides": [{"name": "group_c", "key": ["c:group_c"], "off": True}]}
    rare = data.obs["rare"].astype(str).to_numpy()
    assert _drawn_r(nh.run(_rare_doc(legacy), path)) == nh.held("int", int(np.count_nonzero(rare != "group_c")))


def test_b1_a_legacy_off_entry_under_only_leaves_the_list(path, data):
    """only [a, b] + 0.8.2 off on b: the page takes b out of the only list (withMigratedOff), so only a (and nothing else) is drawn."""
    raw = {**RARE, "visible": {"mode": "only", "keys": [["c:group_a"], ["c:group_b"]]},
           "groupOverrides": [{"name": "group_b", "key": ["c:group_b"], "off": True}]}
    script = (f"import {{ normalizeGrouping }} from {json.dumps(_static('utils/cell-grouping.js'))};\n"
              f"console.log(JSON.stringify(normalizeGrouping({json.dumps(raw)}).recipe.visible ?? null));\n")
    assert _node(script) == {"mode": "only", "keys": [["c:group_a"]]}
    rare = data.obs["rare"].astype(str).to_numpy()
    assert _drawn_r(nh.run(_rare_doc(raw), path)) == nh.held("int", int(np.count_nonzero(rare == "group_a")))


def test_b1_two_legacy_off_entries_and_one_on(path, data):
    raw = {**RARE, "groupOverrides": [{"name": "group_c", "key": ["c:group_c"], "off": True}, {"name": "group_a", "key": ["c:group_a"], "off": False},
                                      {"name": "group_b", "key": ["c:group_b"], "off": True}]}
    rare = data.obs["rare"].astype(str).to_numpy()
    assert _drawn_r(nh.run(_rare_doc(raw), path)) == nh.held("int", int(np.count_nonzero(~np.isin(rare, ["group_b", "group_c"]))))


def test_b1_a_legacy_off_entry_in_an_inner_grouping_is_not_a_number(path):
    """An inner grouping whose 0.8.2 entry turns a level off: the outer grouping's groups of that level are off on the page (offBy); the
    evaluator refuses an inner visible, so it must refuse here too (before the normaliser it saw no inner visible and computed every cell)."""
    inner = {"id": "cell-grouping-i", "version": 1, "partitionings": [{"source": cs.obs("rare")}],
             "groupOverrides": [{"name": "group_c", "key": ["c:group_c"], "off": True}]}
    outer = {"id": "cell-grouping-r", "version": 1, "partitionings": [{"source": {"type": "cell-group", "key": "cell-grouping-i"}}]}
    made = _drawn_r(nh.run(_rare_doc(outer, {"cell-grouping-i": inner}), path, strict=False))
    assert made.get("by") != "server", made


# ------------------------------------------------------------------------------------------------ B2: the colour range, unlocked

def _range_doc(colour, table=True, remove=False, **plot):
    configs = {"cell-plot-g": {"id": "cell-plot-g", **cs.umap(color={"type": "obs", "key": colour}), **plot}}
    if table:
        configs["cell-table-g"] = {"id": "cell-table-g", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                                   "searchBuilderConfig": cs.rows_where("population", "group_a")}
        configs["cell-plot-g"].update(tableFilter="cell-table-g", removeNonTableEntries=remove)
    return cs.panel_set("review3_b2", configs)


def _range(answer):
    return (nh.number(answer, "cell-plot-g#colorScale", "color.domain", "lo"), nh.number(answer, "cell-plot-g#colorScale", "color.domain", "hi"))


def _page_mask(c, table, hide_outliers, cmin, cmax, hide_nan=False):
    """createFilterMask over every point: the table's points lose NaN (hideNaN) and outliers; the grey ones only what has no x/y (none here)."""
    numeric = c[~np.isnan(c)]
    lo = cmin if cmin is not None else (numeric.min() if numeric.size else math.inf)
    hi = cmax if cmax is not None else (numeric.max() if numeric.size else -math.inf)
    keep = np.ones(c.size, dtype=bool)
    if hide_nan:
        keep &= ~(table & np.isnan(c))
    if hide_outliers:
        keep &= ~(table & ~np.isnan(c) & ((c < lo) | (c > hi)))
    return keep


def _centred(c, keep):
    f = c[keep]
    f = f[np.isfinite(f)]
    top = float(np.abs(f).max())
    return -top, top


def test_b2_centred_measure_typed_bounds_table_grey_inf_nan(path, data):
    """measure (zeros, NaN, +inf read as missing), table group_a without remove, hide outliers [30, 60], centred: the grey points reach 100."""
    c, table = _col(data, "measure"), _pop(data) == "group_a"
    keep = _page_mask(c, table, True, 30.0, 60.0)
    lo, hi = _centred(c, keep)
    assert hi == 100.0
    answer = nh.run(_range_doc("measure", hideOutliers=True, centeringActive=True, colorMin=30.0, colorMax=60.0), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_centred_measure_no_typed_bounds(path, data):
    """No typed bound: the outlier bounds are the least and greatest value there is, nothing is an outlier."""
    c, table = _col(data, "measure"), _pop(data) == "group_a"
    lo, hi = _centred(c, _page_mask(c, table, True, None, None))
    answer = nh.run(_range_doc("measure", hideOutliers=True, centeringActive=True), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_centred_hide_outliers_without_a_table(path, data):
    c = _col(data, "signed")
    lo, hi = _centred(c, _page_mask(c, np.ones(c.size, dtype=bool), True, -1.0, 1.0))
    assert hi <= 1.0
    answer = nh.run(_range_doc("signed", table=False, hideOutliers=True, centeringActive=True, colorMin=-1.0, colorMax=1.0), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_centred_without_hide_outliers_with_a_table(path, data):
    c = _col(data, "signed")
    lo, hi = _centred(c, np.ones(c.size, dtype=bool))
    answer = nh.run(_range_doc("signed", centeringActive=True, colorMin=-1.0, colorMax=1.0), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_centred_hide_outliers_with_remove(path, data):
    c, table = _col(data, "signed"), _pop(data) == "group_a"
    keep = table & _page_mask(c, table, True, -1.0, 1.0)
    lo, hi = _centred(c, keep)
    answer = nh.run(_range_doc("signed", remove=True, hideOutliers=True, centeringActive=True, colorMin=-1.0, colorMax=1.0), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_centred_hide_outliers_and_nan_with_grey_nan_and_inf(path, data):
    c, table = _col(data, "measure"), _pop(data) == "group_a"
    keep = _page_mask(c, table, True, -5.0, 50.0, hide_nan=True)
    lo, hi = _centred(c, keep)
    answer = nh.run(_range_doc("measure", hideOutliers=True, hideNaN=True, centeringActive=True, colorMin=-5.0, colorMax=50.0), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_uncentred_first_load_fills_the_untyped_max_from_grey_points(path, data):
    """Not centred, first load: Min 30 typed stays; Max untyped is filled from filteredData (grey points included): the max finite value."""
    c, table = _col(data, "measure"), _pop(data) == "group_a"
    keep = _page_mask(c, table, True, 30.0, None)
    f = c[keep]
    hi = float(f[np.isfinite(f)].max())
    answer = nh.run(_range_doc("measure", hideOutliers=True, colorMin=30.0), path)
    assert _range(answer) == (nh.held("float32", 30.0), nh.held("float32", hi))


def test_b2_log_data_units_centred_hide_outliers_with_remove(path, data):
    """Log, bounds 25 and 60 in data units (restoreColorRange: log10 25, log10 60), remove, centred: the logged colours
    (v > f ? log10 v : log10 f, f = 20 the least positive) of the table's points inside the bounds give the range."""
    c, table = _col(data, "measure"), _pop(data) == "group_a"
    f = float(c[(c > 0) & np.isfinite(c)].min())
    with np.errstate(divide="ignore", invalid="ignore"):
        logged = np.where(np.isnan(c), np.nan, np.where(c > f, np.log10(np.where(c > f, c, 1.0)), math.log10(f)))
    keep = table & _page_mask(logged, table, True, math.log10(25.0), math.log10(60.0))
    lo, hi = _centred(logged, keep)
    assert 1.3 < hi <= math.log10(60.0)
    answer = nh.run(_range_doc("measure", remove=True, hideOutliers=True, centeringActive=True, colorMin=25.0, colorMax=60.0,
                               colorRangeUnits="data", color={"type": "obs", "key": "measure", "log": True}), path)
    assert _range(answer) == (nh.held("float32", lo), nh.held("float32", hi))


def test_b2_log_a_min_at_or_below_zero_counts_as_not_typed(path, data):
    """restoreColorRange gives a Min of 0 under Log no value, so the range starts at the least colour drawn, not at a floor below all of them."""
    weights = _col(data, "weights")
    low, high = float(np.nanmin(weights)), float(np.nanmax(weights))
    assert low == 10.0
    for typed in (0.0, -3.0):
        answer = nh.run(_range_doc("weights", table=False, colorMin=typed, colorRangeUnits="data",
                                   color={"type": "obs", "key": "weights", "log": True, "logFloor": 1.0}), path)
        assert _range(answer) == (nh.held("float32", 1.0), nh.held("float32", math.log10(high))), typed


# ------------------------------------------------------------------------------------------------ B2: locked ranges

def _locked_page(limits, data_min, data_max, centred):
    """array-stats.js lockedColorRange (no log), run by the page's own JS."""
    script = (f"import {{ lockedColorRange }} from {json.dumps(_static('utils/array-stats.js'))};\n"
              f"const r = lockedColorRange({json.dumps(limits)}, {{ log: false, centred: {json.dumps(centred)}, floor: {data_min!r}, top: {data_max!r} }});\n"
              "console.log(JSON.stringify([r.min, r.max]));\n")
    return _node(script)


def test_b2_a_locked_typed_range_under_hide_outliers_and_grey_points_is_derivable(path, data):
    """Locked + centred, typed [-1, 1], hide outliers, table without remove. drawLockedRange: no colorLockedLimits stored, centred ->
    limits [colorMin, colorMax] -> lockedColorRange -> -1, 1 whatever the data. Round 3 refused it (a NOTE: a number was derivable); round 4 computes it."""
    c = _col(data, "signed")
    assert _locked_page([-1.0, 1.0], float(np.nanmin(c)), float(np.nanmax(c)), True) == [-1, 1]
    answer = nh.run(_range_doc("signed", hideOutliers=True, centeringActive=True, lockColorRange=True, colorMin=-1.0, colorMax=1.0), path,
                    strict=False)
    lo, hi = _range(answer)
    assert (lo, hi) == (nh.held("float32", -1.0), nh.held("float32", 1.0)), (lo, hi)          # round 4: two typed bounds do not read the data, so it is computed


def test_finding_stored_locked_limits_are_read(path, data):
    """A stored colorLockedLimits (cell-plot schema: data units, kept while lockColorRange is on) is what drawLockedRange reads; the
    evaluator reads colorMin/colorMax instead. Centred, limits [-2, 0.5], colorMin/Max -1/1: the page draws -2, 2."""
    c = _col(data, "signed")
    page = _locked_page([-2.0, 0.5], float(np.nanmin(c)), float(np.nanmax(c)), True)
    assert page == [-2, 2]
    answer = nh.run(_range_doc("signed", table=False, centeringActive=True, lockColorRange=True, colorMin=-1.0, colorMax=1.0,
                               colorLockedLimits=[-2.0, 0.5]), path, strict=False)
    lo, hi = _range(answer)
    assert hi.get("by") != "server" or (lo, hi) == (nh.held("float32", -2.0), nh.held("float32", 2.0)), (lo, hi)


# ------------------------------------------------------------------------------------------------ M1: the site's line as the page reads it

SITE_VALUES = [500000, 500000.0, 250000.5, "300000", " 300000 ", None, True, False, "", " ", "0x10", "-5", -5, 0, "abc", "Infinity", "1_000",
               [5], "1e5"]


def _page_line(value):
    """config.js:473-474 (``v !== null && v >= 0`` then ``Number(v)``) and large-plot-controls.js largeThreshold, under node."""
    script = (f"import {{ largeThreshold }} from {json.dumps(_static('panels/plot-utilities/large-plot-controls.js'))};\n"
              f"const v = {json.dumps(value)}; const D = {{ LARGE_PLOT_POINTS: 1000000 }};\n"
              "if (v !== null && v >= 0) D.LARGE_PLOT_POINTS = Number(v);\n"
              "const t = largeThreshold(D); console.log(JSON.stringify(Number.isFinite(t) ? t : String(t)));\n")
    return _node(script)


@pytest.mark.parametrize("value", SITE_VALUES, ids=[repr(v) for v in SITE_VALUES])
def test_finding_m1_the_site_line_where_the_page_draws_large_the_evaluator_does_not_compute(value):
    """A line the page puts LOWER than the evaluator's would give numbers for plots the page draws in large mode."""
    page = _page_line(value)
    page = math.inf if page == "Infinity" else page

    class Ctx:
        site = {"large_plot_points": value}
    mine = cellplot._large_points(Ctx())
    assert not (page < mine), (value, page, mine)


# ------------------------------------------------------------------------------------------------ round 4: the stored locked limits, and the narrowed refusal

def test_round4_stored_locked_limits_without_centering_are_the_range(path, data):
    """Not centred: drawLockedRange still runs lockedColorRange over a stored colorLockedLimits ([-2, 0.5] is drawn as typed, whatever colorMin/Max say)."""
    c = _col(data, "signed")
    assert _locked_page([-2.0, 0.5], float(np.nanmin(c)), float(np.nanmax(c)), False) == [-2, 0.5]
    answer = nh.run(_range_doc("signed", table=False, lockColorRange=True, colorMin=-1.0, colorMax=1.0, colorLockedLimits=[-2.0, 0.5]), path, strict=False)
    assert _range(answer) == (nh.held("float32", -2.0), nh.held("float32", 0.5))


def test_round4_stored_locked_limits_are_dropped_by_the_page_when_unlocked(path, data):
    """The page deletes colorLockedLimits when the lock is off (listeners.js): a leftover value, even a malformed one, changes nothing."""
    answer = nh.run(_range_doc("signed", table=False, centeringActive=True, colorMin=-1.0, colorMax=1.0, colorLockedLimits="x"), path, strict=False)
    c = _col(data, "signed")
    f = c[np.isfinite(c)]
    top = float(np.abs(f).max())
    assert _range(answer) == (nh.held("float32", -top), nh.held("float32", top))


@pytest.mark.parametrize("limits", [[1.0], "x", [1.0, "a"], [1.0, True], [1, 2, 3]])
def test_round4_malformed_locked_limits_are_refused_not_guessed(path, limits):
    answer = nh.run(_range_doc("signed", table=False, centeringActive=True, lockColorRange=True, colorMin=-1.0, colorMax=1.0, colorLockedLimits=limits),
                    path, strict=False)
    lo, hi = _range(answer)
    assert lo.get("by") != "server" and hi.get("by") != "server"


def test_round4_a_locked_range_with_one_bound_untyped_under_hide_outliers_is_still_refused(path):
    """Narrowed refusal (NOTE 2): only a range that reads the data stays refused; a missing bound is the data's."""
    answer = nh.run(_range_doc("signed", hideOutliers=True, lockColorRange=True, colorMin=-1.0), path, strict=False)
    lo, hi = _range(answer)
    assert hi.get("by") != "server" and lo.get("by") != "server"
