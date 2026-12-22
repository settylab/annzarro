"""A large Cell Plot is drawn once into the box it keeps, and what follows the draw adds no draw of its own (0.8.3, A4 leftover:
the first edit after opening 95.6M cells waited 7 s).

At tens of millions of points the GPU is still busy with a draw for seconds after Plotly has returned, and the next frame that
changes the plot waits for it: every full draw in those seconds is time the user waits (stall-diff, 50M: 8.9 s of stalled frames
with three full draws after the open, 2.1 s with one). Those draws were not needed:

- the colour controls were shown after the draw (the categorical ones are taller), the plot's box shrank, and the resize drew every
  point again (`relayout({autosize: true})`);
- the legend column was placed after the draw (its width comes from the drawn legend), and the new margin drew every point again;
- the focused cell's highlight, when the point index was ready, set the whole `shapes` array: the plot's other shapes went (the
  scale bar disappeared), and with no highlight to take off it still relaid the plot out.

The store is the grouping fixture (1,200 cells) served with ``ui.defaults.large_plot_points`` 10: every plot of it is large.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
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
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

#: every Plotly.relayout, with its keys and the plot's box when it was asked for; and the point traces drawn (GL draw calls of
#: more than one vertex) after the large draw logged
SPY = """(() => { window.__relayouts = []; window.__afterDraw = null; window.__pointDraws = 0;
  const info = console.info.bind(console);
  console.info = (...a) => { if (String(a[0]).startsWith('Large cell plot:')) window.__afterDraw = performance.now(); info(...a); };
  for (const C of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) { if (!C) continue; const f = C.prototype.drawArrays;
    C.prototype.drawArrays = function (...a) { if (window.__afterDraw !== null && a[2] > 1) window.__pointDraws += 1; return f.apply(this, a); }; }
  window.__reacts = [];
  const iv = setInterval(() => { const P = window.Plotly; if (!P || !P.relayout) return; clearInterval(iv); const r = P.relayout, re = P.react;
    P.relayout = function (gd, upd, ...rest) { window.__relayouts.push(typeof upd === 'string' ? [upd] : Object.keys(upd || {})); return r.call(this, gd, upd, ...rest); };
    // at each react: how many traces, and whether the colour controls were already laid out for a categorical colour
    P.react = function (gd, data, ...rest) { const id = (gd.id || '').replace(/^plot-container-/, ''); const box = document.getElementById('color-range-container-' + id);
      const grid = box && box.closest('.ctl-grid');
      window.__reacts.push({ traces: (data || []).length, colourShown: !!box && getComputedStyle(box).display !== 'none' && !(grid && grid.classList.contains('ctl-no-colour')),
        height: Math.round(gd.getBoundingClientRect().height) });
      return re.call(this, gd, data, ...rest); }; }, 2); })();"""


@pytest.fixture
def page(large_served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.add_init_script(SPY)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _open_large(page, served, **plot):
    _open(page, served, {P: _plot(color=by(GA), **plot), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.__isLarge; }", C)
    # the point index is ready (its hand-over is part of what must not draw again)
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!(gd.__largeState && gd.__largeState.index); }", C)


def _relayouts(page):
    return page.evaluate("() => window.__relayouts")


def test_a_large_plot_is_drawn_into_the_box_it_keeps(page, large_served):
    _open_large(page, large_served)
    reacts = [r for r in page.evaluate("() => window.__reacts") if r["traces"] > 1]
    assert reacts and reacts[-1]["colourShown"], f"the colour controls are laid out before the points are drawn: {reacts}"
    waits.expect_stays(lambda: not any("autosize" in keys for keys in _relayouts(page)),
                       "no resize after the draw: the colour controls were in place before it", page=page, seconds=1.5)
    box = page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const r = gd.getBoundingClientRect();
        return [Math.round(r.width), Math.round(r.height), Math.round(gd._fullLayout.width), Math.round(gd._fullLayout.height)]; }""", C)
    assert abs(box[0] - box[2]) <= 1 and abs(box[1] - box[3]) <= 1, box


def test_the_focused_cells_highlight_leaves_the_plots_other_shapes(page, large_served):
    """It sets or takes off its own shape only: setting the whole `shapes` array took the scale bar (or any shape) away."""
    _open_large(page, large_served)
    page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const n = (gd.layout.shapes || []).length;
        return Plotly.relayout(gd, { [`shapes[${n}]`]: { name: 'az-scalebar', type: 'line', xref: 'paper', yref: 'paper', x0: 0.8, x1: 0.9, y0: 0.05, y1: 0.05 } }); }""", C)
    shapes = "(t) => (document.querySelector(t + ' .js-plotly-plot').layout.shapes || []).map((s) => s.name).sort()"
    anchor = "(t) => { const f = (document.querySelector(t + ' .js-plotly-plot').layout.shapes || []).find((s) => s.name === 'Focused cell'); return f ? [f.xanchor, f.yanchor] : null; }"
    before = page.evaluate(anchor, C)
    page.evaluate("async (name) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedCell(name); }",
                  gstore.cell(5))
    until(page, "([t, was]) => { const f = (document.querySelector(t + ' .js-plotly-plot').layout.shapes || []).find((s) => s.name === 'Focused cell');"
                " return !!f && JSON.stringify([f.xanchor, f.yanchor]) !== JSON.stringify(was); }", [C, before])
    assert page.evaluate(shapes, C) == ["Focused cell", "az-scalebar"]
    page.evaluate("async () => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedCell(null); }")
    until(page, "(t) => !(document.querySelector(t + ' .js-plotly-plot').layout.shapes || []).some((s) => s.name === 'Focused cell')", C)
    assert page.evaluate(shapes, C) == ["az-scalebar"]


def test_the_points_are_drawn_once(page, large_served):
    """The legend is drawn and placed before the points (its column's width sets the plot's margin), so nothing after the
    large draw draws the points again: no legend placement, no resize, no highlight replot."""
    _open_large(page, large_served)
    waits.expect_stays(lambda: page.evaluate("() => window.__pointDraws") == 0,
                       "no draw of the points after the large draw logged", page=page, seconds=1.5)
    assert page.evaluate("() => window.__reacts.filter((r) => r.traces > 1).length") >= 1
