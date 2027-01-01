"""Other cells chosen: how soon the table and the plot beside it show them.

A table of four columns and a plot of two more, in a dataset with fifty: a choice asks for several columns side by side, and a
reply that spoils what the server keeps for the others costs seconds there, nearly nothing with one column alone. Three choices
one after the other, from the press of Apply; the middle one counts, so a machine that is busy once makes no red, and a wait
that every choice pays does. The seconds are printed.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import anndata
import numpy as np
import pandas as pd
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import loading_helpers as lh  # noqa: E402

TABLE, PLOT = "cell-table-T", "cell-plot-P"
#: Seconds. The program needs about a tenth of one, its dialog's closing with it.
LONGEST = 2.5
CHOICES = (100, 60, 150)
SHOWN = """([ta, pl, n]) => { const e = document.querySelector(`#table-container-${ta} .dataTables_scrollBody table`), g = document.querySelector(`.tile[data-tile-id="${pl}"] .js-plotly-plot`);
    const rows = e && jQuery.fn.dataTable.isDataTable(e) ? jQuery(e).DataTable().rows().count() : -1;
    const points = g && g.data ? g.data.filter((d) => !/Focused/.test(d.name || '')).reduce((k, d) => k + (d.x || []).length, 0) : -1;
    return { table: rows === n, plot: points === n }; }"""
TIMED = """([ta, pl, n]) => { const shown = """ + SHOWN + """, took = window.__took = {};
    document.getElementById('subset-apply').addEventListener('click', () => { const from = performance.now(), look = () => { const now = shown([ta, pl, n]);
        for (const k of ['table', 'plot']) if (now[k]) took[k] ??= Math.round(performance.now() - from) / 1000;
        if (took.table === undefined || took.plot === undefined) setTimeout(look, 20); }; look(); }, { capture: true, once: true }); }"""


def _dataset(data):
    for n in (200, 1200):
        obs = pd.DataFrame({f"n{k:02d}": np.arange(n, dtype=float) + k for k in range(50)}, index=[f"c{i}" for i in range(n)])
        adata = anndata.AnnData(X=np.arange(n * 5, dtype=np.float32).reshape(n, 5), obs=obs, var=pd.DataFrame(index=[f"GENE{i}" for i in range(5)]))
        adata.write_zarr(data / f"cells_{n}.zarr")
        adata.write_h5ad(data / f"cells_{n}.h5ad")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = lh.start_server(tmp_path_factory, prepare=_dataset)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 950})
        yield page
        browser.close()


def _column(key):
    return {"type": "obs", "key": key, "column": ""}


def _link(root, store):
    panels = {TABLE: {"id": TABLE, "title": "Table 1", "columns": [_column(f"n0{k}") for k in range(4)]},
              PLOT: {"id": PLOT, "title": "Plot 1", "x": _column("n04"), "y": _column("n05"), "z": None, "color": {"type": "none", "key": "", "column": ""}}}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in panels], "controlState": {i: True for i in panels}, "panelConfigs": panels}}
    packed = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(str(store), safe='/')}#view={packed}"


@pytest.mark.parametrize("store", ["cells_200.zarr", "cells_1200.zarr", "cells_200.h5ad", "cells_1200.h5ad"])
def test_other_cells_are_shown_soon(page, server, store):
    root, data = server
    everything = int(store.split("_")[1].split(".")[0])
    page.goto(_link(root, data / store))
    page.wait_for_function("(a) => { const s = (" + SHOWN + ")(a); return s.table && s.plot; }", arg=[TABLE, PLOT, everything], timeout=60_000)
    took = []
    for n in CHOICES:
        page.click("#subset-button")
        page.wait_for_selector("#subset-enabled", state="visible")
        if not page.is_checked("#subset-enabled"):
            page.click("#subset-enabled")
        if page.is_checked("#subset-n-all"):
            page.click("#subset-n-all")
        page.fill("#subset-n", str(n))
        page.evaluate(TIMED, [TABLE, PLOT, n])
        page.click("#subset-apply")
        page.wait_for_function("() => window.__took.table !== undefined && window.__took.plot !== undefined", timeout=60_000)
        took.append(page.evaluate("() => window.__took"))
        page.wait_for_selector("#subset-modal", state="hidden")
    print("SECONDS |", store, "| cells", CHOICES, "| table", [t["table"] for t in took], "| plot", [t["plot"] for t in took])
    for what in ("table", "plot"):
        assert sorted(t[what] for t in took)[1] < LONGEST, f"the {what} shows other cells after {[t[what] for t in took]} s"
