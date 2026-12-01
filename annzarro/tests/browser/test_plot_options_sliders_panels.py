"""Plot Options' sliders as a drag in the Cell-Gene Plot (Largest dot, not live before) and the Count Plot (Bar footprint, in 3D) (A5 V3).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options_sliders import POP, SURFACE, drag, reveal  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}


def _cell_gene(page, served):
    _open(page, served, {P: _plot(cellAxis=OBS, sections=[{"source": S1}], mode="dots"), S1: _sig(S1, "Markers", GENES[:4])}, open_ids=(P, S1))
    _drawn(page)
    page.click(f"{TP} .cgene-options-btn")
    page.wait_for_selector(f"{POP} [data-option='dotScale']")


def test_a_cell_gene_largest_dot_drag_follows_the_thumb_and_is_one_undo_step(page, served):
    _cell_gene(page, served)
    page.evaluate("() => { document.querySelector(\"[data-popover='plot-options'] [data-option='dotScale']\").scrollIntoView({ block: 'center' }); }")
    steps = page.evaluate(f"() => window.PanelManager.getPanel('{P}')._debugState().undo")
    sizes = "() => JSON.stringify(Array.from(document.querySelector('%s .cgene-plot').data[0].marker.size))" % TP
    first = page.evaluate(sizes)
    drag(page, f"{POP} [data-option='dotScale']", -50)
    until(page, "() => document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')")
    got = page.evaluate(SURFACE)
    assert got["surface"] == "hidden" and got["row"] == "visible", got
    until(page, "([f, was]) => (new Function('return (' + f + ')()'))() !== was", [sizes, first])
    assert page.evaluate(f"() => window.PanelManager.getPanel('{P}')._debugState().undo") == steps, "a preview is no step"
    page.mouse.up()
    until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [P, steps + 1])
    assert page.is_visible(POP)
    assert page.evaluate(f"() => window.PanelManager.getPanel('{P}').getConfig().dotScale") is not None


def test_a_count_plot_bar_footprint_drag_is_one_undo_step(page, served):
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION, view="3d")})
    cc._drawn(page, "bar")
    page.click(f"{cc.S} .ccnt-options-btn")
    reveal(page, f"{POP} [data-option='footprint3d']")
    steps = page.evaluate(f"() => window.PanelManager.getPanel('{cc.CC}')._debugState().undo")
    drag(page, f"{POP} [data-option='footprint3d']", -40)
    until(page, "() => document.querySelector(\"[data-popover='plot-options']\").classList.contains('az-popover--peek')")
    page.mouse.up()
    until(page, f"([n]) => window.PanelManager.getPanel('{cc.CC}')._debugState().undo === n", [steps + 1])
