"""``PanelManager`` is on ``window`` before the page has a tile container (main.js sets it, then waits for the policy and
the config, then calls ``PanelManager.init``). Anything that polls for it, a test or a script on a slow machine, must find a
layout that is empty rather than an error: ``saveLayout()`` before the page has started answers with no panels.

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


def test_save_layout_before_the_page_has_started_is_an_empty_layout_and_then_the_real_one(page, served):
    held = []
    page.route(POLICY, lambda route: held.append(route))          # the page waits here, after PanelManager is on window
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    configs, pid = _configs("cell-plot", styleDefault=True)
    page.goto(_url(served, [pid], configs), wait_until="commit")
    page.wait_for_function("() => !!window.PanelManager")
    assert page.evaluate("() => !document.querySelector('.tile-container .tile')"), "the page had already started"
    early = page.evaluate("() => PanelManager.saveLayout()")
    assert early["hierarchy"] == [] and early["panelConfigs"] == {} and early["controlState"] == {}
    assert early["v"]
    held[0].continue_()
    for route in held[1:]:
        route.continue_()
    _drawn(page, pid)
    later = page.evaluate("() => PanelManager.saveLayout()")
    assert pid in later["panelConfigs"] and later["hierarchy"]
    assert not errors, errors
