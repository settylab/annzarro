"""Six plots open, then a dataset switch: no panel is refused with "too many WebGL canvases".

A redraw releases a plot's old WebGL context before it makes the new one, so the ledger must not charge a panel
mid-redraw for both (static/js/utils/memory-guard.js Ledger.totals). Six plots hold about six contexts, far under 16.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_export_window_free import DRAWN, PANELS, _link  # noqa: E402
from annzarro.tests.browser.test_legend_columns import server  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_url_history import DATA_DIR  # noqa: E402

REFUSED = "() => document.body.innerText.includes('too many WebGL canvases')"


def test_a_dataset_switch_with_six_plots_refuses_none(server):
    root, store = server
    other = os.path.join(DATA_DIR, "fixture_small_v3.zarr")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(_link(root, store))
            until(page, DRAWN, list(PANELS), timeout=120)
            page.evaluate("(p) => window.annzarro.openDataset(p)", other)
            page.wait_for_function("() => location.search.includes('fixture_small_v3')", timeout=60000)
            # settled: every plot drawn again, or shown as not drawn for some reason; none for the WebGL count
            page.wait_for_function(
                "() => { const s = JSON.parse(window.annzarroPlotState()); return s.pending === 0 && !s.loading; }", timeout=120000)
            assert not page.evaluate(REFUSED), "a plot was refused for WebGL canvases"
            assert page.evaluate("() => document.querySelectorAll('.js-plotly-plot').length") == len(PANELS)
        finally:
            browser.close()
