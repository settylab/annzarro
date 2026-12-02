"""The default palette in a Gene Plot and in large-plot mode (palette unification S3), in a real browser.

A Gene Plot coloured by a categorical `var` column draws the default palette (Okabe and Ito first) when the dataset stores no
colours for it, and the stored colours when it does (`uns.<key>_colors`); a Cell Plot of the same dataset does the same in
large-plot mode (`large_plot_points` lowered below the 200 cells), where the colours are decided by the large path. The 20 genes of
the fixture are below that threshold, so the Gene Plot is drawn by the regular path in both server modes.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
import pytest
import zarr

from annzarro.tests.zarr_compat import write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
GENE, CELL = "gene-plot-G", "cell-plot-C"
STORED = ["#aa0000", "#00aa00", "#0000aa", "#aaaa00"]
MODULES = ["m1", "m2", "m3", "m4"]


def _categorical(parent, name, categories, n, seed):
    g = parent.require_group(name)
    g.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
    write_array(g, "codes", np.random.default_rng(seed).integers(0, len(categories), n).astype("int8"))
    write_strings(g, "categories", categories)


def _add_var_columns(store):
    root = zarr.open_group(store, mode="r+")
    var = root["var"]
    n = var["_index"].shape[0]
    for name, seed in (("module", 1), ("plain", 2)):
        _categorical(var, name, MODULES, n, seed)
    var.attrs["column-order"] = list(var.attrs["column-order"]) + ["module", "plain"]
    # the first two components, for the plot's X and Y
    values = np.random.default_rng(3).normal(size=(n, 4)).astype("float32")
    pca = write_array(root["varm"], "X_pca", values)
    pca.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    colours = write_strings(root["uns"], "module_colors", STORED)
    colours.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(store)


@pytest.fixture(scope="module", params=["regular", "large"])
def server(request, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    data = tmp_path_factory.mktemp("data")
    store = str(data / "palette.zarr")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    _add_var_columns(store)
    cfg = home / "c.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n" if request.param == "large" else "ui: {}\n")
    exe = shutil.which("annzarro", path=os.path.dirname(sys.executable)) or shutil.which("annzarro")
    if not exe:
        (pytest.fail if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1" else pytest.skip)("annzarro console script not found")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1")
    proc = subprocess.Popen([exe, "start", "--config", str(cfg), "--host", "127.0.0.1", "--port", str(port), "--data-dir", str(data),
                             "--no-browser", "--auth-disabled"], env=env, cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            time.sleep(min(0.5, 0.1 * (i + 1)))
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, store, request.param
    proc.terminate()
    proc.wait(10)


def _link(root, store, pid, cfg):
    cfg = {"id": pid, "title": "t", "z": None, **cfg}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid, "controlsVisible": True}],
                               "controlState": {pid: True}, "panelConfigs": {pid: cfg}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


STATE = """(pid) => {
  const tile = document.querySelector(`.tile[data-tile-id="${pid}"]`);
  const g = tile && tile.querySelector('.js-plotly-plot');
  if (!g || !g.data) return null;
  const legend = g.data.filter(t => t.meta === 'az-legend' && t.name !== 'NA');
  const busy = [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).length;
  return { names: legend.map(t => t.name), colours: legend.map(t => String(t.marker.color).toLowerCase()),
           large: !!tile.querySelector('.plot-status .ps-tag[data-tag="large"]'), busy };
}"""


def _state(page, pid, large, timeout=60):
    t0, s = time.time(), None
    while time.time() - t0 < timeout:
        s = page.evaluate(STATE, pid)
        if s and not s["busy"] and s["colours"] and s["large"] == large:
            return s
        time.sleep(0.2)
    pytest.fail(f"timed out; last state {s}")


def _default(page, n):
    return [c.lower() for c in page.evaluate("async (n) => (await import('/static/js/utils/palettes.js')).paletteColours('default', n)", n)]


def _run(server, pid, cfg, check):
    root, store, mode = server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.goto(_link(root, store, pid, cfg))
            check(page, mode)
        finally:
            browser.close()


def test_a_gene_plot_by_a_var_column_draws_the_stored_colours(server):
    cfg = {"x": {"type": "varm", "key": "X_pca", "column": "0"}, "y": {"type": "varm", "key": "X_pca", "column": "1"},
           "color": {"type": "var", "key": "module", "column": ""}}

    def check(page, _mode):
        s = _state(page, GENE, large=False)      # 20 genes: below the large-plot threshold in either mode
        assert s["names"] == MODULES and s["colours"] == STORED, s
    _run(server, GENE, cfg, check)


def test_a_gene_plot_by_a_var_column_with_no_stored_colours_draws_the_default_palette(server):
    cfg = {"x": {"type": "varm", "key": "X_pca", "column": "0"}, "y": {"type": "varm", "key": "X_pca", "column": "1"},
           "color": {"type": "var", "key": "plain", "column": ""}}

    def check(page, _mode):
        s = _state(page, GENE, large=False)      # 20 genes: below the large-plot threshold in either mode
        assert s["names"] == MODULES and s["colours"] == _default(page, 4), s
        assert s["colours"][:2] == ["#0072b2", "#e69f00"]
    _run(server, GENE, cfg, check)


def test_a_cell_plot_in_large_mode_draws_the_default_palette_for_a_column_with_no_stored_colours(server):
    cfg = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "color": {"type": "obs", "key": "cell_type", "column": ""}}

    def check(page, mode):
        s = _state(page, CELL, large=(mode == "large"))
        assert s["colours"] == _default(page, len(s["colours"])), s
        assert s["colours"][:2] == ["#0072b2", "#e69f00"]
    _run(server, CELL, cfg, check)
