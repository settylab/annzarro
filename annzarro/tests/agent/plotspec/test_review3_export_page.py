"""Review round 3 of the export (family page): Cell Plot mask, colour scale and large plot against the page's own arithmetic (static/js).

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
CG = {"type": "cell-group", "key": "cell-grouping-b"}


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    return st.make_store(str(tmp_path_factory.mktemp("review3_page_store") / "plot.zarr"))


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


def plot(color, **extra):
    return {"id": "cell-plot-a", **cm.umap(color=color), **extra}


def table(config, columns=None):
    return {"id": "cell-table-a", "columns": columns or [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
            "searchBuilderConfig": config}


def grouping(key="population", **extra):
    return {"id": "cell-grouping-b", "version": 1, "partitionings": [{"source": cm.obs(key)}], **extra}


def numbers_of(document, tmp_path, store, large=None, site=None):
    spec = build(document, dataset=DATASET)
    if large is None:
        text = adapters.full_script(spec, limit=10 ** 7, site=site)
    else:
        rules = {s["rule"] for n in spec["nodes"].values() for s in n.get("steps") or [] if isinstance(s.get("rule"), str)}
        text = export.script(spec, adapters.reference_modules(), adapters=adapters.adapter_modules(), limit=10 ** 8,
                             unfed={r for r in rules if r.startswith(adapters.UNFED)}, large=large)
    tmp_path.mkdir(parents=True, exist_ok=True)
    done, numbers, _ = run(text, tmp_path, "--numbers", "x", store=store)
    assert done.returncode == 0, done.stderr[-2000:]
    return spec, numbers, done


def pop(data):
    return data.obs["population"].astype(str).to_numpy()


# --- findings -----------------------------------------------------------------------------------------------------------------------------


@needs_run
def test_finding_a_level_turned_off_in_an_inner_grouping_is_drawn_by_a_plot_coloured_by_the_outer_one(tmp_path, store_path, data):
    """Grouping c is built on grouping b; b has group_a off. The server's reply for c keeps group_a's cells in a group (turning a group off
    asks nothing of the server, grouping-order.js:1053), and orderOf marks every group of c holding an off level of b off (offByOf,
    grouping-order.js:174-180, fed by group-sources.js readingOf `off`), so the plot leaves those cells out (hiddenCells, offMask).
    The script's groups adapter (groups.py:140-143) makes b's off cells -1, so c has them in no group, and the plot draws them grey."""
    document = cm.panel_set("nested", {"cell-grouping-b": grouping(visible={"mode": "except", "keys": [["c:group_a"]]}),
                                       "cell-grouping-c": {"id": "cell-grouping-c", "version": 1, "partitionings": [{"source": CG}]},
                                       "cell-plot-a": plot({"type": "cell-group", "key": "cell-grouping-c"})})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    page_drawn = int((pop(data) != "group_a").sum())
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == page_drawn, (mask["drawn"], page_drawn)


@needs_run
@pytest.mark.parametrize("color,hidden", [({"type": "obs", "key": "population"}, "group_a"), (CG, "c:group_a")])
def test_finding_hidden_legend_levels_of_the_colour_are_drawn_by_the_script(tmp_path, store_path, data, color, hidden):
    """The Color row's stored ``hiddenLevels`` (utils/hidden-levels.js; legend-levels.js: "a plot opened from a link draws fewer points";
    browser test_cell_plot_levels.py:146-160 counts them out of "N of M cells shown"). No part of annzarro/agent reads it: the builder
    drops it and the mask draws every cell."""
    configs = {"cell-plot-a": plot({**color, "hiddenLevels": [hidden]})}
    if color is CG:
        configs["cell-grouping-b"] = grouping()
    _, numbers, _ = numbers_of(cm.panel_set("hidden", configs), tmp_path, store_path)
    page_drawn = int((pop(data) != "group_a").sum())
    mask = numbers["cell-plot-a#mask"]
    assert mask is None or mask["drawn"] == page_drawn, (mask["drawn"], page_drawn)


# --- checks -------------------------------------------------------------------------------------------------------------------------------


@needs_run
def test_check_off_groups_of_the_colour_grouping(tmp_path, store_path, data):
    p = pop(data)
    wna = data.obs["with_na"].astype(object).to_numpy()
    cases = [
        (grouping(visible={"mode": "except", "keys": [["c:group_a"]]}), {}, int((p != "group_a").sum())),
        (grouping(visible={"mode": "only", "keys": [["c:group_b"]]}), {}, int((p == "group_b").sum())),
        (grouping(visible={"mode": "except", "keys": [["c:group_a"]]}), {"hideNaN": True}, int((p != "group_a").sum())),
        # no value is the group @na ("No value", not a missing category): drawn under Hide NaN
        (grouping("with_na", visible={"mode": "except", "keys": [["c:group_a"]]}), {"hideNaN": True}, int(sum(v != "group_a" for v in wna))),
        (grouping("with_na", visible={"mode": "except", "keys": [["@na"]]}), {}, int(sum(isinstance(v, str) for v in wna))),
    ]
    for i, (g, extra, want) in enumerate(cases):
        _, numbers, _ = numbers_of(cm.panel_set("off", {"cell-grouping-b": g, "cell-plot-a": plot(CG, **extra)}), tmp_path / str(i), store_path)
        assert numbers["cell-plot-a#mask"]["drawn"] == want, (i, numbers["cell-plot-a#mask"], want)
    _, numbers, done = numbers_of(cm.panel_set("off", {"cell-grouping-b": grouping(groupOverrides=[{"key": ["c:group_a"], "off": True}]),
                                                      "cell-plot-a": plot(CG)}), tmp_path / "o", store_path)
    assert numbers["cell-plot-a#mask"] is None and '"cell-grouping-b#groups" (OffByOverride)' in done.stderr


@needs_run
def test_check_hide_outliers_under_log_in_data_units(tmp_path, store_path, data):
    v = data.obs["measure"].to_numpy()
    logs = np.where(~np.isfinite(v), np.nan, np.log10(np.where(v > 20.0, v, 20.0)))      # the page gets no infinite value
    above, below = int(np.count_nonzero(logs > 1.5)), int(np.count_nonzero(logs < 1.4))
    for i, (extra, want) in enumerate(((dict(colorMax=10 ** 1.5, colorRangeUnits="data"), above),
                                       (dict(colorMin=0, colorMax=10 ** 1.5, colorRangeUnits="data"), above),     # Min <= 0: null (data min)
                                       (dict(colorMax=-5, colorRangeUnits="data"), 0),                            # Max <= 0: refused, null
                                       (dict(colorMin=10 ** 1.4, colorRangeUnits="data"), below),
                                       (dict(colorMax=1.5), above))):                                              # an old link: drawn units
        document = cm.panel_set("log", {"cell-plot-a": plot({"type": "obs", "key": "measure", "log": True}, hideOutliers=True, **extra)})
        _, numbers, _ = numbers_of(document, tmp_path / str(i), store_path)
        assert numbers["cell-plot-a#mask"]["outliers"] == want, (i, numbers["cell-plot-a#mask"], want)


@needs_run
def test_check_the_large_plot_line_counts_the_views_cells_under_a_table_that_removes(tmp_path, store_path):
    def document(subset="keep"):
        d = cm.panel_set("lg", {"cell-table-a": table(cm.rows_where("population", "group_b")),
                                "cell-plot-a": plot({"type": "obs", "key": "signed"}, tableFilter="cell-table-a", removeNonTableEntries=True)})
        if subset != "keep":
            d["view"]["subset"] = subset
        return d
    for i, (subset, line, stops) in enumerate(((None, 5000, True), (None, 10000, False), ("keep", 8999, True), ("keep", 9000, False))):
        _, numbers, done = numbers_of(document(subset), tmp_path / str(i), store_path, large=(line, {"cell-plot-a"}))
        assert (numbers["cell-plot-a#mask"] is None) == stops, (i, done.stderr[-600:])
        if stops:
            assert '"cell-plot-a#rows" (above the large-plot line)' in done.stderr
    site = {"subset_threshold": 200_000, "subset_size": 100_000, "large_plot_points": 5000}
    _, numbers, _ = numbers_of(document(), tmp_path / "site", store_path, site=site)
    assert numbers["cell-plot-a#mask"] is None


@needs_run
def test_check_an_uncomputed_table_filter_without_a_hide_draws_every_point(tmp_path, store_path):
    config = {"logic": "AND", "criteria": [{"condition": "=", "data": "grouping", "origData": "cell-group_cell-grouping-b_main", "type": "string",
                                            "value": ["group_b"]}]}
    document = cm.panel_set("unset", {"cell-grouping-b": grouping(),
                                      "cell-table-a": table(config, [{"type": "cell-group", "key": "cell-grouping-b", "label": "grouping"}]),
                                      "cell-plot-a": plot({"type": "obs", "key": "measure"}, tableFilter="cell-table-a", colorMin=50, colorMax=100)})
    _, numbers, _ = numbers_of(document, tmp_path, store_path)
    assert numbers["cell-table-a#filter"] is None
    assert numbers["cell-plot-a#mask"]["drawn"] == st.N_OBS and numbers["cell-plot-a#colorScale"] == [50.0, 100.0]
