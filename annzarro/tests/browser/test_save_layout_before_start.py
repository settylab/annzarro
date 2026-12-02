"""``PanelManager`` is on ``window`` before the page has a tile container (main.js sets it, then waits for the policy and
the config, then calls ``PanelManager.init``). In that window ``PanelManager.isReady()`` is false and ``saveLayout()`` fails
loudly with a clear error: an empty layout there could be saved over a real one. A poller waits for ``isReady()`` first.

The policy request is held, so the page stays in that window until the test lets it go. Needs Playwright with Chromium;
skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import served, page, _url  # noqa: E402,F401
from annzarro.tests.browser.test_cell_gene_plot_options import _configs, CP, _drawn  # noqa: E402

POLICY = "**/api/v1/policy/effective*"


def test_save_layout_before_the_page_has_started_fails_clearly_and_then_gives_the_real_layout(page, served):
    held = []
    page.route(POLICY, lambda route: held.append(route))          # the page waits here, after PanelManager is on window
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    configs, pid = _configs("cell-plot", styleDefault=True)
    page.goto(_url(served, [pid], configs), wait_until="commit")
    page.wait_for_function("() => !!window.PanelManager")
    assert page.evaluate("() => !document.querySelector('.tile-container .tile')"), "the page had already started"
    assert page.evaluate("() => PanelManager.isReady()") is False
    refused = page.evaluate("""() => { try { PanelManager.saveLayout(); return null; } catch (e) { return e.message; } }""")
    assert refused and "PanelManager is not started" in refused
    held[0].continue_()
    for route in held[1:]:
        route.continue_()
    page.wait_for_function("() => PanelManager.isReady()")
    _drawn(page, pid)
    later = page.evaluate("() => PanelManager.saveLayout()")
    assert pid in later["panelConfigs"] and later["hierarchy"]
    assert not errors, errors
