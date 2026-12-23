"""The view history steps a long change back while it loads (0.8.4 undo design, tests 1 to 4 of A8.2).

Every long change (Open link, a dataset chosen, a panel set, new cells) writes its history entry when it starts,
so a step back during its load returns to the view before it, aborts the load, and never says that the change
happened. Redo opens the view the change was going to show. Nothing is disabled or held back meanwhile.

Browser Back is the step here (`page.go_back()`); the buttons and keys of the view history are tested with them.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os
import urllib.parse

import pytest

from annzarro.tests.browser.loading_helpers import OPEN_TILES, make_link, note_panels, start_server, view_shown
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_for_open

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

AZ_IDX = "() => (history.state && history.state.azIdx) || 0"
IDS = ("cell-plot-A", "gene-plot-B", "cell-table-C")
PANEL_READS = ("/data/obs", "/data/obsm", "/data/X")
TILE_COUNT = "(n) => document.querySelectorAll('.tile-container .tile[data-tile-id]').length === n"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


# every change of the Undo button's aria-disabled from now on (and its state now) is noted: it must never be "true"
WATCH_UNDO = """() => { const b = document.getElementById('view-undo'); window.__undoDimmed = b.getAttribute('aria-disabled') === 'true';
    new MutationObserver(() => { if (b.getAttribute('aria-disabled') === 'true') window.__undoDimmed = true; })
        .observe(b, { attributes: true, attributeFilter: ['aria-disabled'] }); }"""


class Park:
    """Parks the data requests `match(url)` says yes to until `release()`, and lists them. The page's own aborts end a parked request."""

    def __init__(self, page, match):
        self.page, self.match, self.parked, self.seen = page, match, [], []
        page.route("**/api/v1/**", self._handler)

    def _handler(self, route):
        url = urllib.parse.unquote(route.request.url)
        if self.match(url):
            self.seen.append(url)
            self.parked.append(route)
        else:
            route.continue_()

    def release(self):
        self.match = lambda url: False
        for route in self.parked:
            try:
                route.continue_()
            except Exception:       # the page aborted it meanwhile
                pass
        self.parked = []


def other_reads(url):
    """A panel read of the other dataset (the requests that open a dataset, and the probes of a link, are let through)."""
    return "other_small" in url and any(k in url for k in PANEL_READS)


def _session(root, store, ids=IDS):
    pw = playwright.sync_playwright().start()
    browser = pw.chromium.launch()
    try:
        page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(make_link(root, store, ids))
        wait_for_open(page)
        page.wait_for_function("() => document.querySelectorAll('.js-plotly-plot').length >= 2", timeout=90_000)
        # the address follows the view (the first write turns the link's own payload into the page's)
        page.wait_for_function("() => location.hash.startsWith('#view=z1.')", timeout=30_000)
        # a first step to undo, so that Undo is live before the change under test starts (A11: it is never dimmed for a load)
        page.locator(".tile[data-tile-id='cell-plot-A'] .tile-toggle-controls").first.click()
        page.wait_for_function("() => ((history.state && history.state.azIdx) || 0) >= 1 && document.getElementById('view-undo').getAttribute('aria-disabled') === 'false'", timeout=30_000)
    except BaseException:       # the caller has nothing to close yet, and a Playwright left running breaks every later browser test of the worker
        browser.close()
        pw.stop()
        raise
    return pw, browser, page, errors


def _paste_link(page, text):
    page.click("#btn-open-link")
    page.wait_for_selector("#open-link-field", state="visible", timeout=10_000)
    page.fill("#open-link-field", text)
    page.wait_for_function("() => !document.getElementById('open-link-open').disabled", timeout=60_000)


def _titles(page):
    return page.evaluate("() => [...document.querySelectorAll('.notification .notification-title')].map(e => e.textContent.trim())")


def _step_back_during_load(page, errors, park, trigger, back_view, forward_view):
    """`trigger` starts the change and its panel reads are parked. Back returns to the view before it; no request for the other dataset
    starts after the step; no notice says the change happened; Forward opens the view the change was going to show."""
    page.evaluate(WATCH_UNDO)
    with page.expect_request(lambda r: park.match(urllib.parse.unquote(r.url)), timeout=60_000):
        trigger()
    entry = page.evaluate(AZ_IDX)
    assert entry >= 1, "the change has its entry from the start of its load"
    said = _titles(page).count("Link opened")      # a view that finished building before the step may say so; the step adds no word
    note_panels(page)
    page.go_back()
    page.wait_for_function("() => /fixture_small/.test(document.getElementById('dataset-button').textContent)", timeout=60_000)
    assert page.evaluate(AZ_IDX) == entry - 1
    started = len(park.seen)
    back_view()
    expect_stays(lambda: len(park.seen) == started, "a request for the superseded dataset must not start after the step", page=page, seconds=2.5)
    park.release()
    expect_stays(lambda: _titles(page).count("Link opened") == said, "the superseded change must not say that it happened", page=page, seconds=1.5)
    page.go_forward()
    page.wait_for_function("() => /other_small/.test(document.getElementById('dataset-button').textContent)", timeout=90_000)
    forward_view()
    assert page.evaluate("() => window.__undoDimmed") is False, "Undo was dimmed at some time between the click that started the load and its end"
    assert errors == [], errors


def _three_tiles_again(page):
    view_shown(page, IDS)


def test_back_during_an_open_link_returns_the_earlier_view_and_forward_opens_the_link(server):
    root, data = server
    pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
    try:
        _paste_link(page, make_link(root, data / "other_small.zarr", ids=("cell-plot-A",)))
        park = Park(page, other_reads)

        def forward_view():
            page.wait_for_function(TILE_COUNT, arg=1, timeout=60_000)
            assert page.evaluate(OPEN_TILES) == ["cell-plot-A"]
        _step_back_during_load(page, errors, park, lambda: page.click("#open-link-open"),
                               lambda: _three_tiles_again(page), forward_view)
    finally:
        page.unroute_all(behavior="ignoreErrors")
        browser.close()
        pw.stop()


def test_back_during_a_dataset_switch_returns_the_earlier_view_and_forward_opens_the_dataset(server):
    root, data = server
    pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
    try:
        park = Park(page, other_reads)
        _step_back_during_load(page, errors, park,
                               lambda: page.evaluate("(p) => { window.annzarro.openDataset(p); }", str(data / "other_small.zarr")),
                               lambda: _three_tiles_again(page),
                               lambda: page.wait_for_function("() => window.annzarro.getDataset().status === 'open'", timeout=90_000))
    finally:
        page.unroute_all(behavior="ignoreErrors")
        browser.close()
        pw.stop()


def test_back_during_a_panel_set_load_returns_the_earlier_view_and_forward_loads_the_set(server):
    root, data = server
    pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
    try:
        plot = {"id": "cell-plot-1", "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}
        panel_set = {"name": "pasted", "dataset": "other_small.zarr", "datasetName": "other_small.zarr", "timestamp": 1,
                     "panelConfigs": {"cell-plot-1": {"id": "cell-plot-1", "type": "cell-plot", "title": "P", "config": plot}}}
        _paste_link(page, json.dumps(panel_set))
        page.click("#open-link-open")
        page.wait_for_selector("#upload-card .session-load", state="visible", timeout=30_000)
        park = Park(page, other_reads)

        def forward_view():
            page.wait_for_function(TILE_COUNT, arg=1, timeout=60_000)
        _step_back_during_load(page, errors, park, lambda: page.locator("#upload-card .session-load").click(),
                               lambda: _three_tiles_again(page), forward_view)
    finally:
        page.unroute_all(behavior="ignoreErrors")
        browser.close()
        pw.stop()


def test_back_during_a_subset_apply_returns_the_earlier_cells(server):
    root, data = server
    pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
    try:
        total = page.evaluate("() => document.getElementById('cell-count').textContent")
        before = page.evaluate(AZ_IDX)
        page.click("#subset-button")
        page.wait_for_selector("#subset-apply", state="visible", timeout=10_000)
        if not page.is_checked("#subset-enabled"):
            page.check("#subset-enabled")
        if page.is_checked("#subset-n-all"):
            page.uncheck("#subset-n-all")
        page.fill("#subset-n", "50")
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled", timeout=15_000)
        park = Park(page, lambda url: any(k in url for k in PANEL_READS + ("/data/cells",)))
        page.click("#subset-apply")
        page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) > n", arg=before, timeout=60_000)
        page.go_back()
        park.release()
        page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) === n", arg=before, timeout=60_000)
        page.wait_for_function("(t) => document.getElementById('cell-count').textContent === t", arg=total, timeout=60_000)
        page.wait_for_function(TILE_COUNT, arg=3, timeout=60_000)
        expect_stays(lambda: page.evaluate("() => document.getElementById('cell-count').textContent") == total,
                     "the cells of the step back stay: the aborted apply must not draw its cells", page=page, seconds=2)
        assert sorted(page.evaluate(OPEN_TILES)) == sorted(IDS)
        page.go_forward()
        page.wait_for_function("() => /^50\\b/.test(document.getElementById('cell-count').textContent.trim())", timeout=60_000)
        assert errors == [], errors
    finally:
        page.unroute_all(behavior="ignoreErrors")
        browser.close()
        pw.stop()


def test_back_while_the_panels_of_a_link_to_the_open_dataset_draw_returns_the_earlier_view(server):
    root, data = server
    pw, browser, page, errors = _session(root, data / "fixture_small.zarr")
    try:
        before = page.evaluate(AZ_IDX)
        _paste_link(page, make_link(root, data / "fixture_small.zarr", ids=("cell-plot-A", "gene-plot-B")))
        park = Park(page, lambda url: any(k in url for k in PANEL_READS))
        page.click("#open-link-open")
        page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) > n", arg=before, timeout=60_000)
        page.go_back()
        park.release()
        page.wait_for_function("(n) => ((history.state && history.state.azIdx) || 0) === n", arg=before, timeout=60_000)
        _three_tiles_again(page)
        expect_stays(lambda: sorted(page.evaluate(OPEN_TILES)) == sorted(IDS), "the link's panels must not come back after Back",
                     page=page, seconds=2.5)
        assert page.evaluate(AZ_IDX) == before
        assert errors == [], errors
    finally:
        page.unroute_all(behavior="ignoreErrors")
        browser.close()
        pw.stop()


def test_a_dataset_opened_from_the_welcome_screen_is_the_first_entry_of_the_tab(server):
    root, data = server
    pw = playwright.sync_playwright().start()
    browser = pw.chromium.launch()
    try:
        page = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(root + "/")
        page.wait_for_function("() => window.annzarro && window.annzarro.getDataset", timeout=60_000)
        page.evaluate("() => window.annzarro.ready")
        entries = page.evaluate("() => history.length")
        page.evaluate("(p) => { window.annzarro.openDataset(p); }", str(data / "fixture_small.zarr"))
        wait_for_open(page)
        page.wait_for_function("() => location.search.includes('dataset_path=')", timeout=30_000)
        expect_stays(lambda: page.evaluate("() => history.length") == entries and page.evaluate(AZ_IDX) == 0,
                     "the first view of a tab is one entry: no entry follows the open", page=page, seconds=1.5)
        assert errors == [], errors
    finally:
        browser.close()
        pw.stop()
