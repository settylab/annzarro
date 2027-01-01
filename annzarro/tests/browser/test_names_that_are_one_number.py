"""Two names of a column that are one number, such as "1.1" and "1.10", are two to a table's filter, and to the plot that takes its cells.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import csv
import json
import os
import urllib.parse

import numpy as np
import pytest

from annzarro.tests.browser.subset_menu_helpers import open_dialog
from annzarro.tests.browser.table_columns import add_column, wait_table_ready
from annzarro.tests.browser.table_filter import close_filter, open_filter, popover
from annzarro.tests.browser.test_subset_use_numbers import CELLS, COLUMNS, NUMBERED, _condition, _truth, server  # noqa: F401
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.integration import present_state as ps
from annzarro.tests.integration.figure_numbers import Figure
from annzarro.tests.integration.test_export_headless import cli

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

TABLE, PLOT, GROUPING = "cell-table-T", "cell-plot-P", "cell-grouping-G"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"
#: the cells the table keeps, and how many points the plot draws
STANDS = f"""() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table');
    const gd = document.querySelector('.tile[data-tile-id="{PLOT}"] .js-plotly-plot');
    return [t && jQuery.fn.dataTable.isDataTable(t) ? {DT}.rows({{ search: 'applied' }}).data().toArray().map((r) => r._index).sort() : null,
        gd && gd.data ? gd.data.filter((d) => !/Focused/.test(d.name || '')).reduce((n, d) => n + (d.x || []).length, 0) : null]; }}"""


#: what a user sees of a table: how many rows, and the words of the note that stands in their place while its filter is not applied
SEEN = """(tile) => [[...document.querySelectorAll(tile + ' .dataTables_scrollBody tbody tr')].filter((row) => row.offsetParent && !row.querySelector('.dataTables_empty')).length,
    document.querySelector(tile + ' .az-score-held-note')?.innerText || '']"""
#: the values of the table's filter in the page's address
IN_ADDRESS = """async (id) => { const deep = await import('/static/js/utils/deeplink.js'), link = deep.parseDeepLinkLocation(window.location);
    const view = link && link.payload ? await deep.decodeViewPayload(link.payload) : null;
    return view?.layout.panelConfigs[id]?.searchBuilderConfig?.criteria?.[0]?.value ?? null; }"""


def _drawn(svg):
    """The cells that have a point in the exported picture: something is drawn at the cell's own place, read by the ticks of the axes."""
    x = 2.0 * np.arange(len(CELLS))              # the embedding of these datasets: cell i lies at 2i, 2i + 1
    _, opacity = Figure(svg).points(x, x + 1)
    return sorted(cell for cell, seen in zip(CELLS, opacity) if seen > 0.5)


@pytest.fixture
def page():
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser.new_page(viewport={"width": 1500, "height": 1000})
        browser.close()


def _view(column, *criteria, subset=None):
    """A table of one column, and a plot of the cells the table keeps, by a link that holds this filter, as a saved view does."""
    axis = {"type": "obsm", "key": "X_umap"}
    panels = {TABLE: {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": column, "column": ""}],
                      "searchBuilderConfig": {"logic": "AND", "criteria": list(criteria)}},
              PLOT: {"id": PLOT, "title": "plot", "xAxis": {**axis, "column": "0"}, "yAxis": {**axis, "column": "1"},
                     "color": {"type": "none", "key": "", "column": ""}, "tableFilter": TABLE, "removeNonTableEntries": True}}
    return {"v": 1, "subset": subset, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in panels],
                                               "controlState": {i: True for i in panels}, "panelConfigs": panels}}


def _open(page, server, column, *criteria, subset=None, ready=True, store=None):  # noqa: F811
    root, store = server[0], store or server[1]
    view = _view(column, *criteria, subset=subset)
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_function(f"(ready) => {{ const th = document.querySelector('{TAB} .dataTables_scrollHead th[data-score-state]');"
                           " return th && (th.dataset.scoreState === 'ready') === ready; }", arg=ready, timeout=60000)


def _hold(page, want):
    """The table keeps these cells, and the plot draws as many. With none of them there is no plot."""
    if not want:
        _wait(page, lambda: page.evaluate(STANDS)[0] == [] and not page.evaluate(STANDS)[1], "the table and the plot have no cell", timeout=20)
        return
    try:
        page.wait_for_function(f"(want) => JSON.stringify(({STANDS})()) === want", arg=json.dumps([want, len(want)], separators=(",", ":")), timeout=20000)
    except playwright.TimeoutError:
        pass
    assert page.evaluate(STANDS) == [want, len(want)]


def _condition_by_hand(page, column, condition="="):
    """A condition begun in the table's Filter; its value is still to be chosen."""
    open_filter(page, TABLE)
    box = popover(TABLE)
    page.click(f"{box} .dtsb-add")
    page.select_option(f"{box} select.dtsb-data", label=column)
    page.select_option(f"{box} select.dtsb-condition", value=condition)
    page.wait_for_selector(f"{box} select.dtsb-value", state="visible")
    return box


@pytest.mark.parametrize("way", ["as it stands", "added to it", "read anew"])
@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_a_filter_made_by_hand_in_a_table_that_stands(page, server, column, way):  # noqa: F811
    _open(page, server, "counts" if way == "added to it" else column)
    if way == "added to it":
        add_column(page, TABLE, "tick", column)
    elif way == "read anew":
        page.click("#refresh-dataset")
        page.wait_for_function("() => !document.querySelector('#refresh-dataset').disabled", timeout=30000)
    wait_table_ready(page, TABLE)
    for condition in ("=", "!="):
        box = _condition_by_hand(page, column, condition)
        for name in ("1.10", "1.1", "2"):
            page.select_option(f"{box} select.dtsb-value", label=name)
            _hold(page, _truth(column, condition, name))
        page.click(f"{box} .dtsb-delete")
        _hold(page, sorted(CELLS))


@pytest.mark.parametrize("arrives", ["before the step", "with the next part"])
@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_a_filter_made_by_hand_after_a_step_to_the_next_part(page, server, column, arrives):  # noqa: F811
    """The rows of another part are put into the table that stands. Its column can still be on its way then: here its values are held back
    until the step was asked for, as a slow server holds them."""
    held = []
    late = arrives == "with the next part"
    if late:
        page.route("**/api/v1/data/obs?*", lambda route: held.append(route))
    _open(page, server, column, subset={"n": 24, "seed": 0}, ready=not late)
    rows = f"() => {DT}.rows().data().toArray().map((r) => r._index).sort()"
    first = page.evaluate(rows)
    assert len(first) == 24
    page.click("#subset-part-next")
    if late:
        page.wait_for_function("() => document.querySelector('#subset-part-input')?.value === '2'", timeout=20000)
        assert held, "the column's values were asked for"
        page.unroute("**/api/v1/data/obs?*")          # what was held goes on by itself
    page.wait_for_function(f"(first) => {{ const now = ({rows})(); return now.length === 24 && JSON.stringify(now) !== JSON.stringify(first); }}", arg=first, timeout=30000)
    wait_table_ready(page, TABLE)
    shown = page.evaluate(rows)
    box = _condition_by_hand(page, column)
    for name in ("1.10", "1.1"):
        want = [c for c in _truth(column, "=", name) if c in shown]
        assert want
        page.select_option(f"{box} select.dtsb-value", label=name)
        _hold(page, want)


def test_a_step_to_the_next_part_shows_no_cell_that_not_leaves_out_at_any_time(page, server):  # noqa: F811
    """The column of the part before still stands while the next one is on its way: it says nothing of the rows that come."""
    drawn = f"""() => {{ const gd = document.querySelector('.tile[data-tile-id="{PLOT}"] .js-plotly-plot');
        return (gd?.data || []).filter((d) => !/Focused/.test(d.name || '')).flatMap((d) => Array.from(d.x || [])).map((x) => x / 2); }}"""
    rows = f"() => {DT}.rows().data().toArray().map((r) => r._index).sort()"
    _open(page, server, "decimals", _condition("decimals", "!=", "0.5"), subset={"n": 24, "seed": 0})
    allowed, first, held, looks = set(_truth("decimals", "!=", "0.5")), page.evaluate(rows), [], []

    def look():
        kept, cells = page.evaluate(STANDS)[0], [CELLS[int(i)] for i in page.evaluate(drawn)]
        looks.append((kept, cells))
        assert set(kept or []) <= allowed and set(cells) <= allowed, looks[-1]
        return True
    _wait(page, lambda: look() and looks[-1][1], "the case: the first part is drawn")
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route))
    page.click("#subset-part-next")
    _wait(page, lambda: look() and bool(held), "the case: the values of the next part are on their way")
    expect_stays(look, "a cell that is left out may not flash by", page=page, seconds=2)
    page.unroute("**/api/v1/data/obs?*")          # what was held goes on by itself
    _wait(page, lambda: look() and page.evaluate(rows) != first and sorted(looks[-1][1]) == looks[-1][0] != [], "the next part is drawn")
    shown = page.evaluate(rows)
    assert len(shown) == 24 and not set(shown) <= allowed, "the case: a cell of this part is left out"
    _hold(page, sorted(set(shown) & allowed))


@pytest.mark.parametrize("column", ["clusters", "whole", "noted whole"])
def test_clusters_chosen_by_hand_hold_the_cells_they_held(page, server, column):  # noqa: F811
    _open(page, server, column)
    box = _condition_by_hand(page, column)
    for name in ("0", "1", "3"):
        page.select_option(f"{box} select.dtsb-value", label=name)
        _hold(page, _truth(column, "=", name))
    page.select_option(f"{box} select.dtsb-condition", value="!=")
    page.wait_for_selector(f"{box} select.dtsb-value", state="visible")
    for name in ("1", "0"):
        page.select_option(f"{box} select.dtsb-value", label=name)
        _hold(page, _truth(column, "!=", name))


@pytest.mark.parametrize("name", ["1.1", "1.10"])
@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_a_saved_filter_on_one_of_them_holds_its_cells_alone(page, server, column, condition, name):  # noqa: F811
    _open(page, server, column, _condition(column, condition, name))
    want = _truth(column, condition, name)
    assert 0 < len(want) < len(CELLS)
    _hold(page, want)


@pytest.mark.parametrize("column, name", [("levels", "01"), ("ids", "9007199254740993")])
def test_so_does_one_on_a_name_with_a_zero_before_it_and_on_a_long_id(page, server, column, name):  # noqa: F811
    _open(page, server, column, _condition(column, "=", name))
    _hold(page, _truth(column, "=", name))


@pytest.mark.parametrize("condition, value", [(">", ["1.1"]), ("<=", ["1.1"]), ("between", ["1.10", "1.2"])], ids=["above", "to", "between"])
def test_a_saved_bound_holds_the_cells_it_held(page, server, condition, value):  # noqa: F811
    _open(page, server, "parts", _condition("parts", condition, *value))
    want = _truth("parts", condition, *value)
    assert 0 < len(want) < len(CELLS)
    _hold(page, want)


def test_each_is_chosen_from_the_list_and_the_order_and_the_file_go_with_it(page, server, tmp_path):  # noqa: F811
    _open(page, server, "parts")
    page.click(f"{TAB} .dataTables_scrollHead th[data-score-state]")
    page.wait_for_function(f"() => {DT}.order()[0]?.[0] === 1 && {DT}.order()[0]?.[1] === 'asc'", timeout=15000)
    order = page.evaluate(f"() => {DT}.rows({{ order: 'applied' }}).data().toArray().map((r) => r._index)")
    numbers = [float(v) for v in (COLUMNS["parts"][CELLS.index(c)] for c in order) if v]
    assert numbers == sorted(numbers)
    box = _condition_by_hand(page, "parts")
    listed = page.eval_on_selector(f"{box} select.dtsb-value", "(s) => [...s.options].map((o) => o.textContent)")
    assert [t for t in listed if t in COLUMNS["parts"]] == ["1.1", "1.10", "1.2", "2"], listed
    for name in ("1.1", "2", "1.10"):
        page.select_option(f"{box} select.dtsb-value", label=name)
        _hold(page, _truth("parts", "=", name))
    with page.expect_download(timeout=30000) as got:
        page.click(f"#export-csv-{TABLE}")
    got.value.save_as(tmp_path / "table.csv")
    lines = list(csv.reader((tmp_path / "table.csv").read_text(encoding="utf-8-sig").splitlines()))
    assert sorted(line[0] for line in lines[1:]) == _truth("parts", "=", "1.10")
    assert {line[1] for line in lines[1:]} == {"1.10"}


def test_a_value_that_is_no_name_of_the_column_finds_nothing_and_the_table_says_so(page, server):  # noqa: F811
    _open(page, server, "clusters", _condition("clusters", "=", "3.0"))
    _hold(page, [])
    assert 'no row has "3.0"' in page.inner_text(f"{TAB} .az-filter-line__text")


@pytest.mark.parametrize("condition, name", [("=", "10%"), ("=", "10.0%"), ("!=", "10%")])
def test_a_name_with_a_sign_is_that_name(page, server, condition, name):  # noqa: F811
    _open(page, server, "signs", _condition("signs", condition, name))
    _hold(page, _truth("signs", condition, name))


@pytest.mark.parametrize("name", ["1", "01", "1.0", " 1", "10", "1e1", "2", "2 "])
@pytest.mark.parametrize("column", ["spelled", "levels"])
def test_each_spelling_is_a_name_of_its_own(page, server, column, name):  # noqa: F811
    _open(page, server, column, _condition(column, "=", name))
    want = _truth(column, "=", name)
    assert 0 < len(want) < 10
    _hold(page, want)


@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_while_the_column_is_on_its_way_nothing_is_taken_and_then_the_right_cells(page, server, column, condition):  # noqa: F811
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route))
    _open(page, server, column, _condition(column, condition, "1.10"), ready=False)
    page.wait_for_function(f"() => !!document.querySelector('{TAB} .az-score-held')", timeout=30000)
    expect_stays(lambda: held and not page.evaluate(STANDS)[1], "the plot drew cells of a table that still waits", page=page)
    page.unroute("**/api/v1/data/obs?*")          # what was held goes on by itself
    _hold(page, _truth(column, condition, "1.10"))


@pytest.mark.parametrize("way", ["on its way", "failed"])
@pytest.mark.parametrize("column, condition, value", [("decimals", "!=", ["0.5"]), ("day", "!=", ["2024-02-05"]), ("names", "!=", ["T"]), ("names", "!contains", ["T"]), ("names", "null", [])],
                         ids=["not a number", "not a day", "not a name", "does not contain", "empty"])
def test_a_filter_on_a_column_that_is_not_read_shows_no_cell_and_says_so(page, server, column, condition, value, way):  # noqa: F811
    """Nothing is known of its cells: neither that they are not what is named, nor that they have no value."""
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if way == "on its way" else route.fulfill(status=500, body="{}"))
    _open(page, server, column, _condition(column, condition, *value), ready=False)
    page.wait_for_function(f"(state) => document.querySelector('{TAB} .dataTables_scrollHead th[data-score-state]').dataset.scoreState === 'failed' === state", arg=way == "failed", timeout=30000)
    held_back = lambda: page.evaluate(SEEN, TAB)[0] == 0 and "not applied" in page.evaluate(SEEN, TAB)[1]      # noqa: E731
    _wait(page, held_back, "no row is seen, and the table says why")
    expect_stays(lambda: held_back() and not page.evaluate(STANDS)[1], "nothing may be drawn of a filter that knows nothing yet", page=page, seconds=1)
    if way == "on its way":
        assert held
        page.unroute("**/api/v1/data/obs?*")          # what was held goes on by itself
        want = [c for c, v in zip(CELLS, COLUMNS[column]) if v != "T"] if condition == "!contains" else _truth(column, condition, *value)
        assert 0 < len(want) < len(CELLS)
        _hold(page, want)
        _wait(page, lambda: page.evaluate(SEEN, TAB)[0] > 0 and not page.evaluate(SEEN, TAB)[1], "its rows are seen, and the note is gone")


@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_undo_and_a_reload_hold_the_cells_of_the_name(page, server, column):  # noqa: F811
    _open(page, server, column)
    box = _condition_by_hand(page, column)
    page.select_option(f"{box} select.dtsb-value", label="1.10")
    _hold(page, _truth(column, "=", "1.10"))
    page.wait_for_function("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig?.criteria?.[0]?.value?.[0] === '1.10'", arg=TABLE, timeout=20000)
    expect_stays(lambda: page.evaluate(STANDS)[0] == _truth(column, "=", "1.10"), "changes of one kind within 1.5 s are one step of Undo (ui/panel-undo.js)", page=page, seconds=2)
    page.select_option(f"{box} select.dtsb-value", label="1.1")
    _hold(page, _truth(column, "=", "1.1"))
    close_filter(page, TABLE)
    expect_stays(lambda: page.evaluate(STANDS)[0] == _truth(column, "=", "1.1"), "a table looks for a step 250 ms after the last event (table-undo.js)", page=page, seconds=0.5)
    page.click(f"{TAB} .table-undo")
    _hold(page, _truth(column, "=", "1.10"))
    _wait(page, lambda: page.evaluate(IN_ADDRESS, TABLE) == ["1.10"], "the address holds the filter of now", timeout=20)
    page.reload()
    wait_table_ready(page, TABLE)
    _hold(page, _truth(column, "=", "1.10"))


def test_cells_that_look_like_numbers_shown_alone_and_then_the_others(page, server):  # noqa: F811
    """Every name shown is a number, and then, with all cells, not every one: the same condition by the same names."""
    where = [{"col": "mixed", "op": "in", "values": ["1", "01", " 1"]}]
    for subset, shown in (({"n": None, "seed": 0, "where": where}, {"1", "01", " 1"}), (None, set(COLUMNS["mixed"]))):
        page.goto("about:blank")
        _open(page, server, "mixed", {**_condition("mixed", "=", "1"), "type": "num"}, subset=subset)
        _hold(page, [c for c, v in zip(CELLS, COLUMNS["mixed"]) if v == "1" and v in shown])


@pytest.mark.parametrize("name", ["1.1", "1.10"])
def test_the_name_of_a_cell_is_a_name(page, server, name):  # noqa: F811
    _open(page, server, "counts", {"condition": "=", "data": "Cell ID", "origData": "_index", "type": "num", "value": [name]},
          store=server[1].replace("filters.zarr", "numbered.zarr"))
    assert name in NUMBERED
    _hold(page, [name])


@pytest.mark.parametrize("name, gene", [("1.1", "g0"), ("1.10", "g1")])
def test_so_is_one_in_a_table_of_genes(page, server, name, gene):  # noqa: F811
    table = "gene-table-T"
    panel = {"id": table, "title": "genes", "columns": [{"type": "var", "key": "family", "column": ""}], "searchBuilderConfig": {"logic": "AND", "criteria": [
        {"condition": "=", "data": "family", "origData": "var_family_main", "type": "num", "value": [name]}]}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": table, "controlsVisible": True}], "controlState": {table: True}, "panelConfigs": {table: panel}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{server[0]}/?dataset_path={urllib.parse.quote(server[1], safe='/')}#view={enc}")
    wait_table_ready(page, table)
    rows = f"""() => jQuery(document.querySelector('.tile[data-tile-id="{table}"] .dataTables_scrollBody table')).DataTable().rows({{ search: 'applied' }}).data().toArray().map((r) => r._index)"""
    assert page.evaluate(rows) == [gene]


@pytest.mark.parametrize("name", ["1.1", "1.10"])
def test_the_export_command_draws_the_cells_of_the_name(server, tmp_path, name):  # noqa: F811
    """It draws the cells that have the name, each at its place, and no other."""
    twin, points = "1.10" if name == "1.1" else "1.1", {}
    for one in (name, twin):
        path, out = tmp_path / f"{one}.json", tmp_path / one
        path.write_text(json.dumps({"name": "one", "view": _view("parts", _condition("parts", "=", one))}), encoding="utf-8")
        ran = cli([server[1], "--panel-set", str(path), "--out", str(out), "--allow-other-store", "--format", "svg"], tmp_path)
        assert ran.returncode == 0, ran.stderr
        points[one] = [_drawn(p.read_text(encoding="utf-8")) for p in out.glob("*.svg")]
    assert points == {one: [_truth("parts", "=", one)] for one in (name, twin)}


#: the values of a table's columns come after everything else
COLUMN_LATE = [{"path": "/data/(obs|var|by_path|paginated)", "delay": 5}]


@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
@pytest.mark.parametrize("column", ["parts", "dotted"])
def test_a_picture_by_the_export_command_waits_for_the_column_of_the_filter(server, tmp_path, column, condition):  # noqa: F811
    name = {"parts": "1.10", "dotted": "10.1.1"}[column]
    due = _truth(column, condition, name)
    assert 0 < len(due) < len(CELLS)
    ran = ps.Export(tmp_path, server[1], "late", {"name": "one", "view": _view(column, _condition(column, condition, name))}, PLOT, COLUMN_LATE)
    assert _drawn(ran.svg) == due
    assert any(r.get("held") == "delay" and "/data/" in r.get("path", "") for r in ran.requests()), "the column's values came late"


@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_undo_and_redo_of_the_page_hold_the_cells_of_the_name(page, server, column):  # noqa: F811
    _open(page, server, column)
    wait_table_ready(page, TABLE)
    at = page.evaluate("() => history.state?.azIdx ?? 0")
    box = _condition_by_hand(page, column)
    page.select_option(f"{box} select.dtsb-value", label="1.10")
    _hold(page, _truth(column, "=", "1.10"))
    page.wait_for_function("(at) => (history.state?.azIdx ?? 0) > at", arg=at, timeout=20000)
    close_filter(page, TABLE)
    page.click("#view-undo")
    _hold(page, sorted(CELLS))
    page.click("#view-redo")
    _hold(page, _truth(column, "=", "1.10"))


@pytest.mark.parametrize("name", ["1.1", "1.10"])
@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
def test_a_grouping_by_the_table_counts_the_cells_of_the_name(page, server, condition, name):  # noqa: F811
    view = _view("parts", _condition("parts", condition, name))
    layout = view["layout"]
    layout["hierarchy"].append({"type": "tile", "id": GROUPING, "controlsVisible": True})
    layout["controlState"][GROUPING] = True
    layout["panelConfigs"][GROUPING] = {"id": GROUPING, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "table", "key": TABLE}}]}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.set_viewport_size({"width": 1500, "height": 2600})         # a grouping below the window computes nothing
    page.goto(f"{server[0]}/?dataset_path={urllib.parse.quote(server[1], safe='/')}#view={enc}")
    kept = len(_truth("parts", condition, name))
    said = f"in cells {kept} · not in cells {len(CELLS) - kept}"
    box = f'.tile[data-tile-id="{GROUPING}"] .az-card__preview'
    try:
        page.wait_for_function("([s, said]) => document.querySelector(s)?.textContent === said", arg=[box, said], timeout=30000)
    except playwright.TimeoutError:
        pass
    assert page.text_content(box) == said


def _choose_cells(page, where):
    """These cells by the page's own dialog, in the table that stands; None for every cell."""
    open_dialog(page)
    if where is None:
        page.uncheck("#subset-enabled")
    else:
        page.check("#subset-n-all")
        if not page.locator("#subset-conditions .subset-condition").count():
            page.click("#subset-add-condition")
            page.locator("#subset-conditions .subset-condition .subset-col").first.select_option("parts")
        page.locator("#subset-conditions .subset-condition .subset-op").first.select_option(where)
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.press("#subset-apply", "Enter")
    page.wait_for_selector("#subset-modal", state="hidden")


@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
def test_names_then_a_part_without_a_value_then_names_again(page, server, condition):  # noqa: F811
    _open(page, server, "parts", _condition("parts", condition, "1.10"))
    want, empty = _truth("parts", condition, "1.10"), [c for c, v in zip(CELLS, COLUMNS["parts"]) if v is None]
    _hold(page, want)
    _choose_cells(page, "empty")
    page.wait_for_function(f"(n) => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table'); return t && jQuery.fn.dataTable.isDataTable(t) && {DT}.rows().count() === n; }}",
                           arg=len(empty), timeout=30000)
    _hold(page, [c for c in want if c in empty])
    _choose_cells(page, None)
    _hold(page, want)


@pytest.mark.parametrize("column, names", [("dotted", ["10.1.1", "10.1.2", "11.2.1"]), ("dashes", ["10-1-1", "10-1-2", "11-2-1"])])
def test_names_of_three_numbers_are_names_and_no_days(page, server, column, names):  # noqa: F811
    for condition in ("=", "!="):
        page.goto("about:blank")
        _open(page, server, column, _condition(column, condition, names[0]))
        _hold(page, _truth(column, condition, names[0]))
    page.goto("about:blank")
    _open(page, server, column)
    box = _condition_by_hand(page, column)
    listed = page.eval_on_selector(f"{box} select.dtsb-value", "(s) => [...s.options].map((o) => o.textContent)")
    assert [t for t in listed if t in names] == names, listed
    page.select_option(f"{box} select.dtsb-value", label=names[1])
    _hold(page, _truth(column, "=", names[1]))


@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
def test_so_are_they_when_the_filter_was_saved_as_one_of_days(page, server, condition):  # noqa: F811
    _open(page, server, "dotted", {**_condition("dotted", condition, "10.1.1"), "type": "date"})
    _hold(page, _truth("dotted", condition, "10.1.1"))


@pytest.mark.parametrize("saved", ["string", "date"])
@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
def test_so_are_they_when_the_column_comes_late(page, server, condition, saved):  # noqa: F811
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route))
    _open(page, server, "dotted", {**_condition("dotted", condition, "10.1.1"), "type": saved}, ready=False)
    page.wait_for_function(f"() => !!document.querySelector('{TAB} .az-score-held')", timeout=30000)
    page.unroute("**/api/v1/data/obs?*")          # what was held goes on by itself
    _hold(page, _truth("dotted", condition, "10.1.1"))


def test_and_where_only_the_cells_shown_have_names_of_that_shape(page, server):  # noqa: F811
    column = "dotted and more"
    where = [{"col": column, "op": "in", "values": ["10.1.1", "10.1.2"]}]
    for subset in ({"n": None, "seed": 0, "where": where}, None):
        for condition in ("=", "!="):
            page.goto("about:blank")
            _open(page, server, column, _condition(column, condition, "10.1.1"), subset=subset)
            _hold(page, [c for c in _truth(column, condition, "10.1.1") if subset is None or COLUMNS[column][CELLS.index(c)] != "B"])


def test_days_with_a_year_of_two_digits_keep_their_order_and_are_found_as_written(page, server):  # noqa: F811
    _open(page, server, "short days")
    page.click(f"{TAB} .dataTables_scrollHead th[data-score-state]")
    page.wait_for_function(f"() => {DT}.order()[0]?.[0] === 1 && {DT}.order()[0]?.[1] === 'asc'", timeout=15000)
    order = page.evaluate(f"() => {DT}.rows({{ order: 'applied' }}).data().toArray().map((r) => r._index)")
    seen = list(dict.fromkeys(COLUMNS["short days"][CELLS.index(c)] for c in order))
    assert seen == ["11/02/23", "10/11/24", "01/05/25"], "sorted by the day"
    page.goto("about:blank")
    _open(page, server, "short days", _condition("short days", "=", "10/11/24"))
    _hold(page, _truth("short days", "=", "10/11/24"))


def test_a_name_chosen_by_hand_stays_chosen_when_only_such_names_are_shown(page, server):  # noqa: F811
    """The filter is made while other names are shown too; then the page's dialog leaves the cells whose names begin with 10."""
    column = "dotted and more"
    want = _truth(column, "=", "10.1.1")
    _open(page, server, column)
    wait_table_ready(page, TABLE)
    box = _condition_by_hand(page, column)
    page.select_option(f"{box} select.dtsb-value", label="10.1.1")
    _hold(page, want)
    close_filter(page, TABLE)
    open_dialog(page)
    page.check("#subset-n-all")
    page.click("#subset-add-condition")
    row = page.locator("#subset-conditions .subset-condition").first
    row.locator(".subset-col").select_option(column)
    row.locator(".subset-op").select_option("starts_with")
    row.locator(".subset-string").fill("10")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.press("#subset-apply", "Enter")
    page.wait_for_selector("#subset-modal", state="hidden")
    shown = sum(v != "B" for v in COLUMNS[column])
    page.wait_for_function(f"(n) => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table'); return t && jQuery.fn.dataTable.isDataTable(t) && {DT}.rows().count() === n; }}",
                           arg=shown, timeout=30000)
    _hold(page, want)


def test_a_column_on_its_way_is_not_offered_to_a_condition_made_by_hand(page, server):  # noqa: F811
    held = []
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route))
    _open(page, server, "parts", ready=False)
    pop = open_filter(page, TABLE)
    page.click(f"{pop} .dtsb-add")
    offered = page.eval_on_selector(f"{pop} select.dtsb-data", "(s) => [...s.options].map((o) => o.textContent)")
    assert held and "parts" not in offered, offered
    assert not page.evaluate(STANDS)[0] or len(page.evaluate(STANDS)[0]) == len(CELLS), "nothing is filtered by it"
