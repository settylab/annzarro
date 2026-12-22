"""Every way home in a 3D point cloud gives the camera a new plot opens with (utils/scene-3d.js CLOUD_CAMERA):
"Reset camera to default", on a plot drawn fresh and on one that a link restored a turned camera into. Plotly's
own default camera is closer, and on a short canvas it cuts off the axis titles. Cell Plot and Gene Plot,
regular and large-plot mode. The 3D bar views have their own Reset camera (test_cell_gene_3d.py,
test_cell_count_3d.py).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_colour_controls import DATA_DIR, _serve  # noqa: E402

TURNED = {"eye": {"x": 0.4, "y": 0.5, "z": 2.2}, "up": {"x": 0, "y": 0, "z": 1}, "center": {"x": 0, "y": 0, "z": 0}}
NEW = [1.55, 1.55, 1.55]
EYE = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    const s = g && g._fullLayout && g._fullLayout.scene && g._fullLayout.scene._scene;
    if (!s || !s.getCamera) return null; const e = s.getCamera().eye; return [e.x, e.y, e.z]; }"""


@pytest.fixture(scope="module", params=[5_000_000, 10], ids=["regular", "large-plot"])
def server(request, tmp_path_factory):
    """The fixture with a gene-by-gene matrix, so a Gene Plot has three numeric axes."""
    import numpy as np
    import zarr
    data = tmp_path_factory.mktemp("home-camera-data")
    store = data / "fixture_small.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    g = zarr.open_group(str(store), mode="r+")
    n = g["var"]["_index"].shape[0]
    arr = g["varp"].create_array("corr", shape=(n, n), dtype="float32")
    arr[:] = np.random.default_rng(3).uniform(-1, 1, size=(n, n)).astype("float32")
    arr.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(str(store))
    home = tmp_path_factory.mktemp("home-camera")
    cfg = home / "large.yaml"
    cfg.write_text(f"ui:\n  defaults:\n    large_plot_points: {request.param}\n")
    proc, root = _serve(home, "--config", str(cfg), data_dir=data)
    yield root, str(store)
    proc.terminate()
    proc.wait(10)


def _plot(kind, camera):
    if kind == "cell-plot":
        axis = [{"type": "obsm", "key": "X_umap", "column": c} for c in ("0", "1")] + [{"type": "obs", "key": "total_counts"}]
    else:
        axis = [{"type": "varp", "key": "corr", "column": f"GENE00{i}", "locked": False} for i in range(3)]
    plot = {"id": f"{kind}-h", "x": axis[0], "y": axis[1], "z": axis[2], "color": axis[2]}
    return {**plot, "viewport3D": camera} if camera else plot


def _url(server, plot):
    root, store = server
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": plot["id"], "controlsVisible": False}],
                               "panelConfigs": {plot["id"]: plot}}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}"


def _wait_eye(page, pid, want):
    page.wait_for_function(f"([id, w]) => {{ const e = ({EYE})(id); return !!e && e.every((v, i) => Math.abs(v - w[i]) < 1e-3); }}",
                           arg=[pid, want], timeout=30000)


@pytest.mark.parametrize("start", ["first draw", "restored view"])
@pytest.mark.parametrize("kind", ["cell-plot", "gene-plot"])
def test_reset_camera_gives_the_camera_of_a_new_plot(server, kind, start):
    pid = f"{kind}-h"
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(_url(server, _plot(kind, TURNED if start == "restored view" else None)))
            _wait_eye(page, pid, list(TURNED["eye"].values()) if start == "restored view" else NEW)
            tile = f'.tile[data-tile-id="{pid}"] '
            if start == "first draw":
                page.evaluate("([s, c]) => Plotly.relayout(document.querySelector(s), {'scene.camera': c})",
                              [tile + ".js-plotly-plot", TURNED])
                _wait_eye(page, pid, list(TURNED["eye"].values()))
            page.hover(tile + ".js-plotly-plot")
            page.click(tile + ".modebar-btn[data-attr='resetDefault']")
            _wait_eye(page, pid, NEW)
        finally:
            browser.close()
