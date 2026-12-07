"""The entries of the view history carry the name of the step that made them (0.8.4 undo design, A2 and A3, test 5).

A change names itself in `history.state.azDid` and in the Navigation API's state of the same entry, which can be read for an
entry ahead as well (Undo and Redo say what they do from it); both survive a reload of the page.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

IDS = ("cell-plot-A", "gene-plot-B", "cell-table-C")
DID = "() => (history.state && history.state.azDid) || null"
AZ_IDX = "() => (history.state && history.state.azIdx) || 0"
NAV_DIDS = "() => navigation.entries().map(e => ((e.getState() || {}).azDid) || null)"
NAV_AT = "() => navigation.currentEntry.index"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


def test_a_closed_panel_names_its_entry_and_the_name_is_read_ahead_and_after_a_reload(server):
    root, data = server
    pw = playwright.sync_playwright().start()
    browser = pw.chromium.launch()
    try:
        page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(make_link(root, data / "fixture_small.zarr", IDS))
        wait_for_open(page)
        page.wait_for_function("() => document.querySelectorAll('.js-plotly-plot').length >= 2", timeout=90_000)
        page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30_000)
        assert page.evaluate(DID) is None, "the first entry of a tab is nobody's step"
        page.locator(".tile[data-tile-id='cell-plot-A'] .tile-close").first.click()
        page.wait_for_function("() => (history.state && history.state.azIdx) >= 1", timeout=30_000)
        assert page.evaluate(DID) == "close Cell Plot A"
        # the same name is the Navigation API's state of the entry on screen
        assert page.evaluate(NAV_DIDS)[page.evaluate(NAV_AT)] == "close Cell Plot A"
        # after Back the entry ahead is still readable
        page.go_back()
        page.wait_for_function("() => ((history.state && history.state.azIdx) || 0) === 0", timeout=30_000)
        at = page.evaluate(NAV_AT)
        assert page.evaluate(NAV_DIDS)[at + 1] == "close Cell Plot A"
        # and after a reload of the page the entries are the same document: the name is still there
        page.reload()
        page.wait_for_function("() => window.annzarro && window.annzarro.getDataset", timeout=90_000)
        page.evaluate("() => window.annzarro.ready")      # the page has started: its own writes of the entry are done
        at = page.evaluate(NAV_AT)
        entries = page.evaluate("() => navigation.entries().map(e => e.sameDocument)")
        assert entries[at + 1] is True, entries
        assert page.evaluate(NAV_DIDS)[at + 1] == "close Cell Plot A"
        assert errors == [], errors
    finally:
        browser.close()
        pw.stop()
