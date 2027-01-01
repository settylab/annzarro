"""Points of a 3D plot with marker opacity below 1 are blended by depth, whatever their order.

Stock gl-plot3d draws a transparent scatter3d as triangles in index order with "over" blending and no depth sort, so
a point in front is composited under the points drawn before it. The plotly.js fork the bundle is built from has
order-independent transparency (``scene.oit``), which AnnZarro asks for in every scene (utils/scene-points.js), so the nearer point wins. The scene is two single points at the same screen
position, a red one at z=+0.5 and a blue one at z=-0.5, markers 60 px, opacity 0.5, orthographic, seen from +z
and from -z, with the traces (and, in one trace, the points) in both orders. Whatever the order, the nearer point
must be the one that dominates the pixel: from +z red over blue, from -z blue over red.

Needs Playwright with Chromium (like test_plotly_traces.py).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import _serve, until  # noqa: E402


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


# draws the scene, exports it as a PNG, and returns the mean RGB of the 11 x 11 block at its centre
CENTRE = """async ([mode, order, eyeZ]) => {
  const div = document.createElement('div');
  div.style.cssText = 'position:fixed;left:0;top:0;width:400px;height:400px;background:#fff';
  document.body.appendChild(div);
  const pt = (z, colour) => ({ x: 0, y: 0, z, colour });
  const front = pt(0.5, 'rgb(255,0,0)'), back = pt(-0.5, 'rgb(0,0,255)');
  const trace = (ps) => ({ type: 'scatter3d', mode: 'markers', x: ps.map(p => p.x), y: ps.map(p => p.y), z: ps.map(p => p.z),
    marker: { size: 60, opacity: 0.5, color: ps.map(p => p.colour) }, showlegend: false, hoverinfo: 'skip' });
  const ps = order === 'front-first' ? [front, back] : [back, front];
  const data = mode === 'two' ? ps.map(p => trace([p])) : [trace(ps)];
  const { withScenePoints } = await import('/static/js/utils/scene-points.js');
  await Plotly.newPlot(div, data, withScenePoints({ width: 400, height: 400, margin: { l: 0, r: 0, t: 0, b: 0 },
    scene: { xaxis: { visible: false, range: [-1, 1] }, yaxis: { visible: false, range: [-1, 1] }, zaxis: { visible: false, range: [-1, 1] },
      aspectmode: 'cube', camera: { eye: { x: 0, y: 0, z: eyeZ }, up: { x: 0, y: 1, z: 0 }, projection: { type: 'orthographic' } } } }),
    { displayModeBar: false });
  const url = await Plotly.toImage(div, { format: 'png', width: 400, height: 400 });
  const img = new Image(); img.src = url; await img.decode();
  const c = document.createElement('canvas'); c.width = 400; c.height = 400;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const d = g.getImageData(195, 195, 11, 11).data;
  const m = [0, 0, 0];
  for (let i = 0; i < d.length; i += 4) for (let k = 0; k < 3; k++) m[k] += d[i + k] / 121;
  Plotly.purge(div); div.remove();
  return m;
}"""


@pytest.mark.parametrize("mode,order", [("two", "front-first"), ("two", "back-first"), ("one", "front-first"), ("one", "back-first")],
                         ids=["two-traces-front-first", "two-traces-back-first", "one-trace-front-first", "one-trace-back-first"])
def test_nearer_point_dominates(root, mode, order):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 700, "height": 700})
        page.goto(root)
        until(page, "() => !!window.Plotly")
        from_front = page.evaluate(CENTRE, [mode, order, 2.5])     # looking from +z: red is nearer
        from_back = page.evaluate(CENTRE, [mode, order, -2.5])     # looking from -z: blue is nearer
        browser.close()
    assert from_front[0] > from_front[2] + 40, f"seen from +z the red point should dominate, got {from_front}"
    assert from_back[2] > from_back[0] + 40, f"seen from -z the blue point should dominate, got {from_back}"
