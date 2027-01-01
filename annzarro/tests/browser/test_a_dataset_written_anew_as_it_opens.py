"""Another program writes a dataset anew just as a link to it opens: the page has the names of its cells and asks for their first values.

As many cells, in another order. It comes about by itself where a pipeline writes a file while somebody opens it; here the page's first request
for values waits until the file is written. In the plot, the table and its CSV every value stands beside its own cell, or there is none and the page
says that the dataset has changed; its Refresh then gives all three.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import csv
import json
import os
import re
import shutil
import urllib.parse

import anndata as ad
import numpy as np
import pandas as pd
import pytest

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

CELLS, P, T = 400, "cell-plot-A", "cell-table-T"
SAYS = "() => [...document.querySelectorAll('.notification')].map((n) => n.innerText).filter((t) => t.includes('The dataset has changed'))"
#: of every point its cell's name and each value it is drawn by
POINTS = """(id) => { const gd = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), out = [];
    for (const t of (gd && gd.data) || []) if (t.customdata && !/^Focused/.test(t.name || '')) { const c = t.marker && t.marker.color;
        Array.from(t.customdata, (one, i) => { const name = String(Array.isArray(one) ? one[0] : one); out.push([name, t.x[i]], [name, t.y[i]]); if (c && typeof c === 'object') out.push([name, c[i]]); }); }
    return out; }"""
ROWS = """(id) => { const node = document.querySelector(`#table-container-${id} .dataTables_scrollBody table`);
    if (!node || !jQuery.fn.dataTable.isDataTable(node)) return [];
    const d = jQuery(node).DataTable(); return d.rows().indexes().toArray().map((i) => [String(d.cell(i, 0).data()), d.cell(i, 1).render('export')]).filter(([, v]) => v !== '' && v !== null); }"""


def _write(path, turned):
    """Each cell's value is its own number; 1,000 more in the file whose cells are turned round, so that it is told which file a value is of."""
    order = np.arange(CELLS)[::-1] if turned else np.arange(CELLS)
    own = (order + 1000 * turned).astype(float)
    x = ad.AnnData(np.stack([own, own], axis=1).astype(np.float32), obs=pd.DataFrame({"own": own, "too": own}, index=[f"cell{i:04d}" for i in order]),
                   var=pd.DataFrame(index=["g0", "g1"]))
    anew = f"{path}.anew"
    x.write_h5ad(anew) if path.endswith(".h5ad") else x.write_zarr(anew)
    if os.path.isdir(path):
        os.rename(path, f"{path}.old")
    os.replace(anew, path)
    shutil.rmtree(f"{path}.old", ignore_errors=True)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


def _link(root, store):
    obs = {name: {"type": "obs", "key": name, "column": ""} for name in ("own", "too")}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in (P, T)], "controlState": {P: True, T: True}, "panelConfigs": {
        P: {"id": P, "title": "A", "x": obs["own"], "y": obs["too"], "z": None, "color": {"type": "layer", "key": "X", "column": "g0", "locked": True}},
        T: {"id": T, "title": "T", "columns": [obs["own"]]}}}}
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def _shown(page, tmp_path):  # noqa: F811
    """What the plot, the table and the CSV have: pairs of a cell's name and a value. No CSV where its button is not to be pressed."""
    seen = {"plot": page.evaluate(POINTS, P), "table": page.evaluate(ROWS, T), "CSV": []}
    button = page.locator(f"#export-csv-{T}")
    if button.count() and button.is_enabled() and seen["table"]:
        with page.expect_download() as got:
            button.click()
        got.value.save_as(tmp_path / "t.csv")
        with open(tmp_path / "t.csv", newline="", encoding="utf-8") as file:
            seen["CSV"] = [row[:2] for row in list(csv.reader(file))[1:]]
    return {what: [(name, float(str(value).replace(",", ""))) for name, value in pairs] for what, pairs in seen.items()}


def _beside_another(pairs):
    return [(name, value) for name, value in pairs if int(name[4:]) != int(value) % 1000]


def _all_of(seen, file):
    """Every cell in all three, with the values of one file."""
    assert not any(map(_beside_another, seen.values())), {what: _beside_another(pairs)[:3] for what, pairs in seen.items()}
    assert {what: len({name for name, _ in pairs}) for what, pairs in seen.items()} == dict.fromkeys(seen, CELLS)
    assert {value >= 1000 for pairs in seen.values() for _, value in pairs} == {file == "the new"}


@pytest.mark.parametrize("written", ["as it opens", "not at all"])
@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_each_value_stands_beside_its_own_cell(page, server, tmp_path, kind, written):  # noqa: F811
    root, data = server
    store, asked = str(data / f"{tmp_path.name}.{kind}"), []
    _write(store, False)

    def first(route):
        if not asked and written == "as it opens":
            _write(store, True)
        asked.append(route.request.url)
        route.continue_()
    page.route(re.compile(r"/data/(obs|layer)/"), first)
    page.goto(_link(root, store))
    _wait(page, lambda: asked, "the case: the first values are asked for", timeout=60)
    wait_until_settled(page)
    if written == "not at all":
        _wait(page, lambda: len(page.evaluate(ROWS, T)) == CELLS and len(page.evaluate(POINTS, P)) >= CELLS, "the plot and the table stand")
        _all_of(_shown(page, tmp_path), "the old")
        assert not page.evaluate(SAYS)
        return
    seen = _shown(page, tmp_path)
    wrong = {what: len(_beside_another(pairs)) for what, pairs in seen.items()}
    assert not any(wrong.values()), f"values beside another cell's name: {wrong} of { {what: len(pairs) for what, pairs in seen.items()} }"
    if not page.evaluate(SAYS):
        _all_of(seen, "the new")         # asked for again by the page itself
        return
    page.click(".notification .notification-action")
    _wait(page, lambda: len(page.evaluate(ROWS, T)) == CELLS and len(page.evaluate(POINTS, P)) >= CELLS, "after its Refresh the plot and the table stand", timeout=60)
    wait_until_settled(page)
    _all_of(_shown(page, tmp_path), "the new")
