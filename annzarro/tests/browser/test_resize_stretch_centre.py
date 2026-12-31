"""Under Equal aspect the stretched picture of a resize stands where the fit will draw it: two cells hold their place and distance.

static/js/panels/plot-utilities/resize-stretch.js. The page's CPU is slowed, so that the plot of 1,200 cells is stretched; where two
cells stand on screen is read while the stretch is on and again after the one fit.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser import test_focus_outside_subset as _focus
from annzarro.tests.browser.test_large_plot_resize_stretch import page  # noqa: F401 (the fixture)
from annzarro.tests.browser.test_names_dataset_scope import _serve
from annzarro.tests.browser.test_resize_stretch_divider import _make_store

PLOT = "cell-plot-A"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _link(root, store, color):
    emb = lambda c: {"type": "obsm", "key": "X_umap", "column": str(c)}   # noqa: E731
    config = {"id": PLOT, "title": PLOT, "x": emb(0), "y": emb(1), "z": None, "pointSize": 6, "pointOpacity": 1, "color": color, "equalAspect": True}
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {PLOT: True}, "panelConfigs": {PLOT: config},
            "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}]}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


# where two places of the data stand in the plot's element, through the stretch if one is on
PLACES = """(at) => { const g = document.querySelector('.js-plotly-plot'), L = g._fullLayout, el = g.querySelector(':scope > .plot-container');
  const m = new DOMMatrix(el.style.transform || 'none');
  return at.map(([x, y]) => { const q = m.transformPoint(new DOMPoint(L.margin.l + L.xaxis.l2p(x), L.margin.t + L.yaxis.l2p(y))); return [q.x, q.y]; }); }"""
# two cells near the middle of what is shown
CELLS = """() => { const L = document.querySelector('.js-plotly-plot')._fullLayout;
  const at = (a, f) => a.range[0] + f * (a.range[1] - a.range[0]);
  return [[at(L.xaxis, 0.45), at(L.yaxis, 0.45)], [at(L.xaxis, 0.55), at(L.yaxis, 0.55)]]; }"""
STILL = """([w, h]) => { const g = document.querySelector('.js-plotly-plot');
  return !g.querySelector(':scope > .plot-container').style.transform && g._fullLayout.width === w && g._fullLayout.height === h; }"""


def _size(page, width, height):
    page.evaluate("([w, h]) => { const g = document.querySelector('.js-plotly-plot'); g.style.width = w + 'px'; g.style.flex = '0 0 ' + h + 'px'; }", [width, height])


def _fitted(page, width, height):
    _size(page, width, height)
    page.wait_for_function(STILL, arg=[width, height], timeout=30000)
    page.wait_for_function("() => { const s = JSON.parse(window.annzarroPlotState()); return s.pending === 0 && !s.loading; }", timeout=30000)


# the plot is a flex child of its tile's column: its height is set by the flex basis
BASE = (800, 560)
CHANGES = {"wider": (1000, 560), "narrower": (560, 560), "higher": (800, 700), "lower": (800, 460), "both": (560, 470)}


@pytest.mark.parametrize("color", [{"type": "none"}, {"type": "obs", "key": "batch"}], ids=["no legend", "legend at the right"])
@pytest.mark.parametrize("zoomed", [False, True], ids=["whole", "zoomed"])
def test_two_cells_stand_where_the_fit_will_draw_them(page, served, zoomed, color):
    root, store = served
    page.goto(_link(root, store, color))
    page.wait_for_function("() => { const g = document.querySelector('.js-plotly-plot'); return g && g._fullLayout && (g.data || []).length; }", timeout=60000)
    page.context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": 6})
    _fitted(page, *BASE)
    if zoomed:
        page.evaluate("""() => { const g = document.querySelector('.js-plotly-plot'), L = g._fullLayout;
            const half = (a) => { const m = (a.range[0] + a.range[1]) / 2, d = (a.range[1] - a.range[0]) / 4; return [m - d, m + d]; };
            return Plotly.relayout(g, {'xaxis.range': half(L.xaxis), 'yaxis.range': half(L.yaxis)}); }""")
        page.wait_for_function("() => !!document.querySelector('.js-plotly-plot').__azZoom", timeout=10000)
    far = {}
    for name, (width, height) in CHANGES.items():
        _fitted(page, *BASE)
        cells = page.evaluate(CELLS)
        _size(page, width, height)
        during = page.wait_for_function("(at) => document.querySelector('.js-plotly-plot > .plot-container').style.transform ? (" + PLACES + ")(at) : false",
                                        arg=cells, timeout=10000).json_value()
        page.wait_for_function(STILL, arg=[width, height], timeout=30000)
        page.wait_for_function("() => { const s = JSON.parse(window.annzarroPlotState()); return s.pending === 0 && !s.loading; }", timeout=30000)
        after = page.evaluate(PLACES, cells)
        far[name] = max(abs(d[i] - a[i]) for d, a in zip(during, after) for i in (0, 1))
    assert all(v <= 6 for v in far.values()), far
