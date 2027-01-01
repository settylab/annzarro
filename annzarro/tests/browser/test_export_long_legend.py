"""An image grows for a legend longer than the plot, and its background grows with it: no strip of another kind at the lower edge.
The user colors a Cell Plot by a column of 24 groups and saves it, by the Export button or by `annzarro export`.

Real server and real browser. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import io
import json

import anndata
import numpy as np
import pandas as pd
import pytest
from PIL import Image

from annzarro.tests.browser.test_memory_guard import STORE as SMALL, _serve
from annzarro.tests.browser.test_plot_options import A, B, _cfgs, _menu, page, playwright  # noqa: F401  (`page` is a fixture)
from annzarro.tests.browser import test_plot_options as options
from annzarro.tests.integration.test_export_headless import cli
from annzarro.tests.ui_helpers import wait_until_settled

BUTTON = "[data-popover='plot-options'] .az-pop-export-btn[data-format='{}'][data-how='full']"
WIDTH, HEIGHT = 900, 420
GROUPS = {"type": "obs", "key": "many", "column": ""}
PAPER = {"white": (255, 255, 255), "a color of its own": (250, 240, 210)}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """The small dataset with a column of 24 groups."""
    data = anndata.read_zarr(SMALL)
    data.obs["many"] = pd.Categorical([f"group {i % 24:02d}" for i in range(data.n_obs)])
    path = tmp_path_factory.mktemp("many") / "many.zarr"
    data.write_zarr(path)
    return path


@pytest.fixture(scope="module")
def server(store, tmp_path_factory):
    root, proc = _serve(tmp_path_factory, data_dir=str(store.parent))
    yield root
    proc.terminate()
    proc.wait(10)


def _plot(space, scale, paper="white", transparent=False):
    more = {"z": {"type": "obsm", "key": "X_umap", "column": "0"}} if space else {}
    color = {} if paper == "white" else {"bgColor": "#%02x%02x%02x" % PAPER[paper]}
    return {"color": GROUPS, "equalAspect": False, "exportWidth": WIDTH, "exportHeight": HEIGHT, "scaleExport": scale == 2, "exportTransparent": transparent, **more, **color}


def _pixels(page, data, svg):  # noqa: F811
    """The picture as a reader sees it, with its own transparency."""
    if not svg:
        return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))
    drawn = page.evaluate("""async (text) => { const img = new Image(); img.src = 'data:image/svg+xml;base64,' + text; await img.decode();
        const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight; c.getContext('2d').drawImage(img, 0, 0); return c.toDataURL('image/png'); }""", base64.b64encode(data).decode())
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(drawn.split(",", 1)[1]))).convert("RGBA"))


def _whole(pixels, scale, paper="white"):
    height, width = pixels.shape[:2]
    assert width == WIDTH * scale and height > (HEIGHT + 20) * scale, ("the case: the legend is longer than the plot", pixels.shape)
    assert (pixels[..., 3] == 255).all(), f"{int((pixels[..., 3] < 255).any(1).sum())} rows of {height} let the page behind them through"
    for y in (0, HEIGHT * scale - 1, height - 1):
        assert tuple(pixels[y, 1, :3]) == PAPER[paper], y


def _saved(page, server, store, config, format):  # noqa: F811
    options.STORE, before = str(store), options.STORE
    try:
        page.goto(options._link(server, _cfgs(config)))
    finally:
        options.STORE = before
    page.wait_for_function("(a) => { const g = document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`); return !!(g && g._fullLayout && g.calcdata && g.querySelector('.legend')); }", arg=A, timeout=60000)
    wait_until_settled(page)
    _menu(page, A)
    with page.expect_download(timeout=90000) as got:
        page.locator(BUTTON.format(format)).first.click()
    with open(got.value.path(), "rb") as file:
        return file.read()


@pytest.mark.parametrize("space,scale,format,paper", [(False, 1, "png", "white"), (False, 2, "png", "white"), (False, 1, "svg", "white"), (False, 2, "svg", "white"),
                                                      (True, 1, "png", "white"), (True, 2, "png", "white"), (False, 1, "png", "a color of its own")])
def test_the_background_reaches_the_lower_edge(page, server, store, space, scale, format, paper):  # noqa: F811
    data = _saved(page, server, store, _plot(space, scale, paper), format)
    _whole(_pixels(page, data, format == "svg"), 1 if format == "svg" else scale, paper)


@pytest.mark.parametrize("format", ["png", "svg"])
def test_a_transparent_image_stays_transparent_to_the_lower_edge(page, server, store, format):  # noqa: F811
    """Holds what is right already."""
    pixels = _pixels(page, _saved(page, server, store, _plot(False, 1, transparent=True), format), format == "svg")
    assert pixels.shape[0] > HEIGHT + 20 and not pixels[[0, HEIGHT - 1, HEIGHT + 1, -1], 1, 3].any(), pixels.shape


def test_a_jpeg_has_no_dark_strip(page, server, store):  # noqa: F811
    pixels = _pixels(page, _saved(page, server, store, _plot(False, 1), "jpeg"), False)
    assert pixels.shape[0] > HEIGHT + 20 and pixels[-1, 1, :3].min() > 250, pixels[-1, 1]


def test_the_image_as_shown_too(page, server, store):  # noqa: F811
    """Holds what is right already: this one brings its own background. The user copies what stands on the screen, in a low window."""
    page.set_viewport_size({"width": 1500, "height": 560})
    _saved(page, server, store, _plot(False, 1), "png")
    got = page.evaluate("""async (a) => { const X = await import('/static/js/utils/plot-export.js'), gd = document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`);
        return [await X.exportImageData(gd, 'shown', { format: 'png' }), gd._fullLayout.height]; }""", A)
    pixels = _pixels(page, base64.b64decode(got[0].split(",", 1)[1]), False)
    assert pixels.shape[0] > got[1] + 20 and (pixels[..., 3] == 255).all(), (pixels.shape, got[1])


@pytest.mark.parametrize("scale", [1, 2])
def test_the_command_writes_the_same(page, server, store, tmp_path, scale):  # noqa: F811
    bars = {"id": "cell-count-c", "version": 1, "mode": "bar", "x": {"source": {"type": "obs", "key": "leiden", "column": ""}}, "split": {"source": GROUPS}}
    factors = [{"source": {"type": "obs", "key": key, "column": ""}} for key in ("leiden", "many")]
    grouping = {"id": "cell-grouping-g", "title": "Two factors", "version": 1, "partitionings": factors}
    rings = {"id": "cell-count-r", "version": 1, "mode": "pie", "x": {"source": {"type": "cell-group", "key": grouping["id"]}}, "rings": {"by": "factors"}}
    configs = {**_cfgs(_plot(False, scale), {**_plot(True, scale)}), **{c["id"]: c for c in (bars, rings, grouping)}}
    tiles = [{"type": "tile", "id": i} for i in configs]
    layout = {"v": 1, "controlState": {}, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 20}] * 5, "children": tiles}], "panelConfigs": configs}
    (tmp_path / "set.json").write_text(json.dumps({"name": "s", "view": {"v": 1, "layout": layout}}))
    for format, ids in (("png", [A, B, bars["id"], rings["id"]]), ("svg", [A, bars["id"], rings["id"]])):
        done = cli([str(store), "--panel-set", str(tmp_path / "set.json"), *[word for pid in ids for word in ("--panels", pid)], "--format", format, "--background", "opaque", "--width", str(WIDTH), "--height", str(HEIGHT), "--scale", str(scale), "--out", str(tmp_path / format) + "/"], tmp_path)
        assert done.returncode == 0, done.stderr
        page.goto(server)
        for pid in ids:
            (path,) = (tmp_path / format).glob(f"{pid}*.{format}")
            _whole(_pixels(page, path.read_bytes(), format == "svg"), 1 if format == "svg" else scale)
