"""Quick successive changes made before any loading finishes (0.8.4).

Every data reply is held (``rapid_helpers.Holder``) while the test works the real controls: an axis, then another,
the colour, the dataset. The replies are then let through in order, reversed, and with the oldest last, so a late reply
of a superseded request arrives after the newer ones. Whatever the order, every plot must end with exactly the last
requested settings and the points of the dataset shown (the two stores differ in every value an axis or a colour reads),
no loading indicator and no page error; the address holds the final view; Back and Forward land on recorded views.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.table_filter import search  # noqa: E402
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import rapid_helpers as R  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.ui_helpers import choose_in_browser, open_browser, wait_for_open, wait_until_settled  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

A, B, C = "cell-plot-A", "cell-plot-B", "cell-plot-C"
FIRST, SECOND = "fixture_small.zarr", "other_small.zarr"
START = ("umap0", "umap1", "cell_type")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare)
    yield root, data
    proc.terminate()
    proc.wait(10)


LARGE = "ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n"


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare, config=LARGE)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["regular", "large"])
def session(request, server, large_server):
    """The page on the 200-cell stores: as they are, or with the large-plot threshold at 100 so every plot is a large plot."""
    root, data = server if request.param == "regular" else large_server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(f"{e} {getattr(e, 'stack', '')}"))
            holder = R.Holder(page)
            yield page, holder, root, data
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


GSTART = ("g0", "g1", "none")


class Run:
    """One scenario: the page with its replies held, the views the page really had (``trail``), and the checks of the end."""

    def __init__(self, session, ids, tables=()):
        self.page, self.holder, root, self.data = session
        self.ids = list(ids)
        self.tables = list(tables)
        start = {pid: (GSTART if pid.startswith("gene-plot") else START) for pid in ids}
        self.page.goto(R.make_view_link(root, self.data / FIRST, start, tables))
        for pid in self.ids + self.tables:
            R.wait_selector(self.page, f"the tile {pid} to open", f'.tile[data-tile-id="{pid}"]', 60000)
        for pid in ids:
            R.wait_selector(self.page, f"the plot of {pid} to be drawn", f'.tile[data-tile-id="{pid}"] .js-plotly-plot', 60000)
        R.idle(self.page)
        # the opening view is in the address (a change before that replaces the opening entry, so Back would leave the page)
        R.wait(self.page, "the opening view to be written to the address", "() => location.hash.startsWith('#view=z1.')")
        for pid in ids:
            R.check_plot(self.page, self.data, FIRST, pid, *start[pid])
        self.trail = [R.raw_snapshot(self.page, self.ids)]
        self.holder.hold()
        self.store = FIRST
        self.model = {pid: list(start[pid]) for pid in ids}

    def tile(self, pid):
        return f'.tile[data-tile-id="{pid}"] '

    def change(self, pid, axis, name):
        table = R.COLORS if axis == "color" else R.axes_for(pid)
        R.choose(self.page, pid, axis, table[name], self.trail, self.ids)
        self.model[pid]["xyc".index(axis[0])] = name

    def switch(self, store, open_it=True):
        """Choose the dataset in the browser. Its controls are disabled while it opens, so (as a user must) the test lets
        the new dataset open (its own replies only) and keeps everything the panels ask for held."""
        mark = len(self.holder.pending)
        # searched for by name: the dialog lists the dataset in use only, and the other one is found in the data directory
        choose_in_browser(self.page, store, query=store.split('.')[0])
        self.store = store
        if open_it:
            self.holder.open_dataset_through(mark)
        self.trail.append(R.raw_snapshot(self.page, self.ids))

    def finish(self, order, minimum=0, rows=None, extra=None):
        """Let the replies through in ``order``: every plot is its last request on the dataset last chosen, the address
        says so, nothing late draws over it, and Back and Forward land on views the page had.

        ``rows``: pid -> the cells a table's filter leaves in that plot (its drawn points are checked against them);
        ``extra``: a function run on the settled page for what the scenario changed beyond the axes."""
        page, data = self.page, self.data
        rows = rows or {}
        self.holder.settle(minimum)
        self.holder.drain(order)
        R.idle(page)
        wait_until_settled(page)      # the replies are in; the plots may still have to draw them
        expected = {pid: tuple(v) for pid, v in self.model.items()}
        for pid, (x, y, c) in expected.items():
            R.check_plot(page, data, self.store, pid, x, y, c, rows.get(pid))
        R.check_address(page, self.store, expected)
        if extra:
            extra()
        if rows:
            # a filtered plot draws fewer points than its settings name: the walk then compares what the controls hold
            final = R.raw_snapshot(page, self.ids)
        else:
            final = R.check_live_raw(page, data, self.ids)
        assert final[0] == self.store
        self.walk(final, strict=not rows)

    def landed(self):
        """A history step is applied: every plot is drawn again and nothing is loading."""
        R.wait(self.page, "the view of the entry to be in", R.ARRIVED, timeout=60000)
        for pid in self.ids:
            R.wait(self.page, f"{pid} to be drawn after a history step", R.DRAWN, arg=pid, timeout=60000)
        R.idle(self.page)
        wait_until_settled(self.page)

    def walk(self, final, strict=True):
        page, data = self.page, self.data
        look = (lambda: R.check_live_raw(page, data, self.ids)) if strict else (lambda: R.raw_snapshot(page, self.ids))
        # A Back pressed while the view holds a change no entry holds yet shows the last recorded view (view-history.js, the revert
        # to the entry just ahead): the address already naming the final axes does not say the last write is done. The Undo button
        # names its step once the view on screen is the one the entry holds (status() has no pending change).
        R.wait(page, "the view on screen to be the one the last history entry holds",
               "() => /^Undo: /.test(document.getElementById('view-undo').title)", timeout=30000)
        before = page.evaluate("() => history.state && history.state.azIdx")
        page.go_back()
        R.wait(page, f"Back to leave history entry {before}", "(b) => (history.state && history.state.azIdx) !== b", arg=before, timeout=15000)
        self.landed()
        back = look()
        assert back in self.trail, f"Back landed on a view the page never had: {back}"
        page.go_forward()
        R.wait(page, f"Forward to return to history entry {before}", "(b) => (history.state && history.state.azIdx) === b", arg=before, timeout=15000)
        self.landed()
        assert look() == final, "Forward did not return to the final view"


@pytest.mark.parametrize("order", R.ORDERS)
def test_one_plot_x_y_colour_then_x_again(session, order):
    run = Run(session, (A,))
    for axis, name in (("x", "pca0"), ("y", "pca1"), ("color", "leiden"), ("x", "counts")):
        run.change(A, axis, name)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_three_plots_changed_in_turn(session, order):
    run = Run(session, (A, B, C))
    for pid, axis, name in ((A, "x", "pca0"), (B, "y", "pca2"), (C, "color", "leiden"), (A, "y", "counts"),
                            (B, "x", "pca1"), (C, "x", "pca0"), (A, "color", "none"), (B, "color", "counts"),
                            (A, "x", "umap1"), (C, "y", "pca2")):
        run.change(pid, axis, name)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_axis_then_dataset_then_axis_and_colour_on_the_new_one(session, order):
    run = Run(session, (A, B))
    run.change(A, "x", "pca0")
    run.switch(SECOND)
    run.change(A, "y", "pca1")
    run.change(A, "color", "leiden")
    run.change(B, "x", "pca2")
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_a_switch_to_the_other_dataset_and_back_before_anything_loads(session, order):
    run = Run(session, (A,))
    run.change(A, "x", "pca0")
    run.switch(SECOND)
    run.change(A, "y", "pca1")
    run.switch(FIRST)
    run.change(A, "color", "leiden")
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_two_switches_and_the_axis_of_each_dataset(session, order):
    run = Run(session, (A,))
    run.switch(SECOND)
    run.change(A, "x", "counts")
    run.switch(FIRST)
    run.change(A, "x", "pca2")
    run.switch(SECOND)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_one_reply_comes_in_the_middle_of_the_changes(session, order):
    run = Run(session, (A, B))
    run.change(A, "x", "pca0")
    run.change(A, "y", "pca1")
    run.holder.settle(1)
    run.holder.release_oldest(1)
    run.change(A, "color", "leiden")
    run.change(B, "x", "pca2")
    run.change(A, "x", "counts")
    run.finish(order)


STALL_SEARCH = """(() => {
  // the search answers with its headers, then stalls on the body until the page gives the request up
  const real = window.fetch.bind(window);
  window.__search = { asked: false, aborted: false, unhandled: 0 };
  window.fetch = function (input, init) {
    const url = String((input && input.url) || input);
    if (!url.includes('/api/v1/datasets/search')) return real(input, init);
    const signal = init && init.signal;
    window.__search.asked = true;
    const body = new ReadableStream({ start(c) {
      c.enqueue(new TextEncoder().encode('{"resul'));
      if (signal) signal.addEventListener('abort', () => { window.__search.aborted = true; c.error(new DOMException('aborted', 'AbortError')); });
    } });
    return Promise.resolve(new Response(body, { status: 200, headers: { 'content-type': 'application/json' } }));
  };
  window.addEventListener('unhandledrejection', () => { window.__search.unhandled++; });
})()"""


def test_choosing_a_dataset_while_a_search_is_still_reading_ends_the_search_quietly(session):
    """Closing the dataset browser by a row click gives the running search up (its request is aborted when the dialog has
    hidden). The aborted read is not an answer: it ends the search, and nothing reaches the dialog's state, which is gone."""
    page, holder, root, data = session
    page.add_init_script(STALL_SEARCH)
    page.goto(R.make_view_link(root, data / FIRST, {A: START}))
    R.idle(page)
    open_browser(page)
    page.fill("#dsb-search", "other")
    R.wait(page, "the search to be asked for", "() => window.__search.asked", timeout=15000)
    row = "#dsb-table tbody tr.dsb-row[data-path$='other_small.zarr'] .dsb-name"
    R.wait_selector(page, "the dataset's row in the browser", row)
    page.click(row)
    R.wait(page, "the stalled search to be given up when the dialog closed", "() => window.__search.aborted", timeout=15000)
    # the read's rejection is delivered after the abort: one round trip through the page's tasks
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert page.evaluate("() => window.__search.unhandled") == 0, "the aborted search raised after the dialog was gone"
    wait_for_open(page, "other_small.zarr")


@pytest.mark.parametrize("order", R.ORDERS)
def test_a_gene_plot_and_a_cell_plot_changed_in_turn(session, order):
    run = Run(session, ("cell-plot-A", "gene-plot-G"))
    for pid, axis, name in (("gene-plot-G", "x", "g2"), ("cell-plot-A", "x", "pca0"), ("gene-plot-G", "y", "gmean"),
                            ("cell-plot-A", "color", "leiden"), ("gene-plot-G", "x", "g1"), ("cell-plot-A", "y", "counts")):
        run.change(pid, axis, name)
    run.finish(order)


@pytest.mark.parametrize("order", R.ORDERS)
def test_a_gene_plot_axis_then_the_dataset_then_its_axis_again(session, order):
    run = Run(session, ("gene-plot-G", "cell-plot-A"))
    run.change("gene-plot-G", "x", "g2")
    run.switch(SECOND)
    run.change("gene-plot-G", "y", "gmean")
    run.change("cell-plot-A", "x", "pca1")
    run.change("gene-plot-G", "x", "g0")
    run.finish(order)


TABLE = "cell-table-C"
#: the table's search text, and the cells (rows of the store) whose id holds it: cell_0010 to cell_0019
SEARCH = "cell_001"
MATCHED = set(range(10, 20))


@pytest.mark.parametrize("order", R.ORDERS)
def test_a_table_filter_a_hover_column_and_axes_changed_while_loading(session, order, request):
    """A plot is filtered to a table's rows (the table searched for a text, the plot told to drop the others), hover
    columns are chosen and both axes change, all before any reply: the plot ends with those cells at those axes and
    their hover text holds those columns' values."""
    if "large" in request.node.callspec.id:
        pytest.skip("the table filter and the hover columns are not available in large-plot mode (by design)")
    run = Run(session, ("cell-plot-A",), tables=(TABLE,))
    a, t = run.tile("cell-plot-A"), run.tile(TABLE)
    run.page.select_option(a + ".table-filter-select", TABLE)
    search(run.page, TABLE, SEARCH)
    run.change("cell-plot-A", "x", "pca0")
    run.page.select_option(a + ".hover-columns-select", ["leiden", "total_counts"])   # not the colour, which has its own line
    run.page.click(a + "#remove-non-table-entries-cell-plot-A")
    run.change("cell-plot-A", "y", "pca1")

    def extra():
        cfg = run.page.evaluate("() => { const c = window.PanelManager.getPanel('cell-plot-A').getConfig(); return [c.tableFilter, c.removeNonTableEntries, c.hoverInfo.map(h => h.key)] }")
        assert cfg == [TABLE, True, ["_index", "leiden", "total_counts"]], cfg
        R.check_hover(run.page, run.data, run.store, "cell-plot-A", ["leiden", "total_counts"], MATCHED)

    run.finish(order, rows={"cell-plot-A": MATCHED}, extra=extra)


@pytest.mark.parametrize("order", R.ORDERS)
def test_hover_columns_changed_before_and_after_a_dataset_switch(session, order, request):
    if "large" in request.node.callspec.id:
        pytest.skip("the hover columns are not available in large-plot mode (by design)")
    run = Run(session, ("cell-plot-A",))
    a = run.tile("cell-plot-A")
    run.page.select_option(a + ".hover-columns-select", ["cell_type"])
    run.change("cell-plot-A", "x", "pca0")
    run.switch(SECOND)
    run.page.select_option(a + ".hover-columns-select", ["leiden", "total_counts"])
    run.change("cell-plot-A", "x", "pca2")

    def extra():
        keys = run.page.evaluate("() => window.PanelManager.getPanel('cell-plot-A').getConfig().hoverInfo.map(h => h.key)")
        assert keys == ["_index", "leiden", "total_counts"], keys
        R.check_hover(run.page, run.data, run.store, "cell-plot-A", ["leiden", "total_counts"])

    run.finish(order, extra=extra)


FOLDER = "**/api/v1/datasets/folder*"
SUB_ROW = "#dsb-table tbody tr.dsb-row[data-kind='folder'][data-path$='sub'] .dsb-name"


def _is_folder(request, name):
    return "/api/v1/datasets/folder" in request.url and urllib.parse.parse_qs(
        urllib.parse.urlparse(request.url).query).get("folder", [""])[0].endswith(name)


def _hold_folder_reads(page):
    """A folder listing asked for from now on is held (never answered) until the test says; returns the switch and the held routes."""
    state, held = {"on": False}, []

    def handler(route):
        if state["on"]:
            held.append(route)
        else:
            route.continue_()
    page.route(FOLDER, handler)
    return state, held


def test_a_folder_listing_the_browser_moved_away_from_is_given_up(session):
    """Into a folder (its listing held), then back to the data directory: the page gives the first request up (it is not
    left to be answered and thrown away)."""
    page, holder, root, data = session
    page.goto(R.make_view_link(root, data / FIRST, {A: START}))
    R.idle(page)
    open_browser(page)
    state, held = _hold_folder_reads(page)
    state["on"] = True
    with page.expect_request(lambda r: _is_folder(r, "sub")):
        page.click(SUB_ROW)
    with page.expect_event("requestfailed", predicate=lambda r: _is_folder(r, "sub"), timeout=10000):
        page.click("#dsb-places [data-place='root']")
    state["on"] = False
    for route in held:
        try:
            route.continue_()
        except Exception:      # noqa: BLE001  the page had given that one up
            pass


def test_a_folder_listing_still_on_its_way_when_the_browser_closes_is_given_up(session):
    page, holder, root, data = session
    page.goto(R.make_view_link(root, data / FIRST, {A: START}))
    R.idle(page)
    open_browser(page)
    state, held = _hold_folder_reads(page)
    state["on"] = True
    with page.expect_request(lambda r: _is_folder(r, "sub")):
        page.click(SUB_ROW)
    with page.expect_event("requestfailed", predicate=lambda r: _is_folder(r, "sub"), timeout=10000):
        page.keyboard.press("Escape")
    page.locator("#dataset-browser").wait_for(state="hidden", timeout=10000)
    state["on"] = False
    for route in held:
        try:
            route.continue_()
        except Exception:      # noqa: BLE001
            pass


def test_a_search_still_on_its_way_when_the_browser_moves_to_another_folder_or_closes_is_given_up(session):
    page, holder, root, data = session
    page.goto(R.make_view_link(root, data / FIRST, {A: START}))
    R.idle(page)
    open_browser(page)
    held = []
    page.route("**/api/v1/datasets/search*", lambda route: held.append(route))
    # moving to another folder: the search of the folder left is given up (the next one, for the new folder, is asked)
    page.click(SUB_ROW)
    R.wait_selector(page, "the folder's store row in the browser", "#dsb-table tbody tr.dsb-row[data-path$='third_small.zarr']")
    with page.expect_request("**/api/v1/datasets/search*"):
        page.fill("#dsb-search", "third")
    with page.expect_event("requestfailed", predicate=lambda r: "/api/v1/datasets/search" in r.url, timeout=10000):
        page.click("#dsb-places [data-place='root']")
    # closing: the one on its way then is given up too
    with page.expect_request("**/api/v1/datasets/search*"):
        page.fill("#dsb-search", "other")
    with page.expect_event("requestfailed", predicate=lambda r: "/api/v1/datasets/search" in r.url, timeout=10000):
        page.keyboard.press("Escape")
    page.locator("#dataset-browser").wait_for(state="hidden", timeout=10000)


#: the page looks idle and a plot still has the picture of before: its camera is pressed there, once for each plot
PRESS_BETWEEN = """(ids) => { const idle = IDLE, of = (id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const seen = (id) => { const gd = of(id); return gd && gd._fullLayout ? gd._fullLayout.xaxis.title.text + gd._fullLayout.yaxis.title.text : null; };
    const before = Object.fromEntries(ids.map((id) => [id, seen(id)])); window.__pressed = {};
    window.__between = setInterval(() => { for (const id of ids) if (!window.__pressed[id] && seen(id) === before[id] && idle()) {
        document.querySelector(`.tile[data-tile-id="${id}"] .modebar-btn[data-title*="png"]`).click();
        window.__pressed[id] = document.querySelector(`.tile[data-tile-id="${id}"] .plot-status`).textContent; } }, 3); }""".replace("IDLE", R.IDLE)


@pytest.mark.parametrize("order", R.ORDERS)
@pytest.mark.parametrize("plots", [1, 3])
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_a_press_after_the_replies_and_before_the_drawing_gives_no_file(server, engine, plots, order):
    """Forced: the press is made by the page. The moment comes about by itself wherever a plot takes longer to draw than its values to come;
    where it is shorter than one look of the page, nothing was pressed, and the page is opened anew."""
    root, data = server
    changes = {1: ((A, "x", "pca0"), (A, "y", "pca1"), (A, "color", "leiden"), (A, "x", "counts")),
               3: ((A, "x", "pca0"), (B, "y", "pca2"), (C, "color", "leiden"), (A, "y", "counts"), (B, "x", "pca1"), (C, "x", "pca0"))}[plots]
    with playwright.sync_playwright() as p:
        browser = getattr(p, engine).launch()
        try:
            for attempt in range(1, 6):
                page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
                files = []
                page.on("download", lambda file: files.append(file))
                run = Run((page, R.Holder(page), root, data), (A, B, C)[:plots])
                for change in changes:
                    run.change(*change)
                run.holder.settle(0)
                page.evaluate(PRESS_BETWEEN, run.ids)
                run.holder.drain(order)
                R.idle(page)
                wait_until_settled(page)
                for pid, want in run.model.items():
                    R.check_plot(page, data, run.store, pid, *want)
                pressed = page.evaluate("() => { clearInterval(window.__between); return window.__pressed; }")
                if pressed:
                    break
                assert not files, "nothing was pressed"
                page.context.close()
            print("PRESSED in the gap at opening", attempt, pressed)
            assert pressed, "the case: a camera was pressed between the replies and the drawing"
            expect_stays(lambda: not files, "a file would come within the two seconds a small image takes", page=page, seconds=2, interval=0.25)
            assert all("Not exported" in said for said in pressed.values()), pressed
            with page.expect_download(timeout=60000):
                page.locator(f'.tile[data-tile-id="{A}"]').hover()
                page.locator(f'.tile[data-tile-id="{A}"] .modebar-btn[data-title*="png"]').click()
        finally:
            browser.close()
