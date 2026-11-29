"""The Cell-Gene Plot keeps the zoom the user made, as the Cell Plot and the Gene Plot do (0.8.2).

The zoom is the panel's view, saved in its configuration as ``viewport2D`` (utils/plane-zoom.js): it stays through a
redraw a setting causes, Undo, a link, and the header's Refresh; Reset axes and a double click return to the fitted
plot; a change of the groups or the genes it was made on draws the plot fitted.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import cgene_controls as CC  # noqa: E402
from annzarro.tests.browser import plane_zoom as Z  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, _url, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}
PLOT = f"{TP} .cgene-plot"


def _opened(page, served, **fields):
    _open(page, served, {P: _plot(cellAxis=OBS, sections=[{"source": S1}], **fields), S1: _sig(S1, "Markers", GENES[:12])},
          open_ids=(P, S1))
    _drawn(page)
    until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && g.data.length > 0; }", PLOT)


def _type(page):
    return page.evaluate("(s) => document.querySelector(s).data[0].type", PLOT)


def _configs(page):
    return page.evaluate("(ids) => Object.fromEntries(ids.map((id) => [id, { id, ...window.PanelManager.getPanel(id).getConfig() }]))", [P, S1])


def test_the_zoom_is_kept_through_redraws_undo_and_a_link_and_a_double_click_resets_it(page, served):
    _opened(page, served)
    view, fitted = Z.zoom(page, PLOT, P)
    assert not Z.close(view, fitted)
    saved = page.evaluate(Z.SAVED, P)
    assert saved["xrange"] and saved["yrange"] and saved["axes"]

    # dots to a heatmap: the figure is built again, the zoom stays
    page.select_option(f"{TP} select.cgene-mode", "heatmap")
    until(page, "(s) => document.querySelector(s).data[0].type === 'heatmap'", PLOT)
    Z.kept(page, PLOT, view, "dots to heatmap")
    assert page.evaluate(Z.SAVED, P) == saved

    # Undo takes the mode back, not the zoom
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", P)
    until(page, "(s) => document.querySelector(s).data[0].type !== 'heatmap'", PLOT)
    Z.kept(page, PLOT, view, "undo")

    # a link: the configuration with the zoom opens at the same view
    configs = _configs(page)
    assert configs[P]["viewport2D"] == saved
    page.goto("about:blank")
    page.goto(_url(served, [P, S1], configs))
    page.wait_for_selector(f"{TP} .cgene-panel[data-state]", timeout=30000)
    _drawn(page)
    until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && g.data.length > 0; }", PLOT)
    Z.kept(page, PLOT, view, "a link")

    # a double click is the way back to the fitted plot, and the saved zoom goes
    Z.dblclick_centre(page, PLOT)
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", P)
    Z.kept(page, PLOT, fitted, "a double click", tol=0.02)


def test_an_old_link_without_a_zoom_opens_fitted(page, served):
    _opened(page, served)
    assert page.evaluate(Z.SAVED, P) is None


def test_the_zoom_of_other_groups_is_not_applied_and_the_plot_is_fitted(page, served):
    _opened(page, served)
    view, fitted = Z.zoom(page, PLOT, P)
    # another column's groups are other positions: the plot is drawn fitted, the zoom is not guessed
    cfg = _config(page)
    cfg["cellAxis"] = {"type": "obs", "key": "condition"}
    page.evaluate("([id, c]) => window.PanelManager.getPanel(id).updateConfig(c)", [P, cfg])
    until(page, "(s) => { const g = document.querySelector(s); return g.layout.yaxis && g.data.length > 0 && g._fullLayout.yaxis.tickvals && g._fullLayout.yaxis.tickvals.length === 2; }", PLOT)
    got = Z.ranges(page, PLOT)
    assert not Z.close(got, view), "a zoom made on six groups was applied to two"
    assert abs(got[1][0] - got[1][1]) > 1.5, got


def test_a_swap_of_the_axes_does_not_apply_the_old_zoom(page, served):
    _opened(page, served)
    view, fitted = Z.zoom(page, PLOT, P)
    cfg = _config(page)
    cfg["swap"] = True
    page.evaluate("([id, c]) => window.PanelManager.getPanel(id).updateConfig(c)", [P, cfg])
    until(page, "(s) => { const g = document.querySelector(s); return g.data.length > 0 && g.layout.xaxis.tickvals && g.layout.xaxis.tickvals.length === 6; }", PLOT)
    assert not Z.close(Z.ranges(page, PLOT), view)


def test_the_zoom_is_kept_through_a_statistic_a_resize_and_the_header_refresh(page, served):
    _opened(page, served)
    view, fitted = Z.zoom(page, PLOT, P)
    saved = page.evaluate(Z.SAVED, P)

    # a statistic that draws the dots again
    CC.pick_stat(page, TP, "color", "sum")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.stat === 'sum'", P)
    Z.kept(page, PLOT, view, "a statistic")

    # the window resized: the figure is laid out again for its new size
    page.set_viewport_size({"width": 1200, "height": 900})
    Z.kept(page, PLOT, view, "a resize")
    assert page.evaluate(Z.SAVED, P) == saved

    # the header's Refresh re-reads the dataset that is open: the same groups and genes, the same view
    page.click("#refresh-dataset")
    until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return e && e.dataset.state === 'ready'; }", TP, timeout=60)
    Z.kept(page, PLOT, view, "the header's Refresh")
    assert page.evaluate(Z.SAVED, P) == saved


def test_reset_axes_from_the_modebar_returns_to_the_fitted_plot(page, served):
    _opened(page, served)
    view, fitted = Z.zoom(page, PLOT, P)
    page.hover(PLOT)
    page.click(f"{PLOT} .modebar-btn[data-attr='zoom'][data-val='reset'], {PLOT} .modebar-btn[data-title='Reset axes']")
    until(page, "(id) => !window.PanelManager.getPanel(id).getConfig().viewport2D", P)
    Z.kept(page, PLOT, fitted, "Reset axes", tol=0.02)
