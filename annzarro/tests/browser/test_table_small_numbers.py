"""A small number in a table does not read as 0, a very large one keeps its exponent, and each is found by what it reads: chosen, typed, searched, sorted, and by a filter saved before.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import csv
import json
import os
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.table_filter import open_filter, popover, search
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

#: cell -> (its number, how the table writes it)
CELLS = {"a": (0.0, "0"), "b": (1e-7, "1e-7"), "c": (4e-7, "4e-7"), "d": (1.234567e-7, "1.2e-7"), "e": (-2.1e-6, "-0.0000021"),
         "f": (4e-5, "0.00004"), "g": (6e-5, "0.0001"), "h": (0.05, "0.05"), "i": (100.0, "100"), "j": (float("nan"), "")}
P = np.array([number for number, _ in CELLS.values()])
#: the same cells in the column of large numbers
LARGE = {"a": (1e30, "1e+30"), "b": (1e3, "1000"), "c": (2e40, "2e+40"), "d": (2e4, "20000"), "e": (1e300, "1e+300"),
         "f": (-1e30, "-1e+30"), "g": (1.5e100, "1.5e+100"), "h": (0.5, "0.5"), "i": (100.0, "100"), "j": (1e21, "1e+21")}
TABLE = "cell-table-T"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    for table, names, columns in (("obs", list(CELLS), ["p", "q"]), ("var", ["g0", "g1"], [])):
        frame = _encode(open_group(os.path.join(path, table), mode="w"), "dataframe")
        frame.attrs.update({"_index": "_index", "column-order": columns})
        _encode(write_strings(frame, "_index", names), "string-array")
        if columns:
            _encode(write_array(frame, "p", P), "array")
            _encode(write_array(frame, "q", np.array([number for number, _ in LARGE.values()])), "array")
    grid = np.arange(len(CELLS) * 2, dtype=np.float32).reshape(len(CELLS), 2)
    _encode(write_array(root, "X", grid), "array")
    _encode(write_array(_encode(root.create_group("obsm"), "dict", "0.1.0"), "X_umap", grid), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "small.zarr")))
    yield root, str(data / "small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser.new_page(viewport={"width": 1200, "height": 900})
        browser.close()


def _open(page, server, *criteria, column="p"):
    """The table by a link that holds this filter, as a saved view does."""
    root, store = server
    table = {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": column, "column": ""}],
             "searchBuilderConfig": {"logic": "AND", "criteria": list(criteria)}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": TABLE, "controlsVisible": True}],
                                               "controlState": {TABLE: True}, "panelConfigs": {TABLE: table}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table');"
                           f" return t && {DT}.columns().count() === 2 && {DT}.rows().count() === {len(CELLS)}"
                           f" && document.querySelector('{TAB} th[data-score-state]')?.dataset.scoreState === 'ready'; }}", timeout=60000)


def _rows(page):
    """The cells the filter lets through, in the order shown."""
    return page.evaluate(f"() => {DT}.rows({{search: 'applied', order: 'applied'}}).data().toArray().map(r => r._index)")


def _come(page, want):
    try:
        page.wait_for_function(f"(want) => JSON.stringify({DT}.rows({{search: 'applied'}}).data().toArray().map(r => r._index).sort()) === want",
                               arg=json.dumps(sorted(want), separators=(",", ":")), timeout=15000)
    except playwright.TimeoutError:
        pass
    assert sorted(_rows(page)) == sorted(want)


def _texts(page):
    return dict(page.evaluate(f"() => [...document.querySelectorAll('{TAB} .dataTables_scrollBody tbody tr')].map(tr => [...tr.cells].map(td => td.innerText.trim()))"))


def _condition(page, sign, column="p"):
    open_filter(page, TABLE)
    page.click(f"{popover(TABLE)} .dtsb-add")
    page.select_option(f"{popover(TABLE)} select.dtsb-data", label=column)
    page.select_option(f"{popover(TABLE)} select.dtsb-condition", value=sign)


def test_each_reads_as_what_it_is_and_the_list_tells_them_apart(page, server):
    _open(page, server)
    shown = _texts(page)
    assert {name: shown[name] for name, (number, _) in CELLS.items() if number == number} \
        == {name: text for name, (number, text) in CELLS.items() if number == number}
    cut = page.evaluate(f"() => [...document.querySelectorAll('{TAB} .dataTables_scrollBody tbody td')].filter(td => td.scrollWidth > td.clientWidth).map(td => td.innerText)")
    assert cut == [], "each is whole in its column"
    _condition(page, "=")
    page.wait_for_selector(f"{popover(TABLE)} select.dtsb-value", state="visible")
    listed = page.eval_on_selector(f"{popover(TABLE)} select.dtsb-value", "s => [...s.options].map(o => o.textContent)")
    assert [t for t in listed if t in {text for _, text in CELLS.values() if text}] \
        == [CELLS[name][1] for name in "eabdcfghi"], listed
    page.select_option(f"{popover(TABLE)} select.dtsb-value", label="1e-7")
    _come(page, "b")
    page.select_option(f"{popover(TABLE)} select.dtsb-value", label="1.2e-7")
    _come(page, "d")


@pytest.mark.parametrize("typed", ["1e-7", "1.0e-7", "0.0000001"])
def test_a_bound_typed_as_it_reads_holds_the_right_cells(page, server, typed):
    _open(page, server)
    _condition(page, ">")
    page.wait_for_selector(f"{popover(TABLE)} input.dtsb-value", state="visible")
    page.locator(f"{popover(TABLE)} input.dtsb-value").press_sequentially(typed)
    _come(page, "cdfghi")


def test_a_cells_text_is_found_by_the_search(page, server):
    _open(page, server)
    search(page, TABLE, _texts(page)["b"])
    _come(page, "b")


def test_the_order_is_that_of_the_numbers(page, server):
    _open(page, server)
    page.click(f"{TAB} .dataTables_scrollHead th[data-score-state]")
    page.wait_for_function(f"() => {DT}.order()[0]?.[0] === 1 && {DT}.order()[0]?.[1] === 'asc'", timeout=15000)
    assert [name for name in _rows(page) if name != "j"] == list("eabdcfghi")


@pytest.mark.parametrize("sign,value,want", [
    ("=", [1e-7], "b"), ("=", ["1e-7"], "b"), ("=", ["0"], "a"), ("!=", ["0"], "bcdefghij"), ("<", ["0.000001"], "abcde"), ("between", ["1e-7", "4e-7"], "bcd"),
], ids=["equals-number", "equals", "equals-zero", "not-zero", "below", "between"])
def test_a_filter_saved_before_holds_its_cells(page, server, sign, value, want):
    _open(page, server, {"condition": sign, "data": "p", "origData": "obs_p_main", "type": "num", "value": value})
    _come(page, want)


def test_a_very_large_number_reads_as_what_it_is_and_is_found_by_that(page, server):
    """In the cell, in the list of a filter, by the search, and in the order of the numbers."""
    _open(page, server, column="q")
    shown = _texts(page)
    assert shown == {name: text for name, (_, text) in LARGE.items()}
    cut = page.evaluate(f"() => [...document.querySelectorAll('{TAB} .dataTables_scrollBody tbody td')].filter(td => td.scrollWidth > td.clientWidth).map(td => td.innerText)")
    assert cut == [], "each is whole in its column"
    page.click(f"{TAB} .dataTables_scrollHead th[data-score-state]")
    page.wait_for_function(f"() => {DT}.order()[0]?.[0] === 1 && {DT}.order()[0]?.[1] === 'asc'", timeout=15000)
    assert _rows(page) == list("fhibdjacge")
    search(page, TABLE, "2e+40")
    _come(page, "c")
    search(page, TABLE, "")
    _come(page, LARGE)
    _condition(page, "=", "q")
    page.wait_for_selector(f"{popover(TABLE)} select.dtsb-value", state="visible")
    listed = page.eval_on_selector(f"{popover(TABLE)} select.dtsb-value", "s => [...s.options].map(o => o.textContent)")
    assert [t for t in listed if t in {text for _, text in LARGE.values()}] == [LARGE[name][1] for name in "fhibdjacge"], listed
    page.select_option(f"{popover(TABLE)} select.dtsb-value", label="1e+30")
    _come(page, "a")


def test_a_bound_typed_as_a_very_large_number_reads_holds_the_right_cells(page, server):
    _open(page, server, column="q")
    _condition(page, ">", "q")
    page.wait_for_selector(f"{popover(TABLE)} input.dtsb-value", state="visible")
    page.locator(f"{popover(TABLE)} input.dtsb-value").press_sequentially("1e+30")
    _come(page, "cge")


def test_the_csv_file_holds_a_very_large_number(page, server, tmp_path):
    _open(page, server, column="q")
    with page.expect_download(timeout=30000) as got:
        page.click(f"#export-csv-{TABLE}")
    got.value.save_as(tmp_path / "table.csv")
    lines = list(csv.reader((tmp_path / "table.csv").read_text(encoding="utf-8-sig").splitlines()))
    assert {line[0]: float(line[1]) for line in lines[1:]} == {name: number for name, (number, _) in LARGE.items()}, lines
