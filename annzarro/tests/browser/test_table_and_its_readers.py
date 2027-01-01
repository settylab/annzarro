"""What reads a table's rows while they are of other cells than the page shows, or are gone: a plot by its filter, its passing cells for a grouping
or a color, its own file. Nothing is taken from it then and each says why; afterwards each has the cells of the table, by their names.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import csv
import json
import re

import numpy as np
import pytest

from annzarro.tests.browser import test_table_values_and_their_rows as _values
from annzarro.tests.browser.table_columns import SURFACE, add_column, remove_column
from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_condition_at_rest import CELLS
from annzarro.tests.browser.test_condition_names import DATA, GA, PL, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import KIND, OF_KIND, PART, READY, browser  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_refused import HAS, PLACED, TILE
from annzarro.tests.browser.test_gene_score_plots import SIG, _sig, _url
from annzarro.tests.browser.test_memory_guard import SET_FREE, until
from annzarro.tests.browser.test_table_values_and_their_rows import (CANCEL, COUNT, GROUPING, HALF, NAMED, NAMES, OF_PAGE, SCORE, TWO, WITHOUT, WORDS, Slow, _asked, _press,
                                                                     _shown, truths)  # noqa: F401 (fixtures)
from annzarro.tests.browser.waits import expect_stays

WORD = DATA.obs["words"].astype(str)
STOPPED, READING = "shows the cells chosen before", "is reading the cells shown now"
#: a filter on each kind of column: its condition, and whether a cell passes, by its name and the scores
BY = {
    "the cell's name": ({"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["1"]}, lambda scores: ["1" in name for name in NAMES]),
    "a grouping": ({"condition": "=", "data": "Grouping 1", "origData": f"cell-group_{GA}_main", "type": "string", "value": [TWO]}, lambda scores: KIND == TWO),
    "a score": ({"condition": ">", "data": "T cell score", "origData": f"gene-score_{SIG}_mean", "type": "num", "value": ["0.4"]},
                lambda scores: [float(scores[name]) > 0.4 for name in NAMES]),
    "a column of the dataset": ({"condition": "=", "data": "words", "origData": "obs_words_main", "type": "string", "value": [WORD.iloc[0]]}, lambda scores: WORD == WORD.iloc[0]),
}
CHANGES = {"to a part": (None, PART), "to every cell": (PART, None), "to a part of the same size": HALF}
PAGE = "async () => Array.from((await import('/static/js/data-manager.js')).DataManager.getCells() || [], String)"
DRAWN = """() => { const g = document.querySelector('.tile[data-tile-id="cell-plot-P"] .js-plotly-plot');
    return g?._fullData ? [...new Set(g._fullData.filter((t) => !/Focused/.test(t.name || '')).flatMap((t) => Array.from(t.customdata || [])
        .filter((c, i) => typeof c === 'string' && Number.isFinite(t.x[i]) && Number.isFinite(t.y[i]))))].sort() : null; }"""
#: the passing cells as a grouping or a color by the table gets them, or the reason why not
MEMBERS = """async ([id, asks]) => { const { tableMembership } = await import('/static/js/utils/group-host.js'), found = tableMembership(id, asks);
    const cells = Array.from((await import('/static/js/data-manager.js')).DataManager.getCells() || [], String);
    return found.flags ? cells.filter((name, i) => found.flags[i]).sort() : found.gate.state; }"""
SEES = """() => ({ tags: [...document.querySelectorAll('.ps-tag, .filter-notice, .coverage-placeholder, .toast, [data-coverage-for]')].map((e) => e.textContent.trim().slice(0, 160)).filter(Boolean),
    drawn: ("""+DRAWN+""")()?.length, filter: window.PanelManager.getPanel('cell-plot-P').getConfig().tableFilter })"""
PASSING = "() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.rows({ search: 'applied' }).data().toArray().map((r) => String(r._index)); }"
SAVE = "(id) => document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } }))"
TOLD = "(t) => document.body.innerText.includes(t)"
IMAGE = """async ([m, s, how]) => (await import(m)).exportPlot(document.querySelector(s), 'png', {}, how)"""


def _open(page, served, by, start=None):
    axis = lambda key: {"type": "obs", "key": key, "column": ""}  # noqa: E731
    page.goto(_url(served, [TA, PL], {
        TA: {"id": TA, "title": "Table 1", "columns": [GROUPING, WORDS, SCORE], "searchBuilderConfig": {"logic": "AND", "criteria": [BY[by][0]]}},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [OF_KIND]}, SIG: _sig(tuple(DATA.var_names[:2])),
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": axis("pseudotime"), "y": axis("depth"), "color": {"type": "none", "key": "", "column": ""},
             "tableFilter": TA, "removeNonTableEntries": True}}, **({"subset": start} if start else {})), wait_until="commit")
    until(page, COUNT, _shown(start))


def _due(page, by, truths, also=None):
    shown = set(page.evaluate(PAGE))
    has = np.asarray(BY[by][1](truths["gene-score"])) if by == "a score" else np.asarray(BY[by][1](None))
    return [str(name) for name in NAMES[has if also is None else has & also] if name in shown]


def _all_right(page, by, truths, n, tmp_path, also=None):
    """The plot, the passing cells and the file are the page's cells that pass, by their names."""
    until(page, OF_PAGE, n)
    until(page, READY)
    due = _due(page, by, truths, also)
    assert due
    drawn = sorted(set(due) & set(NAMES[PLACED]))
    until(page, "(due) => { const now = (" + DRAWN + ")(); return !!now && now.length === due.length && now.every((c, i) => c === due[i]); }", drawn)
    assert page.evaluate(MEMBERS, [TA, PL]) == sorted(due)
    try:
        until(page, "(id) => !document.getElementById('export-csv-' + id).disabled", TA)
    except AssertionError as error:
        raise AssertionError((page.get_attribute(f"#export-csv-{TA}", "title"), page.evaluate(WITHOUT, TA))) from error
    with page.expect_download() as got:
        page.click(f"#export-csv-{TA}")
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="") as f:
        lines = list(csv.DictReader(f))
    cell = next(iter(lines[0]))
    assert sorted(line[cell] for line in lines) == sorted(due)
    for column, own in (("words", dict(zip(NAMES, WORD))), ("Grouping 1", truths["cell-group"])):
        if column in lines[0]:
            wrong = [(line[cell], line[column], own[line[cell]]) for line in lines if line[column] != own[line[cell]]]
            assert not wrong, (column, len(wrong), len(lines), wrong[:4])
    score = next(column for column in lines[0] if "T cell score" in column)
    scores = truths["gene-score"]
    wrong = [(line[cell], line[score], scores[line[cell]]) for line in lines if float(line[score]) != float(scores[line[cell]])]
    assert not wrong, (score, len(wrong), len(lines), wrong[:4])


def _nothing_taken(page, state, files, words=None):
    """No cell drawn, none given to a grouping, no picture and no file; the plot says why."""
    try:
        until(page, f"() => !({DRAWN})()?.length")
    except AssertionError as error:
        raise AssertionError(page.evaluate(SEES)) from error
    assert page.evaluate(MEMBERS, [TA, PL]) == state
    if words:
        try:
            until(page, HAS, [f"{TILE} .filter-notice", words])
        except AssertionError as error:
            raise AssertionError(page.evaluate(SEES)) from error
    for how in ("full", "shown"):
        page.evaluate(IMAGE, ["/static/js/panels/plot-utilities/plot-aesthetics-menu.js", f"{TILE} .js-plotly-plot", how])
        until(page, "(s) => /Not exported/.test((document.querySelector(s) || {}).textContent || '')", f'{TILE} .ps-tag[data-tag="export"]')
    assert not files


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("by", BY)
def test_nothing_is_taken_from_a_table_whose_rows_are_of_other_cells(page, served, tmp_path, truths, by, change):
    slow, (start, to), files = Slow(page), CHANGES[change], []
    _open(page, served, by, start)
    _all_right(page, by, truths, _shown(start), tmp_path)
    stood = _due(page, by, truths)
    page.on("download", lambda d: files.append(d))
    slow.on = True
    page.evaluate(CELLS, to)
    slow.wait()
    _nothing_taken(page, "building", files, READING)
    page.evaluate(SAVE, TA)
    page.evaluate(CANCEL, TA)
    slow.go()
    until(page, READY)          # at rest: the files of other panels are given
    _nothing_taken(page, "refused", files, STOPPED)
    assert sorted(page.evaluate(PASSING)) == sorted(stood), "the rows of before stand, with their filter"
    page.evaluate(SAVE, TA)
    until(page, TOLD, "Not downloaded")
    assert not files
    _press(page, "Load", None)
    _all_right(page, by, truths, _shown(to), tmp_path)
    assert not page.query_selector(f"[data-coverage-for$='-for-table-container-{TA}'] .ps-tag[data-tag='cancelled']"), "it says no more that it was canceled"


@pytest.mark.parametrize("by", BY)
def test_the_cells_of_before_chosen_again_after_a_cancel_bring_the_plot_back(page, served, tmp_path, truths, by):
    slow = Slow(page)
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    slow.on = True
    page.evaluate(CELLS, HALF[1])
    slow.wait()
    page.evaluate(CANCEL, TA)
    until(page, HAS, [f"{TILE} .filter-notice", STOPPED])
    slow.go()
    page.evaluate(CELLS, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)


#: from the step in which the table's values are taken on, at every step till its rows are in and after: what a grouping by the table would get
STEPS = """async (id) => { const { TableColumns } = await import('/static/js/panels/table-utilities/table-columns.js'), { tableMembership } = await import('/static/js/utils/group-host.js');
    const { DataManager } = await import('/static/js/data-manager.js'), adopt = TableColumns.adopt; window.__got = new Set(); window.__steps = 0;
    const ask = () => { const found = tableMembership(id), cells = Array.from(DataManager.getCells() || [], String); window.__steps++;
        window.__got.add(found.flags ? cells.filter((name, i) => found.flags[i]).sort().join() : found.gate.state); };
    TableColumns.adopt = function (table) { const out = adopt.call(this, table); if (table === id) (async () => { for (let i = 0; i < 60; i++) { await null; ask(); } })(); return out; }; }"""


@pytest.mark.parametrize("built", ["in place", "anew"])
@pytest.mark.parametrize("by", BY)
def test_who_asks_between_a_tables_values_and_its_rows_gets_no_cell_by_its_old_place(page, served, tmp_path, truths, by, built):
    slow = Slow(page)
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    page.evaluate(STEPS, TA)
    slow.on = True
    page.evaluate(CELLS, HALF[1])
    slow.wait()
    if built == "anew":
        add_column(page, TA, "tick", "gaps", apply=False)
        page.click(f"{SURFACE} .az-popover-close")
    slow.go()
    _all_right(page, by, truths, 600, tmp_path)
    got, due = page.evaluate("() => [...window.__got]"), sorted(_due(page, by, truths))
    assert page.evaluate("() => window.__steps") >= 60
    wrong = [cells for cells in got if cells not in ("building", ",".join(due))]
    assert not wrong, [(len(cells.split(",")), len(set(cells.split(",")) - set(due))) for cells in wrong]


#: the page has another list of its cells, and no panel is told of it yet (a dataset on its way in)
ANOTHER_LIST = """async (on) => { const { DataManager } = await import('/static/js/data-manager.js');
    window.__own = window.__own || { cellsHeld: DataManager.cellsHeld, getCells: DataManager.getCells, getCellsForPanel: DataManager.getCellsForPanel };
    const turned = Array.from(window.__own.getCells(), String).reverse();
    Object.assign(DataManager, on ? { cellsHeld: () => turned, getCells: () => turned, getCellsForPanel: () => turned } : window.__own); }"""


@pytest.mark.parametrize("by", BY)
def test_values_that_come_for_a_list_the_page_has_no_more_go_beside_no_name_of_the_next(page, served, tmp_path, truths, by):
    slow, files = Slow(page), []
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    stood = _due(page, by, truths)
    page.on("download", lambda d: files.append(d))
    slow.on = True
    page.evaluate(CELLS, HALF[1])
    slow.wait()
    _asked(page, GROUPING)          # one column is in, the other on its way
    page.evaluate(ANOTHER_LIST, True)
    slow.go()

    def nothing_taken():
        page.evaluate(SAVE, TA)
        return page.evaluate(MEMBERS, [TA, PL]) == "building" and sorted(page.evaluate(PASSING)) == sorted(stood) and not files
    expect_stays(nothing_taken, "what would come is an exchange of the rows, at no event of its own", page=page)
    page.evaluate(ANOTHER_LIST, False)
    page.evaluate(CELLS, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)


@pytest.mark.parametrize("by", ["the cell's name", "a grouping"])
def test_a_table_closed_with_the_rows_of_other_cells_leaves_no_cell_that_passes(page, served, tmp_path, truths, by):
    slow, (start, to) = Slow(page), CHANGES["to a part of the same size"]
    _open(page, served, by, start)
    _all_right(page, by, truths, 600, tmp_path)
    slow.on = True
    page.evaluate(CELLS, to)
    slow.wait()
    page.evaluate(CANCEL, TA)
    slow.go()
    until(page, HAS, [f"{TILE} .filter-notice", STOPPED])
    page.evaluate("(id) => window.PanelManager.closePanel(id)", TA)
    due = sorted(set(_due(page, by, truths)) & set(NAMES[PLACED]))
    until(page, "(due) => { const now = (" + DRAWN + ")(); return !!now && now.length === due.length && now.every((c, i) => c === due[i]); }", due)
    _press(page, "closed and opened", None) if page.query_selector(f"#table-container-{TA}") else page.click(f'.panel-closed-btn[data-id="{TA}"]')
    _all_right(page, by, truths, 600, tmp_path)


#: a line at a value of the score, a column the table has: what its readers get right after the press and in every frame till the table is built anew
LINE = """async ([id, plot, value]) => { const { tableMembership } = await import('/static/js/utils/group-host.js'), panel = (i) => window.PanelManager.getPanel(i);
    const cells = Array.from((await import('/static/js/data-manager.js')).DataManager.getCells(), String), seen = new Set(), drawn = (""" + DRAWN + """);
    const look = () => { const got = tableMembership(id, plot);
        seen.add(JSON.stringify([got.flags ? cells.filter((name, i) => got.flags[i]).sort() : got.gate.state, drawn(), !!document.querySelector('""" + TILE + """ .filter-notice')])); };
    let done = false;
    const built = panel(id).applyLine({ x: { type: 'gene-score', key: '""" + SIG + """', column: '' }, y: { type: 'obs', key: 'depth', column: '' },
        cond: { kind: 'vertical', value, op: '<=' } }).finally(() => { done = true; });
    look(); panel(plot).onDataUpdate('tableFiltered', { id }); look();
    while (!done) { await new Promise((r) => requestAnimationFrame(r)); look(); }
    await built; return [...seen].map((s) => JSON.parse(s)); }"""


@pytest.mark.parametrize("by", BY)
def test_a_line_on_a_column_the_table_has_takes_no_cell_away_before_the_table_is_built_anew(page, served, tmp_path, truths, by):
    """The plot asks its table anew meanwhile: it has the cells of the old filter or of the new one, or says that it waits."""
    _open(page, served, by)
    _all_right(page, by, truths, len(NAMES), tmp_path)
    scores = np.asarray([float(truths["gene-score"][name]) for name in NAMES])
    value = float(np.quantile(scores, 0.9))
    before, after = (sorted(_due(page, by, truths, also)) for also in (None, scores <= value))
    assert before != after
    placed = set(NAMES[PLACED])
    allowed = [sorted(set(names) & placed) for names in (before, after)]
    seen = page.evaluate(LINE, [TA, PL, value])
    wrong = [(got if isinstance(got, str) else len(got), len(drawn or []), says) for got, drawn, says in seen
             if not (isinstance(got, str) or got in (before, after)) or not (drawn in allowed or (says and not drawn))]
    assert not wrong, (wrong, len(before), len(after))
    _all_right(page, by, truths, len(NAMES), tmp_path, also=scores <= value)


FAILS = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), was = DataManager.getCellsForPanel; window.__fails = true;
    DataManager.getCellsForPanel = (...a) => { if (window.__fails && /loadTableData/.test(new Error().stack)) throw new Error('made to fail'); return was(...a); }; }"""


@pytest.mark.parametrize("by", ["the cell's name", "a grouping"])
def test_a_table_that_could_not_be_read_leaves_no_row_behind_and_its_readers_are_told(page, served, tmp_path, truths, by):
    _open(page, served, by, PART)
    _all_right(page, by, truths, _shown(PART), tmp_path)
    page.evaluate(FAILS)
    page.evaluate(CELLS, HALF[1])
    _gone(page, "failed")
    page.evaluate("() => { window.__fails = false; }")
    page.locator(f"#table-container-{TA} button", has_text="Load").click()
    _all_right(page, by, truths, 600, tmp_path)


def _gone(page, state):
    until(page, "() => !document.querySelector('.dataTables_scrollBody table')")
    assert not re.search(r"\d of [\d,]+ cells", page.inner_text(f".tile[data-tile-id='{TA}']")), "no count of rows that are gone"
    until(page, READY)
    assert page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return [c.currentEntries.length, !!c.closedSelection]; }", TA) == [0, False]
    _nothing_taken(page, state, [], "No cells are drawn")


ROW = "async (heap) => { (await import('/static/js/utils/memory-guard.js')).DEFAULT_MODEL.tableRow.heap = heap; }"


def _room_for_the_plot_alone(page):
    """A row of a table counts as 120 kB, so 1,200 do not fit into 100 MB and half of them do."""
    page.evaluate(ROW, 120_000)
    page.evaluate(SET_FREE, 10**8)


def _still_gone(page, cells):
    """Neither a Refresh nor the same cells again bring anything of the table that is gone."""
    for again in (lambda: page.click("#refresh-dataset"), lambda: page.evaluate(CELLS, cells)):
        since = page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getDatasetGeneration()")
        again()
        until(page, "async (g) => (await import('/static/js/data-manager.js')).DataManager.getDatasetGeneration() > g", since)
        until(page, TOLD, "Not loaded")
        _gone(page, "refused")


@pytest.mark.parametrize("out", ["Load anyway", "Half the cells", "a reload"])
@pytest.mark.parametrize("by", BY)
def test_a_table_refused_for_memory_gives_its_readers_no_cell_until_it_is_there(page, served, tmp_path, truths, by, out):
    """A part to every cell, with less memory than their rows need. Neither Refresh nor the same cells again bring the rows of before back."""
    _open(page, served, by, PART)
    _all_right(page, by, truths, _shown(PART), tmp_path)
    _room_for_the_plot_alone(page)
    page.evaluate(CELLS, None)
    until(page, TOLD, "Not loaded")
    _gone(page, "refused")
    _still_gone(page, None)
    ways = page.inner_text(f"{TILE} .filter-notice")
    assert "press Load anyway or Half the cells" in ways and "choose the cells again" not in ways
    if out == "a reload":
        until(page, f"async () => (await ({NAMED})()) === null", timeout=5.0)       # a reload opens the cells of the address, which follows the page
        page.reload(wait_until="commit")
        return _all_right(page, by, truths, len(NAMES), tmp_path)
    if out == "Load anyway":
        page.evaluate(SET_FREE, 10**9)          # room for the plot beside it, and so for the table; with none for it: test_load_anyway_brings_the_table.py
    page.locator(f"#table-container-{TA} button", has_text=out).click()
    _all_right(page, by, truths, len(NAMES) // (2 if out == "Half the cells" else 1), tmp_path)


@pytest.mark.parametrize("out", ["Load anyway", "Half the cells", "Half of every cell"])
@pytest.mark.parametrize("by", BY)
def test_a_table_loaded_after_a_refusal_shows_the_values_of_its_own_cells_where_as_many_were_there_before(page, served, tmp_path, truths, by, out):
    """600 cells, then the 600 others (or every cell) with less memory than their rows need, a Refresh, the same cells again, then a way out."""
    every = out == "Half of every cell"
    to = None if every else HALF[1]
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    page.evaluate(ROW, 120_000)
    page.evaluate(SET_FREE, 10**8 if every else 5 * 10**7)
    page.evaluate(CELLS, to)
    until(page, TOLD, "Not loaded")
    _gone(page, "refused")
    _still_gone(page, to)
    if out == "Load anyway":
        page.evaluate(SET_FREE, 10**9)
    page.locator(f"#table-container-{TA} button", has_text="Load anyway" if out == "Load anyway" else "Half the cells").click()
    _all_right(page, by, truths, 300 if out == "Half the cells" else 600, tmp_path)


@pytest.mark.parametrize("out", ["Load anyway", "Half the cells"])
def test_a_formula_has_the_values_of_its_own_cells_after_a_refusal(page, served, tmp_path, truths, out):
    truth = truths["derived"]
    _values._open(page, served, _values.FORMULA, HALF[0], filtered=False)
    _values._ready(page, _values.FORMULA, truth, 600, filtered=False)
    page.evaluate(ROW, 120_000)
    page.evaluate(SET_FREE, 5 * 10**7)
    page.evaluate(CELLS, HALF[1])
    until(page, TOLD, "Not loaded")
    if out == "Load anyway":
        page.evaluate(SET_FREE, 10**9)
    page.locator(f"#table-container-{TA} button", has_text=out).click()
    _values._settled(page, _values.FORMULA, truth, 600 if out == "Load anyway" else 300, tmp_path, filtered=False)


@pytest.mark.parametrize("change", ["added", "taken out"])
@pytest.mark.parametrize("by", BY)
def test_a_column_added_or_taken_out_while_the_cells_change_comes_with_them(page, served, tmp_path, truths, by, change):
    slow, (start, to) = Slow(page), CHANGES["to every cell"]
    _open(page, served, by, start)
    if change == "taken out":
        add_column(page, TA, "tick", "depth")
    _all_right(page, by, truths, _shown(start), tmp_path)
    slow.on = True
    page.evaluate(CELLS, to)
    slow.wait()
    (add_column if change == "added" else remove_column)(page, TA, *(("tick",) if change == "added" else ()), "depth", apply=False)
    page.click(f"{SURFACE} .az-popover-close")
    slow.go()
    _all_right(page, by, truths, _shown(to), tmp_path)
    keys = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns.map((c) => c.key)", TA)
    assert ("depth" in keys) == (change == "added")


#: of the rows on screen: the name and the grouping beside it
SEEN = """() => [...document.querySelectorAll('.dataTables_scrollBody table tbody tr')].map((r) => [...r.cells].slice(0, 2).map((c) => c.textContent.trim()))"""


def test_with_the_names_on_the_server_each_name_stands_beside_its_own_group_while_the_cells_change(page, served):
    def lower(route):
        reply = route.fetch()
        config = reply.json()
        config.setdefault("ui", {}).setdefault("defaults", {})["names_on_demand_above"] = 100
        route.fulfill(response=reply, body=json.dumps(config))
    page.route("**/api/v1/config", lower)
    slow, own = Slow(page), dict(zip(NAMES, KIND))
    _open(page, served, "a grouping", HALF[0])

    def right(n):
        until(page, "() => { const now = (" + SEEN + ")(); return now.length > 5 && now.every((r) => r[0] && r[0] !== '…'); }")
        seen = page.evaluate(SEEN)
        assert all(own.get(name) == group for name, group in seen), seen[:5]
        until(page, COUNT, n)
        return [name for name, _ in seen]
    first = right(600)
    assert page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.cellNamesOnDemand()"), "the names are on the server"
    slow.on = True
    page.evaluate(CELLS, HALF[1])
    slow.wait()
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().page('last').draw(false); }")        # names nobody asked for yet, of the rows of before
    last = right(600)
    assert last != first
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().page('first').draw(false); }")
    assert right(600) == first
    slow.go()
    until(page, "(was) => { const now = (" + SEEN + ")().map((r) => r[0]); return now.length > 5 && !now.includes('…') && JSON.stringify(now) !== JSON.stringify(was); }", first)
    right(600)


@pytest.mark.parametrize("by", ["the cell's name", "a grouping"])
def test_a_cancel_at_the_column_ends_that_column_alone(page, served, truths, by):
    """A column more, stopped while it is read: every other value is there, and the column says that it was stopped."""
    slow = Slow(page)
    _open(page, served, by, HALF[0])
    until(page, READY)
    remove_column(page, TA, "words")
    page.evaluate(CELLS, HALF[1])           # their words have never been read
    until(page, OF_PAGE, 600)
    until(page, READY)
    slow.on = True
    add_column(page, TA, "tick", "words", apply=False)
    page.click(f"{SURFACE} .az-popover-close")
    slow.wait()
    page.evaluate("async ([id, column]) => (await import('/static/js/panels/table-utilities/table-columns.js')).TableColumns.stop(id, column)", [TA, WORDS])
    until(page, OF_PAGE, 600)
    until(page, READY)
    due = _due(page, by, truths)
    assert page.evaluate(MEMBERS, [TA, PL]) == sorted(due)
    state = "async (id) => (await import('/static/js/panels/table-utilities/table-columns.js')).TableColumns.entries(id).find((e) => e.column.key === 'words').snap"
    said = page.evaluate(state, TA)
    assert said["state"] == "stopped" and not said.get("values") and not said.get("codes"), said
    slow.go()


@pytest.mark.parametrize("then", ["Cancel", "the column fails"])
@pytest.mark.parametrize("by", ["the cell's name", "a grouping"])
def test_undo_with_a_column_that_does_not_come_leaves_the_plot_the_right_cells(page, served, tmp_path, truths, by, then):
    """The table stands at once, and what does not need the column goes on."""
    slow = Slow(page)
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    remove_column(page, TA, "words")
    page.evaluate(CELLS, HALF[1])           # their words have never been read
    _all_right(page, by, truths, 600, tmp_path)
    slow.on = True
    page.click(f".tile[data-tile-id='{TA}'] .table-undo")
    slow.wait()
    if then == "Cancel":
        page.evaluate(CANCEL, TA)
        slow.go()
    else:
        slow.on = False
        for route in slow.held:
            route.fulfill(status=500, body="{}")
    until(page, OF_PAGE, 600)
    until(page, READY)
    due = _due(page, by, truths)
    assert page.evaluate(MEMBERS, [TA, PL]) == sorted(due)
    drawn = sorted(set(due) & set(NAMES[PLACED]))
    until(page, "(due) => { const now = (" + DRAWN + ")(); return !!now && now.length === due.length && now.every((c, i) => c === due[i]); }", drawn)
    if then == "the column fails":
        assert page.is_disabled(f"#export-csv-{TA}"), "a column that has no values goes into no file"
        return
    until(page, "(id) => !document.getElementById('export-csv-' + id).disabled", TA)
    with page.expect_download() as got:
        page.click(f"#export-csv-{TA}")
    got.value.save_as(tmp_path / "words.csv")
    with open(tmp_path / "words.csv", newline="") as f:
        lines = list(csv.DictReader(f))
    own, names = dict(zip(NAMES, WORD)), [line[next(iter(line))] for line in lines]
    assert sorted(names) == sorted(due)
    assert [line["words"] for line in lines] == [own[name] for name in names]


def test_a_gene_table_says_no_more_that_it_was_canceled_once_it_loads_again(page, served):
    table, held, on = "gene-table-G", [], [False]
    page.route("**/api/v1/data/var?*", lambda route: held.append(route) if on[0] and "gene_name" in route.request.url else route.continue_())
    page.goto(_url(served, [table], {table: {"id": table, "title": "Genes", "columns": [{"type": "var", "key": "gene_name", "column": ""}]}}), wait_until="commit")
    rows = "() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.rows().indexes().toArray().filter((i) => d.cell(i, 1).render('export')).length; }"
    until(page, "() => window.jQuery && jQuery('.dataTables_scrollBody table').length > 0")
    until(page, READY)
    until(page, f"() => ({rows})() > 1")          # the table stands before its column has come
    whole = page.evaluate(rows)
    assert whole > 1
    on[0] = True
    page.click("#refresh-dataset")
    for _ in range(2000):
        if held:
            break
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    assert held, "the case: the table reads its column again"
    page.evaluate(CANCEL, table)
    tag = f"[data-coverage-for$='-for-table-container-{table}'] .ps-tag[data-tag='cancelled']"
    until(page, "(s) => !!document.querySelector(s)", tag)
    on[0] = False
    for route in held:
        route.continue_()
    page.click(tag)
    page.click(f"[data-coverage-for$='-for-table-container-{table}'] .ps-pop[data-pop='cancelled'] [data-ps-action='redraw']")
    until(page, "(s) => !document.querySelector(s)", tag)
    until(page, READY)
    until(page, f"(n) => ({rows})() === n", whole)
    assert not page.query_selector(tag)


PARTLY, LEVEL = DATA.obs["partly"], DATA.obs["clusters"].astype(str)
#: with these cells it is certain what "Empty" means; with every cell it is not
SURE = {"n": None, "seed": 0, "where": [{"col": "clusters", "op": "in", "values": ["0", "2"]}]}
EMPTY = {"condition": "=", "data": "partly", "origData": "obs_partly_main", "type": "html", "value": [""]}
#: as it was saved before the names of a column were judged
SAVED = {**EMPTY, "condition": "null", "value": []}
ONES = {"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["01"]}
HAND = ["a condition added", "a condition typed half before and half after", "AND to OR", "the added one taken away", "the stored one taken away",
        "Undo of the added one"]


@pytest.mark.parametrize("empty_as", [EMPTY, SAVED], ids=["as chosen", "as saved before"])
@pytest.mark.parametrize("to", ["a part", "every cell"])
@pytest.mark.parametrize("hand", HAND)
def test_a_filter_changed_by_hand_while_the_cells_are_on_their_way_counts_with_them(page, served, tmp_path, hand, to, empty_as):
    held, on = [], [False]
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if on[0] else route.continue_())
    adds, undo = hand.startswith(("a condition", "Undo")), hand.startswith("Undo")
    axis = lambda key: {"type": "obs", "key": key, "column": ""}  # noqa: E731
    page.goto(_url(served, [TA, PL], {
        TA: {"id": TA, "title": "Table 1", "columns": [axis("partly"), axis("words"), axis("depth"), GROUPING],
             "searchBuilderConfig": {"logic": "AND", "criteria": [empty_as] if adds else [empty_as, ONES]}},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [OF_KIND]},
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": axis("pseudotime"), "y": axis("depth"), "color": {"type": "none", "key": "", "column": ""},
             "tableFilter": TA, "removeNonTableEntries": True}}, **({"subset": SURE} if to == "every cell" else {})), wait_until="commit")
    sure = LEVEL.isin(["0", "2"]).to_numpy()
    until(page, COUNT, len(NAMES) if to == "a part" else int(sure.sum()))
    until(page, READY)
    pop = open_filter(page, TA)

    def add():
        page.locator(f"{pop} .dtsb-add").last.click()
        page.locator(f"{pop} select.dtsb-data").last.select_option(label="Cell ID")
        page.locator(f"{pop} select.dtsb-condition").last.select_option("contains")
        page.locator(f"{pop} input.dtsb-value").last.click()
        page.keyboard.type("0")
    if undo:
        add()
        page.keyboard.type("1")
        page.keyboard.press("Tab")
        until(page, "(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria.length === 2", TA)
        until(page, READY)
        until(page, "(s) => !document.querySelector(s).disabled", f".tile[data-tile-id='{TA}'] .table-undo")
    on[0] = True
    page.evaluate(CELLS, SURE if to == "a part" else None)
    for _ in range(4000):
        if held:
            break
        page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    assert held, "the case: the column is on its way"

    def come():
        on[0] = False
        for route in held:
            route.continue_()
    if undo:
        page.keyboard.press("Escape")
        page.click(f".tile[data-tile-id='{TA}'] .table-undo")
    elif adds:
        add()
        if "half" in hand:
            come()
        page.keyboard.type("1")
    elif hand == "AND to OR":
        page.locator(f"{pop} .dtsb-logic").first.click()
    else:
        page.locator(f"{pop} .dtsb-delete").nth(0 if "stored" in hand else 1).click()
    if held and on[0]:
        come()
    shown, empty, ones = sure if to == "a part" else np.ones(len(NAMES), bool), PARTLY.isna().to_numpy(), np.array(["01" in name for name in NAMES])
    until(page, OF_PAGE, int(shown.sum()))
    until(page, READY)
    saved = page.evaluate("(id) => { const b = window.PanelManager.getPanel(id).getConfig().searchBuilderConfig; return [b.logic, b.criteria.map((c) => c.data)]; }", TA)
    kinds = {"the added one taken away": ["partly"], "Undo of the added one": ["partly"], "the stored one taken away": ["Cell ID"]}.get(hand, ["partly", "Cell ID"])
    assert saved == ["OR" if hand == "AND to OR" else "AND", kinds], saved
    if to == "every cell" and "partly" in kinds:           # it cannot be told which cells are meant
        return _nothing_taken(page, "refused", [], "choose the condition again")
    has = {"AND to OR": empty | ones, "the added one taken away": empty, "Undo of the added one": empty, "the stored one taken away": ones}.get(hand, empty & ones) & shown
    due = [str(name) for name in NAMES[has]]
    assert due
    until(page, "(due) => { const now = (" + DRAWN + ")(); return !!now && now.length === due.length && now.every((c, i) => c === due[i]); }", sorted(set(due) & set(NAMES[PLACED])))
    assert page.evaluate(MEMBERS, [TA, PL]) == sorted(due)
    until(page, "(id) => !document.getElementById('export-csv-' + id).disabled", TA)
    with page.expect_download() as got:
        page.click(f"#export-csv-{TA}")
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="") as f:
        lines = list(csv.reader(f))[1:]
    assert sorted(line[0] for line in lines) == sorted(due)
    own = dict(zip(NAMES, PARTLY.astype(object).where(PARTLY.notna(), "")))
    assert all(line[1] == own[line[0]] for line in lines)
