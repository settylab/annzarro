"""N/A in the value list of a table filter means the cells without a value, in a real browser.

Choosing it under "Equals" or "Not" threw ("Cannot read properties of null") and the condition was not applied. "Equals" N/A is
"Empty" now and "Not" N/A is "Not Empty": in the table, the plot linked to it, a link, and a cell subset that copies the filter.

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
SCORE = np.array([np.nan if i % 5 == 0 else (i % 11) - 2.0 for i in range(N_CELLS)])     # every fifth cell has none
DRUG = [None if i % 4 == 0 else "ab"[i % 2] for i in range(N_CELLS)]                     # text, every fourth cell has none
FULL = np.arange(N_CELLS) % 7 + 0.0                                                      # numbers, none missing
TABLE, PLOT = "cell-table-T", "cell-plot-P"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["drug", "full", "score"]})
    _encode(write_strings(obs, "_index", CELLS), "string-array")
    drug = _encode(obs.create_group("drug"), "categorical")
    drug.attrs["ordered"] = False
    _encode(write_strings(drug, "categories", ["a", "b"]), "string-array")
    _encode(write_array(drug, "codes", np.array([-1 if d is None else "ab".index(d) for d in DRUG], dtype=np.int8)), "array")
    _encode(write_array(obs, "full", FULL), "array")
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
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "filters.zarr")))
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
    table = {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": k, "column": ""} for k in ("drug", "full", "score")],
             "searchBuilderConfig": {"logic": logic, "criteria": criteria}}
    plot = {"id": PLOT, "title": "plot", "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None, "tableFilter": TABLE, "removeNonTableEntries": True,
            "color": {"type": "obs", "key": "full", "column": ""}}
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


MISSING = {"score": np.isnan(SCORE), "drug": np.array([d is None for d in DRUG])}


def _condition(condition, value, column="score", kind="num"):
    return {"condition": condition, "data": column, "origData": f"obs_{column}_main", "type": kind, "value": value}


def _pick(page, column, condition, text):
    open_filter(page, TABLE)
    page.click(f"{popover(TABLE)} .dtsb-add")
    page.select_option(f"{popover(TABLE)} select.dtsb-data", label=column)
    page.select_option(f"{popover(TABLE)} select.dtsb-condition", value=condition)
    page.wait_for_selector(f"{popover(TABLE)} select.dtsb-value", state="visible")
    page.select_option(f"{popover(TABLE)} select.dtsb-value", label=text)


def _settled_rows(page, want):
    try:
        page.wait_for_function(f"() => {DT}.rows({{search: 'applied'}}).count() === {len(want)}", timeout=10000)
    except playwright.TimeoutError:
        pass
    return _rows(page)


def _copied_to_a_subset(page):
    """What the subset dialog says of the table's filter."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    for box in ("#subset-enabled", "#subset-n-all"):
        if not page.is_checked(box):
            page.check(box)
    page.click("#subset-import")
    # not "cells will be shown" alone: the count of all cells, asked for when the box was ticked, stands until the filter's own is in
    page.wait_for_function("() => /pass the filter|Not copied|no filter/.test(document.getElementById('subset-preview').textContent)", timeout=30000)
    return page.inner_text("#subset-preview")


@pytest.mark.parametrize("column", ["score", "drug"])
@pytest.mark.parametrize("condition", ["=", "!="])
def test_na_picked_in_the_list_means_the_cells_without_a_value(page, server, column, condition):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    want = _names(lambda i: MISSING[column][i] == (condition == "="))
    assert 0 < len(want) < N_CELLS
    page.goto(_url(*server, _view([])))
    _wait_table(page)
    _pick(page, column, condition, "no value")
    assert _settled_rows(page, want) == want
    assert _plotted(page, want) == want
    assert not errors, errors
    # a link made now opens with the same rows
    view = page.evaluate("() => (window.SessionManager || window.sessionManager).captureView()")
    again = page.context.new_page()
    again.goto(_url(*server, view))
    _wait_table(again)
    assert _rows(again) == want
    again.close()
    # and a cell subset that copies the filter holds the same number of cells
    said = _copied_to_a_subset(page)
    assert said.startswith(f"{len(want)} of {N_CELLS} cells will be shown"), said


def test_na_or_a_number_keeps_both(page, server):
    want = _names(lambda i: MISSING["score"][i] or SCORE[i] == 3)
    page.goto(_url(*server, _view([])))
    _wait_table(page)
    page.evaluate(f"(d) => {DT}.searchBuilder.rebuild(d)", {"logic": "OR", "criteria": [_condition("=", ["3"]), _condition("=", [""])]})
    assert _settled_rows(page, want) == want
    said = _copied_to_a_subset(page)
    assert said.startswith(f"{len(want)} of {N_CELLS} cells will be shown"), said


def test_a_saved_na_condition_on_a_column_without_gaps_keeps_no_row(page, server):
    page.goto(_url(*server, _view([_condition("=", [""], "full")])))
    _wait_table(page)
    assert _rows(page) == []
