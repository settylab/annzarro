"""Stores, a server and page helpers for the tests of the Cell subset dialog's filter (static/js/subset-conditions.js).

Not a test module. ``make_stores`` writes two small stores: A (600 cells; ``cell_type`` of 40 levels whose names hold a comma, ``donor`` of 6,
``batch`` of 4, numeric ``score`` and ``n_genes``) and B (400 cells; ``cell_type`` of 20 levels, ``donor`` of 3, no ``batch``).
"""
import base64
import json
import urllib.parse

import numpy as np

from annzarro.tests.server.test_categorical_codes import _categorical
from annzarro.tests.server.test_focus_rows import _array, _dataframe
from annzarro.tests.zarr_compat import open_group

PLOT = "cell-plot-P"
#: the header's count when every cell is shown, and the part of it a subset adds
COUNT = "() => document.getElementById('cell-count').textContent"


def _store(path, n, n_types, donors, batch, big=False):
    rng = np.random.default_rng(n)
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", rng.random((n, 3), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", (rng.random((n, 2)) * 2 - 1).astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(n)],
               {"score": np.arange(n, dtype=np.float64), "n_genes": rng.integers(200, 6000, n).astype(np.float64)})
    order = ["score", "n_genes"]
    types = [f"CD{i:02d}+ {'T' if i % 3 == 0 else 'B' if i % 3 == 1 else 'myeloid'} cell, subtype {i}" for i in range(n_types)]
    _categorical(root["obs"], "cell_type", np.arange(n) % n_types, types)
    order.append("cell_type")
    _categorical(root["obs"], "donor", np.arange(n) % donors, [f"donor_{i}" for i in range(donors)])
    order.append("donor")
    _categorical(root["obs"], "cluster", np.arange(n) % 6, [0, 1, 2, 3, 4, 5], strings=False)
    order.append("cluster")
    _categorical(root["obs"], "cluster_text", np.arange(n) % 6, ["0", "1", "2", "3", "4", "5"])
    order.append("cluster_text")
    if batch:
        _categorical(root["obs"], "batch", np.arange(n) % 4, ["b1", "b2", "b3", "b4"])
        order.append("batch")
    if big:
        # more levels than the dialog lists as ticks (utils/categories.js VALUE_LIST_MAX = 10,000): a barcode-like column
        _categorical(root["obs"], "barcode", np.arange(n), [f"bc{i}" for i in range(10_001)])
        order.append("barcode")
    root["obs"].attrs["column-order"] = order
    _dataframe(root, "var", [f"g{i}" for i in range(3)], {"mean": np.zeros(3)})
    return types


def make_stores(data):
    """Write a.zarr and b.zarr into the folder `data`; the level names of A's cell_type."""
    types = _store(data / "a.zarr", 600, 40, 6, True)
    _store(data / "b.zarr", 400, 20, 3, False, big=True)
    return types


def link(base, store):
    plot = {"id": PLOT, "title": PLOT, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": None, "color": {"type": "none", "key": "", "column": ""}, "pointSize": 3, "pointOpacity": 1}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}], "controlState": {PLOT: True},
                               "panelConfigs": {PLOT: plot}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def open_view(page, base, store, count):
    """Load the link (a cell plot on `store`) and wait until it is drawn with `count` in the header."""
    page.goto(link(base, store))
    # a link may ask first ("Open link"), or open at once
    page.wait_for_function("""(id) => !!document.querySelector(`.tile[data-tile-id='${id}']`)
        || (document.getElementById('open-link-open') && document.getElementById('open-link-open').offsetParent !== null)""", arg=PLOT, timeout=60_000)
    if page.is_visible("#open-link-open"):
        page.wait_for_function("() => !document.getElementById('open-link-open').disabled")
        page.click("#open-link-open")
    page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
    wait_count(page, count)


def wait_count(page, text):
    """Wait for the header's count to start with `text` (e.g. "100 of 600"), the cells it names being the ones shown."""
    page.wait_for_function("(t) => document.getElementById('cell-count').textContent.startsWith(t)"
                           " && !document.querySelector('#subset-button[aria-busy=\"true\"]')", arg=text, timeout=60_000)


def open_dialog(page):
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.wait_for_function("() => document.querySelector('#subset-modal').classList.contains('show')")
    if not page.is_checked("#subset-enabled"):
        page.check("#subset-enabled")


def row(page, i=0):
    return page.locator("#subset-conditions .subset-condition").nth(i)


def preview(page):
    return page.inner_text("#subset-preview")


def wait_preview(page, text):
    page.wait_for_function("(t) => document.getElementById('subset-preview').textContent.includes(t)", arg=text, timeout=30_000)


def active(page):
    """What has the focus: the class of the control and the index of its row, or the id."""
    return page.evaluate("""() => { const a = document.activeElement; if (!a) return null;
        const r = a.closest('.subset-condition');
        return { id: a.id, cls: a.className, row: r ? [...r.parentNode.children].indexOf(r) : -1, tag: a.tagName }; }""")


def tick_levels(page, i, on=(), off=()):
    """Tick (`on`) and untick (`off`) levels in the tick list of the i-th filter row of the dialog, opening the list first when it is closed."""
    r = row(page, i)
    summary = r.locator(".subset-summary")
    if summary.get_attribute("aria-expanded") != "true":
        summary.click()
    body = r.locator("xpath=following-sibling::div[contains(@class,'subset-ticks')][1]")
    for name in on:
        body.get_by_label(name, exact=True).check()
    for name in off:
        body.get_by_label(name, exact=True).uncheck()
    return body
