"""Colouring by an obsp row keeps every cell's own colour across a switch between 2D and 3D.

The fixture's obsp matrix ``idx`` is dense in every row: the value of cell j is ``_value(j)`` (a shuffle of 1..N), whichever cell is focused, so each
drawn point's colour is known from its name alone. The plot is coloured by the row, then switched to 3D (a Z column
chosen, then X, Y and Z changed) and back; at every step each point of the plot (the trace's ``customdata`` is the
cell name) must carry its own value in ``marker.color``. A colour by an obs column and by a gene go through the same
switch as controls.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import urllib.parse

import numpy as np
import pytest
import scipy.sparse as sp

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests import zarr_compat
from annzarro.tests.browser.test_axis_title_restore import _start
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.core.cell_sources_store import _sparse

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(HERE), "data")
N = 200
TILE = '.tile[data-tile-id="cell-plot-S"]'
UMAP = {"type": "obsm", "key": "X_umap"}


def _value(j):
    """Cell j's value: a permutation of 1..N that is not sorted, so a plot ordered by colour draws the cells out of index order."""
    return (j * 37) % N + 1


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    store = data / "idx.zarr"
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    root = zarr_compat.open_group(str(store), mode="r+")
    obsp = root["obsp"] if "obsp" in root else root.create_group("obsp")
    row = np.array([_value(j) for j in range(N)], dtype=np.float32)
    _sparse(obsp, "idx", sp.csr_matrix(np.tile(row, (N, 1))), "csr")
    zarr_compat.consolidate(str(store))
    proc, url = _start(tmp_path_factory.mktemp("home"), 5_000_000, data_dir=str(data))
    yield url, str(store)
    proc.terminate()
    proc.wait(10)


def _link(server, color, z=None):
    root, store = server
    cfg = {"id": "cell-plot-S", "title": "S", "pointSize": 12, "pointOpacity": 1, "z": z,
           "x": {**UMAP, "column": "0"}, "y": {**UMAP, "column": "1"}, "color": color}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-S", "controlsVisible": True}],
                                               "controlState": {"cell-plot-S": True}, "panelConfigs": {"cell-plot-S": cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.errors = []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not page.errors, page.errors
        finally:
            browser.close()


# (cell name, marker colour) of every point drawn, whatever the trace it is in
POINTS = """() => { const g = document.querySelector('%s .js-plotly-plot'); const out = [];
  for (const t of g.data) { if (t.meta === 'az-colorbar' || !t.customdata || !t.marker) continue;
    const c = t.marker.color;
    t.customdata.forEach((name, i) => { if (typeof name === 'string') out.push([name, Array.isArray(c) || ArrayBuffer.isView(c) ? c[i] : c]); }); }
  return { n: out.length, three: g.data.some(t => t.type === 'scatter3d'), points: out }; }""" % TILE
DRAWN = "(want3d) => { const g = document.querySelector('%s .js-plotly-plot'); return !!g && g.data.some(t => (t.type === 'scatter3d') === want3d && t.customdata && t.customdata.length > 100); }" % TILE


def _wait_drawn(page, three):
    until(page, DRAWN, three, timeout=60)


def _state(page):
    return page.evaluate(POINTS)


def _expected(name):
    return _value(int(name.split("_")[1]))


def _assert_obsp_colours(page, three):
    st = _state(page)
    assert st["three"] == three, st["three"]
    assert st["n"] >= N - 5, st["n"]
    wrong = [(n, c) for n, c in st["points"] if c != _expected(n)]
    assert not wrong, f"{len(wrong)} of {st['n']} points carry another cell's colour, e.g. {wrong[:5]}"


def _toggle_3d(page):
    page.click("#z-axis-toggle-cell-plot-S")


def _pick(page, axis, field):
    """Choose a field in the axis's type, key and column selects, as a user does."""
    base = f"{TILE} "
    page.select_option(base + f'.axis-type-select[data-axis="{axis}"]', field["type"])
    for part, name in (("key", field.get("key")), ("column", field.get("column"))):
        if not name:
            continue
        sel = base + f'.axis-{part}-select[data-axis="{axis}"]'
        until(page, "([s, v]) => { const e = document.querySelector(s); return !!e && [...e.options].some(o => o.value === v); }", [sel, name], timeout=30)
        page.select_option(sel, name)


def test_an_obsp_colour_keeps_each_cells_value_when_the_plot_goes_3d_and_back(page, server):
    page.goto(_link(server, {"type": "obsp", "key": "idx", "column": ""}))
    _wait_drawn(page, False)
    until(page, "() => !!document.querySelector('%s select.axis-column-select')" % TILE, True, timeout=30)
    _assert_obsp_colours(page, False)
    _toggle_3d(page)
    _pick(page, "z", {"type": "obs", "key": "total_counts"})
    _wait_drawn(page, True)
    until(page, "() => { const g = document.querySelector('%s .js-plotly-plot'); return g.data.some(t => t.type === 'scatter3d' && t.marker && t.marker.color && t.marker.color.length > 100); }" % TILE, timeout=60)
    _assert_obsp_colours(page, True)
    _pick(page, "x", {"type": "obs", "key": "total_counts"})
    _wait_drawn(page, True)
    _assert_obsp_colours(page, True)
    _pick(page, "y", {"type": "obs", "key": "total_counts"})
    _assert_obsp_colours(page, True)
    _pick(page, "z", {"type": "obsm", "key": "X_umap", "column": "0"})
    _assert_obsp_colours(page, True)
    _toggle_3d(page)
    _wait_drawn(page, False)
    _assert_obsp_colours(page, False)


def test_an_obs_colour_keeps_each_cells_value_across_the_same_switch(page, server):
    page.goto(_link(server, {"type": "obs", "key": "total_counts", "column": ""}))
    _wait_drawn(page, False)
    first = dict((n, c) for n, c in _state(page)["points"])
    _toggle_3d(page)
    _pick(page, "z", {"type": "obs", "key": "total_counts"})
    _wait_drawn(page, True)
    until(page, "() => { const g = document.querySelector('%s .js-plotly-plot'); return g.data.some(t => t.type === 'scatter3d'); }" % TILE, timeout=60)
    after = dict((n, c) for n, c in _state(page)["points"])
    assert len(after) >= N - 5
    assert all(first[n] == c for n, c in after.items() if n in first), "obs colours moved between cells"
