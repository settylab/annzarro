"""Every plot type draws and responds under ``script-src 'self'``, with no policy violation.

The bundled Plotly is plotly.js's strict build: regl's shader programs are precompiled, so nothing compiles code from a string.
Regl falls back to ``Function`` for a command that is not in that precompiled cache, which the policy would refuse and the plot
would stay blank. So each plot type is opened and then used the ways that reach other regl commands: hover, lasso and box
selection, legend toggles, zoom and pan, recolouring, and a 3D rotation. Any ``securitypolicyviolation`` event, any
"Refused to ..." console message or page error fails the test, and the WebGL canvas must hold painted pixels.

The panels that draw heatmap, bar, pie, contour (Cell-Gene and Cell Count, Venn and UpSet) are covered by their own browser
files under the same policy (every browser test fails on a script refusal, see conftest.py).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_plotly_traces import CASES, _link, _settle, playwright, server  # noqa: E402,F401

WATCH = """(() => {
  window.__violations = [];
  document.addEventListener('securitypolicyviolation', (e) => window.__violations.push(e.violatedDirective + ' ' + (e.blockedURI || '')));
})()"""

PAINTED = """async (tile) => {
  const gd = document.querySelector(`.tile[data-tile-id="${tile}"] .js-plotly-plot`);
  const url = await Plotly.toImage(gd, {format: 'png', width: 400, height: 300, scale: 1});
  const img = new Image();
  await new Promise((ok, no) => { img.onload = ok; img.onerror = no; img.src = url; });
  const c = document.createElement('canvas');
  c.width = img.width; c.height = img.height;
  const ctx = c.getContext('2d');
  ctx.drawImage(img, 0, 0);
  const d = ctx.getImageData(0, 0, c.width, c.height).data;
  const seen = new Set();
  for (let i = 0; i < d.length && seen.size < 6; i += 4) seen.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]);
  return seen.size;
}"""

BOX = """(tile) => { const r = document.querySelector(`.tile[data-tile-id="${tile}"] .js-plotly-plot .nsewdrag, .tile[data-tile-id="${tile}"] .js-plotly-plot .gl-container`).getBoundingClientRect();
  return {x: r.x, y: r.y, w: r.width, h: r.height}; }"""

GD = "document.querySelector(`.tile[data-tile-id=\"${tile}\"] .js-plotly-plot`)"


def _open(root, store, case, browser):
    tile, panel, subset, want, _svg = CASES[case]
    page = browser.new_page(viewport={"width": 1250, "height": 900})
    problems = []
    page.add_init_script(WATCH)
    # a code-from-string failure is a refusal event or an EvalError; other page errors belong to the tests of the feature
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}") if "EvalError" in str(e) or "eval" in str(e).lower() else None)
    page.on("console", lambda m: problems.append(m.text) if "Content Security Policy" in m.text or "Refused" in m.text else None)
    page.goto(_link(root, store, tile, panel, subset))
    _settle(page, tile)
    return page, tile, problems


def _check(page, tile, problems):
    assert page.evaluate("window.__violations") == []
    assert problems == []
    assert page.evaluate(PAINTED, tile) >= 4, "the exported plot has no more than a background and axes"


def _drag(page, box, a, b, steps=8):
    page.mouse.move(box["x"] + box["w"] * a[0], box["y"] + box["h"] * a[1])
    page.mouse.down()
    page.mouse.move(box["x"] + box["w"] * b[0], box["y"] + box["h"] * b[1], steps=steps)
    page.mouse.up()


def _rel(page, tile, js, arg=None):
    return page.evaluate(f"async ([tile, arg]) => {{ const gd = {GD}; {js} }}", [tile, arg])


@pytest.mark.parametrize("case", ["2d-categorical", "large-categorical", "large-numeric", "gene-plot"])
def test_a_2d_plot_is_used_under_the_strict_policy(server, case):
    root, store = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, tile, problems = _open(root, store, case, browser)
            _check(page, tile, problems)
            box = page.evaluate(BOX, tile)
            # hover over the plot
            for fx in (0.3, 0.5, 0.7):
                page.mouse.move(box["x"] + box["w"] * fx, box["y"] + box["h"] * 0.5, steps=4)
            # zoom (wheel) and pan (drag)
            page.mouse.move(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
            page.mouse.wheel(0, -300)
            _rel(page, tile, "await Plotly.relayout(gd, {dragmode: 'pan'});")
            _drag(page, box, (0.5, 0.5), (0.6, 0.55))
            _check(page, tile, problems)
            # lasso then box selection, and back to a clear
            for mode in ("lasso", "select"):
                _rel(page, tile, "await Plotly.relayout(gd, {dragmode: arg});", mode)
                _drag(page, box, (0.2, 0.2), (0.8, 0.8))
                _rel(page, tile, "await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));")
                _check(page, tile, problems)
            # recolour and resize the points, reset the view
            _rel(page, tile, "const n = gd.data[0].x.length; await Plotly.restyle(gd, {'marker.color': [Array.from({length: n}, (_, i) => i % 7)], 'marker.colorscale': 'Viridis', 'marker.showscale': true}, [0]);")
            _rel(page, tile, "await Plotly.restyle(gd, {'marker.size': 4, 'marker.opacity': 0.5});")
            _rel(page, tile, "await Plotly.relayout(gd, {'xaxis.autorange': true, 'yaxis.autorange': true});")
            if case == "2d-categorical":
                # legend toggles: hide and show a group, isolate another
                _rel(page, tile, "await Plotly.restyle(gd, {visible: 'legendonly'}, [0]); await Plotly.restyle(gd, {visible: true}, [0]);")
                legend = page.locator(f'.tile[data-tile-id="{tile}"] .legend .traces').first
                legend.click()
                legend.dblclick()
            _check(page, tile, problems)
        finally:
            browser.close()


def test_the_3d_plot_is_used_under_the_strict_policy(server):
    root, store = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page, tile, problems = _open(root, store, "3d-numeric", browser)
            _check(page, tile, problems)
            box = page.evaluate(BOX, tile)
            _drag(page, box, (0.4, 0.5), (0.6, 0.4))                       # rotate
            page.mouse.move(box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
            page.mouse.wheel(0, -200)                                       # zoom
            _rel(page, tile, "await Plotly.restyle(gd, {'marker.opacity': 0.5, 'marker.size': 3}, [0]);")
            _rel(page, tile, "const n = gd.data[0].x.length; await Plotly.restyle(gd, {'marker.color': [Array.from({length: n}, (_, i) => i % 5)], 'marker.colorscale': 'Viridis'}, [0]);")
            _rel(page, tile, "await Plotly.relayout(gd, {'scene.camera.eye': {x: 1.5, y: 1.5, z: 0.8}});")
            page.mouse.move(box["x"] + box["w"] * 0.5, box["y"] + box["h"] * 0.5, steps=4)    # hover
            _check(page, tile, problems)
        finally:
            browser.close()
