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


# ------------------------------------------------------------------ Choose groups / Choose levels

BTN = f"{C} .az-levels-btn"
POP = "[data-popover='plot-levels']"


def _open_list(page):
    page.wait_for_selector(f"{BTN}:not([hidden])")
    page.click(BTN)
    page.wait_for_selector(f"{POP} .az-plot-levels__row")


def _ticks(page):
    return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll("[data-popover='plot-levels'] .az-plot-levels__row:not(.az-plot-levels__row--off)")]
        .map((r) => [r.querySelector('.az-plot-levels__name').textContent, r.querySelector('input').checked]))""")


def test_choose_groups_lists_the_groups_in_the_groupings_order_and_ticks_are_the_stored_list(page, served):
    _open_colour(page, served, order={"by": "name"})
    assert page.inner_text(BTN).startswith("Choose groups")
    _open_list(page)
    assert list(_ticks(page)) == sorted(TYPES), "the grouping's order"
    assert all(_ticks(page).values())
    asked = len(_computes(page))
    page.click(f"{POP} .az-plot-levels__row:has-text('NK cell') input")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => d.name === 'NK cell' && d.meta === 'az-legend' && d.visible === 'legendonly'); }", C)
    assert _stored(page) == [NK]
    assert _ticks(page)["NK cell"] is False
    assert "1 hidden" in page.inner_text(BTN)
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a tick asks the server for nothing", page=page, seconds=0.8)


def test_the_list_and_the_legend_are_one_state(page, served):
    _open_colour(page, served)
    _open_list(page)
    _legend_click(page, "B cell")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length === 1", P)
    page.click(f"{POP} button:has-text('All')")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length", P)
    assert all(_ticks(page).values())
    page.click(f"{POP} button:has-text('None')")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length === 6", P)
    assert not any(_ticks(page).values())


def test_a_column_gets_choose_levels(page, served):
    _open(page, served, {P: _plot(color={"type": "obs", "key": "cell_type", "column": ""})}, open_ids=(P,))
    _wait_legend(page, TYPES)
    page.wait_for_selector(f"{BTN}:not([hidden])")
    assert page.inner_text(BTN).startswith("Choose levels")
    page.click(BTN)
    page.wait_for_selector(f"{POP} .az-plot-levels__row")
    page.click(f"{POP} .az-plot-levels__row:has-text('NK cell') input")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length === 1", P)
    assert _stored(page) == ["NK cell"], "a column level's id is its name"


def test_no_button_without_a_categorical_color(page, served):
    _open(page, served, {P: _plot()}, open_ids=(P,))
    page.wait_for_selector(f"{C} .js-plotly-plot")
    assert page.query_selector(f"{BTN}:not([hidden])") is None


# ------------------------------------------------------------------ an axis row

AXBTN = f"{C} .az-levels-btn[data-axis='x']"


def _x_points(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const n = {};
        for (const d of gd.data.filter((e) => e.name !== 'Focused Cell')) for (const v of (d.x || [])) if (typeof v === 'string') n[v] = (n[v] || 0) + 1; return n; }""", C)


def test_an_unticked_level_leaves_the_axis(page, served):
    _open(page, served, {P: _plot(x=by(GA)), GA: _grouping(order={"by": "name"})}, open_ids=(P, GA))
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.layout && !!gd.layout.xaxis && gd.layout.xaxis.type === 'category' && !!gd.data.length && (gd.data[0].x || []).length > 100; }", C)
    page.wait_for_selector(f"{AXBTN}:not([hidden])")
    assert page.inner_text(AXBTN).startswith("Choose groups")
    assert "NK cell" in _x_points(page)
    page.click(AXBTN)
    page.wait_for_selector(f"{POP} .az-plot-levels__row")
    assert list(_ticks(page)) == sorted(TYPES)
    page.click(f"{POP} .az-plot-levels__row:has-text('NK cell') input")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && gd.data.length > 0 && !gd.data.some((d) => (d.x || []).includes && d.x.includes('NK cell')); }", C)
    assert "NK cell" not in _x_points(page), "its cells are not drawn"
    assert sum(_x_points(page).values()) == 1200 - 200
    assert "NK cell" not in page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').layout.xaxis.categoryarray", C), "and its category is off the axis"
    assert _ticks(page)["NK cell"] is False
    page.click(f"{POP} .az-plot-levels__row:has-text('NK cell') input")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => (d.x || []).includes && d.x.includes('NK cell')); }", C)
    assert _x_points(page)["NK cell"] == 200


def test_a_group_that_is_off_is_listed_apart_and_cannot_be_ticked(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(order={"by": "name"}, groupOverrides=[{"name": "NK cell", "key": ["c:NK cell"], "off": True}])}, open_ids=(P, GA))
    _wait_legend(page, ["B cell"])
    assert "NK cell" not in _hidden(page)
    page.wait_for_selector(f"{BTN}:not([hidden])")
    page.click(BTN)
    page.wait_for_selector(f"{POP} .az-plot-levels__row")
    assert "NK cell" not in _ticks(page), "no tick box for it"
    head = page.inner_text(f"{POP} .az-plot-levels__off-head")
    assert head == "Turned off in 'Grouping 1'", head
    off = page.query_selector(f"{POP} .az-plot-levels__row--off")
    assert off is not None and "NK cell" in off.inner_text() and "200" in off.inner_text()
    assert "Off in 'Grouping 1'. Turn it on there." == off.get_attribute("title")
    assert page.query_selector(f"{POP} .az-plot-levels__row--off input") is None
    page.click(f"{POP} button:has-text('None')")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length === 5", P)
    assert "c:NK cell" not in "".join(_stored(page)), "None does not write an off group"


def test_the_plot_says_how_many_cells_the_unticked_levels_of_an_axis_leave_out(page, served):
    _open(page, served, {P: _plot(x=by(GA)), GA: _grouping(order={"by": "name"})}, open_ids=(P, GA))
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.layout && !!gd.layout.xaxis && gd.layout.xaxis.type === 'category' && !!gd.data.length && (gd.data[0].x || []).length > 100; }", C)
    page.wait_for_selector(f"{AXBTN}:not([hidden])")
    page.click(AXBTN)
    page.wait_for_selector(f"{POP} .az-plot-levels__row")
    page.click(f"{POP} .az-plot-levels__row:has-text('NK cell') input")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && gd.data.length > 0 && !gd.data.some((d) => d.x && d.x.includes && d.x.includes('NK cell')); }", C)
    page.keyboard.press("Escape")
    until(page, """(t) => [...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes('unticked levels'))""", C)
    text = page.evaluate("(t) => [...document.querySelectorAll(t + ' .plot-status *')].map((e) => (e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).join(' ')", C)
    assert "200" in text and "cells of unticked levels of the x axis ('Grouping 1') are not drawn" in text, text
    assert "turned off" not in text, "an unticked level is not a group turned off"


STRIP = """(t) => [...document.querySelectorAll(t + ' .plot-status *')].map((e) => (e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).join(' ')"""
SAYS = "cells of unticked levels of Color ('Grouping 1') are not drawn"


def test_the_plot_says_how_many_cells_the_unticked_color_levels_leave_undrawn(page, served):
    _open_colour(page, served)
    assert "unticked levels" not in page.evaluate(STRIP, C)
    asked = len(_computes(page))
    _legend_click(page, "NK cell")
    until(page, "([t, s]) => [...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes(s))", [C, SAYS])
    assert "200" in page.evaluate(STRIP, C)
    waits.expect_stays(lambda: len(_computes(page)) == asked, "the count asks the server for nothing", page=page, seconds=0.8)
    # the list says the same: ticking it again clears the sentence
    _open_list(page)
    page.click(f"{POP} .az-plot-levels__row:has-text('NK cell') input")
    until(page, "([t, s]) => ![...document.querySelectorAll(t + ' .plot-status *')].some((e) => ((e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '') + ' ' + e.textContent).includes(s))", [C, SAYS])
