"""A cell without a value in a number column passes no comparison of a table filter but "Not", in a real browser.

SearchBuilder read an empty cell as 0: "less than 5" and "equals 0" kept the cells without a value, and the plot linked to the
table, the CSV and the counts followed. "Not" leaves out the value it names and nothing else, so it keeps them; no other comparison
does, "Not Between" included; "Empty" finds them.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import csv
import io
import json
import os
import pathlib
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS, N_GENES = 60, 8
CELLS = [f"c{i:02d}" for i in range(N_CELLS)]
CELL_ID = [f"S{i % 6}" for i in range(N_CELLS)]                                          # obs column "Cell ID"
SCORE = np.array([np.nan if i % 5 == 0 else (i % 11) - 2.0 for i in range(N_CELLS)])     # every fifth cell has none
IDENT = ["a" if i % 2 else "b" for i in range(N_CELLS)]                                  # obs column "orig.ident"
TABLE, PLOT = "cell-table-T", "cell-plot-P"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["Cell ID", "score", "orig.ident"]})
    for name, values in (("_index", CELLS), ("Cell ID", CELL_ID), ("orig.ident", IDENT)):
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


HAS = ~np.isnan(SCORE)
CASES = {
    "less than 5": ("<", ["5"], HAS & (SCORE < 5)),
    "equals 0": ("=", ["0"], HAS & (SCORE == 0)),
    "not 3": ("!=", ["3"], SCORE != 3),               # and those without a value
    "not between 1 and 4": ("!between", ["1", "4"], HAS & ((SCORE < 1) | (SCORE > 4))),
    "empty": ("null", [], ~HAS),
}


def _score(condition, value):
    return {"condition": condition, "data": "score", "origData": "obs_score_main", "type": "num", "value": value}


@pytest.mark.parametrize("case", list(CASES))
def test_the_table_the_plot_the_count_and_the_csv_have_the_same_cells(page, server, case):
    condition, value, keep = CASES[case]
    want = _names(lambda i: keep[i])
    assert 0 < len(want) < N_CELLS
    page.goto(_url(*server, _view([_score(condition, value)])))
    _wait_table(page)
    assert _rows(page) == want
    assert f"of {len(want)} entries (filtered from {N_CELLS}" in page.inner_text(f"{TAB} .dataTables_info")
    assert _plotted(page, want) == want
    with page.expect_download() as info:
        page.click(f"#export-csv-{TABLE}")
    exported = list(csv.reader(io.StringIO(pathlib.Path(info.value.path()).read_text(encoding="utf-8-sig"))))
    assert sorted(row[0] for row in exported[1:]) == want


def test_a_closed_table_filters_the_plot_by_the_same_rule(page, server):
    want = _names(lambda i: HAS[i] and SCORE[i] < 5)
    page.goto(_url(*server, _view([_score("<", ["5"])])))
    _wait_table(page)
    page.evaluate(f"() => window.PanelManager.closePanel('{TABLE}')")
    view = page.evaluate("() => (window.SessionManager || window.sessionManager).captureView()")
    again = page.context.new_page()            # the closed table's filter is built in the background here
    again.goto(_url(*server, view))
    assert _plotted(again, want) == want

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "table_filter_missing_links.json")) as fh:
    LINKS = json.load(fh)          # share links that v0.8.0 and v0.9.8 wrote over this store, by release and name


@pytest.mark.parametrize("release", list(LINKS))
def test_a_link_of_an_older_release_opens_with_its_filter(page, server, release):
    want = _names(lambda i: HAS[i] and SCORE[i] < 5)
    page.goto(LINKS[release]["gaps"].replace("{root}", server[0]))
    _wait_table(page)
    saved = page.evaluate(f"() => {DT}.searchBuilder.getDetails().criteria")
    assert [(c["data"], c["condition"], c["value"]) for c in saved] == [("score", "<", ["5"])]
    assert _rows(page) == want
