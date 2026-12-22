"""The pinned Plotly bundle draws a level-of-detail preview with the alpha of the points it leaves out.

A preview draws every k-th point. At the alpha of one point it is k times too faint, so the plot flashed between faint and
full; the fork now draws it with 1 - (1 - a) ** k (2D) and the optical depth times k (3D, depth blending). This checks the
bundle AnnZarro ships (design-091-auto-opacity.md): on a page of the app, a translucent cloud drawn as a preview covers about
what its full picture covers. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402
import urllib.parse  # noqa: E402

CLOUD = """async (kind) => {
  const n = 8000;
  const rnd = (seed) => { const a = new Float32Array(n); let q = seed; for (let i = 0; i < n; i++) { q = (q * 1664525 + 1013904223) >>> 0; a[i] = q / 4294967296; } return a; };
  const host = document.createElement('div');
  document.body.appendChild(host);
  const coverage = (gl, dark) => {
    const w = gl.drawingBufferWidth, h = gl.drawingBufferHeight, px = new Uint8Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
    let s = 0;
    for (let i = dark ? 0 : 3; i < px.length; i += 4) s += dark ? 255 - px[i] : px[i];
    return s / (w * h);
  };
  if (kind === '2d') {
    await Plotly.newPlot(host, [{ type: 'scattergl', mode: 'markers', x: rnd(1), y: rnd(2), marker: { size: 12, color: 'black', opacity: 0.1 } }],
      { width: 400, height: 300, lod: { minpoints: 1000, budget: 500, maxstride: 64, settle: 400 } });
    const scene = host._fullLayout._plots.xy._scene;
    const gl = host._fullLayout._glcanvas.data()[0].regl._gl;
    const state = scene.lod.state, stride = scene.lod.stride, preview = coverage(gl, false);
    scene.lod.settle();
    return { state, stride, preview, full: coverage(gl, false) };
  }
  await Plotly.newPlot(host, [{ type: 'scatter3d', mode: 'markers', x: rnd(1), y: rnd(2), z: rnd(3), marker: { size: 6, color: 'black', opacity: 0.1, line: { width: 0 } } }],
    { width: 400, height: 300, scene: { bgcolor: '#ffffff' } });
  const gp = host._fullLayout.scene._scene.glplot, gl = gp.gl;
  gp.objects.forEach(o => { o.discA2C = false; });
  const frame = () => { gp.dirty = true; gp.redraw(); };
  frame();
  const full = coverage(gl, true);
  gp.objects.forEach(o => { o.lodStride = 8; });
  frame();
  const thin = coverage(gl, true);
  gp.objects.forEach(o => { o.lodStride = 0; });
  return { full, thin };
}"""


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
            page = browser.new_page(viewport={"width": 900, "height": 700})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}")
            page.wait_for_function("() => typeof Plotly !== 'undefined'", timeout=60000)
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def test_a_2d_preview_covers_what_the_full_picture_covers(page):
    r = page.evaluate(CLOUD, "2d")
    assert r["state"] == "preview" and r["stride"] == 16, r
    assert r["full"] > 20, r
    # without the compensation a sixteenth of the points covers about a quarter of that
    assert 0.8 < r["preview"] / r["full"] < 1.15, r


def test_a_3d_preview_frame_covers_what_the_full_frame_covers(page):
    r = page.evaluate(CLOUD, "3d")
    assert r["full"] > 5, r
    assert 0.85 < r["thin"] / r["full"] < 1.15, r
