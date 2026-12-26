"""Names, colors and places given to groups belong to the dataset they were given on, and so does a chosen species.

Two made-up datasets with the same cells, genes and cluster names, where cluster "1" holds other cells: over the second one the names
of the first are kept but not used, a notice offers them, and the first one has them again."""
import base64
import json
import shutil
import urllib.parse

import numpy as np
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_gene_set_panel as gene_set  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402
from annzarro.tests.e2e.dsb_servers import start  # noqa: E402
from annzarro.tests.server.test_categorical_codes import _categorical  # noqa: E402
from annzarro.tests.server.test_focus_rows import _array, _dataframe  # noqa: E402
from annzarro.tests.ui_helpers import open_dataset, start_open_dataset  # noqa: E402
from annzarro.tests.zarr_compat import open_group  # noqa: E402

N = 200
GROUPING = "cell-grouping-G"
PLOT = "cell-plot-P"
NOTICE = ".notification:has-text('came along from')"
NAMED = ["0", "2", "B cells", "T cells"]
PLAIN = ["0", "1", "2", "3"]


def _store(path, shift):
    """Cluster "1" holds other cells for every shift, and the score has another range."""
    codes = (np.arange(N) // (13 + shift) + shift) % 4
    root = open_group(str(path))
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    _array(root, "X", np.ones((N, 3), dtype=np.float32))
    _array(root.create_group("obsm"), "X_umap", np.stack([codes * 5.0 + shift, np.arange(N) / 50.0], axis=1).astype(np.float32))
    _dataframe(root, "obs", [f"cell_{i:04d}" for i in range(N)], {"score": np.arange(N, dtype=float) * (1 + 9 * shift)})
    _categorical(root["obs"], "leiden", codes, PLAIN)
    root["obs"].attrs["column-order"] = ["score", "leiden"]
    _dataframe(root, "var", ["GENE00", "GENE01", "GENE02"], {"mean": np.arange(3, dtype=float)})


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    data = tmp_path_factory.mktemp("two-datasets")
    _store(data / "a.zarr", 0)
    _store(data / "b.zarr", 1)
    (data / "sub").mkdir()
    _store(data / "sub" / "a.zarr", 2)
    base, proc = start(tmp_path_factory.mktemp("home"), data)
    yield base, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        yield page
        browser.close()
        assert not errors, errors


def _umap(column):
    return {"type": "obsm", "key": "X_umap", "column": column}


def _view(factor_names=False):
    grouping = {"id": GROUPING, "title": "Types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "leiden"}}]}
    if factor_names:
        grouping["partitionings"][0].update(labels={"c:1": "B cells", "c:3": "T cells"}, colors={"overrides": {"c:1": "#ff0000"}})
    else:
        grouping["groupOverrides"] = [{"name": "1", "label": "B cells", "key": ["c:1"], "color": "#ff0000"},
                                      {"name": "3", "label": "T cells", "key": ["c:3"]}]
    plot = {"id": PLOT, "title": "Cells", "x": _umap("0"), "y": _umap("1"), "z": None, "pointSize": 5, "tableFilter": "none",
            "color": {"type": "cell-group", "key": GROUPING}}
    tiles = [{"type": "tile", "id": GROUPING}, {"type": "tile", "id": PLOT}]
    return {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {}, "panelConfigs": {GROUPING: grouping, PLOT: plot},
            "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": tiles}]}}


def _open(page, base, path, view):
    text = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto("about:blank")
    page.goto(f"{base}/?dataset_path={urllib.parse.quote(path, safe='/')}#view={text}")


def _legend(page, dataset, expected):
    """Wait until the plot is drawn on `dataset` with exactly these group names."""
    page.wait_for_function(
        """([id, path, names]) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
            if (!g || !g._fullData || !g.__azDrawnDataset || !String(g.__azDrawnDataset).endsWith(path)) return false;
            const now = [...new Set(g._fullData.filter((t) => t.x && t.x.length && t.name !== 'Focused cell').map((t) => t.name))].sort();
            return JSON.stringify(now) === JSON.stringify(names); }""", arg=[PLOT, dataset, expected], timeout=30000)


def _config(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", GROUPING)


def _save(page, name):
    assert page.evaluate("(n) => window.sessionManager.saveSession(n)", name)["status"] == "success"


def _load(page, name, mode):
    assert page.evaluate("([n, mode]) => window.sessionManager.loadSession(n, {mode})", [name, mode])["status"] == "success"


@pytest.mark.parametrize("factor_names", [False, True], ids=["group-names", "level-names"])
def test_a_switch_leaves_the_names_behind_and_brings_them_back(page, served, factor_names):
    base, a, b = served
    _open(page, base, a, _view(factor_names=factor_names))
    _legend(page, a, NAMED)
    assert page.locator(NOTICE).count() == 0
    open_dataset(page, b)
    _legend(page, b, PLAIN)
    notice = page.locator(NOTICE)
    notice.wait_for(timeout=30000)
    assert 'came along from "a.zarr"' in notice.inner_text() and '"1" was called "B cells"' in notice.inner_text()
    assert notice.count() == 1
    open_dataset(page, a)
    _legend(page, a, NAMED)
    assert "namesOf" not in _config(page)


def test_one_press_uses_them_here_and_undo_takes_them_back(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    open_dataset(page, b)
    page.locator(NOTICE).get_by_role("button", name="Use them here too").click(timeout=30000)
    _legend(page, b, NAMED)
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", GROUPING)
    _legend(page, b, PLAIN)


def test_undo_after_a_switch_brings_no_name_of_the_other_dataset(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({source: {type: 'obs', key: 'leiden'}})", GROUPING)
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", GROUPING)
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({source: {type: 'obs', key: 'leiden'}})", GROUPING)
    open_dataset(page, b)
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", GROUPING)
    _legend(page, b, PLAIN)
    open_dataset(page, a)
    _legend(page, a, NAMED)


def test_a_panel_set_over_another_dataset_and_over_its_own(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    _save(page, "names-a")
    open_dataset(page, b, base=base)
    _load(page, "names-a", "current")
    _legend(page, b, PLAIN)
    page.locator(NOTICE).wait_for(timeout=30000)
    # saved over the second dataset, the set still holds the names of the first
    _save(page, "names-b")
    open_dataset(page, a, base=base)
    _load(page, "names-b", "current")
    _legend(page, a, NAMED)
    # over its own dataset nothing is said and nothing changes
    open_dataset(page, a, base=base)
    _load(page, "names-a", "current")
    _legend(page, a, NAMED)
    expect_stays(lambda: page.locator(NOTICE).count() == 0, "no notice is expected, so there is no event to wait for", page=page, seconds=1)


@pytest.mark.parametrize("spelled", ["a.zarr", "./a.zarr"])
def test_the_same_dataset_by_another_spelling_keeps_its_names(page, served, spelled):
    base, a, _ = served
    view = {**_view(), "store": {"path": spelled, "name": "a.zarr"}}
    _open(page, base, a, view)
    _legend(page, a, NAMED)
    assert page.locator(NOTICE).count() == 0


def test_a_closed_grouping_that_a_plot_uses_is_said_too(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    page.evaluate("(id) => window.PanelManager.closePanel(id)", GROUPING)
    open_dataset(page, b)
    _legend(page, b, PLAIN)
    page.locator(NOTICE).get_by_role("button", name="Use them here too").click(timeout=30000)
    _legend(page, b, NAMED)


def test_what_is_exported_while_the_notice_stands_has_no_name_of_the_other_dataset(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    open_dataset(page, b)
    _legend(page, b, PLAIN)
    page.locator(NOTICE).wait_for(timeout=30000)
    tile = page.locator(f'.tile[data-tile-id="{GROUPING}"]')
    for button in ("Export CSV", "Export cells"):
        with page.expect_download(timeout=30000) as got:
            tile.get_by_role("button", name=button, exact=True).click()
        with open(got.value.path(), encoding="utf8") as fh:
            text = fh.read()
        assert "leiden" in text or "1" in text
        assert "B cells" not in text and "T cells" not in text, button
    assert page.locator(NOTICE).count() == 1


def test_another_file_of_the_same_name_is_another_dataset(page, served):
    base, a, _ = served
    other = a.replace("a.zarr", "sub/a.zarr")
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    _save(page, "same-name")
    open_dataset(page, other, base=base)
    _load(page, "same-name", "current")
    _legend(page, "sub/a.zarr", PLAIN)
    page.locator(NOTICE).wait_for(timeout=30000)


def test_panels_added_closed_leave_the_names_aside_until_they_are_used(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    _save(page, "to-add")
    open_dataset(page, b, base=base)
    _load(page, "to-add", "add")
    added = page.evaluate("() => window.PanelManager.getAllPanels().map((p) => p.getConfig()).filter((c) => c.partitionings)")
    assert len(added) == 1 and "groupOverrides" not in added[0]
    assert "B cells" in json.dumps(added[0]["namesOf"]["kept"])


def test_a_bin_named_by_hand_is_left_behind_too(page, served):
    base, a, b = served
    view = _view()
    view["layout"]["panelConfigs"][GROUPING].update(
        partitionings=[{"source": {"type": "obs", "key": "score"}, "binning": {"method": "quantile", "bins": 4}}],
        groupOverrides=[{"name": "a bin", "label": "Low middle", "key": ["bin:1"]}])
    _open(page, base, a, view)
    has = """([id, name]) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
        return !!g && !!g._fullData && g._fullData.length > 3 && g._fullData.some((t) => t.name === name); }"""
    page.wait_for_function(has, arg=[PLOT, "Low middle"], timeout=30000)
    open_dataset(page, b)
    notice = page.locator(NOTICE)
    notice.wait_for(timeout=30000)
    assert 'was called "Low middle"' in notice.inner_text()
    assert not page.evaluate(has, [PLOT, "Low middle"])


def test_the_address_brings_the_kept_names_back_and_no_folder_is_in_them(page, served):
    base, a, b = served
    _open(page, base, a, _view())
    _legend(page, a, NAMED)
    open_dataset(page, b)
    _legend(page, b, PLAIN)
    kept = json.dumps(_config(page)["namesOf"])
    assert "a.zarr#" in kept and "/" not in kept
    # the page loaded again, on the second dataset: still aside, and offered again as nothing was pressed
    view = page.evaluate("() => window.sessionManager.captureView()")
    _open(page, base, b, view)
    _legend(page, b, PLAIN)
    page.locator(NOTICE).get_by_role("button", name="Use them here too").click(timeout=30000)
    _legend(page, b, NAMED)
    view = page.evaluate("() => window.sessionManager.captureView()")
    _open(page, base, b, view)
    _legend(page, b, NAMED)
    expect_stays(lambda: page.locator(NOTICE).count() == 0, "no notice is expected, so there is no event to wait for", page=page, seconds=1)


@pytest.mark.parametrize("over, species", [("mouse_ens.zarr", "10090"), ("symbols.zarr", "9606"), (None, "10116")],
                         ids=["it-says-mouse", "it-says-nothing", "its-own"])
def test_the_species_of_a_set_is_for_its_own_dataset(tmp_path_factory, over, species):
    data = gene_set._species_stores(tmp_path_factory)
    for name in ("first.zarr", "symbols.zarr"):
        shutil.copytree(gene_set.STORE, data / name)
    base, proc = start(tmp_path_factory.mktemp("home"), data)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            context, page, services, errors = gene_set._open(browser, base)
            asked = []
            page.on("request", lambda r: asked.append(r.url + (r.post_data or "")) if "mygene.info" in r.url else None)
            page.goto(gene_set._species_link(base, data / "first.zarr", taxonomy="10116"))
            gene_set._ready(page)
            _save(page, "rat")
            open_dataset(page, str(data / (over or "first.zarr")), base=base)
            _load(page, "rat", "current")
            gene_set._ready(page)
            gene_set.until(page, "([sel, tax]) => { const v = document.querySelector(sel).value; return v.includes({10090: 'Mus musculus', 9606: 'not checked', 10116: 'Rattus'}[tax]); }",
                           [gene_set.SPECIES_FIELD, species])
            assert gene_set._taxonomy(page)[0] == species
            page.click(f"{gene_set.GS} .gs-run")
            with page.expect_request(lambda r: "mygene.info" in r.url):
                page.click(f"{gene_set.GS} .gs-consent button:has-text('Send')")
            assert asked and all(f"species={species}" in text for text in asked), asked
            assert not errors, errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait(20)


def test_a_dataset_that_does_not_open_leaves_the_chosen_species(tmp_path_factory):
    data = gene_set._species_stores(tmp_path_factory)
    shutil.copytree(gene_set.STORE, data / "first.zarr")
    base, proc = start(tmp_path_factory.mktemp("home"), data)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            context, page, services, errors = gene_set._open(browser, base)
            page.goto(gene_set._species_link(base, data / "first.zarr", taxonomy="10116"))
            gene_set._ready(page)
            before = gene_set._taxonomy(page)
            assert before[0] == "10116"
            page.route("**/api/v1/data/dataset_structure*mouse_ens*", lambda route: route.fulfill(status=500, json={"detail": "no"}))
            start_open_dataset(page, str(data / "mouse_ens.zarr"))
            page.locator(".notification-error").first.wait_for(timeout=30000)
            assert page.evaluate("() => window.DataManager ? window.DataManager.getCurrentDataset() : null") in (None, str(data / "first.zarr"))
            assert gene_set._taxonomy(page) == before
            browser.close()
    finally:
        proc.terminate()
        proc.wait(20)
