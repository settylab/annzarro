"""The CSV of the Cell Table and of the Gene Table has every name as it is written: in the ID, in a column of the dataset
and in a grouping's column, whether its values are there when the table is drawn or come after. A name goes into the file to the letter: a part in <...>,
"&amp;", blanks and line ends stay, and commas and quotes are kept by the rules of CSV.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import urllib.parse

import numpy as np
import pandas as pd
import pytest
import zarr

from annzarro.tests.browser.test_memory_guard import _serve

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

DATA = os.path.join(os.path.dirname(__file__), "..", "data", "fixture_small.zarr")
NAMES = ["<low>", "CD4 <low>", "a & b", "&amp;", "x,y", 'say "hi"', "two\nlines", "  edge  ", "B & T cells", "CD4"]
GROUPING = "cell-grouping-A"
ASKED = re.compile(r"/data/cell_groups(\?|$)")


expect = playwright.expect


def _name(i):
    return NAMES[i % len(NAMES)]


def _id(i):
    """The first rows are named by the names themselves; the rest only have to be different from one another."""
    return NAMES[i] if i < len(NAMES) else f"{_name(i)} {i}"


def _strings(group, name, values):
    arr = group.create_array(name, shape=(len(values),), dtype=zarr.dtype.VariableLengthUTF8(), overwrite=True)
    arr[:] = np.array(values, dtype=object)
    arr.attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})


def _store(path, odd_names=True):
    shutil.copytree(DATA, path)
    g = zarr.open_group(str(path), mode="r+")
    for slot in ("obs", "var"):
        group = g[slot]
        index, order = group.attrs["_index"], list(group.attrs["column-order"])
        n = group[index].shape[0]
        if odd_names:
            _strings(group, index, [_id(i) for i in range(n)])
        _strings(group, "kind_name", [_name(i) if odd_names else "plain" for i in range(n)])
        number = group.create_array("row_number", shape=(n,), dtype="float64")
        number[:] = np.arange(n) + 0.5
        number.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        group.attrs["column-order"] = order + ["kind_name", "row_number"]
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    _store(data / "names.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(data))
    yield root, str(data / "names.zarr")
    proc.terminate()
    proc.wait(10)


def _link(root, store, kind):
    slot = "obs" if kind == "cells" else "var"
    tile = f"{kind[:-1]}-table-N"
    columns = [{"type": slot, "key": k, "column": ""} for k in ("kind_name", "row_number")]
    configs = {}
    if kind == "cells":
        configs[GROUPING] = {"id": GROUPING, "title": "Grouping 1", "version": 1,
                             "partitionings": [{"source": {"type": "obs", "key": "kind_name"}}]}
        columns.append({"type": "cell-group", "key": GROUPING, "column": ""})
    configs[tile] = {"id": tile, "title": kind, "columns": columns}
    layout = {"v": 1, "controlState": {i: True for i in configs}, "panelConfigs": configs,
              "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(configs)}] * len(configs),
                             "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]}]}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "constants": {}, "layout": layout}).encode()).decode().rstrip("=")
    return tile, f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={view}"


def _cells_of_column(page, tile, title):
    """What the table holds for a column, as it would be written, or [] while the table or the column is not there."""
    return page.evaluate("""([tile, title]) => {
        const t = document.querySelector(`.tile[data-tile-id="${tile}"] table[id^=DataTables_Table]`);
        if (!t || !jQuery.fn.DataTable.isDataTable(t)) return [];
        const api = jQuery(t).DataTable();
        const at = api.columns().header().toArray().findIndex((h) => h.textContent.trim().startsWith(title));
        return at < 0 ? [] : api.cells(null, at).render('export').toArray().map(String);
    }""", [tile, title])


def _filled(page, tile, title):
    page.wait_for_function("""([tile, title]) => {
        const t = document.querySelector(`.tile[data-tile-id="${tile}"] table[id^=DataTables_Table]`);
        if (!t || !jQuery.fn.DataTable.isDataTable(t)) return false;
        const api = jQuery(t).DataTable();
        const at = api.columns().header().toArray().findIndex((h) => h.textContent.trim().startsWith(title));
        return at >= 0 && api.rows().count() > 0 && api.cells(null, at).render('export').toArray().every((v) => v !== '');
    }""", arg=[tile, title], timeout=60000)


@pytest.mark.parametrize("kind,late", [("cells", False), ("cells", True), ("genes", False)])
def test_the_csv_has_every_name_as_it_is_written(server, kind, late):
    root, store = server
    tile, url = _link(root, store, kind)
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch() if os.environ.get("ANNZARRO_BROWSERS") is None else getattr(pw, os.environ["ANNZARRO_BROWSERS"].split(",")[0]).launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True).new_page()
            held, holding = [], [True]
            if late:      # the grouping's groups are asked for and not answered until the table is drawn
                page.route(ASKED, lambda route: held.append(route) if holding else route.continue_())
                with page.expect_request(ASKED, timeout=60000):
                    page.goto(url)
            else:
                page.goto(url)
            _filled(page, tile, "kind_name")
            if late:
                assert held and set(_cells_of_column(page, tile, "Grouping 1")) == {""}, "the table is drawn without the groups"
                holding.clear()
                for route in held:
                    route.continue_()
            if kind == "cells":
                _filled(page, tile, "Grouping 1")
            with page.expect_download(timeout=30000) as info:
                page.click(f"#export-csv-{tile}")
            with open(info.value.path(), "rb") as fh:
                data = fh.read().decode("utf-8-sig")
        finally:
            browser.close()
    rows = list(csv.reader(io.StringIO(data, newline="")))
    head, body = rows[0], rows[1:]
    column = lambda title: next(k for k, t in enumerate(head) if t.startswith(title))
    number = [float(r[column("row_number")]) for r in body]
    at = [int(v - 0.5) for v in number]
    assert sorted(at) == list(range(len(body))) and len(body) >= len(NAMES), "numbers are written as numbers"
    written = {head[0]: [r[0] for r in body], "kind_name": [r[column("kind_name")] for r in body]}
    want = {head[0]: [_id(i) for i in at], "kind_name": [_name(i) for i in at]}
    if kind == "cells":
        written["grouping"] = [r[column("Grouping 1")] for r in body]
        want["grouping"] = want["kind_name"]
    wrong = {k: sorted({(e, w) for e, w in zip(want[k], written[k]) if e != w and e in NAMES}) for k in want}
    print("\nCSV", kind, "late" if late else "", "written otherwise:", wrong)
    assert written == want, wrong
    # and a program that reads the file gets the same names
    frame = pd.read_csv(io.StringIO(data, newline=""), dtype=str, keep_default_na=False)
    assert list(frame.iloc[:, 0]) == want[head[0]]


def _gaps(path):
    """A store with two columns that lack values: every third cell or gene has no category, every fourth no number.
    Its names are ordinary ones."""
    _store(path, odd_names=False)
    g = zarr.open_group(str(path), mode="r+")
    for slot in ("obs", "var"):
        group = g[slot]
        n = group[group.attrs["_index"]].shape[0]
        kind = group.create_group("kind_gaps")
        kind.attrs.update({"encoding-type": "categorical", "encoding-version": "0.2.0", "ordered": False})
        _strings(kind, "categories", ["one", "two"])
        codes = kind.create_array("codes", shape=(n,), dtype="int8")
        codes[:] = np.where(np.arange(n) % 3 == 0, -1, np.arange(n) % 2).astype("int8")
        codes.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        number = group.create_array("number_gaps", shape=(n,), dtype="float64")
        number[:] = np.where(np.arange(n) % 4 == 0, np.nan, np.arange(n) + 0.25)
        number.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        group.attrs["column-order"] = list(group.attrs["column-order"]) + ["kind_gaps", "number_gaps"]
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def gaps_server(tmp_path_factory):
    data = tmp_path_factory.mktemp("gaps")
    _gaps(data / "gaps.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(data))
    yield root, str(data / "gaps.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("kind,on_its_way", [("cells", False), ("cells", True), ("genes", False)])
def test_a_value_that_is_not_there_is_written_as_before(gaps_server, kind, on_its_way):
    """A missing category and a missing number are empty fields; a cell in no group is written as the table names it;
    while a grouping's values have not come there is no file to be had."""
    root, store = gaps_server
    slot = "obs" if kind == "cells" else "var"
    tile = f"{kind[:-1]}-table-N"
    columns = [{"type": slot, "key": k, "column": ""} for k in ("row_number", "kind_gaps", "number_gaps")]
    configs = {}
    if kind == "cells":
        configs[GROUPING] = {"id": GROUPING, "title": "Grouping 1", "version": 1,
                             "partitionings": [{"source": {"type": "obs", "key": "kind_gaps"}}]}
        columns.append({"type": "cell-group", "key": GROUPING, "column": ""})
    configs[tile] = {"id": tile, "title": kind, "columns": columns}
    layout = {"v": 1, "controlState": {i: True for i in configs}, "panelConfigs": configs,
              "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(configs)}] * len(configs),
                             "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]}]}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "constants": {}, "layout": layout}).encode()).decode().rstrip("=")
    url = f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={view}"
    some = """([tile, title]) => {
        const t = document.querySelector(`.tile[data-tile-id="${tile}"] table[id^=DataTables_Table]`);
        if (!t || !jQuery.fn.DataTable.isDataTable(t)) return false;
        const api = jQuery(t).DataTable();
        const at = api.columns().header().toArray().findIndex((h) => h.textContent.trim().startsWith(title));
        return at >= 0 && api.cells(null, at).render('export').toArray().some((v) => v !== '');
    }"""
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch() if os.environ.get("ANNZARRO_BROWSERS") is None else getattr(pw, os.environ["ANNZARRO_BROWSERS"].split(",")[0]).launch()
        try:
            page = browser.new_context(viewport={"width": 1600, "height": 1000}, accept_downloads=True).new_page()
            held, holding = [], [True]
            if on_its_way:      # the groups of the cells are asked for and not answered: no file can be asked for
                page.route(ASKED, lambda route: held.append(route) if holding else route.continue_())
                with page.expect_request(ASKED, timeout=60000):
                    page.goto(url)
            else:
                page.goto(url)
            for title in ["row_number", "kind_gaps", "number_gaps"]:
                page.wait_for_function(some, arg=[tile, title], timeout=60000)
            if on_its_way:
                expect(page.locator(f"#export-csv-{tile}")).to_be_disabled()
                holding.clear()
                for route in held:
                    route.continue_()
            if kind == "cells":
                page.wait_for_function(some, arg=[tile, "Grouping 1"], timeout=60000)
                expect(page.locator(f"#export-csv-{tile}")).to_be_enabled(timeout=60000)
            with page.expect_download(timeout=30000) as info:
                page.click(f"#export-csv-{tile}")
            with open(info.value.path(), "rb") as fh:
                data = fh.read()
            assert bool(held) == on_its_way
        finally:
            browser.close()
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    head, body = rows[0], rows[1:]
    column = lambda title: [r[next(k for k, t in enumerate(head) if t.startswith(title))] for r in body]
    at = [int(float(v) - 0.5) for v in column("row_number")]
    kinds = ["" if i % 3 == 0 else ["one", "two"][i % 2] for i in at]
    print("\nEMPTY", kind, "on its way" if on_its_way else "", hashlib.sha256(data).hexdigest()[:16], sum(k == "" for k in kinds), "without a category")
    assert column("kind_gaps") == kinds
    assert [v == "" for v in column("number_gaps")] == [i % 4 == 0 for i in at]
    assert all(float(v) == i + 0.25 for i, v in zip(at, column("number_gaps")) if v)
    if kind == "cells":
        assert column("Grouping 1") == [k or "kind_gaps no value" for k in kinds]
    assert not {"null", "NaN", "undefined", "None", "nan"} & {v for r in body for v in r}
