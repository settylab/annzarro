"""Equal aspect in 3D (0.8.2): the Cell Plot's scene takes the data's own proportions.

Reported: Equal aspect did nothing in 3D. In 2D it anchors y to x; the 3D scene set no aspect mode, so Plotly drew its default
(data-proportional unless the ranges differ by more than 4 to 1) whatever the button said. Off is now a cube (each axis fills it, whatever
its range; operator, 2026-12-09). On, the scene is `aspectmode: 'data'`: each axis as
long as its range. The store has an elongated embedding (x about 40 times as long as y), so the default cube and the data's
proportions are far apart. The button switches it in place and keeps the camera.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import urllib.parse

import numpy as np
import pytest
import zarr

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "data")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CELL = "cell-plot-A"
GD = f'.tile[data-tile-id="{CELL}"] .js-plotly-plot'


def _store(path):
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), path)
    g = zarr.open_group(str(path), mode="r+")
    umap = g["obsm"]["X_umap"][:]
    elong = g["obsm"].create_array("elong", shape=(umap.shape[0], 3), dtype="float64")
    elong[:] = np.column_stack([umap[:, 0] * 40.0, umap[:, 1], umap[:, 1] * 3.0])
    elong.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(str(path))


def _make_store(path):
    _store(path)
    return str(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    # the server of test_focus_outside_subset (the code under test first on its path), on the elongated embedding
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _link(root, store, equal):
    emb = lambda column: {"type": "obsm", "key": "elong", "column": str(column)}   # noqa: E731
    cfg = {"id": CELL, "title": "t", "x": emb(0), "y": emb(1), "z": emb(2), "pointSize": 4, "pointOpacity": 1,
           "color": {"type": "none"}, "equalAspect": equal}
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": CELL, "controlsVisible": True}],
                                                 "controlState": {CELL: True}, "panelConfigs": {CELL: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


# the drawn scene: its aspect (Plotly's full layout) and the length of each axis's range
SCENE = """(s) => { const g = document.querySelector(s); const sc = g && g._fullLayout && g._fullLayout.scene;
  if (!sc || !sc.aspectratio || !g.data.length || g.data[0].type !== 'scatter3d') return null;
  const span = (a) => Math.abs(sc[a].range[1] - sc[a].range[0]);
  return { ratio: sc.aspectratio, mode: sc.aspectmode, spans: { x: span('xaxis'), y: span('yaxis'), z: span('zaxis') },
           eye: sc._scene.getCamera().eye }; }"""


def _scene(page):
    until(page, f"(s) => !!({SCENE})(s)", GD, timeout=60)
    return page.evaluate(SCENE, GD)


def _open(pw, root, store, equal):
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(_link(root, store, equal))
    page.wait_for_selector(GD, timeout=60_000)
    return browser, page


def _proportional(scene):
    """The aspect is the ranges' proportions: x:y and x:z of the aspect equal those of the spans."""
    r, s = scene["ratio"], scene["spans"]
    return abs(r["x"] / r["y"] - s["x"] / s["y"]) < 0.05 * s["x"] / s["y"] and abs(r["x"] / r["z"] - s["x"] / s["z"]) < 0.05 * s["x"] / s["z"]


def test_equal_aspect_on_draws_the_scene_in_the_proportions_of_its_data(server):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser, page = _open(pw, root, store, True)
        try:
            scene = _scene(page)
            assert scene["spans"]["x"] > 10 * scene["spans"]["y"], f"the embedding is elongated: {scene['spans']}"
            assert scene["mode"] == "data", scene
            assert _proportional(scene), scene
            assert not page.errors, page.errors
        finally:
            browser.close()


def test_equal_aspect_off_is_a_cube_whatever_the_ranges(server):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser, page = _open(pw, root, store, False)
        try:
            scene = _scene(page)
            assert scene["mode"] == "cube", scene
            assert not _proportional(scene), f"a cube is not the data's proportions: {scene}"
        finally:
            browser.close()


def test_the_button_switches_the_scene_in_place_and_keeps_the_camera(server):
    root, store = server
    with playwright.sync_playwright() as pw:
        browser, page = _open(pw, root, store, False)
        try:
            off = _scene(page)
            button = f'#equal-aspect-{CELL}'
            page.wait_for_selector(button, state="visible")
            assert page.get_attribute(button, "aria-pressed") == "false"
            page.click(button)
            until(page, f"(s) => {{ const g = document.querySelector(s); return g._fullLayout.scene.aspectmode === 'data'; }}", GD, timeout=30)
            on = _scene(page)
            assert _proportional(on), on
            assert abs(on["eye"]["x"] - off["eye"]["x"]) < 1e-6 and abs(on["eye"]["z"] - off["eye"]["z"]) < 1e-6, "the camera stays"
            page.click(button)
            until(page, f"(s) => {{ const g = document.querySelector(s); return g._fullLayout.scene.aspectmode === 'cube'; }}", GD, timeout=30)
            assert not _proportional(_scene(page))
            assert not page.errors, page.errors
        finally:
            browser.close()
