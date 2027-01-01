"""A reload of a tab reopens its view, however soon after its draw, and while a small plot is drawn; a heavy draw is held back.

The page keeps a restore marker in the browser's storage while a draw or restore runs, and for a second after the page goes
quiet (session-manager.js SETTLE_MS). A reload reads a marker that is still standing as "the page ended mid-draw" and holds
the view back. A page that goes while no heavy draw runs takes its marker with it (pagehide); one that goes during a heavy
draw keeps it (test_a_reload_while_it_loads.py), which is what test_crash_restore pins for a page that ended. A step back (Back, Undo) is the exception: it goes
to a view the tab has shown before, so a reload during it opens that view.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.loading_helpers import make_link, start_server

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

A = "cell-plot-A"
FIRST = "fixture_small.zarr"
FAST = "ui:\n  autosave:\n    interval_ms: 300\n"
MARKER = "() => !!localStorage.getItem('annzarro_restoring')"
#: the page is quiet (no draw, no restore, no overlay) and its marker still stands: the settle window
QUIET_WITH_MARKER = """() => { const m = window.sessionManager && window.sessionManager.restoreMarker();
  return !!m && m.hold === 0 && !document.querySelector('.az-wait[data-state=working]') && !!localStorage.getItem('annzarro_restoring')
    && !!document.querySelector('.tile[data-tile-id] .js-plotly-plot'); }"""
OPEN = "() => window.annzarro && window.annzarro.getDataset && window.annzarro.getDataset().status === 'open'"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare, config=FAST)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page_on(server):
    root, data = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            page.set_default_timeout(25000)
            yield page, root, data
        finally:
            browser.close()


def test_a_reload_right_after_the_draw_goes_quiet_reopens_the_view(page_on):
    page, root, data = page_on
    page.goto(make_link(root, data / FIRST, ids=(A,)))
    page.wait_for_function(QUIET_WITH_MARKER)
    page.reload()
    page.wait_for_function(OPEN, timeout=60000)
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot', timeout=60000)
    assert "dataset_path=" in page.evaluate("() => location.href"), "the reload kept the dataset in the address"


def test_a_reload_while_a_small_plot_is_drawn_reopens_the_view(page_on):
    page, root, data = page_on
    holder = R.Holder(page, series_only=True)
    holder.hold()
    page.goto(make_link(root, data / FIRST, ids=(A,)))
    page.wait_for_function(MARKER)      # the first load is under way: its marker stands
    holder.settle(1)
    holder.passing = True
    assert _status_after_reload(page) == "open"
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot', timeout=60000)


# ---- a step back, and the back/forward cache ------------------------------------------------------------------------

B = "cell-plot-B"
IDX = "((history.state || {}).azIdx || 0)"


def _status_after_reload(page):
    """What the reloaded page opened by itself, once its start-up is over."""
    page.evaluate("() => { window.beforeTheReload = true; }")
    page.reload()
    page.wait_for_function("() => !window.beforeTheReload && window.annzarro && window.annzarro.ready", timeout=60000)
    return page.evaluate("async () => { await window.annzarro.ready; return window.annzarro.getDataset().status; }")


def _one_closed(page, root, data):
    """Two plots drawn and B closed: an entry to step back from."""
    page.goto(make_link(root, data / FIRST, ids=(A, B)))
    for pid in (A, B):
        page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .js-plotly-plot', timeout=60000)
    page.wait_for_function("() => !localStorage.getItem('annzarro_restoring') && history.state && history.state.azPage")
    page.click(f'.tile[data-tile-id="{B}"] .tile-close')
    page.wait_for_function(f"() => {IDX} === 1")


def test_a_reload_while_undo_is_applied_opens_the_view_undo_returns_to(page_on):
    """The marker that stands is that of the view being left, whose draw has not finished; it says nothing of the view Undo returns to."""
    page, root, data = page_on
    _one_closed(page, root, data)
    page.evaluate("() => window.sessionManager.beginRestore('test')")      # stands in for the unfinished draw
    page.evaluate("() => history.back()")
    page.wait_for_function(f"() => {IDX} === 0")
    assert _status_after_reload(page) == "open", "the view Undo returned to opens by itself"
    assert page.evaluate("() => [...document.querySelectorAll('.tile[data-tile-id]')].map((t) => t.dataset.tileId).sort()") == [A, B]


def test_a_new_heavy_draw_after_a_step_back_is_held_back_like_any_other(page_on):
    """The marker of a step does not cover the draw begun after it, though it still stands for a second."""
    page, root, data = page_on
    _one_closed(page, root, data)
    # begun in the very tick the step is seen to have ended: inside the settle window whatever the load
    page.evaluate("async () => { window.guard = await import('/static/js/utils/memory-guard-ui.js'); }")
    page.evaluate("() => history.back()")
    page.wait_for_function("""() => { const m = window.sessionManager.restoreMarker();
        if (!m || !m.known || m.hold !== 0) return false;
        window.guard.reserve('test', { kind: 'cell-plot', n: 1e6, large: true, colour: 'none' });      // stands in for a heavy draw
        window.sessionManager.beginRestore('test'); return true; }""", polling=20)
    assert _status_after_reload(page) != "open", "a draw that is no step is held back"


def test_a_page_back_from_the_cache_mid_step_has_its_marker_again(page_on):
    """The browser's events, sent by the test: the page is put in the back/forward cache during a step, returns and goes on drawing."""
    page, root, data = page_on
    _one_closed(page, root, data)
    page.wait_for_function("() => !localStorage.getItem('annzarro_restoring')")
    visit = """() => { const kept = () => JSON.parse(localStorage.getItem('annzarro_restoring'));
        window.dispatchEvent(new PageTransitionEvent('pagehide', { persisted: true })); const away = kept();
        window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })); return [away, kept()]; }"""
    page.evaluate("() => window.sessionManager.beginRestore('history', { known: true })")
    away, back = page.evaluate(visit)
    assert away is None, "a step leaves no marker behind"
    assert back and back["known"], "the page goes on with the step: a tab that ends now is held back"
    # the same visit with nothing running writes none
    page.evaluate("() => window.sessionManager.endRestore()")
    page.wait_for_function("() => { const m = window.sessionManager.restoreMarker(); return !m || m.hold === 0; }")
    assert page.evaluate(visit) == [None, None]
