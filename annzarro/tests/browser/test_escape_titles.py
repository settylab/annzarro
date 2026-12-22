"""Names that arrive in a share link, a panel set or a dataset are text, never markup.

A panel title, a panel set's name, a panel id, a column name, a category, a cell or a gene
name reaches the page in many places. These tests open links, panel sets and a dataset whose
strings are markup (an image that fails to load and runs a handler, an attribute breakout)
and check that nothing runs (`window.__pwned` stays unset) and that the literal text is what
the page shows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
import pytest
import zarr

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.zarr_compat import new_array  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PAY1 = "<img src=x onerror=window.__pwned=1>"
PAY2 = '"><svg onload=window.__pwned=1>'
N = 30
STRING = {"encoding-type": "string-array", "encoding-version": "0.2.0"}
ARRAY = {"encoding-type": "array", "encoding-version": "0.2.0"}
DATA = {}


def _port():
    """A free port the system chooses: workers that start servers together cannot pick the same one."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _strings(group, name, values):
    a = new_array(group, name, shape=(len(values),), dtype=str)
    a[:] = np.array(values, dtype=object)
    a.attrs.update(STRING)


def _store(path):
    """Cell names, column names, categories and gene names that are markup."""
    rng = np.random.default_rng(0)
    g = zarr.open_group(str(path), mode="w")
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    obs = g.create_group("obs")
    obs.attrs.update({"_index": "_index", "column-order": [PAY1, "grp"],
                      "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    _strings(obs, "_index", [PAY1 if i == 0 else f"cell{i}" for i in range(N)])
    num = new_array(obs, PAY1, shape=(N,), dtype="float32")
    num[:] = rng.random(N).astype("float32")
    num.attrs.update(ARRAY)
    cat = obs.create_group("grp")
    cat.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
    _strings(cat, "categories", ["a", PAY2])
    c = new_array(cat, "codes", shape=(N,), dtype="int8")
    c[:] = (np.arange(N) % 2).astype("int8")
    c.attrs.update(ARRAY)
    var = g.create_group("var")
    var.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe",
                      "encoding-version": "0.2.0"})
    _strings(var, "_index", ["G1", PAY2])
    x = new_array(g, "X", shape=(N, 2), dtype="float32")
    x[:] = rng.random((N, 2)).astype("float32")
    x.attrs.update(ARRAY)
    obsm = g.create_group("obsm")
    obsm.attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    umap = new_array(obsm, "X_umap", shape=(N, 2), dtype="float32")
    umap[:] = rng.normal(0, 1, (N, 2)).astype("float32")
    umap.attrs.update(ARRAY)
    for name in ("layers", "obsp", "uns", "varm", "varp"):
        g.create_group(name).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    _store(data / "markup.zarr")
    home = tmp_path_factory.mktemp("home")
    DATA["store"] = str(data / "markup.zarr")
    DATA["sets"] = home / "panel-sets"
    port = _port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data), "--no-browser", "--auth-disabled"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    # ready when the server answers: a refused connection returns at once, so this asks again, with no pause
    deadline = time.monotonic() + 120
    ready = False
    while not ready and proc.poll() is None and time.monotonic() < deadline:
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            ready = True
        except OSError:
            pass
    if not ready:
        proc.kill()
        pytest.fail("server did not start")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


UMAP = lambda c: {"type": "obsm", "key": "X_umap", "column": str(c)}   # noqa: E731


def _link(root, panels, hierarchy=None):
    ids = list(panels)
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in ids]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy or tiles,
                               "controlState": {i: True for i in ids}, "panelConfigs": panels}}
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}#view={payload}"


def _open(browser, url, ready):
    page = browser.new_page(viewport={"width": 1500, "height": 1000})
    seen = {"errors": [], "dialogs": []}
    page.on("pageerror", lambda e: seen["errors"].append(str(e)))
    page.on("dialog", lambda d: (seen["dialogs"].append(d.message), d.dismiss()))
    page.goto(url)
    page.wait_for_selector(ready, timeout=30000)
    return page, seen


def _quiet(page, seen):
    """Whatever ran after load has run: the page is idle, then nothing was executed."""
    page.wait_for_load_state("networkidle")
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert page.evaluate("window.__pwned") is None, "markup in a name ran as code"
    assert seen["dialogs"] == []


def test_panel_titles_in_the_chooser_are_text(server, browser):
    plot = {"id": "cell-plot-a", "title": PAY1, "x": UMAP(0), "y": UMAP(1), "color": {"type": "none"}}
    table = {"id": "cell-table-b", "title": PAY2, "columns": [{"type": "obs", "key": "grp", "column": ""}]}
    page, seen = _open(browser, _link(server, {"cell-plot-a": plot, "cell-table-b": table}),
                       ".tile[data-tile-id='cell-table-b'] table")
    try:
        page.wait_for_function("() => document.querySelectorAll('.source-panel-option .tile-type-label').length === 2", timeout=30000)
        labels = page.evaluate("[...document.querySelectorAll('.source-panel-option .tile-type-label')]"
                               ".map(e => e.textContent)")
        assert sorted(labels) == sorted([PAY1, PAY2]), labels
        _quiet(page, seen)
        assert not seen["errors"], seen["errors"]
    finally:
        page.close()


def test_a_panel_id_that_is_markup_is_not_used(server, browser):
    pid = 'cell-plot-"><img src=x onerror=window.__pwned=1>'
    plot = {"id": pid, "title": "ok", "x": UMAP(0), "y": UMAP(1), "color": {"type": "none"}}
    page, seen = _open(browser, _link(server, {pid: plot}), ".tile[data-tile-id]")
    try:
        _quiet(page, seen)
        ids = page.evaluate("[...document.querySelectorAll('.tile[data-tile-id]')].map(e => e.dataset.tileId)")
        assert ids and all("<" not in i and '"' not in i for i in ids), ids
    finally:
        page.close()


def test_plot_settings_that_are_markup_are_not_run(server, browser):
    plot = {"id": "cell-plot-a", "title": "ok", "x": UMAP(0), "y": UMAP(1), "color": {"type": "none"},
            "pointOpacity": PAY2, "colorMin": PAY2, "colorMax": PAY1}
    page, seen = _open(browser, _link(server, {"cell-plot-a": plot}), ".tile .js-plotly-plot")
    try:
        _quiet(page, seen)
    finally:
        page.close()


def test_table_names_and_values_are_text(server, browser):
    table = {"id": "cell-table-b", "title": "t",
             "columns": [{"type": "obs", "key": PAY1, "column": ""}, {"type": "obs", "key": "grp", "column": ""}]}
    genes = {"id": "gene-table-c", "title": "g", "columns": []}
    page, seen = _open(browser, _link(server, {"cell-table-b": table, "gene-table-c": genes}),
                       ".tile[data-tile-id='cell-table-b'] table tbody tr")
    try:
        page.wait_for_selector(".tile[data-tile-id='gene-table-c'] table tbody tr", timeout=30000)
        # the table is drawn before its columns are read: its values are looked at once they are there
        page.wait_for_function("() => document.querySelectorAll(\".tile[data-tile-id='cell-table-b'] .dataTables_scrollHead th[data-score-state=ready]\").length === 2", timeout=30000)
        # the header and the body of a DataTables table are separate tables: read the whole tile
        text = "id => document.querySelector(`.tile[data-tile-id='${id}'] .dt-container, .tile[data-tile-id='${id}'] .dataTables_wrapper`).textContent"
        shown = page.evaluate(text, "cell-table-b")
        assert PAY1 in shown and PAY2 in shown, shown[:400]
        genes_shown = page.evaluate(text, "gene-table-c")
        assert PAY2 in genes_shown, genes_shown[:400]
        _quiet(page, seen)
        assert not seen["errors"], seen["errors"]
    finally:
        page.close()


def test_a_filter_dropdown_of_values_is_text(server, browser):
    table = {"id": "cell-table-b", "title": "t", "columns": [{"type": "obs", "key": "grp", "column": ""}],
             "searchBuilderConfig": {"logic": "AND", "criteria": [
                 {"condition": "=", "data": "grp", "origData": "obs_grp_main", "type": "string", "value": ["a"]}]}}
    page, seen = _open(browser, _link(server, {"cell-table-b": table}),
                       ".tile[data-tile-id='cell-table-b'] table tbody tr")
    try:
        page.wait_for_selector(".dtsb-criteria", state="attached", timeout=30000)
        options = page.evaluate("[...document.querySelectorAll('.dtsb-criteria select option')].map(o => o.textContent)")
        assert any(PAY2 in o for o in options), options
        _quiet(page, seen)
    finally:
        page.close()


def _write_set(name, doc_name):
    """A panel set in the older shape, whose list shows the panels' icons with their titles."""
    DATA["sets"].mkdir(exist_ok=True)
    configs = {
        "cell-plot-a": {"id": "cell-plot-a", "type": "cell-plot", "title": PAY1,
                        "config": {"id": "cell-plot-a", "title": PAY1}},
        "cell-table-b": {"id": "cell-table-b", "type": "cell-table", "title": PAY2,
                         "config": {"id": "cell-table-b", "title": PAY2}}}
    (DATA["sets"] / f"{name}.json").write_text(json.dumps(
        {"name": doc_name, "dataset": DATA["store"], "panelConfigs": configs}))


@pytest.mark.parametrize("where", ["dialog", "welcome"])
def test_panel_set_names_and_panel_titles_in_the_lists_are_text(server, browser, where):
    _write_set("safe-name", "safe-name")      # panel titles that are markup
    _write_set("odd-name", PAY1)              # a name that is markup (a hand-made set's)
    base = f"{server}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}"
    page, seen = _open(browser, base, ".panel-type-option[data-type='cell-plot']")
    try:
        if where == "dialog":
            page.click("#btn-load-session")
            page.locator("#session-grid .session-card").first.wait_for(timeout=30000)
            previews = "#session-grid .session-card[data-session-name='safe-name'] .session-card-preview > i"
            page.locator(previews).first.wait_for(timeout=30000)
            titles = page.evaluate(f"[...document.querySelectorAll(\"{previews}\")].map(e => e.title)")
            assert PAY1 in titles and PAY2 in titles, titles
            names = page.evaluate("[...document.querySelectorAll('#session-grid .session-card-title')]"
                                  ".map(e => e.textContent)")
            assert any(PAY1 in n for n in names), names
        else:
            page.locator(".session-item .session-name").first.wait_for(timeout=30000)
            page.locator(".session-item .session-card-preview[data-session-name='safe-name'] > i").first.wait_for(timeout=30000)
            names = page.evaluate("[...document.querySelectorAll('.session-item .session-name')]"
                                  ".map(e => e.textContent.trim())")
            assert any(PAY1 in n for n in names), names
        _quiet(page, seen)
        assert not seen["errors"], seen["errors"]
    finally:
        page.close()
