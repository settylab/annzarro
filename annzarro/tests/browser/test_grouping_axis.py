"""A grouping as the x axis of a Cell Plot, like a categorical column (0.8.2, T6): its groups lie on the axis in the grouping's order,
and a reorder or a rename of the grouping follows in place, with no request and no new traces (grouping-top-level-082.md 5.2).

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
    C, GA, P, TYPES, _computes, _grouping, _open, _plot, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NK = ["c:NK cell"]
AXIS = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); if (!gd || !gd.layout) return null;
    const a = gd.layout.xaxis || {}; const xs = gd.data.filter((d) => d.showlegend !== false || !d.legendgroup).map((d) => [...new Set((d.x || []).filter((v) => typeof v === 'string'))].sort());
    return { type: a.type, order: a.categoryorder || null, array: a.categoryarray || null, names: [...new Set(xs.flat())].sort() }; }"""


def _axis(page):
    return page.evaluate(AXIS, C)


def _open_x(page, served, **grouping):
    _open(page, served, {P: _plot(x=by(GA)), GA: _grouping(**grouping)}, open_ids=(P, GA))
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.layout && !!gd.layout.xaxis && gd.layout.xaxis.type === 'category'"
                " && !!gd.data.length && (gd.data[0].x || []).length > 100; }", C)


def _mark(page):
    page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); window.__mark = { gd, xs: gd.data.map((d) => d.x) }; }""", C)


def _same(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const m = window.__mark;
        return { gd: gd === m.gd, xs: gd.data.length === m.xs.length && gd.data.every((d, i) => d.x === m.xs[i]) }; }""", C)


def _fresh(page, served, **grouping):
    page.goto("about:blank")
    _open_x(page, served, **grouping)
    return _axis(page)


def test_a_grouping_on_x_lies_in_the_groupings_order(page, served):
    _open_x(page, served, order={"by": "name"})
    axis = _axis(page)
    assert axis["order"] == "array" and axis["array"] == sorted(TYPES), axis


def test_a_reorder_moves_the_categories_in_place(page, served):
    _open_x(page, served, order={"by": "name"})
    _mark(page)
    asked = len(_computes(page))
    page.evaluate("([id]) => window.PanelManager.getPanel(id).updateConfig({ order: { by: 'name', reverse: true } })", [GA])
    until(page, "([t, f]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return (gd.layout.xaxis.categoryarray || [])[0] === f; }", [C, sorted(TYPES)[-1]])
    same = _same(page)
    assert same["gd"] and same["xs"], "no rebuild: the graph div and every trace's points are the ones drawn before"
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a reorder asks the server for nothing", page=page, seconds=0.8)
    live = _axis(page)
    assert _fresh(page, served, order={"by": "name", "reverse": True}) == live, "the same axis as a fresh load"


def test_a_rename_changes_the_tick_in_place(page, served):
    _open_x(page, served, order={"by": "name"})
    _mark(page)
    asked = len(_computes(page))
    entry = {"name": "NK cell", "key": NK, "label": "Natural killer"}
    page.evaluate("([id, e]) => window.PanelManager.getPanel(id).updateConfig({ groupOverrides: [e] })", [GA, entry])
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return (gd.layout.xaxis.categoryarray || []).includes('Natural killer'); }", C)
    same = _same(page)
    assert same["gd"], "no rebuild: the graph div is the one drawn before"
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a rename asks the server for nothing", page=page, seconds=0.8)
    axis = _axis(page)
    assert "NK cell" not in axis["array"] and "NK cell" not in axis["names"], axis
    assert _fresh(page, served, order={"by": "name"}, groupOverrides=[entry]) == axis, "the same axis as a fresh load"
