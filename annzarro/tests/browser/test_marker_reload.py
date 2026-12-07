"""A reload of a tab that finished drawing reopens its view, however soon after; a reload mid-draw still holds back (0.8.4).

The page keeps a restore marker in the browser's storage while a draw or restore runs, and for a second after the page goes
quiet (session-manager.js SETTLE_MS). A reload reads a marker that is still standing as "the page ended mid-draw" and holds
the view back. A page that goes while nothing is in flight now takes its marker with it (pagehide); one that goes during a
draw keeps it, which is what test_crash_restore pins for a page that ended.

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
  return !!m && m.hold === 0 && !document.querySelector('.loading-overlay, .spinner-border') && !!localStorage.getItem('annzarro_restoring')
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


def test_a_reload_while_a_draw_is_in_flight_holds_the_view_back(page_on):
    page, root, data = page_on
    holder = R.Holder(page, series_only=True)
    holder.hold()
    page.goto(make_link(root, data / FIRST, ids=(A,)))
    page.wait_for_function(MARKER)      # the first load is under way: its marker stands
    holder.settle(1)
    page.reload()
    page.wait_for_function("() => document.readyState === 'complete' && !location.search.includes('dataset_path=')")
    assert page.evaluate("() => window.annzarro.getDataset().status") != "open", "a view that did not finish is not drawn by itself"
    holder.drain()
