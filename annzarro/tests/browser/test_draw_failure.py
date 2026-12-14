"""A drawing that throws ends "computing" and says so (utils/draw-failure.js): the Count Plot shows a short notice and the details are in the
console, never an endless spinner. The throw is made from the page, as a test would: Plotly's purge, which a change of the kind of figure
calls, is made to fail; nothing in the product is hooked for it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served, page = cc.served, cc.page
STATE = f"{cc.S} .ccnt-state"


def test_a_plot_whose_drawing_throws_says_so_and_clears_when_a_draw_works(page, served):
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE)})
    cc._drawn(page, "bar")
    page.evaluate("() => { window.__purge = window.Plotly.purge; window.Plotly.purge = () => { throw new Error('purge failed for the test'); }; }")
    page.select_option(f"{cc.S} .ccnt-mode", "pie")                      # a pie is another kind of figure: the draw purges the plot first
    until(page, "(s) => /could not be drawn/.test((document.querySelector(s + ' .ccnt-state__text') || {}).textContent || '')", STATE)
    text = page.inner_text(f"{STATE} .ccnt-state__text")
    assert text.startswith("The plot could not be drawn: purge failed for the test.") and "console" in text, text
    assert page.get_attribute(STATE, "data-state") == "failed"
    assert any("could not be drawn" in e for e in errors), "the details are in the console"
    page.evaluate("() => { window.Plotly.purge = window.__purge; }")
    page.select_option(f"{cc.S} .ccnt-mode", "bar")
    cc._drawn(page, "bar")
    assert page.is_hidden(STATE) or "could not be drawn" not in page.inner_text(f"{STATE} .ccnt-state__text")

