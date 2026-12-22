"""A flat axis draws: a column that is constant, or constant but for float noise, on an axis of a 3D or a 2D Cell Plot (operator, 2026-12-09).

A diffusion map's first eigenvector (obsm DM_EigenVectors, component 0) is constant but for float noise: 886 values within 3e-15 of
-0.0107664. Plotly pads an axis only when its range is exactly one value, so the GL scene got a range 3e-15 wide, collapsed in float32,
and drew nothing: a white canvas, no axes, no error. The axis is now given a padded range around the value (all the points on a plane,
as Plotly's 2D does for a constant column), and a scene that still has an axis it cannot draw says so (tests/js/scene-host.test.mjs).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os
import shutil
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.test_axis_title_restore import _start  # noqa: E402
from annzarro.tests.browser.test_memory_guard import DATA_DIR, _serve, until  # noqa: E402

PID = "cell-plot-A"
# the value and the noise of DM_EigenVectors[:, 0] in the operator's dataset
LEVEL, NOISE = -0.010766389836438456, 5e-16


@pytest.fixture(scope="module")
def flat_store(tmp_path_factory):
    """The 200-cell fixture with obsm X_flat: column 0 exactly constant, 1 constant but for float noise, 2 an ordinary spread, 3 a spread."""
    import numpy as np
    import zarr
    data = tmp_path_factory.mktemp("flat-data")
    store = data / "fixture_small.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    g = zarr.open_group(str(store), mode="r+")
    n = g["obs"]["_index"].shape[0]
    rng = np.random.default_rng(3)
    m = np.empty((n, 4), dtype="float64")
    m[:, 0] = 2.5
    m[:, 1] = LEVEL + (np.arange(n) % 7) * NOISE
    m[:, 2:] = rng.normal(size=(n, 2))
    m[:, 3] *= 100          # a spread 100 times the other's: Equal aspect off must still draw a cube
    arr = g["obsm"].create_array("X_flat", shape=m.shape, dtype="float64")
    arr[:] = m
    arr.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(str(store))
    return data, str(store)


@pytest.fixture(scope="module")
def server(tmp_path_factory, flat_store):
    root, proc = _serve(tmp_path_factory, data_dir=str(flat_store[0]))
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 800})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _open(page, root, store, columns, three_d, color=None, equal=None):
    def axis(c):
        return {"type": "obsm", "key": "X_flat", "column": str(c)}
    cfg = {"id": PID, "x": axis(columns[0]), "y": axis(columns[1]), "z": axis(columns[2]) if three_d else None,
           "color": color or {"type": "obs", "key": "cell_type", "column": ""}}
    if equal is not None:
        cfg["equalAspect"] = equal
    layout = {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}], "controlState": {PID: True},
              "panelConfigs": {PID: cfg}}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 1, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")


GD = f"document.querySelector('.tile[data-tile-id=\"{PID}\"] .js-plotly-plot')"
# a drawn scene: three axes with a finite range of some width, the points and the GL scene's own bounds
SCENE = """() => { const gd = %s; const fl = gd && gd._fullLayout; const s = fl && fl.scene; if (!s || !s.xaxis || !s.xaxis.range || !s._scene) return null;
    const gl = s._scene.glplot; if (!gl) return null;
    const ranges = ['x', 'y', 'z'].map(a => s[a + 'axis'].range);
    const b = gl.axesPixels || gl.bounds || gl.dataBounds || [];
    return { ranges, gl: JSON.stringify(gl.dataBounds || null), points: gd.data.some(t => t.type === 'scatter3d' && t.x && t.x.length > 1) }; }""" % GD
# the picture the plot makes: how many of its pixels are not the background
INK = """async () => { const gd = %s; const url = await Plotly.toImage(gd, { format: 'png', width: 600, height: 400 });
    const img = new Image(); img.src = url; await img.decode();
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(img, 0, 0);
    const d = x.getImageData(0, 0, c.width, c.height).data; let ink = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 0 && (d[i] < 235 || d[i + 1] < 235 || d[i + 2] < 235)) ink++;
    return ink; }""" % GD


@pytest.mark.parametrize("flat", [0, 1], ids=["exactly-constant", "constant-but-for-noise"])
@pytest.mark.parametrize("axis", [0, 1, 2], ids=["on-x", "on-y", "on-z"])
def test_a_3d_plot_with_a_flat_axis_draws(page, server, flat_store, flat, axis):
    columns = [2, 3, 3]
    columns[axis] = flat
    _open(page, server, flat_store[1], columns, True)
    until(page, SCENE, timeout=60)
    got = page.evaluate(SCENE)
    assert got["points"]
    for a, (lo, hi) in zip("xyz", got["ranges"]):
        assert lo == lo and hi == hi and abs(hi - lo) > 1e-6 * max(abs(lo), abs(hi), 1e-300), f"{a} axis range [{lo}, {hi}] cannot be drawn"
    lo, hi = got["ranges"][axis]
    assert lo < (2.5 if flat == 0 else LEVEL) < hi, "the flat axis has its value in the middle of its range"
    assert until(page, INK, timeout=30) > 500, "the scene draws something: axes, ticks and the points"


@pytest.mark.parametrize("flat", [0, 1], ids=["exactly-constant", "constant-but-for-noise"])
def test_a_2d_plot_with_a_flat_axis_draws(page, server, flat_store, flat):
    _open(page, server, flat_store[1], [flat, 2, 3], False)
    until(page, f"() => {{ const g = {GD}; return !!(g && g._fullLayout && g._fullLayout.xaxis && g._fullLayout.xaxis.range && g.data.some(t => t.x && t.x.length > 1)); }}", timeout=60)
    lo, hi = page.evaluate(f"() => {GD}._fullLayout.xaxis.range")
    # a constant axis is padded; one constant but for noise is drawn as it is (2D works in float64), its noise filling the axis
    assert hi > lo and (flat == 1 or abs(hi - lo) > 0.1), f"x range [{lo}, {hi}]"
    assert lo <= (2.5 if flat == 0 else LEVEL) <= hi
    assert until(page, INK, timeout=30) > 500


@pytest.mark.parametrize("three_d", [False, True], ids=["2d", "3d"])
@pytest.mark.parametrize("flat", [0, 1], ids=["exactly-constant", "constant-but-for-noise"])
def test_a_flat_column_as_the_colour_draws(page, server, flat_store, flat, three_d):
    _open(page, server, flat_store[1], [2, 3, 3], three_d, {"type": "obsm", "key": "X_flat", "column": str(flat)})
    until(page, f"() => {{ const g = {GD}; return !!(g && g._fullLayout && g.data.some(t => t.marker && t.marker.cmin !== undefined && t.x && t.x.length > 1)); }}", timeout=60)
    cmin, cmax = page.evaluate(f"() => {{ const m = {GD}.data.find(t => t.marker && t.marker.cmin !== undefined).marker; return [m.cmin, m.cmax]; }}")
    assert cmin == cmin and cmax == cmax and cmax >= cmin
    assert until(page, INK, timeout=30) > 500


ASPECT = "() => { const s = %s._fullLayout.scene; return s && s.aspectratio ? [s.aspectmode, s.aspectratio.x, s.aspectratio.y, s.aspectratio.z] : null; }" % GD


@pytest.mark.parametrize("flat", [0, 1], ids=["exactly-constant", "constant-but-for-noise"])
@pytest.mark.parametrize("axis", [0, 1, 2], ids=["on-x", "on-y", "on-z"])
def test_equal_aspect_on_with_a_flat_axis_still_draws_a_box(page, server, flat_store, flat, axis):
    """Plotly's 'data' aspect comes from the data bounds, not the ranges: a flat axis was a sliver (x 2e-9 of y) and nothing was drawn."""
    columns = [2, 3, 3]
    columns[axis] = flat
    _open(page, server, flat_store[1], columns, True, equal=True)
    until(page, SCENE, timeout=60)
    mode, *ratio = until(page, ASPECT, timeout=30)
    assert all(r == r and r > 0 for r in ratio), (mode, ratio)
    assert max(ratio) == pytest.approx(1.0)
    assert ratio[axis] > 0.5, f"the flat axis is as wide as the widest of the others, not a sliver: {mode} {ratio}"
    assert until(page, INK, timeout=30) > 500


@pytest.mark.parametrize("equal", [None, False], ids=["default", "off"])
def test_equal_aspect_off_is_a_cube_even_when_the_ranges_differ(page, server, flat_store, equal):
    """Plotly's own 'auto' is data-proportional unless the ranges differ by more than 4 to 1."""
    _open(page, server, flat_store[1], [2, 2, 3], True, equal=equal)      # spans about 6 and 600 (x and y are the same column)
    until(page, SCENE, timeout=60)
    assert until(page, ASPECT, timeout=30) == ["cube", 1, 1, 1]


SCALE = "() => { const s = %s._fullLayout.scene._scene; return s && s.dataScale ? Array.from(s.dataScale) : null; }" % GD
# the first trace that has points, and what it holds on each axis
TRACE = """() => { const gd = %s; const t = gd.data.find(t => t.type === 'scatter3d' && t.x && t.x.length > 1);
    return { x: Array.from(t.x).slice(0, 200), annotations: (gd._fullLayout.scene.annotations || []).length }; }""" % GD


@pytest.mark.parametrize("flat", [0, 1], ids=["exactly-constant", "constant-but-for-noise"])
@pytest.mark.parametrize("axis", [0, 1, 2], ids=["on-x", "on-y", "on-z"])
def test_a_flat_axis_is_scaled_like_the_others_so_the_labels_do_not_spin(page, server, flat_store, flat, axis):
    """gl3d scales an axis by 1 / its data span and orients every title and tick label from the projected unit vector of the scaled axes: the
    noisy column (span 3e-15) was scaled by 3e14 against about 1 for the others and the labels of its axis and its neighbours spun from frame to
    frame, from any camera (operator, 2026-12-09)."""
    columns = [2, 3, 3]
    columns[axis] = flat
    _open(page, server, flat_store[1], columns, True)
    until(page, SCENE, timeout=60)
    scale = until(page, SCALE, timeout=30)
    others = [s for i, s in enumerate(scale) if i != axis]
    assert 1e-6 < scale[axis] / min(others) < 1e6 and 1e-6 < scale[axis] / max(others) < 1e6, scale


def test_the_points_of_a_noisy_flat_axis_keep_their_values(page, server, flat_store):
    """Only the scale is fixed (annotations in the bounds): hover, copies and exports read the trace's own values."""
    _open(page, server, flat_store[1], [1, 2, 3], True)
    until(page, SCENE, timeout=60)
    got = page.evaluate(TRACE)
    assert got["annotations"] == 2, "the two invisible anchors"
    assert len(set(got["x"])) > 1, "the noise is still in the values"
    assert all(abs(v - LEVEL) < 1e-12 for v in got["x"])


@pytest.fixture(scope="module")
def large_server(tmp_path_factory, flat_store):
    """The same store served with large_plot_points 100: its 200 cells are a large plot."""
    proc, root = _start(tmp_path_factory.mktemp("home"), 100, data_dir=str(flat_store[0]))
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("flat", [0, 1], ids=["exactly-constant", "constant-but-for-noise"])
def test_a_large_3d_plot_with_a_flat_axis_is_scaled_like_the_others_too(page, large_server, flat_store, flat):
    """The large path builds its layout before any series is drawn; it must get the same flat-axis scale and anchors."""
    _open(page, large_server, flat_store[1], [flat, 2, 3], True)
    until(page, f"() => {{ const g = {GD}; return !!(g && g.__isLarge && g._fullLayout && g._fullLayout.scene && g._fullLayout.scene._scene && g._fullLayout.scene.xaxis.range); }}", timeout=60)
    scale = until(page, SCALE, timeout=30)
    assert 1e-6 < scale[0] / scale[1] < 1e6 and 1e-6 < scale[0] / scale[2] < 1e6, scale
    lo, hi = page.evaluate(f"() => {GD}._fullLayout.scene.xaxis.range")
    assert abs((hi - lo) - 1) < 1e-9, "the flat axis is one data unit wide"
    assert until(page, INK, timeout=30) > 500
