"""Automatic point size and opacity follow the area the points cover, not the whole plot rectangle.

Under Equal aspect Plotly keeps the plot rectangle and widens one axis' range, so the cells fill only part of it
(design-091-auto-opacity.md 2a). One cell plot on the 200-cell fixture in a wide window, with a steep size curve and a
small opacity level (as test_auto_point_area.py, so the tiny fixture has an overdraw to follow):

1. Equal aspect off: the fitted plot's area is the whole plot rectangle (its sizes do not move from before);
2. Equal aspect on: the area is smaller than the rectangle, and the automatic size and opacity are the rule's for it;
3. turning Equal aspect on or off changes the style through marker restyles only (no new graph), and back again gives the
   values of the whole rectangle;
4. a resize with Equal aspect on follows the new covered area with no redraw.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import time
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

PID = "cell-plot-A"
GRAPH = f'document.querySelector(\'.tile[data-tile-id="{PID}"] .js-plotly-plot\')'
STEEP = {"**/utils/point-style.js*": (("nHalf: 6000, exponent: 0.3", "nHalf: 10, exponent: 0.5"),
                                 ("level: base.level > 0 ? base.level : AUTO_OPACITY_LEVEL", "level: 0.0008"))}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 700})

            def steepen(pairs):
                def steep(route):
                    body = route.fetch().text()
                    for shipped, steep_one in pairs:
                        assert shipped in body, "constants changed: update STEEP"
                        body = body.replace(shipped, steep_one)
                    route.fulfill(body=body, content_type="text/javascript")
                return steep

            for pattern, pairs in STEEP.items():
                page.route(pattern, steepen(pairs))
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _link(root, equal):
    x = {"type": "obsm", "key": "X_umap", "column": "0"}
    y = {"type": "obsm", "key": "X_umap", "column": "1"}
    cfg = {"id": PID, "x": x, "y": y, "z": None, "equalAspect": equal,
           "color": {"type": "obs", "key": "cell_type", "column": ""}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
            "controlState": {PID: True}, "panelConfigs": {PID: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}"


# The graph's state, read in the page; the modules are loaded once (LOAD), so a wait_for_function can read it without an async call
LOAD = """async () => {
  window.__s13 = {
    ...(await import('/static/js/utils/point-style.js')),
    ...(await import('/static/js/utils/view-point-style.js')),
    ...(await import('/static/js/panels/plot-utilities/plot-make.js')),
  };
  window.__s13.state = () => {
    const m = window.__s13, g = %s;
    const pts = g.data.filter(t => t.meta !== 'az-legend' && t.meta !== 'az-colorbar'
        && !/^focused/i.test(t.name || '') && t.x && t.x.length > 1);
    const n = pts.reduce((s, t) => s + t.x.length, 0);
    const rect = g._fullLayout._size.w * g._fullLayout._size.h;
    const area = m.plotArea(g);
    const want = m.autoPointStyle(n, m.pointStyleBase(), false, area);
    const sizes = [...new Set(pts.map(t => t.marker.size))], opacities = [...new Set(pts.map(t => t.marker.opacity))];
    return { rect, area, n, equal: !!g._fullLayout.yaxis.scaleanchor, sizes, opacities, want,
             matches: sizes.length === 1 && sizes[0] === want.size && opacities.length === 1 && opacities[0] === want.opacity,
             spy: window.__azSpy ? { ...window.__azSpy } : null };
  };
}""" % GRAPH

SPY = """() => {
  const g = %s;
  const c = window.__azSpy = { draws: 0, restyles: 0 };
  for (const name of ['newPlot', 'react']) {
    const orig = Plotly[name];
    Plotly[name] = function (...a) { if (a[0] === g) c.draws++; return orig.apply(this, a); };
  }
  const scene = g._fullLayout._plots.xy._scene;
  const update = scene.scatter2d.update.bind(scene.scatter2d);
  let last = JSON.stringify(scene.markerOptions.map(o => o && o.size));
  scene.scatter2d.update = (opts) => {
    const out = update(opts);
    const now = JSON.stringify(scene.markerOptions.map(o => o && o.size));
    if (now !== last) { c.restyles++; last = now; }
    return out;
  };
}""" % GRAPH


def _state(page):
    return page.evaluate("() => window.__s13.state()")


def _until(page, condition, what):
    """Wait until `condition` (JavaScript on `s`, the graph's state) holds, then return the state."""
    try:
        page.wait_for_function("() => { const s = window.__s13.state(); return %s; }" % condition, timeout=40000)
    except playwright.TimeoutError:
        pytest.fail(f"{what}: {_state(page)}")
    return _state(page)


def _settled(page, what):
    """The state, once nothing is restyling or redrawing it any more."""
    s = _state(page)
    expect_stays(lambda: _state(page)["spy"] == s["spy"] and _state(page)["area"] == s["area"], what, page=page, seconds=1)
    return _state(page)


def _open(page, server, equal):
    page.goto(_link(server, equal))
    page.wait_for_function(f"() => {GRAPH} && {GRAPH}._fullLayout && {GRAPH}._fullLayout._plots.xy._scene", timeout=60000)
    page.evaluate(LOAD)
    return _until(page, "s.n === 200 && s.matches", "first draw")


def test_a_fitted_plot_without_equal_aspect_covers_the_whole_rectangle(page, server):
    s = _open(page, server, False)
    assert not s["equal"], s
    assert s["area"] == s["rect"], s


def test_equal_aspect_in_a_wide_panel_covers_less_and_draws_smaller_points(page, server):
    off = _open(page, server, False)
    on = _open(page, server, True)
    assert on["equal"], on
    assert on["area"] < 0.9 * on["rect"], on
    assert on["area"] > 0.05 * on["rect"], on
    assert on["sizes"][0] < off["sizes"][0], (on, off)
    assert on["matches"], on


def test_toggling_equal_aspect_restyles_the_markers_and_back_gives_the_whole_rectangle(page, server):
    start = _open(page, server, False)
    page.evaluate(SPY)
    button = page.locator(f"#equal-aspect-{PID}")
    button.scroll_into_view_if_needed()
    button.click()
    _until(page, "s.equal && s.area < 0.9 * s.rect && s.matches", "equal aspect on")
    on = _settled(page, "the restyle set off more work")
    assert on["sizes"][0] < start["sizes"][0], (on, start)
    assert on["spy"]["draws"] == 0 and on["spy"]["restyles"] >= 1, on["spy"]
    button.click()
    _until(page, "!s.equal && s.area === s.rect && s.matches", "equal aspect off")
    off = _settled(page, "the restyle set off more work")
    assert off["sizes"] == start["sizes"] and off["opacities"] == start["opacities"], (off, start)
    assert off["spy"]["draws"] == 0, off["spy"]


def test_a_resize_with_equal_aspect_follows_the_covered_area_with_no_redraw(page, server):
    before = _open(page, server, True)
    page.evaluate(SPY)
    page.set_viewport_size({"width": 450, "height": 700})      # narrow: the width, not the height, decides the covered area under Equal aspect
    _until(page, "s.rect !== %s && s.matches" % before["rect"], "resized")
    after = _settled(page, "the restyle set off more work")
    assert after["area"] != before["area"], (after, before)
    assert after["spy"]["draws"] == 0, after["spy"]
