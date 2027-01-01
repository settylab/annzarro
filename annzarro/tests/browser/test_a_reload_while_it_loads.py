"""A page that is reloaded while it reads or draws opens its view again; after a heavy draw, which can have frozen the page, it is held back.

The restore marker says that a page restores or draws. A tab that ends leaves it (test_tab_killed.py: the renderer is really killed). A page that
is left takes it with it, unless what it draws is heavy by the memory guard's own measure (memory-guard.js isHeavyDraw: every large plot, and
draws that together need a twentieth of the browser's memory): that reload may be the user's way out of a frozen page. The welcome screen then
says that the page was left, not that the tab ended.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import re

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.killed_tab import A, DRAWING, ENDS, FIRST, OTHER, KilledTab, ctx, drawing, drawn, held_back, link_to, server  # noqa: F401 (fixtures)
from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_a_tables_cells_after_a_file_written_anew import _lower
from annzarro.tests.browser.test_condition_names import DATA, served  # noqa: F401 (a fixture)
from annzarro.tests.browser.test_gene_score_plots import SIG, _set_subset, _sig, _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import start_open_dataset, wait_for_open

AXIS = "**/data/obsm/**"
FOUR = (A, "cell-plot-B", "cell-plot-C", "cell-plot-D")
#: the page's start is over. The question has an end of its own (a call into the page has none): a start that hangs is a row that falls
STARTED = """async () => !window.beforeTheReload && !!window.annzarro?.ready
  && Promise.race([window.annzarro.ready.then(() => true), new Promise((r) => setTimeout(r, 1000, false))])"""
STANDS = """() => ({ status: window.annzarro.getDataset().status, url: location.href, tiles: [...document.querySelectorAll('.tile[data-tile-id]')].map((t) => t.dataset.tileId).sort() })"""
#: so many draws are in flight, and the restore marker stands
IN_FLIGHT = "async (n) => (await import('/static/js/utils/memory-guard-ui.js')).drawsInFlight() === n && !!localStorage.getItem('annzarro_restoring')"
WORDS = "Did not finish loading: the page was left or reloaded while a large plot was being drawn."


def _reload(page):
    """A reload by the browser, what the page opened by itself. The reads are free once the page before has gone: it would draw to the end."""
    page.evaluate("() => { sessionStorage.removeItem('test-hold'); window.beforeTheReload = true; }")
    page.lets_go = True
    page.reload(wait_until="commit")
    page.unroute(AXIS)
    until(page, STARTED, timeout=60)
    return page.evaluate(STANDS)


def _held(page):
    """The reads of an embedding do not end: whatever draws one goes on being drawn. Those of the page after the reload are not held."""
    held, page.lets_go = [], False
    page.route(AXIS, lambda route: route.continue_() if page.lets_go else held.append(route))
    return held


#: `sessionStorage['test-hold'] = 'plots'`: a plot's read does not end in the page itself, so the browser cannot end it either as the page goes (an init
#: script). A read that the reload ends is a draw given up before the page goes, and of a large plot one that counts as out of memory (plot-make.js).
HOLD_PLOTS = """(() => { const real = window.fetch.bind(window);
  window.fetch = (...a) => (sessionStorage.getItem('test-hold') === 'plots' && String((a[0] && a[0].url) || a[0]).includes('/data/obsm/') ? new Promise(() => {}) : real(...a)); })()"""


def _busy(ctx, server, ids):  # noqa: F811
    """A page that goes while its plots are being drawn: nothing ends a draw before."""
    page = ctx.new_page()
    page.add_init_script(HOLD_PLOTS)
    page.goto(server[0] + "/static/css/styles.css")
    page.evaluate("() => sessionStorage.setItem('test-hold', 'plots')")
    page.goto(link_to(server, FIRST, ids))
    until(page, IN_FLIGHT, len(ids))
    return page


def _drawing(ctx, server, ids):  # noqa: F811
    """A page whose dataset is open, and whose plots are being drawn."""
    page = ctx.new_page()
    _held(page)
    page.goto(link_to(server, FIRST, ids))
    until(page, IN_FLIGHT, len(ids))
    return page


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    """The same data, where every plot of its cells is a large plot."""
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare, config="ui:\n  autosave:\n    interval_ms: 300\n  defaults:\n    large_plot_points: 50\n")
    yield root, data
    proc.terminate()
    proc.wait(10)


def _is_back(page, tiles):
    got = _reload(page)
    assert got["status"] == "open" and got["tiles"] == sorted(tiles), got
    for pid in tiles:
        page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .js-plotly-plot .main-svg')


@pytest.mark.parametrize("what", ["the link, before its cells are read", "the link's plot", "other cells", "a Refresh"])
def test_the_view_comes_back(ctx, server, what):  # noqa: F811
    """Twice, for the second reload meets a page that was restored."""
    if what.startswith("the link,"):
        page = drawing(ctx, server)
    elif what.startswith("the link"):
        page = _drawing(ctx, server, (A,))
    else:
        page = drawn(ctx, server)
        _held(page)
        if what == "a Refresh":
            page.click("#refresh-dataset")
        else:
            _set_subset(page, True, 120)
        until(page, IN_FLIGHT, 1)
    _is_back(page, [A])
    if what == "other cells":
        assert page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getCells().length") == 120
    page.wait_for_function("() => /#view=/.test(location.hash)")
    held = _held(page)
    page.click("#refresh-dataset")
    _wait(page, lambda: bool(held), "the case: the plot is being drawn again")
    until(page, IN_FLIGHT, 1)
    _is_back(page, [A])


@pytest.mark.parametrize("reloaded", [False, True], ids=["killed", "reloaded, then killed"])
def test_a_link_whose_view_kills_the_tab_is_never_opened_by_itself_after_that(ctx, server, reloaded):  # noqa: F811
    """After each death it is held back, also where a reload before had opened it again; only the user opens it."""
    page = drawing(ctx, server)
    if reloaded:
        page.reload()
        page.wait_for_function(DRAWING)
    for _ in range(2):
        tab = KilledTab(page)
        held_back(tab.reload())
        held_back(tab.reload())
        page = drawing(ctx, server)                   # the user opens the link once more, and it kills the tab again


@pytest.mark.parametrize("minutes", [0, 10], ids=["just begun", "begun ten minutes ago"])
def test_a_large_plot_being_drawn_is_held_back_and_the_words_are_true(ctx, large, minutes):
    page = _busy(ctx, large, (A,))
    page.evaluate("(ms) => { const real = Date.now; Date.now = () => real() + ms; }", minutes * 60000)      # longer than a turn lasts (draw-turns.js)
    held_back(_reload(page))
    until(page, "(t) => document.body.innerText.includes(t)", WORDS)
    assert "the tab ended" not in page.inner_text("body")
    held_back(_reload(page))


@pytest.mark.parametrize("reloaded", [False, True], ids=["killed", "reloaded, then killed"])
def test_a_tab_that_ends_while_a_large_plot_is_read_is_held_back(ctx, large, reloaded):
    """A reload opens a view whose large plot was only being read. A tab that ended is another case, also where such a reload came before."""
    if reloaded:
        page = drawn(ctx, large)
        page.wait_for_function("() => /#view=/.test(location.hash)")
        page.add_init_script(HOLD_PLOTS)
        held = _held(page)
        page.click("#refresh-dataset")
        _wait(page, lambda: bool(held), "the case: the large plot is being read")
        page.evaluate("() => sessionStorage.setItem('test-hold', 'plots')")
        page.reload(wait_until="commit")
        page.unroute(AXIS)
        # (not STARTED: a view that opens is ready once its plot is drawn, and here it is held)
        until(page, "(t) => window.annzarro?.getDataset?.().status === 'open' || document.body.innerText.includes(t)", WORDS, timeout=60)
        opened = page.evaluate(STANDS)["status"] == "open"
        print("RELOADED AS THE READ BEGINS: the view is", "opened again" if opened else "offered")
        if not opened:            # now and then in WebKit: the user opens it
            page.locator(".sessions-list .last-session .load-actions[data-status='ready']").first.wait_for()
            page.locator(".sessions-list .last-session .session-load").first.click()
            until(page, "() => window.annzarro.getDataset().status === 'open'")
        until(page, IN_FLIGHT, 1)
    else:
        page = _busy(ctx, large, (A,))
    tab = KilledTab(page)
    held_back(tab.reload())
    held_back(tab.reload())


def test_a_view_that_ends_the_tab_is_not_opened_again_where_the_browser_forgot_the_tabs_entry(ctx, large):
    """A browser may reload a tab with the history entry as it was before the page's last write (seen in Chromium and WebKit). The view the page
    before had saved is drawn again, and ends the tab: no later reload opens it by itself."""
    page = drawn(ctx, large)
    page.wait_for_function("() => /#view=/.test(location.hash)")
    saved = "() => Object.keys(localStorage).some((k) => k.startsWith('annzarro_autosave:') && JSON.parse(localStorage.getItem(k)).page === history.state.azPage)"
    page.wait_for_function(saved)
    page.add_init_script("window.enteredWith = history.state && history.state.azPage;")
    page.add_init_script(HOLD_PLOTS)
    page.evaluate("""() => { sessionStorage.setItem('test-hold', 'plots');
        setTimeout(() => { History.prototype.replaceState.call(history, null, '', location.href); location.reload(); }, 0); }""")
    page.wait_for_function("() => window.enteredWith === null")      # the page after the reload, and its entry has lost its state
    until(page, IN_FLIGHT, 1)
    page.evaluate("() => sessionStorage.removeItem('test-hold')")
    page.evaluate(ENDS)
    for _ in range(3):
        held_back(_reload(page))


def test_back_to_a_view_that_was_held_back_opens_it_and_a_tab_that_ends_by_it_is_held_back_again(ctx, large):
    """The view that ended the tab is held back, the user opens another dataset from the start page, and presses Back: their own press opens the view.
    The tab ends by it once more: no reload opens it by itself."""
    page = _busy(ctx, large, (A,))
    held_back(_reload(page))
    start_open_dataset(page, str(large[1] / OTHER))
    wait_for_open(page)
    until(page, "(name) => (history.state || {}).azIdx === 1 && location.search.includes(name)", OTHER)
    page.evaluate("() => { sessionStorage.setItem('test-hold', 'plots'); history.back(); }")
    until(page, IN_FLIGHT, 1, timeout=60)
    assert page.evaluate(STANDS)["tiles"] == [A] and page.evaluate("() => history.state?.azIdx ?? 0") == 0, "Back opens the view that was held back"
    page.evaluate("() => sessionStorage.removeItem('test-hold')")
    page.evaluate(ENDS)
    for _ in range(2):
        held_back(_reload(page))


def test_a_reload_that_the_server_answers_late_says_nothing_of_memory(ctx, large):
    """The browser ends the reads of a large plot as the reload begins, and the page lives on until the answer: nothing ran out of memory. The view is
    opened again, or offered as one that was left."""
    page = _drawing(ctx, large, (A,))
    beside = ctx.new_page()
    beside.goto(large[0] + "/static/css/styles.css")
    late = []

    def answer(route):
        if route.request.is_navigation_request() and not late:
            late.append(route)       # answered once the page that goes has written what it makes of its read: that a plot failed, or that nothing is being drawn
            if ctx.browser.browser_type.name != "chromium":       # which ends no read before the page goes: it has nothing to write
                beside.wait_for_function("() => { const m = JSON.parse(localStorage.getItem('annzarro_restoring')); return !m || !!m.failed; }")
        route.continue_()
    page.route(re.compile(r"[?]dataset_path="), answer)
    got = _reload(page)
    assert late, "the case: the reload is answered late"
    opened = got["status"] == "open"
    print("ANSWERED LATE: the view is", "opened again" if opened else "offered")
    if opened:
        page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot .main-svg')
    else:
        until(page, "(t) => document.body.innerText.includes(t)", WORDS)
    assert "memory" not in page.inner_text("body")
    if opened:
        until(page, IN_FLIGHT.replace("=== n && !!", "=== n && !"), 0)
        _is_back(page, [A])
    else:
        held_back(_reload(page))


def test_a_large_plot_whose_read_dies_on_a_page_that_stayed_still_says_memory(ctx, large):
    """The page began to go and the user stayed (a download, a dialog refused); what is read after that is judged as ever."""
    page = ctx.new_page()
    page.goto(link_to(large, FIRST, (A,)))
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot .main-svg')
    until(page, IN_FLIGHT.replace("=== n && !!", "=== n && !"), 0)
    page.evaluate("() => { window.dispatchEvent(new Event('beforeunload', { cancelable: true })); }")
    page.route(AXIS, lambda route: route.abort())
    page.click("#refresh-dataset")
    until(page, "(id) => /memory/.test(document.querySelector(`.tile[data-tile-id=\"${id}\"]`).innerText)", A)
    until(page, "() => !!(JSON.parse(localStorage.getItem('annzarro_restoring')) || {}).failed")


@pytest.mark.parametrize("ids", [FOUR, FOUR[:1]], ids=["four together", "one alone"])
def test_small_plots_that_are_heavy_together_are_held_back(ctx, server, ids):  # noqa: F811
    """A browser with so little memory that one of these plots is light, and four at once are not."""
    page = _busy(ctx, server, ids)
    alone = page.evaluate("""async () => { const { Config } = await import('/static/js/config.js'), g = await import('/static/js/utils/memory-guard-ui.js'), m = await import('/static/js/utils/memory-guard.js');
        const most = Math.max(...[...g.ledger._drawing.values()].map((e) => e.peak.heap));
        Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), total_gb: 1e6, heap_gb: 2.5 * most / m.HEAVY_SHARE / (m.GB * m.HEAP_USABLE_SHARE) };
        document.dispatchEvent(new CustomEvent(g.MEMORY_EVENT));
        return g.turnsInUse(); }""")
    assert alone == 0, "the case: no one of them is heavy by itself"
    if len(ids) == 1:
        return _is_back(page, ids)
    held_back(_reload(page))


def test_a_page_back_from_the_browsers_cache_that_goes_on_drawing_has_its_marker_again(ctx, server):  # noqa: F811
    """The browser's own events, sent by the test. A tab that ends after that is held back."""
    page = _drawing(ctx, server, (A,))
    away, back = page.evaluate("""() => { const kept = () => JSON.parse(localStorage.getItem('annzarro_restoring'));
        window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true })); const away = kept();
        window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })); return [away, kept()]; }""")
    assert away is None and back and "left" not in back, (away, back)


def _with_a_place(page, n):
    """How many of the n cells shown have a pseudotime: the others are not drawn."""
    until(page, "async (n) => (await import('/static/js/data-manager.js')).DataManager.getSubset()?.n === n", n)
    values = page.evaluate("async () => (await (await import('/static/js/data-manager.js')).DataManager.loadObs({ columns: ['pseudotime'] })).data.pseudotime.filter((v) => v !== null && v === v).length")
    assert 0 < values <= n
    return values


@pytest.mark.parametrize("above", [None, 300], ids=["small plots", "large plots"])
def test_a_plot_that_waits_to_be_seen_holds_no_view_back(ctx, served, above):  # noqa: F811
    """A score is computed for a plot in the window: with other cells, a plot below it keeps its picture and waits, for as long as nobody scrolls there."""
    page = ctx.new_page()
    if above:
        _lower(page, large_plot_points=above)
    page.set_viewport_size({"width": 900, "height": 620})
    page.add_init_script("""document.addEventListener('DOMContentLoaded', () => { document.head.appendChild(document.createElement('style')).textContent =
        '.tile { flex: 0 0 100% !important; width: 100% !important; max-width: 100% !important; grid-column: 1 / -1 !important; margin-bottom: 1600px !important; }'; });
        const own = Element.prototype.scrollIntoView; window.__show = (el) => own.call(el, { block: 'center', inline: 'center', behavior: 'instant' }); Element.prototype.scrollIntoView = () => {};""")
    P, Q = "cell-plot-P", "cell-plot-Q"
    see = lambda pid: until(page, """(q) => { const at = (id) => { const r = document.querySelector(`.tile[data-tile-id="${id}"]`).getBoundingClientRect(); return r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight; };
        window.__show(document.querySelector(`.tile[data-tile-id="${q}"]`)); return at(q) && !at(q === 'cell-plot-P' ? 'cell-plot-Q' : 'cell-plot-P'); }""", pid)      # noqa: E731
    drawn_ = "async (q) => { const gd = document.querySelector(`.tile[data-tile-id=\"${q}\"] .js-plotly-plot`); return !!gd && !!gd.querySelector('.main-svg') && !(await import('/static/js/utils/load-scope.js')).notFinal(gd); }"
    axes = {"z": None, "x": {"type": "obs", "key": "pseudotime", "column": ""}, "y": {"type": "obs", "key": "depth", "column": ""}}
    plots = {P: {"type": "none", "key": "", "column": ""}, Q: {"type": "gene-score", "key": SIG, "column": "mean"}}
    front, enc = _url(served, list(plots), {**{pid: {"id": pid, "title": pid, **axes, "color": color} for pid, color in plots.items()}, SIG: _sig(tuple(DATA.var_names[:2]))}).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["hierarchy"] = [{"type": "tile", "id": pid, "controlsVisible": True} for pid in plots]      # one below the other
    page.goto(front + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    page.wait_for_selector(f'.tile[data-tile-id="{Q}"]', state="attached")
    for n in (400, 500):
        see(Q)
        until(page, drawn_, Q)
        see(P)
        until(page, drawn_, P)
        _set_subset(page, True, n)
        until(page, "async () => (await import('/static/js/utils/memory-guard-ui.js')).drawsInFlight() === 1 && !!window.sessionManager.restoreMarker()")
        due = _with_a_place(page, n)
        until(page, "([q, n]) => (document.querySelector(`.tile[data-tile-id=\"${q}\"] .js-plotly-plot`)?.data || []).filter((t) => !/Focused/.test(t.name || '')).reduce((sum, t) => sum + (t.x || []).length, 0) === n", [P, due])
        page.wait_for_function("() => /#view=/.test(location.hash)")
        got = _reload(page)
        assert got["status"] == "open" and got["tiles"] == [P, Q], got
