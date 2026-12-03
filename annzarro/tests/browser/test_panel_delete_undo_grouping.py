"""A closed grouping that a plot is coloured by, deleted from the opener and taken back with Undo (0.8.3, slice X1): while it is gone the
plot says so, and after Undo it is coloured by the grouping again with no reload, since the grouping comes back under its own id.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_group_plots import (  # noqa: E402,F401  (fixtures: served, page)
    C, GA, P, _grouping, _plot, _wait_legend, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

UNDO = ".notification .notification-action"


def _open_with_opener(page, served):
    root, store = served
    configs = {P: _plot(color=by(GA)), GA: _grouping()}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": P, "controlsVisible": True}, {"type": "selector"}],
                               "controlState": {P: True}, "panelConfigs": configs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")


def test_a_grouping_the_plot_is_coloured_by_is_deleted_and_undo_colours_it_again_with_no_reload(page, served):
    _open_with_opener(page, served)
    page.wait_for_selector(f"{C} .js-plotly-plot", timeout=30000)
    until(page, "() => !!window.PanelManager.getPanel('%s')" % GA)
    button = f".tile-selector .delete-panel-btn[data-id='{GA}']"
    page.wait_for_selector(button)
    page.click(button)
    if page.evaluate("(b) => !!document.querySelector(b + '[data-armed=\"1\"]')", button):
        page.click(button)                       # a panel in use asks first
    until(page, "(id) => !window.PanelManager.getPanel(id)", GA)
    until(page, "([t]) => { const n = document.querySelector(t + ' .score-notice'); return !!n; }", [C])
    marker = page.evaluate("() => { window.__noReload = 1; return performance.timeOrigin; }")
    page.click(UNDO)
    until(page, "(id) => !!window.PanelManager.getPanel(id)", GA)
    _wait_legend(page, ["NK cell"])
    assert page.evaluate("() => window.__noReload") == 1 and page.evaluate("() => performance.timeOrigin") == marker, "no reload"
