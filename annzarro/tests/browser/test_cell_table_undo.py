"""The Cell Table has the same Undo as the panels of 0.8.0 (static/js/panels/table-utilities/table-undo.js).

Every change of the table's saved settings is one step: the columns, the filter, the search, the rows per page, Methods ▾.
Undo gives the settings before back and builds the table from them. Not steps: scroll, page, sort (the DataTable's own, in no
saved view), the controls being shown or hidden.

1.  Two changes, two undos back to the start; the button is disabled at the start and says what it undoes.
2.  The filter and the rows per page are steps.
3.  A config that arrives from outside (Back and Forward) forgets the steps: Undo never goes to an unrelated state, and
    Back and Forward still work.
4.  Undo asks nothing of the server that a link would not.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_group_table_column import (  # noqa: E402,F401
    BOX, OBS_TYPE, SIZES, T, TA, TYPES, _headers, _open, _table, equals, key_of, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.table_columns import add_column  # noqa: E402
from annzarro.tests.browser.table_filter import open_filter, search  # noqa: E402
from annzarro.tests.browser.test_gene_table_undo import CSV_ON, CSV_WATCH, ROWS_SHOWN, WAYS, csv_rows, the_button_was  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

UNDO = f"{T} .table-undo"
BUILT = "async () => (await import('/static/js/utils/table-resolver.js')).TableResolver.buildsStarted"
MAY_BE_SAVED = "async () => !(await import('/static/js/utils/load-scope.js')).notFinal(document.querySelector('.tile[data-tile-id=\"cell-plot-C\"] .js-plotly-plot'))"


def _config(page):
    return page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return { columns: c.columns.map(x => x.key), searchText: c.searchText, pageLength: c.pageLength || null }; }", TA)


def _ready(page, columns=None):
    page.wait_for_selector(UNDO)
    until(page, "(box) => document.querySelectorAll(box + ' .dataTables_scrollBody tbody tr').length > 0", BOX)


def _tick_condition(page):
    add_column(page, TA, "tick", "condition")
    until(page, "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].some(th => th.textContent.trim().startsWith('condition'))", BOX)


def _enabled(page, title):
    until(page, "([s, t]) => { const b = document.querySelector(s); return !!b && !b.disabled && b.title === t; }", [UNDO, title])


def _empty(page):
    until(page, "(s) => { const b = document.querySelector(s); return !!b && b.disabled && b.title === 'Nothing to undo'; }", UNDO)


def test_two_changes_two_undos_back_to_the_start_and_the_button_says_what_it_undoes(page, served):
    _open(page, served, {TA: _table([OBS_TYPE])})
    _ready(page)
    assert page.inner_text(UNDO) == "Undo"
    assert page.is_disabled(UNDO) and page.get_attribute(UNDO, "title") == "Nothing to undo"
    start = _config(page)
    _tick_condition(page)
    _enabled(page, "Undo: add condition")
    search(page, TA, "Monocyte")
    _enabled(page, "Undo: search")
    assert "condition" in _config(page)["columns"]
    assert _config(page)["searchText"] == "Monocyte"
    page.click(UNDO)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().searchText === ''", TA)
    _enabled(page, "Undo: add condition")
    assert "condition" in _config(page)["columns"], "the columns stay while only the search is undone"
    page.click(UNDO)
    until(page, "(box) => ![...document.querySelectorAll(box + ' .dataTables_scrollHead th')].some(th => th.textContent.trim().startsWith('condition'))", BOX)
    assert _config(page) == start
    _empty(page)


NK = {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main", "type": "string", "value": ["NK cell"]}]}


def _rows(page):
    return page.evaluate("(box) => $(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count()", BOX)


def test_a_filter_and_the_rows_per_page_are_steps(page, served):
    _open(page, served, {TA: _table([OBS_TYPE], searchBuilderConfig=NK)})
    _ready(page)
    until(page, "(box) => $(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count() === %d" % SIZES["NK cell"], BOX)
    # the filter: the condition's value is another cell type
    page.evaluate("""(box) => { const sel = document.querySelector(box + ' .dtsb-criteria select.dtsb-value');
        sel.value = [...sel.options].find(o => o.textContent.trim() === 'Monocyte').value; $(sel).trigger('change'); }""", BOX)
    _enabled(page, "Undo: change the filter")
    until(page, "(box) => $(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count() === %d" % SIZES["Monocyte"], BOX)
    # the rows per page
    page.select_option(f"#table-container-{TA} .dataTables_length select", "50")
    _enabled(page, "Undo: change the rows per page")
    assert _config(page)["pageLength"] == 50
    page.evaluate(ROWS_SHOWN, TA)
    page.click(UNDO)
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().pageLength || window.PanelManager.getPanel(id).getConfig().pageLength === 25", TA)
    _enabled(page, "Undo: change the filter")
    _count_is(page, SIZES["Monocyte"])
    until(page, "(box) => !document.querySelector(box).classList.contains('az-score-held')", BOX)
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert set(page.evaluate("() => window.__shown")) == {SIZES["Monocyte"]}, "the filter stays while only the page length is undone: until its column is read again no row is in sight"
    page.click(UNDO)
    until(page, "(box) => $(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count() === %d" % SIZES["NK cell"], BOX)
    _empty(page)


def _count_is(page, n):
    until(page, "(box) => $(box + ' .dataTables_scrollBody table').DataTable().rows({search: 'applied'}).count() === %d" % n, BOX)


def test_a_condition_edited_in_the_filter_pop_over_is_one_step_and_so_is_clear(page, served):
    _open(page, served, {TA: _table([OBS_TYPE], searchBuilderConfig=NK)})
    _ready(page)
    _count_is(page, SIZES["NK cell"])
    pop = open_filter(page, TA)
    page.select_option(f"{pop} .dtsb-criteria select.dtsb-value", label="Monocyte")
    _enabled(page, "Undo: change the filter")
    _count_is(page, SIZES["Monocyte"])
    page.click(UNDO)                                                  # the builder is built again in the pop-over
    _count_is(page, SIZES["NK cell"])
    _empty(page)
    search(page, TA, "NK")
    _enabled(page, "Undo: search")
    page.click(f"{T} .az-filter-line__clear")
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return c.searchText === '' && !(c.searchBuilderConfig.criteria || []).length; }", TA)
    _count_is(page, sum(SIZES.values()))
    _enabled(page, "Undo: change the filter")                         # Clear has become its step
    page.click(UNDO)                                                  # one step takes both back
    until(page, "(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return c.searchText === 'NK' && (c.searchBuilderConfig.criteria || []).length === 1; }", TA)


@pytest.mark.parametrize("change", ["an undo", "another condition"])
def test_a_table_closed_at_once_after_a_change_filters_its_plot_and_is_not_built_over_and_over(page, served, change):
    page.set_viewport_size({"width": 1500, "height": 2600})
    obs = lambda key: {"type": "obs", "key": key, "column": ""}      # noqa: E731
    plot = {"id": "cell-plot-C", "title": "Cells", "x": obs("depth"), "y": obs("depth"), "color": {"type": "none"}, "tableFilter": TA, "removeNonTableEntries": True}
    _open(page, served, {TA: _table([OBS_TYPE], searchBuilderConfig=NK), "cell-plot-C": plot}, open_ids=(TA, "cell-plot-C"))
    _ready(page)
    drawn = """(n) => { const gd = document.querySelector('.tile[data-tile-id="cell-plot-C"] .js-plotly-plot');
        return new Set((gd?.data || []).filter((t) => !/Focused/.test(t.name || '')).flatMap((t) => Array.from(t.customdata || [])).map((v) => String(Array.isArray(v) ? v[0] : v))).size === n; }"""
    until(page, drawn, SIZES["NK cell"])
    to = """(box) => { const sel = document.querySelector(box + ' .dtsb-criteria select.dtsb-value');
        sel.value = [...sel.options].find(o => o.textContent.trim() === 'Monocyte').value; $(sel).trigger('change'); }"""
    close = "document.querySelector('.tile[data-tile-id=\"%s\"] .tile-close').click();" % TA
    if change == "an undo":
        page.evaluate(to, BOX)
        _enabled(page, "Undo: change the filter")
        until(page, drawn, SIZES["Monocyte"])
        page.evaluate("(id) => { const look = () => { if (!JSON.stringify(PanelManager.getPanel(id).getConfig().searchBuilderConfig).includes('NK cell')) requestAnimationFrame(look); else { %s } }; look(); }" % close, TA)
        page.click(UNDO)
    else:
        page.evaluate("(box) => { (%s)(box); %s }" % (to, close), BOX)
    page.wait_for_selector(f'.panel-closed-btn[data-id="{TA}"]')
    until(page, MAY_BE_SAVED)
    until(page, drawn, SIZES["NK cell" if change == "an undo" else "Monocyte"])
    built = page.evaluate(BUILT)
    assert built <= 1, "for the closed table once"
    expect_stays(lambda: page.evaluate(BUILT) == built and page.evaluate(MAY_BE_SAVED), "a further build would come by itself", page=page, seconds=1.5)


@pytest.mark.parametrize("way", WAYS)
def test_the_csv_is_off_while_the_rows_are_held_and_comes_on_again(page, served, way, tmp_path):
    unfiltered = way == "a sort without a filter"
    _open(page, served, {TA: _table([OBS_TYPE], **({} if unfiltered else {"searchBuilderConfig": NK}))})
    _ready(page)
    every = sum(SIZES.values())
    _count_is(page, every if unfiltered else SIZES["NK cell"])
    until(page, CSV_ON, TA)
    if unfiltered:
        page.evaluate(CSV_WATCH, [TA, False])
        for _ in range(2):
            before = page.evaluate("(box) => JSON.stringify($(box + ' .dataTables_scrollBody table').DataTable().order())", BOX)
            page.locator(f"{BOX} .dataTables_scrollHead th").nth(1).click(position={"x": 20, "y": 14})
            until(page, "([box, was]) => JSON.stringify($(box + ' .dataTables_scrollBody table').DataTable().order()) !== was", [BOX, before])
    else:
        page.select_option(f"{BOX} .dataTables_length select", "50")
        _enabled(page, "Undo: change the rows per page")
        page.evaluate(CSV_WATCH, [TA, way.startswith("the filter")])
        page.click(UNDO)
        until(page, "() => window.__csv.held > 0")
    until(page, CSV_ON, TA)
    due = SIZES["NK cell"] if way == "an undo" else every
    _count_is(page, due)
    until(page, CSV_ON, TA)
    assert csv_rows(page, TA, tmp_path / "t.csv") == due
    the_button_was(page, way)


def _history_index(page):
    return page.evaluate("() => (history.state && history.state.azIdx) || 0")


def test_back_and_forward_still_work_and_forget_the_steps_so_undo_never_jumps(page, served):
    """Back and Forward rebuild the panels from the view they step to: the new panel has no steps (its Undo is disabled), so
    Undo can never go to a state unrelated to the one on screen. An undo is a change like any other to the address: it makes
    its own entry, which Back goes back from."""
    _open(page, served, {TA: _table([OBS_TYPE])})
    _ready(page)
    _tick_condition(page)
    _enabled(page, "Undo: add condition")
    search(page, TA, "Monocyte")
    _enabled(page, "Undo: search")
    until(page, "() => (history.state && history.state.azIdx || 0) >= 2")
    at = _history_index(page)
    # Undo reaches the address like any other change, and Back goes back from it
    page.click(UNDO)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().searchText === ''", TA)
    until(page, "(n) => (history.state && history.state.azIdx || 0) > n", at)
    page.go_back()
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().searchText === 'Monocyte'", TA)
    _empty(page)
    # a step taken now is the only one: Undo goes back to the state this panel was rebuilt in, not to an older one
    search(page, TA, "B cell")
    _enabled(page, "Undo: search")
    page.click(UNDO)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().searchText === 'Monocyte'", TA)
    _empty(page)
    assert "condition" in _config(page)["columns"]
    # Forward still works
    page.go_forward()
    until(page, "() => (history.state && history.state.azIdx || 0) >= 1")
    assert page.locator(UNDO).count() == 1
