"""The legend of a Cell Plot coloured by a grouping is one view of the Color row's stored `hiddenLevels` (0.8.2, T3;
grouping-top-level-082.md 4.5): a click on an entry hides or shows that group and writes its key, a double click shows only it or all
again, and the list survives a rename, a reorder and a reload, and is one step of Undo.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import (  # noqa: E402,F401  (fixtures: served, page)
    C, GA, P, TYPES, _computes, _grouping, _open, _plot, _wait_legend, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NK = '["c:NK cell"]'   # a group's key as its canonical text (utils/level-id.js canonKey)
HIDDEN = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return gd.data.filter((d) => d.meta === 'az-legend' && d.visible === 'legendonly').map((d) => d.name).sort(); }"""


def _hidden(page):
    return page.evaluate(HIDDEN, C)


def _stored(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []", P)


def _legend_click(page, name, double=False):
    """What Plotly does on a click on a legend entry: the event with the entry's trace, through the graph div's own emitter."""
    page.evaluate("""([t, name, dbl]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const i = gd.data.findIndex((d) => d.meta === 'az-legend' && d.name === name);
        gd.emit(dbl ? 'plotly_legenddoubleclick' : 'plotly_legendclick', { curveNumber: i, data: gd.data, fullData: gd._fullData }); }""", [C, name, double])


def _open_colour(page, served, **grouping):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(**grouping)}, open_ids=(P, GA))
    _wait_legend(page, TYPES)


def test_a_legend_click_hides_the_group_and_writes_its_key(page, served):
    _open_colour(page, served)
    asked = len(_computes(page))
    _legend_click(page, "NK cell")
    assert _hidden(page) == [], "Plotly waits for a second click before it acts, and so does the list"
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => d.name === 'NK cell' && d.visible === 'legendonly'); }", C)
    assert _hidden(page) == ["NK cell"]
    assert _stored(page) == [NK]
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a legend click asks the server for nothing", page=page, seconds=0.8)
    _legend_click(page, "NK cell")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !gd.data.some((d) => d.visible === 'legendonly'); }", C)
    assert _stored(page) == []


def test_a_double_click_shows_only_that_group_or_all_again(page, served):
    _open_colour(page, served)
    _legend_click(page, "B cell", double=True)
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.filter((d) => d.meta === 'az-legend' && d.visible === 'legendonly').length === 5; }", C)
    assert _hidden(page) == sorted(t for t in TYPES if t != "B cell")
    assert sorted(_stored(page)) == sorted('["c:%s"]' % t for t in TYPES if t != "B cell")
    _legend_click(page, "B cell", double=True)
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !gd.data.some((d) => d.visible === 'legendonly'); }", C)
    assert _stored(page) == []


def test_a_hidden_group_stays_hidden_through_a_rename_a_reorder_and_a_reload(page, served):
    _open_colour(page, served, order={"by": "name"})
    _legend_click(page, "NK cell")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => d.visible === 'legendonly'); }", C)
    page.evaluate("""([id]) => window.PanelManager.getPanel(id).updateConfig({ groupOverrides: [{ name: 'NK cell', key: ['c:NK cell'], label: 'Natural killer' }],
        order: { by: 'name', reverse: true } })""", [GA])
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => d.name === 'Natural killer'); }", C)
    assert _hidden(page) == ["Natural killer"], "the key is the id: the rename and the reorder keep it hidden"
    assert _stored(page) == [NK]
    # a reload from the link: the list is in the stored config
    config = page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))", P)
    grouping = page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))", GA)
    page.goto("about:blank")
    _open(page, served, {P: config, GA: grouping}, open_ids=(P, GA))
    _wait_legend(page, ["Natural killer"])
    assert _hidden(page) == ["Natural killer"]


def test_hiding_is_one_step_of_undo(page, served):
    _open_colour(page, served)
    _legend_click(page, "NK cell")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length === 1", P)
    page.wait_for_selector(f"{C} #plot-undo-{P}:not([disabled])")
    page.click(f"{C} #plot-undo-{P}")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && gd.data.some((d) => d.name === 'NK cell') && !gd.data.some((d) => d.visible === 'legendonly'); }", C)
    assert _stored(page) == []


STRIP = """(t) => [...document.querySelectorAll(t + ' .plot-status *')].map((e) => (e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).join(' ')"""
SAYS = "cells of hidden legend entries of Color ('Grouping 1') are not drawn"


def test_the_plot_says_how_many_cells_the_hidden_legend_entries_leave_undrawn(page, served):
    _open_colour(page, served)
    assert "hidden legend entries" not in page.evaluate(STRIP, C)
    asked = len(_computes(page))
    _legend_click(page, "NK cell")
    until(page, "([t, s]) => [...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes(s))", [C, SAYS])
    assert "200" in page.evaluate(STRIP, C)
    waits.expect_stays(lambda: len(_computes(page)) == asked, "the count asks the server for nothing", page=page, seconds=0.8)
    # Undo shows the entry again and the sentence goes with it
    page.wait_for_selector(f"{C} #plot-undo-{P}:not([disabled])")
    page.click(f"{C} #plot-undo-{P}")
    until(page, "([t, s]) => ![...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes(s))", [C, SAYS])
    # the plot is redrawn by Undo: wait for its legend to be wired again (the stored list reads the plot's own handlers)
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && typeof gd.__azLevelsGap === 'function' && !document.querySelector(t + ' .loading-overlay') && gd.data.some((d) => d.name === 'NK cell'); }", C)
    # and a link carries the hidden entry and its count
    _legend_click(page, "NK cell")
    until(page, "([t, s]) => [...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes(s))", [C, SAYS])
    plot = page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))", P)
    grouping = page.evaluate("(id) => JSON.parse(JSON.stringify(window.PanelManager.getPanel(id).getConfig()))", GA)
    page.goto("about:blank")
    _open(page, served, {P: plot, GA: grouping}, open_ids=(P, GA))
    _wait_legend(page, ["B cell"])
    until(page, "([t, s]) => [...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes(s))", [C, SAYS])
    assert "200" in page.evaluate(STRIP, C)
