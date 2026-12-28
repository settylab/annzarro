"""Undo back to the cells before the first filter shows every cell again (f-filter audit 2026-12-11, F12).

The history entry written before the first filter has no ``subset`` key; ``app/history-apply.js`` read a missing key as "the same cells", so
Undo said "Undone: change the cells shown" and the cells stayed filtered (100 of 600). Redo brings the filter back.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.subset_menu_helpers import PLOT, make_stores, open_dialog, open_view, row, tick_levels, wait_count, wait_preview
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.e2e.dsb_servers import Session, start


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("subset_undo")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    assert not base.endswith(":8798")
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(server):
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[1], "600")
        yield s.page
        wait_for_late_errors(s.page)
        assert not s.errors, s.errors
    finally:
        s.close()


def _filter(page):
    open_dialog(page)
    page.click("#subset-add-condition")
    row(page).locator(".subset-col").select_option("donor")
    tick_levels(page, 0, on=["donor_1"])
    wait_preview(page, "pass the filter")
    page.click("#subset-apply")
    page.wait_for_function("() => !document.querySelector('#subset-modal').classList.contains('show')")


def test_undo_goes_back_to_every_cell(page):
    _filter(page)
    wait_count(page, "100 of 600")
    page.click("#view-undo")
    # Undo says "Undone" and shows the cells before the filter: every one of them
    wait_count(page, "600")
    assert page.inner_text("#cell-count").strip() == "600"
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') === 'true'")
    page.click("#view-redo")
    wait_count(page, "100 of 600")


#: the look for the focused cell among the filter's cells is held; who is told of other cells and of another focus is noted. `letGo(false)`: the dataset has no such cell
HOLD_THE_LOOK = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), { PanelManager } = await import('/static/js/panel-manager.js');
    const look = DataManager.locateCell, tell = PanelManager.notifyPanels, waits = [];
    window.looks = 0; window.told = [];
    DataManager.locateCell = (name) => new Promise((go) => { window.looks += 1; waits.push((has) => go(has ? look(name) : { name, position: -1, row: null, shown: false })); });
    PanelManager.notifyPanels = (event, ...rest) => { window.told.push([event]); return tell(event, ...rest); };
    document.addEventListener('focusedCellChanged', (event) => window.told.push(['focus', event.detail.cell]));
    window.holdNoMore = () => { DataManager.locateCell = look; };
    window.letGo = (has) => { window.holdNoMore(); for (const go of waits.splice(0)) go(has); }; }"""
FOCUS = "async () => (await import('/static/js/data-manager.js')).DataManager.getFocusedCell()"
FOCUS_ANOTHER = "async () => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedCell(DataManager.getCells()[7]); }"
CELLS = "async () => ((await import('/static/js/data-manager.js')).DataManager.getCells() || []).length"
ENTRIES = "() => [(history.state || {}).azIdx || 0, history.length]"


@pytest.mark.parametrize("has, before", [(True, False), (False, False), (False, True)], ids=["the dataset has the cell", "it has no such cell", "no such cell, said before the cells gone back to are in"])
def test_what_a_left_filter_still_asked_for_changes_nothing(page, has, before):
    """Undo while the page still looks for the focused cell among the filter's cells: the answer is about cells that are gone. It moves no focus and tells no plot,
    so the view gone back to stays as it was, and Redo is there."""
    address = page.evaluate("() => location.href")
    page.evaluate(FOCUS_ANOTHER)
    page.wait_for_function("(before) => location.href !== before", arg=address)      # the other cell is in the view
    focus, first = page.evaluate(FOCUS), page.evaluate(ENTRIES)[0]
    page.evaluate(HOLD_THE_LOOK)
    _filter(page)
    page.wait_for_function("(at) => window.looks > 0 && ((history.state || {}).azIdx || 0) === at", arg=first + 1)
    entries = page.evaluate(ENTRIES)[1]
    page.evaluate("() => window.holdNoMore()")      # the look of the view gone back to is answered as ever: the filter's alone is held
    held, free = [], []
    if before:
        page.route(lambda url: "/data/" in url, lambda route: route.continue_() if free else held.append(route))
        page.evaluate("async () => (await import('/static/js/cache-manager.js')).CacheManager.clear()")
    page.click("#view-undo")
    page.wait_for_function("(at) => ((history.state || {}).azIdx || 0) === at", arg=first)
    if before:
        _wait(page, lambda: held, "the cells gone back to are asked for")
    else:
        _wait(page, lambda: page.evaluate(CELLS) == 600 and _points(page) == 600, "the cells gone back to are in, and drawn")      # the header names the filter asked for until its look has ended
    page.evaluate("(has) => { window.told.length = 0; window.letGo(has); }", has)
    if before:
        expect_stays(lambda: page.evaluate(FOCUS) == focus, "the left filter's first cell is not focused while the cells gone back to are read", page=page, seconds=1)
        free.append(True)
        for route in held:
            route.continue_()
    wait_count(page, "600")
    expect_stays(lambda: page.evaluate(FOCUS) == focus and page.evaluate(ENTRIES) == [first, entries], "an answer about cells that are gone sets no focus and writes no entry",
                 page=page, seconds=5)
    assert before or not [told for told in page.evaluate("() => window.told") if told[0] in ("focus", "subsetChanged")], "no plot is told of cells that are gone"
    page.click("#view-redo")
    wait_count(page, "100 of 600")


def _points(page):
    """The points drawn; 0 while the plot is built."""
    return page.evaluate("(id) => Math.max(0, ...(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)?.data || []).map((t) => (t.x || []).length))", PLOT)


def _cancel(page):
    """The plot's badge says that it waits for the cells; Cancel is in its box."""
    page.click(f".tile[data-tile-id='{PLOT}'] .ps-tag[data-tag='wait']")
    page.click(f".tile[data-tile-id='{PLOT}'] .ps-pop[data-pop='wait'] [data-ps-action='cancel']")


def test_a_cancel_once_the_filters_cells_are_in_leaves_no_plot_behind(page):
    """The cells are the filter's already, and only the focused cell is still looked for: Cancel comes too late, and the plot shows what the header says."""
    page.evaluate(HOLD_THE_LOOK)
    _filter(page)
    page.wait_for_function("() => window.looks > 0")
    _cancel(page)
    page.evaluate("() => window.letGo(true)")
    wait_count(page, "100 of 600")
    _wait(page, lambda: _points(page) == 100, "the plot shows the filter's cells")


@pytest.mark.parametrize("canceled", [False, True], ids=["applied", "canceled"])
def test_a_filter_while_the_opening_looks_for_the_gene_waits_and_takes_nothing_from_it(page, canceled):
    """A dataset that opens has a focused gene and cell afterwards, whatever is done to its cells meanwhile."""
    names, focus = [], page.evaluate(FOCUS)
    page.route(lambda url: "/data/names?" in url and "entity=genes" in url, lambda route: names.append(route))
    page.click("#refresh-dataset")
    _wait(page, lambda: names, "the opening looks for the focused gene")
    _filter(page)
    if canceled:
        _cancel(page)
    for route in names:
        route.continue_()
    page.unroute_all()
    wait_count(page, "600" if canceled else "100 of 600")
    _wait(page, lambda: _points(page) == (600 if canceled else 100), "the plot shows the cells the header says")
    assert [page.input_value("#focused-gene"), page.input_value("#focused-cell")] == ["g0", focus]
