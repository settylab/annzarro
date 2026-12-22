"""Transparent background on a 3D plot: the re-pin gate of design-next/transparent-export.md (test 7).

LINUX-SENSITIVE: WebGL. The pixels come from the GPU path of the headless browser (SwiftShader), and the alpha of overlapping
half-transparent marks from the Plotly build's composite. Run on the new bundle at every re-pin of the plotting library: red means
`TRANSPARENT_3D = false` (utils/export-background.js) and a note to the plotly session, never a looser tolerance here.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    root, store = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 900, "height": 700})
            problems = []
            page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
            page.goto(root + "/?dataset_path=" + urllib.parse.quote(store, safe="/"))
            page.wait_for_function("() => typeof Plotly !== 'undefined'")
            yield page
            wait_for_late_errors(page)
            assert not problems, problems
        finally:
            browser.close()


#: A scatter3d of big red markers at the centre, the scene opaque on screen; exported with the option, read in the page.
EXPORT = """async ({ opacity, points, transparent }) => {
  const X = await import('/static/js/utils/plot-export.js');
  const div = document.createElement('div');
  div.style.width = '400px'; div.style.height = '300px';
  document.body.appendChild(div);
  const axis = { visible: false, range: [-2, 2] };
  await Plotly.newPlot(div, [{ type: 'scatter3d', mode: 'markers', x: points.map((p) => p[0]), y: points.map((p) => p[1]), z: points.map((p) => p[2]),
      marker: { size: 40, color: 'rgb(255,0,0)', opacity } }],
    { width: 400, height: 300, margin: { l: 0, r: 0, t: 0, b: 0 }, paper_bgcolor: '#1e1e1e',
      scene: { bgcolor: '#1e1e1e', xaxis: axis, yaxis: axis, zaxis: axis, camera: { eye: { x: 0, y: 0, z: 2.2 }, up: { x: 0, y: 1, z: 0 } } } });
  const image = await X.exportImageData(div, 'full', { format: 'png', width: 400, height: 300, scale: 1, transparent });
  const img = new Image(); img.src = image; await img.decode();
  const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const w = c.width, h = c.height;
  const at = (x, y) => Array.from(g.getImageData(x, y, 1, 1).data);
  const out = { corners: [at(0, 0), at(w - 1, 0), at(0, h - 1), at(w - 1, h - 1)], centre: at(Math.floor(w / 2), Math.floor(h / 2)) };
  Plotly.purge(div); div.remove();
  return out;
}"""


def test_3d_opaque_marks_are_opaque_and_the_corners_are_clear(page):
    got = page.evaluate(EXPORT, {"opacity": 1, "points": [[0, 0, 0]], "transparent": True})
    assert [c[3] for c in got["corners"]] == [0, 0, 0, 0], got["corners"]
    assert got["centre"][3] == 255 and got["centre"][0] >= 250, got["centre"]


def test_3d_half_transparent_marks_have_half_alpha_and_are_not_darkened(page):
    got = page.evaluate(EXPORT, {"opacity": 0.5, "points": [[0, 0, 0]], "transparent": True})
    assert [c[3] for c in got["corners"]] == [0, 0, 0, 0], got["corners"]
    assert abs(got["centre"][3] - 128) <= 2, got["centre"]
    assert got["centre"][0] >= 250, f"red is not premultiplied into the dark: {got['centre']}"


def test_3d_two_overlapping_half_transparent_marks_add_up_to_three_quarters(page):
    # the line the composite of the plotting library can break (order-independent transparency): 1 - 0.5 * 0.5 = 0.75 of 255
    got = page.evaluate(EXPORT, {"opacity": 0.5, "points": [[0, 0, 0], [0, 0, 0.2]], "transparent": True})
    assert abs(got["centre"][3] - 191) <= 3, got["centre"]


def test_3d_without_the_option_the_background_is_opaque(page):
    got = page.evaluate(EXPORT, {"opacity": 1, "points": [[0, 0, 0]], "transparent": False})
    assert [c[3] for c in got["corners"]] == [255, 255, 255, 255], got["corners"]
