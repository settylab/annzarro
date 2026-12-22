"""A Cell Grouping's look on a LARGE plot is changed in place (0.8.3, A4 leftover a): a rename and a colour change restyle the
group's legend entry and its point traces, with no new draw ("Large cell plot: ..." is logged by each full draw) and every point
array kept, as a regular plot does (test_grouping_legend_in_place.py). A full draw of a large plot is seconds at tens of millions
of cells; 0.8.2 drew it again for every rename, colour and reorder.

A legend entry hidden by a click stays hidden. A change of look while a full draw is in flight ends in ONE completed draw that
shows the look asked for last (the draw in flight is dropped), not two.

The store is the grouping fixture (tests/core/grouping_store.py): 1,200 cells, served with ``ui.defaults.large_plot_points`` 10,
so every plot of it is a large plot.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, GA, P, TYPES, _grouping, _open, _plot, _wait_legend, by  # noqa: E402
from annzarro.tests.browser.test_large_group_colour import large_served  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_gl_scene import COUNT_UPLOADS  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NK = ["c:NK cell"]
#: every full draw of a large plot logs "Large cell plot: ..." (large-plot.js) when it lands: counted from the page's start
COUNT_DRAWS = """(() => { window.__largeDraws = 0; const info = console.info.bind(console);
    console.info = (...a) => { if (String(a[0]).startsWith('Large cell plot:')) window.__largeDraws += 1; info(...a); }; })();"""
#: what a figure shows of the grouping: per trace, name, kind (proxy or points), group, legendrank, colour, visibility
SIG_JS = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return gd.data.map((d) => [d.name, d.showlegend === false ? 'p' : 'l', d.legendgroup, d.legendrank ?? null,
        typeof (d.marker && d.marker.color) === 'string' ? d.marker.color : null, d.visible ?? true, (d.x || []).length]); }"""


@pytest.fixture
def page(large_served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.add_init_script(COUNT_DRAWS)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.calls = []
            page.on("request", lambda r: page.calls.append(r.url) if "/data/cell_groups" in r.url and r.method == "POST" else None)
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _draws(page):
    return page.evaluate("() => window.__largeDraws")


def _open_large(page, served, names=TYPES, **grouping):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(**grouping)}, open_ids=(P, GA))
    _wait_legend(page, names)
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.__isLarge; }", C)
    until(page, "() => window.__largeDraws >= 1", None)


def _mark(page):
    """The graph div and every point trace's x array: what an in-place change leaves as it was."""
    page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        window.__mark = { gd, data: gd.data, xs: gd.data.filter((d) => d.showlegend === false).map((d) => d.x) }; }""", C)


def _kept(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const m = window.__mark;
        const xs = gd.data.filter((d) => d.showlegend === false).map((d) => d.x);
        return gd === m.gd && xs.length === m.xs.length && xs.every((x) => m.xs.includes(x)); }""", C)


def _update(page, patch):
    page.evaluate("([id, p]) => window.PanelManager.getPanel(id).updateConfig(p)", [GA, patch])


def _fresh(page, served, **grouping):
    page.goto("about:blank")
    labels = {e["name"]: e.get("label", e["name"]) for e in grouping.get("groupOverrides", [])}
    off = {e["name"] for e in grouping.get("groupOverrides", []) if e.get("off")}
    _open_large(page, served, names=[labels.get(n, n) for n in TYPES if n not in off], **grouping)
    return page.evaluate(SIG_JS, C)


def test_a_rename_on_a_large_plot_is_in_place(page, large_served):
    _open_large(page, large_served)
    _mark(page)
    draws, asked = _draws(page), len(page.calls)
    entry = {"name": "NK cell", "key": NK, "label": "Natural killer"}
    _update(page, {"groupOverrides": [entry]})
    until(page, "(t) => document.querySelector(t + ' .js-plotly-plot').data.filter((d) => d.name === 'Natural killer').length >= 2", C)
    waits.expect_stays(lambda: _draws(page) == draws, "a rename draws nothing again", page=page, seconds=1.0)
    assert _kept(page), "the graph div and every point array are the ones drawn before"
    assert len(page.calls) == asked, "a rename asks the server for nothing"
    live = page.evaluate(SIG_JS, C)
    assert not any(t[0] == "NK cell" for t in live)
    assert _fresh(page, large_served, groupOverrides=[entry]) == live, "the same figure as a fresh load"


def test_a_colour_change_on_a_large_plot_is_in_place(page, large_served):
    _open_large(page, large_served)
    _mark(page)
    draws = _draws(page)
    entry = {"name": "NK cell", "key": NK, "color": "#123456"}
    _update(page, {"groupOverrides": [entry]})
    until(page, "(t) => document.querySelector(t + ' .js-plotly-plot').data.filter((d) => d.name === 'NK cell')"
                ".every((d) => d.marker.color === '#123456')", C)
    waits.expect_stays(lambda: _draws(page) == draws, "a colour change draws nothing again", page=page, seconds=1.0)
    assert _kept(page)
    live = page.evaluate(SIG_JS, C)
    assert _fresh(page, large_served, groupOverrides=[entry]) == live, "the same figure as a fresh load"


def test_a_hidden_legend_entry_stays_hidden_through_a_rename_and_a_colour_change(page, large_served):
    _open_large(page, large_served)
    page.evaluate("""(t) => { const g = document.querySelector(t + ' .js-plotly-plot');
        const item = Array.from(g.querySelectorAll('.legend .traces')).find((n) => n.textContent.trim() === 'NK cell');
        item.querySelector('.legendtoggle').dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }""", C)
    until(page, "(t) => document.querySelector(t + ' .js-plotly-plot').data.some((d) => d.name === 'NK cell' && d.visible === 'legendonly')", C)
    _mark(page)
    draws = _draws(page)
    _update(page, {"groupOverrides": [{"name": "NK cell", "key": NK, "label": "Natural killer", "color": "#123456"}]})
    until(page, "(t) => document.querySelector(t + ' .js-plotly-plot').data.some((d) => d.name === 'Natural killer')", C)
    waits.expect_stays(lambda: _draws(page) == draws, "nothing is drawn again", page=page, seconds=1.0)
    assert _kept(page)
    hidden = page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const group = gd.data.find((d) => d.name === 'Natural killer').legendgroup;
        return gd.data.filter((d) => d.legendgroup === group).map((d) => [d.name, d.visible ?? true, d.marker.color]); }""", C)
    assert hidden and all(v == "legendonly" and n == "Natural killer" and c == "#123456" for n, v, c in hidden), hidden


def test_a_look_change_while_a_large_draw_is_in_flight_ends_in_one_draw(page, large_served):
    _open_large(page, large_served, order={"by": "name"})
    draws = _draws(page)
    # the next draw is held after it has read its series (large-plot.js __annzarroHoldLargeDraw)
    page.evaluate("() => { window.__annzarroLargeDrawsHeld = 0; window.__annzarroHoldLargeDraw = new Promise((r) => { window.__releaseLargeDraw = r; }); }")
    # a reorder (in place since perf-a: no draw) and a group turned off, which draws the plot again (its cells are left out) ...
    _update(page, {"order": {"by": "name", "reverse": True}})
    off = {"name": "B cell", "key": ["c:B cell"], "off": True}
    _update(page, {"groupOverrides": [off]})
    until(page, "() => window.__annzarroLargeDrawsHeld === 1", None)
    # ... and while that draw is in flight, with the old names read, a rename
    _update(page, {"groupOverrides": [off, {"name": "NK cell", "key": NK, "label": "Natural killer"}]})
    page.evaluate("() => { const r = window.__releaseLargeDraw; window.__annzarroHoldLargeDraw = null; r(); }")
    until(page, "(t) => document.querySelector(t + ' .js-plotly-plot').data.some((d) => d.name === 'Natural killer')", C, timeout=60)
    waits.expect_stays(lambda: _draws(page) == draws + 1, "one completed draw, showing the last look", page=page, seconds=1.5)
    live = page.evaluate(SIG_JS, C)
    assert not any(t[0] == "B cell" for t in live), "the group turned off is not drawn"
    assert _fresh(page, large_served, order={"by": "name", "reverse": True},
                  groupOverrides=[off, {"name": "NK cell", "key": NK, "label": "Natural killer"}]) == live


LEGEND_ORDER = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return gd.data.filter((d) => d.showlegend !== false && d.legendgroup && d.legendrank < 1000).sort((a, b) => a.legendrank - b.legendrank).map((d) => d.name); }"""


def test_a_reorder_moves_the_traces_in_place_with_no_draw_and_no_positions_uploaded(page, large_served):
    """A reorder of a large plot is done in place, as in the regular plot: the legend takes the new order and the point traces
    move (Plotly.moveTraces), so the grouping's top group is drawn on top, with no full draw. The Plotly fork (annzarro/perf-a)
    keeps no calc positions for the plot's Float32 traces and knows them by their buffer range: the move uploads no positions.
    Before (0.8.3 until perf-a, LARGE_REORDER_REDRAWS) the order took one full draw."""
    page.add_init_script(f"({COUNT_UPLOADS})()")
    _open_large(page, large_served, order={"by": "name"})
    assert page.evaluate(LEGEND_ORDER, C) == sorted(TYPES)
    until(page, "(t) => { const sc = document.querySelector(t + ' .js-plotly-plot')._fullLayout._plots.xy._scene; return !!sc && !sc.dirty; }", C)
    draws = _draws(page)
    _mark(page)
    page.evaluate("() => { window.__glBytes = 0; }")
    _update(page, {"order": {"by": "name", "reverse": True}})
    until(page, "([t, want]) => JSON.stringify((%s)(t)) === JSON.stringify(want)" % LEGEND_ORDER, [C, sorted(TYPES, reverse=True)])
    points = "(t) => document.querySelector(t + ' .js-plotly-plot').data.filter((d) => d.showlegend === false && d.legendgroup && d.name !== 'Not in any group').map((d) => d.name)"
    until(page, "([t, top]) => { const p = (%s)(t); return p[p.length - 1] === top; }" % points, [C, sorted(TYPES, reverse=True)[0]])
    waits.expect_stays(lambda: _draws(page) == draws, "no full draw for a reorder", page=page, seconds=1.0)
    assert _kept(page), "the graph and every point array were kept"
    uploaded = page.evaluate("() => window.__glBytes")
    n = page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data.reduce((s, d) => s + (d.showlegend === false ? (d.x || []).length : 0), 0)", C)
    assert uploaded < 8 * n, f"the reorder uploaded {uploaded} B; the positions are {8 * n} B"
    live = page.evaluate(SIG_JS, C)
    fresh = _fresh(page, large_served, order={"by": "name", "reverse": True})
    assert fresh == live, (fresh, live)


def test_opening_a_large_plot_coloured_by_a_grouping_draws_once_in_its_colours(page, large_served):
    """A large plot coloured by a grouping that is still being computed waits for its groups and draws once, coloured
    (0.8.3: at 95.6M cells it drew every cell in grey first, 957 traces and 2.1 s, then all again in colour, 1,037 traces and
    2.5 s, and the GPU work of both was still queued when the first edit came)."""
    lines = []
    page.on("console", lambda m: lines.append(m.text) if m.text.startswith("Large cell plot:") else None)
    _open_large(page, large_served)
    waits.expect_stays(lambda: _draws(page) == 1, "one full draw at open", page=page, seconds=1.5)
    assert len(lines) == 1, lines
    traces = page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data.filter((d) => d.showlegend !== false && d.legendgroup).map((d) => d.name)", C)
    assert sorted(traces) == sorted(TYPES), "the one draw is the coloured one"
