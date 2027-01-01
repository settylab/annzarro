"""A table's filter is set anew by a button of the page while a column it reads is still on its way: the other conditions stay."""
import csv

import numpy as np
import pytest

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_group_table_column import (BOX, CELL_TYPE, GA, OBS_TYPE, SIZES, TA, _grouping, _open, _table, by, equals, key_of,  # noqa: F401
                                                            lh, page, served, until)
from annzarro.tests.core import grouping_store as gstore

OTHER = {"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main", "type": "string", "value": ["B cell"]}
PASS = "(box) => jQuery(box + ' .dataTables_scrollBody table').DataTable().rows({ search: 'applied' }).count()"
SAVED = "(id) => (window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria || []).map((c) => [c.origData, c.condition, c.value])"
HELD = "(box) => document.querySelector(box).classList.contains('az-score-held')"
DRAWS = """(box) => { window.__draws = []; const t = jQuery(box + ' .dataTables_scrollBody table');
    t.on('draw.dt', () => window.__draws.push((t.DataTable().searchBuilder.getDetails().criteria || []).filter((c) => c.condition).length)); }"""


@pytest.mark.parametrize("comes", ["after the press", "just before the press", "with the table"])
def test_remove_this_filter_leaves_the_condition_on_another_column(page, served, comes):  # noqa: F811
    late = comes != "with the table"
    kept, hold = [], [late]

    def let_go():
        hold[0] = False
        for route in kept:
            route.continue_()

    page.route("**/data/obs?**", lambda route: kept.append(route) if hold[0] and "cell_type" in route.request.url else route.continue_())
    both = equals(GA, "Grouping 1", "in Table 1 | B cell")
    both["criteria"].append(OTHER)
    _open(page, served, {TA: _table([OBS_TYPE, by(GA)], searchBuilderConfig=both),
                         GA: _grouping(partitionings=[{"source": {"type": "table", "key": TA}}, CELL_TYPE])}, open_ids=(TA, GA))
    lh.wait_table_notice(page, BOX, "cycle")
    assert bool(kept) == late, "the column is held back, or read"
    page.evaluate(DRAWS, BOX)
    if comes == "just before the press":
        with page.expect_response(lambda reply: "cell_type" in reply.url):
            let_go()
    lh.table_action(page, BOX, "score-unfilter")
    waits._wait(page, lambda: key_of(GA) not in [c[0] for c in page.evaluate(SAVED, TA)], "the condition on the grouping is gone")
    assert page.evaluate(SAVED, TA) == [["obs_cell_type_main", "=", ["B cell"]]], "and it alone"
    assert 0 not in page.evaluate("() => window.__draws"), "no draw in between, without a filter"
    if comes == "after the press":
        waits.expect_stays(lambda: page.evaluate(HELD, BOX), "the rows wait for the column", page=page)
        let_go()
    until(page, f"([box, n]) => ({PASS})(box) === n && !({HELD})(box)", [BOX, SIZES["B cell"]])
    assert page.evaluate(SAVED, TA) == [["obs_cell_type_main", "=", ["B cell"]]]


PL = "cell-plot-P"
IN_PLOT = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`); return g?._fullData ? new Set(g._fullData
    .filter((t) => !/Focused/.test(t.name || '')).flatMap((t) => Array.from(t.customdata || []).filter((c, i) => typeof c === 'string' && Number.isFinite(t.x[i]) && Number.isFinite(t.y[i])))).size : -1; }"""


def test_after_the_press_the_table_its_plot_and_its_file_have_the_cells_of_the_condition_that_stays(page, served):  # noqa: F811
    kept, hold = [], [True]
    page.route("**/data/obs?**", lambda route: kept.append(route) if hold[0] and "cell_type" in route.request.url else route.continue_())
    both = equals(GA, "Grouping 1", "in Table 1 | B cell")
    both["criteria"].append(OTHER)
    axis = [{"type": "obs", "key": key, "column": ""} for key in ("pseudotime", "depth")]
    plot = {"id": PL, "title": "Plot 1", "x": axis[0], "y": axis[1], "z": None, "color": {"type": "none", "key": "", "column": ""},
            "tableFilter": TA, "removeNonTableEntries": True}
    _open(page, served, {TA: _table([OBS_TYPE, by(GA)], searchBuilderConfig=both), PL: plot,
                         GA: _grouping(partitionings=[{"source": {"type": "table", "key": TA}}, CELL_TYPE])}, open_ids=(TA, GA, PL))
    lh.wait_table_notice(page, BOX, "cycle")
    assert kept, "the column is held back"
    lh.table_action(page, BOX, "score-unfilter")
    waits._wait(page, lambda: key_of(GA) not in [c[0] for c in page.evaluate(SAVED, TA)], "the condition on the grouping is gone")
    hold[0] = False
    for route in kept:
        route.continue_()
    obs = gstore.make_data().obs
    drawn = int(((obs["cell_type"] == "B cell") & np.isfinite(obs["pseudotime"].astype(float)) & np.isfinite(obs["depth"].astype(float))).sum())
    until(page, f"([id, n]) => ({IN_PLOT})(id) === n", [PL, drawn])
    until(page, f"([box, n]) => ({PASS})(box) === n && !({HELD})(box)", [BOX, SIZES["B cell"]])
    page.wait_for_selector(f"#export-csv-{TA}:not([disabled])", state="attached")
    with page.expect_download() as download:
        page.locator(f"#export-csv-{TA}").evaluate("(b) => b.click()")
    with open(download.value.path(), encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert len(rows) - 1 == SIZES["B cell"], "and so has the file"
