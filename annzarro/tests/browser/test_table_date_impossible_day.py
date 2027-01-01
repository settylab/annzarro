"""A day no calendar has (2024-02-30) in a date column does not switch a date filter off in Safari.

DataTables asks the browser whether each value is a date. Chrome reads 2024-02-30 as 1 March; WebKit refuses it, typed the whole
column as text there, and a saved date condition, which text does not have, let every row pass. The column is one of dates in both
now, and the cell with the impossible day passes no comparison but "Not", which leaves out the day it names and nothing else.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS, N_GENES = 12, 4
CELLS = [f"c{i:02d}" for i in range(N_CELLS)]
DAYS = [f"2024-{1 + i // 4:02d}-{5 + i:02d}" for i in range(N_CELLS)]
DAYS[7] = "2024-02-30"
CUT = "2024-02-10"
TILE = "cell-table-D"
TAB = f'.tile[data-tile-id="{TILE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": ["sampled"]})
    _encode(write_strings(obs, "_index", CELLS), "string-array")
    _encode(write_strings(obs, "sampled", DAYS), "string-array")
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
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "days.zarr")))
    yield root, str(data / "days.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(params=["chromium", "webkit"])
def page(request):
    with playwright.sync_playwright() as pw:
        browser = getattr(pw, request.param).launch()
        page = browser.new_page(viewport={"width": 1300, "height": 900})
        yield page
        browser.close()


def _open(page, server, condition, value, kind):
    root, store = server
    table = {"id": TILE, "title": "cells", "columns": [{"type": "obs", "key": "sampled", "column": ""}],
             "searchBuilderConfig": {"logic": "AND", "criteria": [
                 {"condition": condition, "data": "sampled", "origData": "obs_sampled_main", "type": kind, "value": [value]}]}}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": TILE, "controlsVisible": False}],
                               "controlState": {TILE: False}, "panelConfigs": {TILE: table}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={store}#view={enc}")
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table');"
                           f" return t && {DT}.columns().count() === 2 && {DT}.rows().count() === {N_CELLS} && !document.querySelector('.az-score-held') && !document.querySelector('th[data-score-state=reading]'); }}", timeout=90000)
    return sorted(page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).data().toArray().map(r => r._index)"))


def test_a_saved_date_condition_filters_beside_an_impossible_day(page, server):
    want = [c for c, d in zip(CELLS, DAYS) if d < CUT]
    assert 0 < len(want) < N_CELLS
    assert _open(page, server, "<", CUT, "date") == want


@pytest.mark.parametrize("condition, value, want", [
    ("!=", DAYS[0], [d for d in DAYS if d != DAYS[0]]), ("=", "2024-03-01", []), (">", CUT, [d for d in DAYS if d > CUT and d != "2024-02-30"]),
], ids=["not", "equals", "after"])
def test_the_impossible_day_passes_not_and_no_other_comparison(page, server, condition, value, want):
    """2024-03-01 is the day some browsers read it as."""
    assert _open(page, server, condition, value, "date") == [c for c, d in zip(CELLS, DAYS) if d in want]


def test_a_condition_saved_on_such_a_column_as_text_still_filters_in_webkit(page, server):
    if page.context.browser.browser_type.name != "webkit":
        pytest.skip("Chromium has always typed the column as dates")
    assert _open(page, server, "contains", "2024-02", "string") == [c for c, d in zip(CELLS, DAYS) if "2024-02" in d]
