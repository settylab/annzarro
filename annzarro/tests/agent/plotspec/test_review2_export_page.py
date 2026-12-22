"""Review round 2 of the export (family page): Cell Plot nodes against the page's own arithmetic (static/js), not against the reference.

``test_finding_*`` asserts what the page draws (or an honest stop); a failure is a finding. ``test_check_*`` should pass.
"""
import numpy as np
import pytest

from annzarro.agent.plotspec import adapters, export
from annzarro.agent.plotspec.build import build
from annzarro.tests.agent.plotspec import cases as cm
from annzarro.tests.agent.plotspec import store as st
from annzarro.tests.agent.plotspec.test_export import needs_run, run

DATASET = {"name": "plot_fixture", "n_obs": st.N_OBS, "n_var": st.N_VAR}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review2_page_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


def table(config, columns=None):
    return {"id": "cell-table-a", "columns": columns or [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
            "searchBuilderConfig": config}


def grouping(**extra):
    return {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": cm.obs("population")}], **extra}


def numbers_of(document, tmp_path, store, large=None, site=None):
    spec = build(document, dataset=DATASET, site=site)
    if large is None:
        text = adapters.full_script(spec, limit=10 ** 7)
    else:
        rules = {s["rule"] for n in spec["nodes"].values() for s in n.get("steps") or [] if isinstance(s.get("rule"), str)}
        text = export.script(spec, adapters.reference_modules(), adapters=adapters.adapter_modules(), limit=10 ** 8,
                             unfed={r for r in rules if r.startswith(adapters.UNFED)}, large=large)
    tmp_path.mkdir(parents=True, exist_ok=True)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return spec, numbers, done


# --- findings -----------------------------------------------------------------------------------------------------------------------------


@needs_run
def test_finding_a_table_filter_not_computed_beside_a_plot_that_keeps_the_other_points_leaves_hide_nan_over_every_point(tmp_path, store_path, data):
    """A grouping column (a categorical source column) in the table: the filter is a stop (rows.py _typed), the plot's rows too, but the
    mask is computed as if no table were linked (page.py _greys_differ returns False on a None rows input). The page hides NaN on the
    table's points only (plot-make.js:2189-2207)."""
    config = {"logic": "AND", "criteria": [{"condition": "=", "data": "grouping", "origData": "cell-group_cell-grouping-b_main", "type": "string",
                                            "value": ["group_b"]}]}
    document = cm.panel_set("grey_unset", {"cell-grouping-b": grouping(),
                                           "cell-table-a": table(config, [{"type": "cell-group", "key": "cell-grouping-b", "label": "grouping"}]),
                                           "cell-plot-a": plot({"type": "obs", "key": "measure"}, tableFilter="cell-table-a", hideNaN=True)})
    _, numbers, done = numbers_of(document, tmp_path, store_path)
    assert numbers["cell-table-a#filter"] is None and numbers["cell-plot-a#rows"] is None
    assert 'not computed: "cell-plot-a#mask" (TableFilterNotComputed)' in done.stderr
    nan = np.isnan(data.obs["measure"].to_numpy())
    page_drawn = st.N_OBS - int((nan & (data.obs["population"].astype(str).to_numpy() == "group_b")).sum())
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == page_drawn, (mask, page_drawn)


@needs_run
def test_finding_a_group_turned_off_in_the_colour_grouping_is_drawn_by_the_script(tmp_path, store_path, data):
    """visible except group_a: the page leaves the cells of an off group out of a Cell Plot coloured by the grouping
    (cell-group-source.js:196 series.hide, plot-make.js:2263 offMask); the mask ignores the factor's ``shown``."""
    document = cm.panel_set("off", {"cell-grouping-b": grouping(visible={"mode": "except", "keys": [["c:group_a"]]}),
                                    "cell-plot-a": plot({"type": "cell-group", "key": "cell-grouping-b"})})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    page_drawn = int((data.obs["population"].astype(str).to_numpy() != "group_a").sum())
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == page_drawn, (mask["drawn"], page_drawn)


@needs_run
def test_finding_hide_outliers_under_log_with_bounds_in_data_units_compares_data_units_with_log_colours(tmp_path, store_path, data):
    """restoreColorRange (array-stats.js:279) turns a data-unit Max into log10 before createFilterMask; points.drop gets the raw 31.62."""
    document = cm.panel_set("units", {"cell-plot-a": plot({"type": "obs", "key": "measure", "log": True}, hideOutliers=True, colorMax=10 ** 1.5,
                                                          colorRangeUnits="data")})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    v = data.obs["measure"].to_numpy()
    logs = np.where(~np.isfinite(v), np.nan, np.log10(np.where(v > 20.0, v, 20.0)))      # the page gets no infinite value
    page_outliers = int(np.count_nonzero(logs > 1.5))
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["outliers"] == page_outliers, (mask["outliers"], page_outliers)


@needs_run
def test_finding_above_the_line_a_table_that_removes_the_other_points_hides_the_large_plot_from_the_script(tmp_path, store_path):
    """The page counts DataManager.getCells() (plot-make.js:1068, the view's cells, before the table) and above the line draws every cell
    with no table filter; the script counts the node's rows, which are the table's (3,000), so it computes under a line of 5,000."""
    document = cm.panel_set("large_table", {"cell-table-a": table(cm.rows_where("population", "group_b")),
                                            "cell-plot-a": plot({"type": "obs", "key": "signed"}, tableFilter="cell-table-a",
                                                                removeNonTableEntries=True)})
    document["view"]["subset"] = None
    _, numbers, done = numbers_of(document, tmp_path, store_path, large=(5000, {"cell-plot-a"}))
    assert numbers["cell-plot-a#mask"] is None and numbers["cell-plot-a#colorScale"] is None, (numbers["cell-plot-a#mask"], done.stderr[-800:])


def test_finding_the_export_reads_no_site_line():
    """build() takes the site; full_script has no site and writes the built-in line, whatever the site the specification was built for."""
    site = {"subset_threshold": 200_000, "subset_size": 100_000, "large_plot_points": 5000}
    spec = build(cm.panel_set("site", {"cell-plot-a": plot({"type": "obs", "key": "signed"})}), dataset=DATASET, site=site)
    line = [x for x in adapters.full_script(spec, site=site).split("\n") if x.startswith("LARGE = json.loads(")][0]
    assert '\\"points\\":5000' in line, line
    line = [x for x in adapters.full_script(spec).split("\n") if x.startswith("LARGE = json.loads(")][0]
    assert '\\"points\\":1000000' in line, line            # no site: the built-in line


# --- checks -------------------------------------------------------------------------------------------------------------------------------


@needs_run
def test_check_categorical_hide_nan_beside_a_table_that_keeps_the_other_points(tmp_path, store_path, data):
    def document(**more):
        return cm.panel_set("cat", {"cell-table-a": table(cm.rows_where("population", "group_b")),
                                    "cell-plot-a": plot({"type": "obs", "key": "with_na"}, tableFilter="cell-table-a", **more)})
    _, numbers, done = numbers_of(document(hideNaN=True), tmp_path / "a", store_path)
    assert numbers["cell-plot-a#mask"] is None and 'not computed: "cell-plot-a#mask" (GreyPointWouldBeHidden)' in done.stderr
    _, numbers, _ = numbers_of(document(), tmp_path / "b", store_path)
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS


@needs_run
def test_check_hide_outliers_beside_a_table_that_keeps_the_other_points_equals_the_page_when_no_grey_point_is_out(tmp_path, store_path, data):
    signed = data.obs["signed"].to_numpy()
    for i, (extra, want) in enumerate(((dict(colorMin=-10, colorMax=10), [-10.0, 10.0]),
                                       (dict(centeringActive=True), [-float(np.abs(signed).max()), float(np.abs(signed).max())]))):
        document = cm.panel_set("out", {"cell-table-a": table(cm.rows_where("population", "group_b")),
                                        "cell-plot-a": plot({"type": "obs", "key": "signed"}, tableFilter="cell-table-a", hideOutliers=True, **extra)})
        _, numbers, _ = numbers_of(document, tmp_path / str(i), store_path)
        assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS and numbers["cell-plot-a#colorScale"] == want


@needs_run
@pytest.mark.parametrize("extra,want", [
    (dict(colorMin=-1, colorMax=2, lockColorRange=True), [-1.0, 2.0]),                                  # locked: typed (drawLockedRange, no limits)
    (dict(colorMin=-1, colorMax=2, lockColorRange=True, centeringActive=True), [-2.0, 2.0]),           # locked + centred: the larger |bound|
    (dict(colorMin=-1, colorMax=1, centeringActive=True), "absmax"),                                    # centred, unlocked: typed bounds overwritten
    (dict(colorMin=-1), "min_only"),                                                                    # one bound typed: the other from the data
], ids=["locked", "locked_centred", "centred", "min_only"])
def test_check_first_load_colour_range_variants_equal_the_page(tmp_path, store_path, data, extra, want):
    signed = data.obs["signed"].to_numpy()
    want = {"absmax": [-float(np.abs(signed).max()), float(np.abs(signed).max())], "min_only": [-1.0, float(signed.max())]}.get(want, want) \
        if isinstance(want, str) else want
    _, numbers, _ = numbers_of(cm.panel_set("fl", {"cell-plot-a": plot({"type": "obs", "key": "signed"}, **extra)}), tmp_path, store_path)
    assert numbers["cell-plot-a#colorScale"] == want


@needs_run
def test_check_first_load_log_typed_unlocked_bounds_in_drawn_units_hold(tmp_path, store_path):
    document = cm.panel_set("fl_log", {"cell-plot-a": plot({"type": "obs", "key": "measure", "log": True}, colorMin=1.4, colorMax=1.8)})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    assert numbers["cell-plot-a#colorScale"] == [1.4, 1.8]


@needs_run
def test_check_a_where_subset_stops_every_cell_plot_node_and_no_subset_computes(tmp_path, store_path):
    document = cm.panel_set("where", {"cell-plot-a": plot({"type": "obs", "key": "signed"})},
                            subset={"where": [{"column": "population", "op": "=", "value": "group_b"}]})
    _, numbers, done = numbers_of(document, tmp_path / "w", store_path)
    for aspect in ("rows", "x", "y", "color", "mask", "colorScale"):
        assert numbers["cell-plot-a#" + aspect] is None
        assert 'not computed: "cell-plot-a#%s" (rows not computed)' % aspect in done.stderr
    document = cm.panel_set("none", {"cell-plot-a": plot({"type": "obs", "key": "signed"})})
    document["view"]["subset"] = None
    _, numbers, _ = numbers_of(document, tmp_path / "n", store_path)
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS and numbers["cell-plot-a#colorScale"] is not None


@needs_run
def test_check_the_line_counts_the_cells_after_the_subset_exactly(tmp_path, store_path):
    document = cm.panel_set("line", {"cell-plot-a": plot({"type": "obs", "key": "signed"})}, subset={"n": 5000, "seed": 3})
    for points, stopped in ((5000, False), (4999, True)):
        _, numbers, _ = numbers_of(document, tmp_path / str(points), store_path, large=(points, {"cell-plot-a"}))
        assert (numbers["cell-plot-a#mask"] is None) == stopped and (numbers["cell-plot-a#colorScale"] is None) == stopped


@needs_run
def test_check_an_old_group_switch_on_the_colour_grouping_is_a_named_stop(tmp_path, store_path):
    document = cm.panel_set("b1", {"cell-grouping-b": grouping(groupOverrides=[{"name": "group_a", "key": ["c:group_a"], "off": True}]),
                                   "cell-plot-a": plot({"type": "cell-group", "key": "cell-grouping-b"})})
    _, numbers, done = numbers_of(document, tmp_path, store_path)
    assert numbers["cell-plot-a#mask"] is None and '"cell-grouping-b#groups" (OffByOverride)' in done.stderr
