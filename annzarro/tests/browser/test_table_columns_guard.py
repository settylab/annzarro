"""The rows of a table are never those of a filter built over a column that is not there (plan step 3 of the table rework).

test_table_columns_async.py holds reads of numbers and text on the small fixture. Here the other kinds of condition, on a store of its
own (10,100 cells, so that a column of labels is filtered by typing): Yes/No saved as the cells show it and as an older link saved it,
typed text, a date. Then what else reads a held table (a Gene Plot filtered by a Gene Table), a change to other cells of the same
number while a column is read, and a line's column: the numbers of an older link, and those numbers once its operand column is removed.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS, N_GENES = 10_100, 20
CELLS = [f"c{i:05d}" for i in range(N_CELLS)]
GENES = [f"g{i:02d}" for i in range(N_GENES)]
FLAG = np.array([i % 3 == 0 for i in range(N_CELLS)])
DATES = [f"2024-{1 + i % 12:02d}-{1 + i % 27:02d}" for i in range(N_CELLS)]
LABELS = [f"barcode-{(i * 7919) % N_CELLS:05d}" for i in range(N_CELLS)]
COUNTS = np.array([(i * 37) % 1000 + 0.25 for i in range(N_CELLS)])
UMAP = np.random.default_rng(3).random((N_CELLS, 2), dtype=np.float32)
WEIGHT = np.arange(N_GENES, dtype=np.float64)
CUT = "2024-03-01"
TABLE, GENE_TABLE, GENE_PLOT = "cell-table-G", "gene-table-G", "gene-plot-G"
BOX = f"#table-container-{TABLE}"
HELD = f"{BOX}.az-score-held"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["flag", "sampled", "label", "counts"]})
    _encode(write_strings(obs, "_index", CELLS), "string-array")
    _encode(write_array(obs, "flag", FLAG), "array")
    _encode(write_strings(obs, "sampled", DATES), "string-array")
    _encode(write_strings(obs, "label", LABELS), "string-array")
    _encode(write_array(obs, "counts", COUNTS), "array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": ["weight"]})
    _encode(write_strings(var, "_index", GENES), "string-array")
    _encode(write_array(var, "weight", WEIGHT), "array")
    _encode(write_array(root, "X", np.random.default_rng(5).random((N_CELLS, N_GENES), dtype=np.float32)), "array")
    obsm = _encode(root.create_group("obsm"), "dict", "0.1.0")
    _encode(write_array(obsm, "X_umap", UMAP), "array")
    varm = _encode(root.create_group("varm"), "dict", "0.1.0")
    _encode(write_array(varm, "PCs", np.random.default_rng(7).random((N_GENES, 2), dtype=np.float32)), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "guard.zarr")))
    yield root, str(data / "guard.zarr")
    proc.terminate()
    proc.wait(10)


def obs(key):
    return {"type": "obs", "key": key, "column": ""}


def _link(root, store, configs, subset=None):
    ids = list(configs)
    tiles = [{"type": "tile", "id": i, "controlsVisible": False} for i in ids]
    hierarchy = tiles if len(tiles) == 1 else [{"type": "split", "direction": "horizontal",
                                                "panes": [{"percentage": 50}, {"percentage": 50}], "children": tiles}]
    view = {"v": 1, "subset": subset, "layout": {"v": 1, "hierarchy": hierarchy, "controlState": {i: False for i in ids},
                                                 "panelConfigs": {i: {"id": i, **c} for i, c in configs.items()}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


class Held:
    """A page whose reads of the named obs and var columns wait until the test lets them go."""

    def __init__(self, pw, hold=()):
        self.browser = pw.chromium.launch()
        self.page = self.browser.new_page(viewport={"width": 1400, "height": 1000})
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.hold = set(hold)
        self.routes = []
        for pattern in ("**/api/v1/data/obs?*", "**/api/v1/data/var?*"):
            self.page.route(pattern, self._route)

    def _route(self, route):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(route.request.url).query)
        if any(name in column for name in self.hold for column in query.get("columns", [])):
            self.routes.append(route)
        else:
            route.continue_()

    def release(self):
        self.hold = set()
        while self.routes:
            route = self.routes.pop()
            try:
                route.continue_()
            except playwright.Error:
                pass                      # a read that was stopped meanwhile

    def wait_read(self):
        """A held read has arrived at the route."""
        for _ in range(4000):
            if self.routes:
                return
            self.page.evaluate("() => new Promise((resolve) => requestAnimationFrame(resolve))")
        raise AssertionError("no read arrived")

    def ready(self, table=TABLE):
        self.page.wait_for_function("(id) => window.PanelManager && window.PanelManager.getPanel(id) && window.PanelManager.getPanel(id).isReady()"
                                    " && !document.querySelector(`#table-container-${id}.az-score-held`)"
                                    " && [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th[data-score-state]`)]"
                                    ".every(th => th.dataset.scoreState === 'ready')", arg=table, timeout=60_000)


ROWS = """(id) => jQuery(document.querySelector(`#table-container-${id} table[id^=DataTables_Table]`)).DataTable()
    .rows({search: 'applied'}).indexes().toArray()"""
FILTER = "(id) => JSON.stringify(window.PanelManager.getPanel(id).getConfig().searchBuilderConfig)"
#: the shown rows of a table as [name, text of column `col`]
PAIRS = """([id, col]) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollBody tbody tr`)]
    .filter(tr => tr.children[col]).map(tr => [tr.children[0].textContent.trim(), tr.children[col].textContent.trim()])"""


def _condition(key, kind, condition, value):
    return {"data": key, "origData": f"obs_{key}_main", "condition": condition, "type": kind, "value": [value]}


CASES = {
    "yes": ("flag", _condition("flag", "string", "=", "Yes"), int(FLAG.sum())),
    "yes-as-an-older-link": ("flag", _condition("flag", "string", "=", "true"), int(FLAG.sum())),
    "typed-text": ("label", _condition("label", "az-text", "contains", "7"), sum("7" in v for v in LABELS)),
    "date": ("sampled", _condition("sampled", "date", "<", CUT), sum(d < CUT for d in DATES)),
}


@pytest.mark.parametrize("case", list(CASES))
def test_a_late_column_of_each_kind_holds_the_rows_and_then_gives_those_of_a_table_loaded_whole(server, case):
    root, store = server
    column, criterion, count = CASES[case]
    link = _link(root, store, {TABLE: {"columns": [obs(column)], "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}}})
    with playwright.sync_playwright() as pw:
        whole, late = Held(pw), Held(pw, hold=[column])
        try:
            whole.page.goto(link)
            whole.ready()
            expected = whole.page.evaluate(ROWS, TABLE)
            assert len(expected) == count and 0 < count < N_CELLS
            late.page.goto(link)
            late.page.wait_for_selector(HELD, timeout=60_000)
            late.wait_read()
            assert late.page.evaluate("(id) => window.PanelManager.getPanel(id).isReady()", TABLE) is False
            held = json.loads(late.page.evaluate(FILTER, TABLE))["criteria"][0]
            assert (held["type"], held["condition"], held["origData"]) == (criterion["type"], criterion["condition"], criterion["origData"])
            late.release()
            late.ready()
            assert late.page.evaluate(ROWS, TABLE) == expected
            assert json.loads(late.page.evaluate(FILTER, TABLE)) == json.loads(whole.page.evaluate(FILTER, TABLE))
            assert not whole.errors and not late.errors, (whole.errors, late.errors)
        finally:
            whole.browser.close()
            late.browser.close()


DRAWN = """(id) => { const g = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
    return g && g.data ? g.data.reduce((n, t) => n + ((t.customdata && t.customdata.length) || 0), 0) : null; }"""


def test_a_gene_plot_draws_no_gene_while_the_column_its_gene_table_filters_by_is_read(server):
    root, store = server
    pc = lambda c: {"type": "varm", "key": "PCs", "column": c}  # noqa: E731
    criterion = {"data": "weight", "origData": "var_weight_main", "condition": ">", "type": "num", "value": ["11.5"]}
    link = _link(root, store, {
        GENE_PLOT: {"x": pc("0"), "y": pc("1"), "z": None, "tableFilter": GENE_TABLE, "removeNonTableEntries": True},
        GENE_TABLE: {"columns": [{"type": "var", "key": "weight", "column": ""}],
                     "searchBuilderConfig": {"logic": "AND", "criteria": [criterion]}}})
    with playwright.sync_playwright() as pw:
        app = Held(pw, hold=["weight"])
        try:
            app.page.goto(link)
            app.page.wait_for_selector(f"#table-container-{GENE_TABLE}.az-score-held", timeout=60_000)
            app.page.wait_for_selector(f'.tile[data-tile-id="{GENE_PLOT}"] .filter-notice', timeout=60_000)
            app.page.wait_for_function(f"(id) => ({DRAWN})(id) === 0", arg=GENE_PLOT, timeout=60_000)
            app.release()
            app.page.wait_for_function(f"(id) => ({DRAWN})(id) === 8", arg=GENE_PLOT, timeout=60_000)
            assert not app.errors, app.errors
        finally:
            app.browser.close()


def test_other_cells_of_the_same_number_while_a_column_is_read_never_show_a_value_of_other_cells(server):
    root, store = server
    truth = dict(zip(CELLS, COUNTS))
    link = _link(root, store, {TABLE: {"columns": [obs("counts")]}}, subset={"n": 50, "seed": 1, "part": 0})
    with playwright.sync_playwright() as pw:
        app = Held(pw, hold=["counts"])
        try:
            app.page.goto(link)
            app.page.wait_for_selector(f"{BOX} .dataTables_scrollBody tbody tr", timeout=60_000)
            app.wait_read()
            first = [name for name, _ in app.page.evaluate(PAIRS, [TABLE, 1])]
            subset = "async () => (await import('/static/js/data-manager.js')).DataManager.getSubsetParam()"
            before = app.page.evaluate(subset)
            app.page.click("#subset-part-next")
            until(app.page, "async (before) => (await import('/static/js/data-manager.js')).DataManager.getSubsetParam() !== before", before)

            def values_are_their_cells():
                for name, text in app.page.evaluate(PAIRS, [TABLE, 1]):
                    assert text in ("…", "") or abs(float(text) - truth[name]) < 1e-3, (name, text, truth[name])

            values_are_their_cells()
            app.release()
            app.page.wait_for_function("""([box, first]) => { const names = [...document.querySelectorAll(`${box} .dataTables_scrollBody tbody tr td:first-child`)]
                .map(td => td.textContent.trim()); return names.length && !names.some(n => first.includes(n)); }""", arg=[BOX, first], timeout=60_000)
            app.ready()
            values_are_their_cells()
            assert all(text not in ("…", "") for _, text in app.page.evaluate(PAIRS, [TABLE, 1]))
            assert not app.errors, app.errors
        finally:
            app.browser.close()


LINE = {"type": "derived", "key": "counts − 100·X_umap:0", "column": "",
        "expr": {"y": obs("counts"), "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "m": 100}}


def _line_values_are_right(app, col):
    pairs = app.page.evaluate(PAIRS, [TABLE, col])
    assert pairs
    for name, text in pairs:
        i = int(name[1:])
        assert abs(float(text) - (COUNTS[i] - 100 * float(UMAP[i, 0]))) < 1e-3, (name, text)


def test_a_line_column_of_an_older_link_keeps_its_numbers_when_its_operand_column_is_removed(server):
    root, store = server
    link = _link(root, store, {TABLE: {"columns": [obs("counts"), LINE]}})
    with playwright.sync_playwright() as pw:
        app = Held(pw)
        try:
            app.page.goto(link)
            app.ready()
            _line_values_are_right(app, 2)
            app.page.evaluate("""async ([id, keep]) => { const panel = window.PanelManager.getPanel(id); panel.updateConfig({ columns: [keep] });
                await panel.refreshTable(); }""", [TABLE, LINE])
            app.page.wait_for_function("(box) => document.querySelectorAll(`${box} .dataTables_scrollHead th`).length === 2", arg=BOX, timeout=60_000)
            app.ready()
            _line_values_are_right(app, 1)
            assert app.page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns.map(c => c.type)", TABLE) == ["derived"]
            assert not app.errors, app.errors
        finally:
            app.browser.close()
