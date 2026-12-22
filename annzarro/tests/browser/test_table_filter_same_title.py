"""A filter on one of two table columns with the same title tests that column, in a real browser.

An obs column "Cell ID" has the title of the table's own first column. SearchBuilder took the conditions and the list of values of
the first column with a saved condition's title or key, and the values of the last one with the title. A reopened filter on the
cells' own names tested the obs column and kept no row; one on an obs column of numbers was read as text, where "Less Than" does not
exist, and let every row pass. Moving or deleting a condition builds every condition again, with the same mistake. A condition is found by its
column's key now.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.zarr_compat import open_group, write_array, write_strings
from annzarro.tests.browser.table_filter import open_filter, popover  # noqa: E402

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS, N_GENES = 60, 8
CELLS = [f"c{i:02d}" for i in range(N_CELLS)]
CELL_ID = [f"S{i % 6}" for i in range(N_CELLS)]                                          # obs column "Cell ID"
NUMBERED = np.arange(N_CELLS, dtype=float)                                               # and as numbers, in another store
SCORE = np.array([np.nan if i % 5 == 0 else (i % 11) - 2.0 for i in range(N_CELLS)])     # every fifth cell has none
IDENT = ["a" if i % 2 else "b" for i in range(N_CELLS)]                                  # obs column "orig.ident"
TABLE, PLOT = "cell-table-T", "cell-plot-P"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path, cell_id=CELL_ID):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["Cell ID", "score", "orig.ident"]})
    for name, values in (("_index", CELLS), ("Cell ID", cell_id), ("orig.ident", IDENT)):
        if isinstance(values, np.ndarray):
            _encode(write_array(obs, name, values), "array")
        else:
            _encode(write_strings(obs, name, values), "string-array")
    _encode(write_array(obs, "score", SCORE), "array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": []})
    _encode(write_strings(var, "_index", [f"g{i}" for i in range(N_GENES)]), "string-array")
    grid = np.arange(N_CELLS * N_GENES, dtype=np.float32).reshape(N_CELLS, N_GENES)
    _encode(write_array(root, "X", grid), "array")
    obsm = _encode(root.create_group("obsm"), "dict", "0.1.0")
    _encode(write_array(obsm, "X_umap", grid[:, :2]), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    def prepare(d):
        _make_store(str(d / "filters.zarr"))
        _make_store(str(d / "numbers.zarr"), NUMBERED)
    root, proc, data = start_server(tmp_path_factory, prepare=prepare)
    yield root, str(data / "filters.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser.new_context(viewport={"width": 1500, "height": 1200}, accept_downloads=True).new_page()
        browser.close()


def _url(root, store, view):
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def _view(criteria, logic="AND"):
    """A table with the three columns and this filter, and a plot that shows only the table's cells."""
    table = {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": k, "column": ""} for k in ("Cell ID", "score", "orig.ident")],
             "searchBuilderConfig": {"logic": logic, "criteria": criteria}}
    plot = {"id": PLOT, "title": "plot", "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None, "tableFilter": TABLE, "removeNonTableEntries": True,
            "color": {"type": "obs", "key": "orig.ident", "column": ""}}
    return {"v": 1, "subset": None, "layout": {
        "v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
                               "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in (TABLE, PLOT)]}],
        "controlState": {TABLE: True, PLOT: True}, "panelConfigs": {TABLE: table, PLOT: plot}}}


def _wait_table(page):
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table');"
                           f" return t && {DT}.columns().count() === 4 && {DT}.rows().count() === {N_CELLS} && !document.querySelector('.az-score-held') && !document.querySelector('th[data-score-state=reading]'); }}", timeout=90000)


def _rows(page):
    """The names of the rows that pass the table's filter."""
    return sorted(page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).data().toArray().map(r => r._index)"))


def _plotted(page, want):
    """The cells the linked plot draws, once they are `want` (or after 30 s)."""
    names = """() => { const g = document.querySelector('.tile[data-tile-id="%s"] .js-plotly-plot');
        return g && g.data ? g.data.flatMap(t => Array.from(t.customdata || [])).map(v => String(Array.isArray(v) ? v[0] : v)).sort() : null; }""" % PLOT
    try:
        page.wait_for_function(f"(want) => JSON.stringify(({names})()) === JSON.stringify(want)", arg=want, timeout=30000)
    except playwright.TimeoutError:
        pass
    return page.evaluate(names)


def _names(keep):
    return [CELLS[i] for i in range(N_CELLS) if keep(i)]


def _condition(title, key, value, condition="=", kind="string"):
    return {"condition": condition, "data": title, "origData": key, "type": kind, "value": [value]}


def test_a_reopened_filter_on_the_cells_own_names(page, server):
    page.goto(_url(*server, _view([_condition("Cell ID", "_index", "c07")])))
    _wait_table(page)
    assert _rows(page) == ["c07"]
    assert _plotted(page, ["c07"]) == ["c07"]
    # the saved form is what it was: title and key
    saved = page.evaluate(f"() => {DT}.searchBuilder.getDetails().criteria[0]")
    assert (saved["data"], saved["origData"]) == ("Cell ID", "_index"), saved


def test_a_reopened_filter_on_the_obs_column_lists_its_values(page, server):
    want = _names(lambda i: CELL_ID[i] == "S1")
    page.goto(_url(*server, _view([_condition("Cell ID", "obs_Cell_ID_main", "S1")])))
    _wait_table(page)
    assert _rows(page) == want
    listed = page.eval_on_selector_all(f"{TAB} select.dtsb-value option.dtsb-option", "l => l.map(o => o.value)")
    assert listed == [f"S{i}" for i in range(6)]


def test_a_reopened_filter_on_an_obs_column_of_numbers(page, server):
    root, store = server
    want = _names(lambda i: NUMBERED[i] < 5)
    page.goto(_url(root, store.replace("filters.zarr", "numbers.zarr"),
                   _view([_condition("Cell ID", "obs_Cell_ID_main", "5", "<", "num")])))
    _wait_table(page)
    assert _rows(page) == want


def test_a_condition_moved_into_a_group_stays_on_its_column(page, server):
    page.goto(_url(*server, _view([])))
    _wait_table(page)
    open_filter(page, TABLE)
    page.click(f"{popover(TABLE)} .dtsb-add")
    page.select_option(f"{popover(TABLE)} select.dtsb-data", value="0")
    page.select_option(f"{popover(TABLE)} select.dtsb-condition", value="=")
    page.wait_for_selector(f"{popover(TABLE)} select.dtsb-value", state="visible")
    page.select_option(f"{popover(TABLE)} select.dtsb-value", label="c07")
    page.wait_for_function(f"() => {DT}.rows({{search: 'applied'}}).count() === 1", timeout=20000)
    page.click(f"{popover(TABLE)} .dtsb-add")                     # one of several conditions can be moved
    page.click(f"{popover(TABLE)} .dtsb-right >> nth=0")          # into a group: every condition is built again
    page.wait_for_function(f"() => ({DT}.searchBuilder.getDetails().criteria[0] || {{}}).criteria", timeout=20000)
    page.evaluate(f"() => {DT}.draw()")
    assert _rows(page) == ["c07"]


@pytest.mark.parametrize("title, key, value, keep", [
    ("Cell ID", "obs_Cell_ID_main", "S1", lambda i: CELL_ID[i] == "S1"),
    ("orig.ident", "obs_orig\u241e2e\u241eident_main", "a", lambda i: IDENT[i] == "a")])
def test_a_condition_of_a_link_moves_into_a_group_and_out_again(page, server, title, key, value, keep):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    want = _names(keep)
    page.goto(_url(*server, _view([_condition(title, key, value), {**_condition(title, key, ""), "condition": "!null", "value": []}])))
    _wait_table(page)
    assert _rows(page) == want
    first = f"() => {DT}.searchBuilder.getDetails().criteria.map(c => c.criteria ? c.criteria.map(d => [d.origData, d.condition, d.value[0]]) : c.condition)"
    open_filter(page, TABLE)
    for button, shape in ((".dtsb-right", [[[key, "=", value]], "!null"]), (".dtsb-left", ["=", "!null"]), (".dtsb-right", [[[key, "=", value]], "!null"])):
        page.click(f"{popover(TABLE)} {button} >> nth=0")
        try:
            page.wait_for_function(f"(want) => JSON.stringify(({first})().map(c => JSON.stringify(c)).sort()) === JSON.stringify(want)",
                                   arg=sorted(json.dumps(c, separators=(",", ":"), ensure_ascii=False) for c in shape), timeout=5000)
        except playwright.TimeoutError:
            pass                                        # the assertion says what is there instead
        got = page.evaluate(first)
        assert sorted(got, key=str) == sorted(shape, key=str), got
        assert not errors, errors
        page.evaluate(f"() => {DT}.draw()")
        assert _rows(page) == want


def test_a_key_the_table_does_not_have_is_still_found_by_its_title(page, server):
    # a key as releases wrote it before they encoded the dot of a column's name
    page.goto(_url(*server, _view([_condition("orig.ident", "obs_orig.ident_main", "a")])))
    _wait_table(page)
    assert _rows(page) == _names(lambda i: IDENT[i] == "a")

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "table_filter_same_title_links.json")) as fh:
    LINKS = json.load(fh)          # share links that v0.8.0 and v0.9.8 wrote over this store, by release and name

KEPT = {
    "names": lambda i: CELLS[i] == "c07",
    "same-title": lambda i: CELL_ID[i] == "S1",
    "nested": lambda i: IDENT[i] == "a" and (SCORE[i] < 0 or CELL_ID[i] == "S1"),
}


@pytest.mark.parametrize("name", list(KEPT))
@pytest.mark.parametrize("release", list(LINKS))
def test_a_link_of_an_older_release_finds_its_columns(page, server, release, name):
    page.goto(LINKS[release][name].replace("{root}", server[0]))
    _wait_table(page)
    assert _rows(page) == _names(KEPT[name])
