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
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.e2e.dsb_servers import start  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.zarr_compat import write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
GENE, CELL = "gene-plot-G", "cell-plot-C"
STORED = ["#aa0000", "#00aa00", "#0000aa", "#aaaa00"]
STORED_OBS = ["#880000", "#008800", "#000088", "#888800"]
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
    # a cell column with stored colors too (the Cell Plot's round trip below)
    obs = root["obs"]
    _categorical(obs, "stored_obs", MODULES, obs["_index"].shape[0], 4)
    obs.attrs["column-order"] = list(obs.attrs["column-order"]) + ["stored_obs"]
    obs_colours = write_strings(root["uns"], "stored_obs_colors", STORED_OBS)
    obs_colours.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    zarr.consolidate_metadata(store)


@pytest.fixture(scope="module", params=["regular", "large"])
def server(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("palette")
    data = tmp / "data"
    data.mkdir()
    store = str(data / "palette.zarr")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), store)
    _add_var_columns(store)
    cfg = tmp / "c.yaml"
    cfg.write_text("ui:\n  defaults:\n    large_plot_points: 100\n" if request.param == "large" else "ui: {}\n")
    root, proc = start(tmp, data, extra=("--config", str(cfg)))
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
    until(page, "([pid, large]) => { const tile = document.querySelector(`.tile[data-tile-id=\"${pid}\"]`); const g = tile && tile.querySelector('.js-plotly-plot');"
                " if (!g || !g.data) return false;"
                " const busy = [...document.querySelectorAll('.loading-overlay, .spinner-border')].filter(e => e.offsetParent !== null).length;"
                " return !busy && g.data.some(t => t.meta === 'az-legend' && t.name !== 'NA') && !!tile.querySelector('.plot-status .ps-tag[data-tag=\"large\"]') === large; }",
          [pid, large], timeout=timeout)
    return page.evaluate(STATE, pid)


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


# ------------------------------------------------------------------ Dataset colors stays offered (operator bug, 0.8.3)
#
# The menu's first entry said where the drawn colors came from, so choosing Default colors made the plot report "default" and the
# menu dropped Dataset colors: no way back. The entry now follows the column: offered while the dataset stores colors that fit it.

def _round_trip(page, pid, stored):
    button = f"#category-palette-button-{pid}"
    listbox = f'.az-popover[data-popover="palette-{pid}"] [role=listbox]'

    def choose(value):
        page.wait_for_selector(button)
        page.focus(button)
        page.keyboard.press("Enter")
        page.wait_for_selector(listbox)
        page.evaluate("([l, v]) => document.querySelector(l + ` [role=option][data-value=\"${v}\"]`).focus()", [listbox, value])
        page.keyboard.press("Enter")
        page.wait_for_selector(listbox, state="detached")

    def snapshot():
        return page.evaluate("(pid) => { const s = document.getElementById(`category-palette-${pid}`); return {options: [...s.options].map((o) => o.value + '=' + o.textContent), value: s.value}; }", pid)

    def drawn(want):
        until(page, "([pid, want]) => { const g = document.querySelector(`.tile[data-tile-id=\"${pid}\"] .js-plotly-plot`);"
                    " if (!g || !g.data) return false;"
                    " const c = g.data.filter(t => t.meta === 'az-legend' && t.name !== 'NA').map(t => String(t.marker.color).toLowerCase());"
                    " return c.length === want.length && c.every((x, i) => x === want[i]); }", [pid, want], timeout=60)

    drawn(stored)
    assert snapshot()["options"][0] == "uns=Dataset colors", snapshot()
    choose("default")
    drawn(_default(page, len(stored)))
    after = snapshot()
    assert after["value"] == "default", after
    assert after["options"][:2] == ["uns=Dataset colors", "default=Default colors"], "Dataset colors is still offered: " + str(after)
    choose("uns")
    drawn(stored)
    assert snapshot()["value"] == "uns", snapshot()


def test_dataset_colors_stays_offered_after_default_colors_in_a_gene_plot(server):
    cfg = {"x": {"type": "varm", "key": "X_pca", "column": "0"}, "y": {"type": "varm", "key": "X_pca", "column": "1"},
           "color": {"type": "var", "key": "module", "column": ""}}
    _run(server, GENE, cfg, lambda page, _mode: _round_trip(page, GENE, STORED))


def test_dataset_colors_stays_offered_after_default_colors_in_a_cell_plot(server):
    cfg = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
           "color": {"type": "obs", "key": "stored_obs", "column": ""}}
    _run(server, CELL, cfg, lambda page, _mode: _round_trip(page, CELL, STORED_OBS))


def test_the_default_strip_explains_its_smaller_blocks(server):
    """The last blocks of the default's strip, smaller and after a gap, are generated colors; the flyout says so (its text is the button's description, read out by a screen reader)."""
    cfg = {"x": {"type": "varm", "key": "X_pca", "column": "0"}, "y": {"type": "varm", "key": "X_pca", "column": "1"},
           "color": {"type": "var", "key": "plain", "column": ""}}

    def check(page, _mode):
        _state(page, GENE, large=False)
        said = page.evaluate("(pid) => { const b = document.getElementById(`category-palette-button-${pid}`); return b.getAttribute('aria-label') + ' | ' + document.getElementById(b.getAttribute('aria-describedby')).textContent; }", GENE)
        assert "Default colors" in said and "smaller blocks" in said and "generated" in said, said
    _run(server, GENE, cfg, check)
