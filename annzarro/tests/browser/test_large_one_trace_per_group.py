"""A large plot draws one point trace per group, and its edits upload no positions (Plotly fork annzarro/perf-a).

The fork takes a trace's Float32 x and y as they are (no calc positions; data known by its buffer range) and, with hover
off, builds no spatial index, so large-plot.js no longer cuts a group into traces of under 100,000 points. A synthetic
store of 450,000 cells (four categories of about 112,500 cells, a numeric column of four values) drawn in large-plot mode:

1. coloured by the category: four point traces, one per category, each a view of one X and one Y, drawn in the legend's
   order with its top entry last, and four legend entries; before, eight (two per category);
2. coloured by the number: one point trace per colour step that has points, four, not eight;
3. a reorder of the traces (Plotly.moveTraces), a colour restyle (which makes Plotly calculate every trace) and a group
   hidden with the legend upload no positions: under 64 KB to the GPU in all, against 3.6 MB of positions (8 B a point).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

import zarr  # noqa: E402

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.loading_helpers import start_server  # noqa: E402
from annzarro.tests.browser.test_gl_scene import COUNT_UPLOADS  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

N, KINDS = 450_000, ["alpha", "beta", "gamma", "delta"]
PID = "cell-plot-L"
GD = f'.tile[data-tile-id="{PID}"] .js-plotly-plot'
STRING = {"encoding-type": "string-array", "encoding-version": "0.2.0"}
ARRAY = {"encoding-type": "array", "encoding-version": "0.2.0"}
QUIET = 64 * 1024                  # bytes an edit may upload: no positions (3.6 MB here)


def _store(path):
    g = zarr.open_group(str(path), mode="w")
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    rng = np.random.default_rng(3)
    obs = g.create_group("obs")
    obs.attrs.update({"_index": "_index", "column-order": ["kind", "level"], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    index = obs.create_array("_index", shape=(N,), chunks=(1 << 17,), dtype=str)
    index[:] = np.array([f"c{i}" for i in range(N)], dtype=object)
    index.attrs.update(STRING)
    kind = obs.create_group("kind")
    kind.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
    cats = kind.create_array("categories", shape=(len(KINDS),), dtype=str)
    cats[:] = np.array(KINDS, dtype=object)
    cats.attrs.update(STRING)
    codes = kind.create_array("codes", shape=(N,), chunks=(1 << 17,), dtype="int8")
    codes[:] = (np.arange(N) % len(KINDS)).astype("int8")
    codes.attrs.update(ARRAY)
    level = obs.create_array("level", shape=(N,), chunks=(1 << 17,), dtype="float32")
    level[:] = (np.arange(N) % 4).astype("float32")
    level.attrs.update(ARRAY)
    var = g.create_group("var")
    var.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    vi = var.create_array("_index", shape=(2,), dtype=str)
    vi[:] = np.array(["g0", "g1"], dtype=object)
    vi.attrs.update(STRING)
    x = g.create_group("X")
    x.attrs.update({"shape": [N, 2], "encoding-type": "csc_matrix", "encoding-version": "0.1.0"})
    x.create_array("data", shape=(0,), dtype="float64")
    x.create_array("indices", shape=(0,), dtype="int32")
    x.create_array("indptr", shape=(3,), dtype="int32")[:] = 0
    obsm = g.create_group("obsm")
    obsm.attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    umap = obsm.create_array("X_umap", shape=(N, 2), chunks=(1 << 17, 2), dtype="float32")
    umap[:] = rng.normal(0, 4, (N, 2)).astype("float32")
    umap.attrs.update(ARRAY)
    for name in ("layers", "obsp", "uns", "varm", "varp"):
        g.create_group(name).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, config="ui:\n  defaults:\n    large_plot_points: 1000\n")
    _store(data / "groups.zarr")
    yield root, str(data / "groups.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 900})
            page.add_init_script(f"({COUNT_UPLOADS})()")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _open(page, server, colour):
    root, store = server
    plot = {"id": PID, "title": "L", "pointSize": 3, "pointOpacity": 1, "z": None,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "obs", "key": colour, "column": ""}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PID, "controlsVisible": True}],
                                               "controlState": {PID: True}, "panelConfigs": {PID: plot}}}
    enc = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    until(page, """(sel) => { const g = document.querySelector(sel);
        const sc = g && g._fullLayout && g._fullLayout._plots && g._fullLayout._plots.xy && g._fullLayout._plots.xy._scene;
        return !!(sc && !sc.dirty && g.__isLarge && g.__largeState && g.__largeState.index); }""", GD, timeout=120)


TRACES = """(sel) => { const g = document.querySelector(sel);
    const pts = g.data.filter((t) => t.meta === 'az-points');
    return { points: pts.map((t) => [t.name, t.x.length, t.x instanceof Float32Array, t.x.buffer === pts[0].x.buffer]),
             proxies: g.data.filter((t) => t.meta === 'az-legend').map((t) => [t.name, t.legendrank]) }; }"""


def _settled(page):
    until(page, "(sel) => { const sc = document.querySelector(sel)._fullLayout._plots.xy._scene; return !!sc && !sc.dirty; }", GD)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def test_a_category_is_one_point_trace_drawn_in_the_legend_order(page, server):
    _open(page, server, "kind")
    got = page.evaluate(TRACES, GD)
    assert len(got["points"]) == len(KINDS), got["points"]
    assert sum(n for _, n, _, _ in got["points"]) == N
    assert all(typed and same for _, _, typed, same in got["points"]), "views of one Float32 X"
    assert sorted(name for name, _, _, _ in got["points"]) == sorted(KINDS)
    assert sorted(got["proxies"], key=lambda p: p[1]) == [[k, i + 1] for i, k in enumerate(KINDS)]
    top = min(got["proxies"], key=lambda p: p[1])[0]
    assert [name for name, _, _, _ in got["points"]] == list(reversed(KINDS)), "the legend's order, its top entry drawn last"
    assert got["points"][-1][0] == top


def test_a_number_is_one_point_trace_per_colour_step(page, server):
    _open(page, server, "level")
    got = page.evaluate(TRACES, GD)
    assert len(got["points"]) == 4, got["points"]
    assert sum(n for _, n, _, _ in got["points"]) == N
    assert all(n == N // 4 for _, n, _, _ in got["points"]), "each of the four values is a quarter of the cells, one trace each"


def test_a_reorder_a_colour_restyle_and_a_hidden_group_upload_no_positions(page, server):
    _open(page, server, "kind")
    _settled(page)
    page.evaluate("() => { window.__glBytes = 0; }")
    # a reorder of the point traces: the top group drawn first now
    page.evaluate("""async (sel) => { const g = document.querySelector(sel);
        const at = g.data.map((t, i) => (t.meta === 'az-points' ? i : -1)).filter((i) => i >= 0);
        await Plotly.moveTraces(g, at, at.slice().reverse()); }""", GD)
    _settled(page)
    moved = page.evaluate("() => window.__glBytes")
    assert moved < QUIET, f"a reorder uploaded {moved} B"
    names = [name for name, _, _, _ in page.evaluate(TRACES, GD)["points"]]
    assert names == KINDS, "moved"
    # a colour restyle of one group: Plotly calculates every trace again
    page.evaluate("() => { window.__glBytes = 0; }")
    page.evaluate("""async (sel) => { const g = document.querySelector(sel);
        const i = g.data.findIndex((t) => t.meta === 'az-points' && t.name === 'beta');
        await Plotly.restyle(g, { 'marker.color': '#123456' }, [i]); }""", GD)
    _settled(page)
    recoloured = page.evaluate("() => window.__glBytes")
    assert recoloured < QUIET, f"a colour restyle uploaded {recoloured} B"
    # a group hidden and shown with the legend
    page.evaluate("() => { window.__glBytes = 0; }")
    for visible in ("legendonly", True):
        page.evaluate("""async ([sel, v]) => { const g = document.querySelector(sel);
            const at = g.data.map((t, i) => (t.legendgroup === 'gamma' ? i : -1)).filter((i) => i >= 0);
            await Plotly.restyle(g, { visible: v }, at); }""", [GD, visible])
        _settled(page)
    hidden = page.evaluate("() => window.__glBytes")
    assert hidden < QUIET, f"hiding and showing a group uploaded {hidden} B"
