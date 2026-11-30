"""A Cell Plot coloured by a grouping follows the grouping's names, order and colours in its legend, in place (0.8.2, T4;
operator: "changing group orders does not update the legend of a Cell Plot that is colored by the same grouping").

Reorder: the legend lists the groups in the grouping's order, and follows an order change with no request. The legend order is
`legendrank`; the trace order (and so the drawing order of the points) does not change.

Drawing order: the Cell Plot's traces follow the grouping's order too, as its legend does. Operator (0.8.2), asked "the cell plot
traces also follow this plotting order (as the legend)": "yes". The group at the top of the grouping's list is drawn on top, so
its trace is drawn last, after a load and after a reorder (the traces are moved in place).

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
    C, CELL_TYPE, GA, P, TYPES, _computes, _grouping, _open, _plot, _wait_legend, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def _legend_order(page):
    """The legend entries as Plotly lists them: the shown entries by `legendrank`, then trace order (Plotly's own rule)."""
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.map((d, i) => [d, i]).filter(([d]) => d.showlegend !== false && d.name !== 'Focused Cell')
            .sort((a, b) => ((a[0].legendrank ?? 1000) - (b[0].legendrank ?? 1000)) || (a[1] - b[1])).map(([d]) => d.name); }""", C)


def _trace_order(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.filter((d) => d.showlegend === false && d.legendgroup).map((d) => d.name); }""", C)


def _set_order(page, order):
    page.evaluate("""([id, order]) => { window.PanelManager.getPanel(id).updateConfig({ order }); }""", [GA, order])


def test_the_legend_follows_the_groupings_order(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(order={"by": "name"})}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    assert _legend_order(page) == sorted(TYPES), "the grouping's order (by name), not the order the server listed the groups in"
    points = _trace_order(page)
    assert points == sorted(TYPES, reverse=True), "the top group of the list is the trace drawn last"
    asked = len(_computes(page))
    _set_order(page, {"by": "name", "reverse": True})
    until(page, "([t, first]) => { const gd = document.querySelector(t + ' .js-plotly-plot');"
                " const l = gd.data.map((d, i) => [d, i]).filter(([d]) => d.showlegend !== false && d.name !== 'Focused Cell')"
                ".sort((a, b) => ((a[0].legendrank ?? 1000) - (b[0].legendrank ?? 1000)) || (a[1] - b[1])).map(([d]) => d.name);"
                " return l[0] === first; }", [C, sorted(TYPES)[-1]])
    assert _legend_order(page) == sorted(TYPES, reverse=True)
    waits.expect_stays(lambda: len(_computes(page)) == asked, "an order change asks the server for nothing", page=page, seconds=0.8)
    assert _trace_order(page) == sorted(TYPES), "after the reorder the new top group is drawn last"
    assert sorted(_trace_order(page)) == sorted(points), "the same groups are drawn"


# ------------------------------------------------------------------ rename, reorder and color in place

NK = ["c:NK cell"]
SIG_JS = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return gd.data.map((d) => [d.name, d.showlegend === false ? 'p' : 'l', d.legendgroup, d.azKey, d.legendrank ?? null,
        typeof (d.marker && d.marker.color) === 'string' ? d.marker.color : null, d.hovertemplate || null, (d.x || []).length]); }"""


def _mark(page):
    """Remember the graph div and the point traces' arrays: what an in-place change must leave as it was."""
    page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const k = (d, i) => (d.azKey || d.name || i) + (d.showlegend === false ? ':p' : ':l');
        window.__mark = { gd, xs: new Map(gd.data.map((d, i) => [k(d, i), d.x])), colours: new Map(gd.data.map((d, i) => [k(d, i), d.marker && d.marker.color])) }; }""", C)


def _same_nodes(page, unchanged_markers=True):
    return page.evaluate("""([t, markers]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const m = window.__mark;
        const k = (d, i) => (d.azKey || d.name || i) + (d.showlegend === false ? ':p' : ':l');
        return { gd: gd === m.gd, xs: gd.data.length === m.xs.size && gd.data.every((d, i) => d.x === m.xs.get(k(d, i))),
                 markers: gd.data.map((d, i) => (d.marker && d.marker.color) === m.colours.get(k(d, i))) }; }""", [C, unchanged_markers])


def _fresh(page, served, configs):
    page.goto("about:blank")
    _open(page, served, configs, open_ids=(P, GA))
    _wait_legend(page, TYPES[:1])
    return page.evaluate(SIG_JS, C)


def _wait_name(page, name):
    until(page, "([t, n]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && gd.data.some((d) => d.name === n); }", [C, name])


def test_a_rename_restyles_the_group_in_place(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    _mark(page)
    asked = len(_computes(page))
    entry = {"name": "NK cell", "key": NK, "label": "Natural killer"}
    page.evaluate("""([id, e]) => window.PanelManager.getPanel(id).updateConfig({ groupOverrides: [e] })""", [GA, entry])
    _wait_name(page, "Natural killer")
    assert not any(d == "NK cell" for d in [t[0] for t in _legend_entries(page)])
    same = _same_nodes(page)
    assert same["gd"] and same["xs"], "no rebuild: the graph div and every trace's points are the ones drawn before"
    assert all(same["markers"]), "no trace's color was touched by a rename"
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a rename asks the server for nothing", page=page, seconds=0.8)
    hover = page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.find((d) => d.name === 'Natural killer' && d.showlegend === false).hovertemplate; }""", C)
    assert "Natural killer<extra>" in hover and "NK cell" not in hover
    live = page.evaluate(SIG_JS, C)
    assert _fresh(page, served, {P: _plot(color=by(GA)), GA: _grouping(groupOverrides=[entry])}) == live, "the same figure as a fresh load"


def test_a_color_change_restyles_that_trace_only(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    _mark(page)
    asked = len(_computes(page))
    entry = {"name": "NK cell", "key": NK, "color": "#123456"}
    page.evaluate("""([id, e]) => window.PanelManager.getPanel(id).updateConfig({ groupOverrides: [e] })""", [GA, entry])
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');"
                " return gd.data.some((d) => d.name === 'NK cell' && d.marker.color === '#123456'); }", C)
    same = _same_nodes(page)
    assert same["gd"] and same["xs"]
    names = page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data.map((d) => d.name)", C)
    changed = [n for n, ok in zip(names, same["markers"]) if not ok]
    assert changed and set(changed) == {"NK cell"}, f"only the NK cell traces got a new color: {changed}"
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a color change asks the server for nothing", page=page, seconds=0.8)
    live = page.evaluate(SIG_JS, C)
    assert _fresh(page, served, {P: _plot(color=by(GA)), GA: _grouping(groupOverrides=[entry])}) == live


def test_a_reorder_restyles_the_ranks_in_place(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(order={"by": "name"})}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    _mark(page)
    asked = len(_computes(page))
    _set_order(page, {"by": "name", "reverse": True})
    until(page, "([t, first]) => { const gd = document.querySelector(t + ' .js-plotly-plot');"
                " const p = gd.data.find((d) => d.name === first && d.showlegend !== false); return !!p && p.legendrank === 1; }", [C, sorted(TYPES)[-1]])
    same = _same_nodes(page)
    assert same["gd"] and same["xs"] and all(same["markers"])
    waits.expect_stays(lambda: len(_computes(page)) == asked, "an order change asks the server for nothing", page=page, seconds=0.8)
    live = page.evaluate(SIG_JS, C)
    assert _fresh(page, served, {P: _plot(color=by(GA)), GA: _grouping(order={"by": "name", "reverse": True})}) == live


def _legend_entries(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.filter((d) => d.showlegend !== false).map((d) => [d.name]); }""", C)


def test_other_codes_draw_the_plot_again(page, served):
    # a group dropped from the grouping changes its codes: the plot is read again, not restyled
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    _mark(page)
    part = {"source": CELL_TYPE["source"], "levels": ["c:B cell", "c:T cell", "c:NK cell", "c:Monocyte"], "rest": "exclude"}
    page.evaluate("""([id, p]) => window.PanelManager.getPanel(id).updateConfig({ partitionings: [p] })""", [GA, part])
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');"
                " return !!gd && !gd.data.some((d) => d.name === 'Platelet') && gd.data.some((d) => d.name === 'Not in any group'); }", C)
    assert not _same_nodes(page)["xs"], "the traces were made again"
