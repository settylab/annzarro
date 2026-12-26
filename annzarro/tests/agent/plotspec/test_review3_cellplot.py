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


# ------------------------------------------------------------------------------------------------ B2: the colour range

def _range_doc(colour, table=True, remove=False, **plot):
    configs = {"cell-plot-g": {"id": "cell-plot-g", **cs.umap(color={"type": "obs", "key": colour}), **plot}}
    if table:
        configs["cell-table-g"] = {"id": "cell-table-g", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
                                   "searchBuilderConfig": cs.rows_where("population", "group_a")}
        configs["cell-plot-g"].update(tableFilter="cell-table-g", removeNonTableEntries=remove)
    return cs.panel_set("review3_b2", configs)


def _range(answer):
    return (nh.number(answer, "cell-plot-g#colorScale", "color.domain", "lo"), nh.number(answer, "cell-plot-g#colorScale", "color.domain", "hi"))


def _page_range(c, keep=None, low=None, high=None, centred=False):
    """color-bound.js colourRange over the colours of the points drawn (Hide Outliers aside): a typed limit, else the finite least or greatest."""
    f = c[np.isfinite(c) if keep is None else keep & np.isfinite(c)]
    low, high = float(f.min()) if low is None else low, float(f.max()) if high is None else high
    top = max(abs(low), abs(high))
    return (-top, top) if centred else (low, high)


def _held(low, high):
    return (nh.held("float32", low), nh.held("float32", high))


def test_b2_centred_measure_typed_bounds_table_grey_inf_nan(path):
    """measure (zeros, NaN, +inf read as missing), table group_a without remove, hide outliers [30, 60], centred: the typed limits decide, not the grey points at 100."""
    answer = nh.run(_range_doc("measure", hideOutliers=True, centeringActive=True, colorMin=30.0, colorMax=60.0), path)
    assert _range(answer) == _held(-60.0, 60.0)


def test_b2_centred_measure_no_typed_bounds(path, data):
    """No typed bound: the range is that of the points drawn, grey ones too, and nothing is outside it."""
    answer = nh.run(_range_doc("measure", hideOutliers=True, centeringActive=True), path)
    assert _range(answer) == _held(*_page_range(_col(data, "measure"), centred=True))
    assert nh.number(answer, "cell-plot-g#mask", "points.drop", "color_outliers") == nh.held("int", 0)


def test_b2_centred_hide_outliers_without_a_table(path):
    answer = nh.run(_range_doc("signed", table=False, hideOutliers=True, centeringActive=True, colorMin=-1.0, colorMax=1.0), path)
    assert _range(answer) == _held(-1.0, 1.0)


def test_b2_centred_without_hide_outliers_with_a_table(path):
    answer = nh.run(_range_doc("signed", centeringActive=True, colorMin=-1.0, colorMax=1.0), path)
    assert _range(answer) == _held(-1.0, 1.0)


@pytest.mark.parametrize("remove", [False, True])
def test_b2_hidden_outliers_are_the_tables_points_outside_the_range_drawn(path, data, remove):
    """Center makes the range of [-1, 1.5] plus and minus 1.5: the table's points outside that are hidden, grey ones are not."""
    c, table = _col(data, "signed"), _pop(data) == "group_a"
    answer = nh.run(_range_doc("signed", remove=remove, hideOutliers=True, centeringActive=True, colorMin=-1.0, colorMax=1.5), path)
    outside = table & (np.abs(c) > 1.5)
    assert 0 < outside.sum() < (table & (c < -1.0) | table & (c > 1.5)).sum()          # the typed limits alone would hide more
    assert _range(answer) == _held(-1.5, 1.5)
    assert nh.number(answer, "cell-plot-g#mask", "points.drop", "outliers") == nh.held("int", int(outside.sum()))


def test_b2_with_no_colour_drawn_no_point_of_the_table_is_an_outlier(tmp_path, data):
    """createFilterMask: the one coloured cell of the table has no place, so the range is NaN, and nothing is below or above it."""
    first = int(np.flatnonzero(_pop(data) == "group_a")[0])
    only, gap = np.full(st.N_OBS, np.nan), np.arange(st.N_OBS, dtype=np.float64)
    only[first], gap[first] = 5.0, np.nan
    store = st._write_store(str(tmp_path / "lone.zarr"), "csc", st.PlotData(data.obs.assign(only=only, gap=gap), data.x, data.counts, data.obsm))
    answer = nh.run(_range_doc("only", hideOutliers=True, x={"type": "obs", "key": "gap"}), store)
    got = {k: nh.number(answer, "cell-plot-g#mask", "points.drop", k) for k in ("drawn", "no_xyz", "outliers", "color_outliers")}
    assert got == {"drawn": nh.held("int", st.N_OBS - 1), "no_xyz": nh.held("int", 1), "outliers": nh.held("int", 0), "color_outliers": nh.held("int", 0)}


def test_b2_centred_hide_outliers_and_nan_with_grey_nan_and_inf(path):
    answer = nh.run(_range_doc("measure", hideOutliers=True, hideNaN=True, centeringActive=True, colorMin=-5.0, colorMax=50.0), path)
    assert _range(answer) == _held(-50.0, 50.0)


def test_b2_uncentred_first_load_fills_the_untyped_max_from_grey_points(path, data):
    """Min 30 typed stays; Max untyped is the greatest finite value of the points drawn, grey points included."""
    answer = nh.run(_range_doc("measure", hideOutliers=True, colorMin=30.0), path)
    assert _range(answer) == _held(*_page_range(_col(data, "measure"), low=30.0))


def test_b2_log_data_units_centred_hide_outliers_with_remove(path):
    """Log, bounds 25 and 60 in data units (restoreColorRange: log10 25, log10 60), centred: the larger |log10|."""
    answer = nh.run(_range_doc("measure", remove=True, hideOutliers=True, centeringActive=True, colorMin=25.0, colorMax=60.0,
                               colorRangeUnits="data", color={"type": "obs", "key": "measure", "log": True}), path)
    assert _range(answer) == _held(-math.log10(60.0), math.log10(60.0))


def test_b2_log_a_min_at_or_below_zero_counts_as_not_typed(path, data):
    """restoreColorRange gives a Min of 0 under Log no value, so the range starts at the least colour drawn, not at a floor below all of them."""
    low, high = _page_range(_col(data, "weights"))
    assert low == 10.0
    answer = nh.run(_range_doc("weights", table=False, colorMin=0.0, colorRangeUnits="data",
                               color={"type": "obs", "key": "weights", "log": True, "logFloor": 1.0}), path)
    assert _range(answer) == _held(1.0, math.log10(high))


# ------------------------------------------------------------------------------------------------ B2: locked ranges

def test_b2_a_locked_range_under_hide_outliers_and_grey_points_is_the_unlocked_one(path, data):
    """The lock decides what a later change of the colour does to the limits; the range drawn does not read it, with one typed limit too."""
    for typed in ({"colorMin": -1.0, "colorMax": 1.0}, {"colorMin": -1.0}):
        ranges = [_range(nh.run(_range_doc("signed", hideOutliers=True, lockColorRange=locked, **typed), path)) for locked in (True, False)]
        assert ranges[0] == ranges[1] == _held(*_page_range(_col(data, "signed"), low=-1.0, high=typed.get("colorMax")))


@pytest.mark.parametrize("centred", [False, True])
@pytest.mark.parametrize("limits", [[-2.0, 0.5], [1.0], "x", [1.0, "a"], [1.0, True], [1, 2, 3]])
def test_round4_stored_locked_limits_of_an_older_set_are_not_read(path, limits, centred):
    answer = nh.run(_range_doc("signed", table=False, centeringActive=centred, lockColorRange=True, colorMin=-1.0, colorMax=1.0, colorLockedLimits=limits),
                    path, strict=False)
    assert _range(answer) == _held(-1.0, 1.0)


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
