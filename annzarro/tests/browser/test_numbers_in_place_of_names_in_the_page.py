"""A dataset whose cells or genes have no names, opened by a link: the page shows numbers in their place, the same in the plot, the table and
its CSV, and says so until the notice is closed. A list of genes finds none there; a file written anew is noticed.

Beside it: the names of a large dataset, which stay on the server, are found whatever their column is called.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import csv
import json
import os
import shutil
import urllib.parse

import anndata as ad
import h5py
import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_after_a_refresh_the_user_goes_on import FOCUS as CHOOSE_GENE
from annzarro.tests.browser.test_a_dataset_written_anew_as_it_opens import POINTS, ROWS, SAYS
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import open_dataset, start_open_dataset, wait_until_settled

CELLS, P, T, S = 150, "cell-plot-A", "cell-table-T", "gene-signature-S"
NOTICES = "() => [...document.querySelectorAll('.notification')].map((n) => n.innerText)"
LINE = "numbers stand in their place, counted from 0 in the order of the file."
EARLIER = "A cell or gene chosen earlier, in a link, a panel set or another dataset, is found by its number alone and can be another one now."
FOCUS = "async () => { const { DataManager } = await import('/static/js/data-manager.js'); return String(DataManager.getFocusedCell()); }"
OPEN = "async () => (await import('/static/js/data-manager.js')).DataManager.getCurrentDataset()"
FADING = "() => [...document.querySelectorAll('.notification')].some((n) => n.style.opacity === '0')"
TIP = "() => { const t = document.querySelector('.large-plot-tip'); return t && t.style.display !== 'none' ? t.firstChild.textContent : null; }"
#: where the pointer goes for each point of a large plot, and its row
PLACES = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`), at = g && g.__largeState && g.__largeState.index;
    if (!at || !g._fullLayout) return []; const r = g.querySelector('.nsewdrag').getBoundingClientRect(), x = g._fullLayout.xaxis, y = g._fullLayout.yaxis;
    return Array.from(at.rows, (row, i) => ({row, x: r.left + x.l2p(at.X[i]), y: r.top + y.l2p(at.Y[i])})); }"""


def _write(path, names="my_id", turned=False):
    """Each cell's value is its own number, 1,000 more in the file whose cells are turned round. ``names``: the column that holds the names, or None."""
    order = np.arange(CELLS)[::-1] if turned else np.arange(CELLS)
    own = (order + 1000 * turned).astype(float)
    obs = pd.DataFrame({"own": own, "too": (own * 37) % 101}, index=[f"cell{i:04d}" for i in order])
    var = pd.DataFrame({"n": [0.0, 1.0, 2.0]}, index=["g0", "g1", "g2"])
    obs.index.name = var.index.name = names if names and names != "_index" else "my_id" if names is None else None
    x = ad.AnnData(np.stack([own, own * 2, own * 3], axis=1).astype(np.float32), obs=obs, var=var)
    anew = f"{path}.anew"
    with ad.settings.override(zarr_write_format=2):
        x.write_h5ad(anew) if path.endswith(".h5ad") else x.write_zarr(anew)
    if names is None:
        root = h5py.File(anew, "r+") if path.endswith(".h5ad") else zarr.open_group(anew, mode="r+")
        for table in ("obs", "var"):
            del root[table]["my_id"]
        root.close() if path.endswith(".h5ad") else zarr.consolidate_metadata(anew)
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


def _link(root, store, gene="1", more=(), locked=True, **view_extra):
    obs = {name: {"type": "obs", "key": name, "column": ""} for name in ("own", "too")}
    configs = {P: {"id": P, "title": "A", "x": obs["own"], "y": obs["too"], "z": None, "color": {"type": "layer", "key": "X", "column": gene, "locked": locked}},
               T: {"id": T, "title": "T", "columns": [obs["own"]]}}
    configs.update({S: {"id": S, "title": "S", "genes": []}} if S in more else {})
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in configs],
                               "controlState": dict.fromkeys(configs, True), "panelConfigs": configs}, **view_extra}
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def _stand(page, n):  # noqa: F811
    _wait(page, lambda: len(page.evaluate(ROWS, T)) == n and len(page.evaluate(POINTS, P)) >= n, "the plot and the table stand", timeout=60)
    wait_until_settled(page)


def _said(page):  # noqa: F811
    return [text for text in page.evaluate(NOTICES) if LINE in text]


@pytest.mark.parametrize("part", [False, True], ids=["all cells", "a part"])
@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_a_number_is_the_same_cell_everywhere(page, server, tmp_path, kind, part):  # noqa: F811
    root, data = server
    store = str(data / f"{tmp_path.name}.{kind}")
    _write(store, None)
    subset = {"subset": {"n": None, "seed": 0, "where": [{"col": "own", "op": ">", "value": 99}]}} if part else {}
    page.goto(_link(root, store, constants={"focusedCell": "120"}, **subset))
    due = set(range(100, CELLS) if part else range(CELLS))
    _stand(page, len(due))
    assert page.evaluate(FOCUS) == "120"
    points = page.evaluate(POINTS, P)
    assert {int(name) for name, _ in points} == due
    x_and_color = {name: set() for name, _ in points}
    for name, value in points:
        x_and_color[name].add(round(float(value), 3))
    assert all({float(int(n)), float(int(n) * 2)} <= seen for n, seen in x_and_color.items()), "x and the color of gene 1 are the cell's own"
    assert {(int(name), float(str(value).replace(",", ""))) for name, value in page.evaluate(ROWS, T)} == {(i, float(i)) for i in due}
    with page.expect_download() as got:
        page.click(f"#export-csv-{T}")
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="", encoding="utf-8") as file:
        assert {(int(row[0]), float(row[1])) for row in list(csv.reader(file))[1:]} == {(i, float(i)) for i in due}


@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_it_is_said_until_it_is_closed(page, server, tmp_path, kind):  # noqa: F811
    root, data = server
    store = str(data / f"{tmp_path.name}.{kind}")
    _write(store, None)
    page.clock.install()
    page.goto(_link(root, store))
    _stand(page, CELLS)
    if kind == "zarr":              # a second notice of the same moment: a column its listing does not have, found by Refresh
        ad.io.write_elem(zarr.open_group(store, mode="r+", use_consolidated=False)["obs"], "added", np.arange(CELLS))
        page.click("#refresh-dataset")
        _wait(page, lambda: any("onsolidated metadata" in text for text in page.evaluate(NOTICES)), "the listing is out of date, says the page")
        _stand(page, CELLS)
    page.clock.fast_forward(120_000)
    said = _said(page)
    assert len(said) == 1 and "the names of its cells and genes" in said[0], page.evaluate(NOTICES)
    assert (kind == "zarr") == ("onsolidated metadata" in said[0]), said
    page.click(".notification .notification-close")
    page.clock.fast_forward(5_000)
    _wait(page, lambda: not _said(page), "the notice is closed")


def test_a_list_of_genes_finds_none_till_there_are_names(page, server, tmp_path):  # noqa: F811
    root, data = server
    paste, text = f'.tile[data-tile-id="{S}"] .gsig-inline[data-id=paste-upload]', f'.tile[data-tile-id="{S}"] [data-testid=gp-text]'
    stores = {names: str(data / f"{tmp_path.name}-{names}.zarr") for names in (None, "my_id")}
    for names, store in stores.items():
        _write(store, names)
    for names in (None, "my_id"):
        page.goto("about:blank")
        page.goto(_link(root, stores[names], gene="g1" if names else "1", more=(S,)))
        _stand(page, CELLS)
        page.locator(paste).first.click()
        page.wait_for_selector(text)
        page.fill(text, "g1 g2" if names else "1 2")
        page.locator(f'.tile[data-tile-id="{S}"] [data-testid=gp-preview-btn]').click()
        tile = f"() => document.querySelector('.tile[data-tile-id=\"{S}\"]').innerText"
        wanted = "Add 2 genes" if names else "This dataset has no gene names, so a list of genes finds none."
        _wait(page, lambda: wanted in page.evaluate(tile), wanted)
        assert names or "Add 2 genes" not in page.evaluate(tile)


@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_a_file_written_anew_is_noticed_and_names_come_back(page, server, tmp_path, kind):  # noqa: F811
    root, data = server
    store = str(data / f"{tmp_path.name}.{kind}")
    _write(store, None)
    page.goto(_link(root, store, locked=False, constants={"focusedGene": "1"}))
    _stand(page, CELLS)
    before = page.evaluate(POINTS, P)
    _write(store, None, turned=True)
    page.evaluate(CHOOSE_GENE, "2")             # the plot's color follows the gene in focus
    _wait(page, lambda: page.evaluate(SAYS), "the page says that the dataset has changed", timeout=60)
    after = page.evaluate(POINTS, P)
    assert all(pair in before for pair in after), "no value of the new file stands beside a number of the old"
    _write(store, "my_id")
    page.click(".notification .notification-action")
    _wait(page, lambda: {name for name, _ in page.evaluate(ROWS, T)} == {f"cell{i:04d}" for i in range(CELLS)}, "after its Refresh the names are there", timeout=60)
    _wait(page, lambda: not _said(page), "nothing is said of missing names any more")


@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_it_is_said_of_the_dataset_that_stands(page, server, tmp_path, kind):  # noqa: F811
    root, data = server
    named, numbered = (str(data / f"{tmp_path.name}-{what}.{kind}") for what in ("named", "numbered"))
    _write(named)
    _write(numbered, None)
    page.goto(_link(root, named))
    _stand(page, CELLS)
    assert not _said(page)
    open_dataset(page, numbered)
    _wait(page, lambda: len(_said(page)) == 1, "said of the dataset without names", timeout=60)
    _stand(page, CELLS)
    page.route("**/api/v1/data/**", lambda route, request: route.fulfill(status=500, json={"error": "Failed to open dataset"})
               if "-named." in request.url and "dataset_structure" in request.url else route.fallback())
    start_open_dataset(page, named)
    _wait(page, lambda: any("not opened" in text for text in page.evaluate(NOTICES)), "the other dataset cannot be opened, says the page")
    page.unroute("**/api/v1/data/**")
    wait_until_settled(page)
    assert page.evaluate(OPEN) == numbered
    assert len(_said(page)) == 1, "the dataset without names still stands"
    start_open_dataset(page, named)          # open_dataset() would take the failure before for one of this opening
    _wait(page, lambda: page.evaluate(ROWS, T) and page.evaluate(ROWS, T)[0][0].startswith("cell"), "the dataset with names stands", timeout=60)
    _wait(page, lambda: not _said(page), "nothing is said of missing names any more")


def test_an_opening_that_is_canceled_leaves_what_is_said(page, server, tmp_path):  # noqa: F811
    """No panel is open: there the dataset bar has a Cancel."""
    root, data = server
    named, numbered = (str(data / f"{tmp_path.name}-{what}.zarr") for what in ("named", "numbered"))
    _write(named)
    _write(numbered, None)
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(numbered, safe='/')}")
    _wait(page, lambda: len(_said(page)) == 1, "said of the dataset without names", timeout=60)
    held = []
    page.route("**/api/v1/data/**", lambda route, request: held.append(route) if "-named." in request.url else route.fallback())
    start_open_dataset(page, named)
    cancel = page.locator('#load-progress [data-wait-action="cancel"]')
    cancel.wait_for(state="visible")
    assert held, "the case: the other dataset has not answered"
    cancel.click()
    cancel.wait_for(state="hidden")
    for route in held:
        route.abort()
    page.unroute("**/api/v1/data/**")
    wait_until_settled(page)
    _wait(page, lambda: not page.evaluate(FADING), "no notice is on its way out")
    assert page.evaluate(OPEN) == numbered and len(_said(page)) == 1


@pytest.mark.parametrize("then", ["Refresh", "another without names"])
def test_a_notice_that_is_open_stands_on_where_it_is_still_so(page, server, tmp_path, then):  # noqa: F811
    root, data = server
    first, second = (str(data / f"{tmp_path.name}-{n}.zarr") for n in "ab")
    _write(first, None)
    _write(second, None, turned=True)
    page.goto(_link(root, first))
    _stand(page, CELLS)
    assert len(_said(page)) == 1
    if then == "Refresh":
        with page.expect_response(lambda reply: "dataset_structure" in reply.url and reply.ok):
            page.click("#refresh-dataset")
    else:
        open_dataset(page, second)
        _wait(page, lambda: any(float(str(value).replace(",", "")) >= 1000 for _, value in page.evaluate(ROWS, T)), "the second dataset", timeout=60)
    _stand(page, CELLS)
    _wait(page, lambda: not page.evaluate(FADING), "no notice is on its way out")
    assert len(_said(page)) == 1, page.evaluate(NOTICES)


@pytest.mark.parametrize("way", ["a reload", "Refresh"])
def test_a_number_chosen_earlier_can_be_another_cell_is_said_again(page, server, tmp_path, way):  # noqa: F811
    """The file is written anew, its cells the other way round, between two looks at it; the notice had been closed."""
    root, data = server
    store = str(data / f"{tmp_path.name}.zarr")
    _write(store, None)
    page.goto(_link(root, store, constants={"focusedCell": "120"}))
    _stand(page, CELLS)
    assert [EARLIER in text for text in _said(page)] == [True], "at a link"
    page.click(".notification .notification-close")
    _wait(page, lambda: not _said(page), "the notice is closed")
    _write(store, None, turned=True)
    page.reload() if way == "a reload" else page.click("#refresh-dataset")
    _wait(page, lambda: any(float(str(value).replace(",", "")) >= 1000 for _, value in page.evaluate(ROWS, T)), "the new file's values", timeout=60)
    _wait(page, lambda: [EARLIER in text for text in _said(page)] == [True], "said again")


@pytest.mark.parametrize("names", ["my_id", "_index", None], ids=["a column called otherwise", "a column called _index", "none"])
@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_a_point_of_a_large_dataset_has_its_name(page, server, tmp_path, kind, names):  # noqa: F811
    root, data = server
    store = str(data / f"{tmp_path.name}.{kind}")
    _write(store, names)

    def lower(route):
        reply = route.fetch()
        config = reply.json()
        config.setdefault("ui", {}).setdefault("defaults", {}).update(large_plot_points=100, names_on_demand_above=100, three_d_max_points=0)
        route.fulfill(response=reply, json=config)
    page.route("**/api/v1/config", lower)
    page.goto(_link(root, store, gene="1" if names is None else "g1"))
    _wait(page, lambda: len(page.evaluate(PLACES, P)) == CELLS, "the large plot stands", timeout=60)
    wait_until_settled(page)
    places = page.evaluate(PLACES, P)
    one = next(a for a in places if all(a is b or abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]) > 24 for b in places))
    due = str(one["row"]) if names is None else f"cell{one['row']:04d}"
    page.mouse.move(one["x"] - 40, one["y"] - 40)
    page.mouse.move(one["x"] + 1, one["y"] + 1, steps=4)
    seen = {}
    for what, ask in (("pointed at", TIP), ("clicked", FOCUS)):
        if what == "clicked":
            page.mouse.click(one["x"] + 1, one["y"] + 1)
        try:
            _wait(page, lambda: page.evaluate(ask) == due, what, timeout=20)
        except AssertionError:
            pass
        seen[what] = page.evaluate(ask)
    assert seen == {"pointed at": due, "clicked": due}
