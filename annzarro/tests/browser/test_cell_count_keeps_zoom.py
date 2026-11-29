"""The Cell Count Plot keeps the zoom the user made, as the Cell Plot and the Gene Plot do (0.8.2).

The zoom is the panel's view, saved in its configuration as ``viewport2D`` (utils/plane-zoom.js), for every mode that has
a plane to zoom (bars, histogram, 2D histogram, 2D density, heatmap): it stays through a redraw a setting causes, Undo, a
link, a resize and the header's Refresh; Reset axes and a double click return to the fitted plot; a change of the
categories or of the fields it was made on draws the plot fitted.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import plane_zoom as Z  # noqa: E402
from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
_count, _open, _drawn, _config, _url = cc._count, cc._open, cc._drawn, cc._config, cc._url
PLOT = f"{S} .ccnt-plot"
CELL_TYPE, CONDITION = cc.CELL_TYPE, cc.CONDITION
DEPTH = {"source": {"type": "obs", "key": "depth"}}
SCORE = {"source": {"type": "obs", "key": "score"}}


def _configs(page):
    return {CC: {"id": CC, **page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", CC)}}


def _reopen(page, served, mode):
    """A link made from the panel's configuration, opened afresh."""
    configs = _configs(page)
    page.goto("about:blank")
    page.goto(_url(served, [CC], configs))
    page.wait_for_selector(f"{S} .ccnt-panel[data-state]", timeout=30000)
    _drawn(page, mode)


def test_bars_keep_the_zoom_through_a_setting_undo_a_link_a_resize_and_the_refresh(page, served):
    _open(page, served, {CC: _count(mode="bar", x=CELL_TYPE, split=CONDITION)})
    _drawn(page, "bar")
    view, fitted = Z.zoom(page, PLOT, CC)
    assert not Z.close(view, fitted)
    saved = page.evaluate(Z.SAVED, CC)
    assert saved["axes"] and saved["xrange"] and saved["yrange"]

    # a setting that draws the bars again (side by side instead of stacked), then Undo
    page.click(f"{S} .ccnt-arrangement__opt:has-text('Side by side')")
    _drawn(page, "bar", "c.arrangement === 'dodge'")
    Z.kept(page, PLOT, view, "side by side")
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "bar", "!c.arrangement")
    Z.kept(page, PLOT, view, "undo")
    assert page.evaluate(Z.SAVED, CC) == saved

    # a resize
    page.set_viewport_size({"width": 1200, "height": 900})
    Z.kept(page, PLOT, view, "a resize")

    # the header's Refresh
    page.click("#refresh-dataset")
    until(page, "(s) => { const e = document.querySelector(s + ' .ccnt-panel'); return e && e.dataset.state === 'ready'; }", S, timeout=60)
    Z.kept(page, PLOT, view, "the header's Refresh")
    assert page.evaluate(Z.SAVED, CC) == saved

    # a link
    _reopen(page, served, "bar")
    Z.kept(page, PLOT, view, "a link")

    # a double click is the way back to the fitted plot
    Z.dblclick_centre(page, PLOT)
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", CC)
    Z.kept(page, PLOT, fitted, "a double click", tol=0.02)


def test_reset_axes_from_the_modebar_returns_to_the_fitted_plot(page, served):
    _open(page, served, {CC: _count(mode="bar", x=CELL_TYPE)})
    _drawn(page, "bar")
    view, fitted = Z.zoom(page, PLOT, CC)
    page.hover(PLOT)
    page.click(f"{PLOT} .modebar-btn[data-attr='zoom'][data-val='reset'], {PLOT} .modebar-btn[data-title='Reset axes']")
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", CC)
    Z.kept(page, PLOT, fitted, "Reset axes", tol=0.02)


def test_the_zoom_of_other_categories_is_not_applied(page, served):
    _open(page, served, {CC: _count(mode="bar", x=CELL_TYPE)})
    _drawn(page, "bar")
    view, fitted = Z.zoom(page, PLOT, CC)
    # another column's levels are other positions: the plot is drawn fitted, the zoom is not guessed
    cfg = _config(page)
    cfg["x"] = CONDITION
    page.evaluate("([id, c]) => window.PanelManager.getPanel(id).updateConfig(c)", [CC, cfg])
    _drawn(page, "bar", "c.x.source.key === 'condition'")
    until(page, "(s) => document.querySelector(s)._fullLayout.xaxis.tickvals.length === 2", PLOT)
    got = Z.ranges(page, PLOT)
    assert not Z.close(got, view)
    assert abs(got[0][1] - got[0][0]) <= 3, got
    # and back to the first column: its zoom is there again
    cfg["x"] = CELL_TYPE
    page.evaluate("([id, c]) => window.PanelManager.getPanel(id).updateConfig(c)", [CC, cfg])
    _drawn(page, "bar", "c.x.source.key === 'cell_type'")
    Z.kept(page, PLOT, view, "back to the first categories")


@pytest.mark.parametrize("mode,fields", [
    ("histogram", {"x": DEPTH}),
    ("hist2d", {"x": DEPTH, "y": SCORE}),
    ("density2d", {"x": DEPTH, "y": SCORE, "split": CONDITION}),
], ids=["histogram", "hist2d", "density2d"])
def test_every_mode_with_a_plane_keeps_the_zoom_through_a_redraw_and_a_link(page, served, mode, fields):
    _open(page, served, {CC: _count(mode=mode, **fields)})
    _drawn(page, mode)
    until(page, "(s) => { const g = document.querySelector(s); return !!g._fullLayout && g.data.length > 0 && !!g._fullLayout.xaxis.range; }", PLOT)
    view, fitted = Z.zoom(page, PLOT, CC)
    assert not Z.close(view, fitted)
    # the figure is built again (a new title redraws the plot)
    page.evaluate("(id) => window.PanelManager.getPanel(id).setTitle('Another title')", CC)
    _drawn(page, mode)       # the panel drops its drawn mark when it draws and sets it when the plot is drawn
    Z.kept(page, PLOT, view, "a redraw")
    # a link
    _reopen(page, served, mode)
    until(page, "(s) => { const g = document.querySelector(s); return !!g._fullLayout && g.data.length > 0; }", PLOT)
    Z.kept(page, PLOT, view, "a link")
    # and a double click returns to the fitted plot
    Z.dblclick_centre(page, PLOT)
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", CC)
    Z.kept(page, PLOT, fitted, "a double click", tol=0.05)
