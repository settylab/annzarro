""""Use" in the cell subset dialog sends what the cell table keeps, in a real browser.

A column whose values are all numbers is one of numbers to the table, also when they are stored as text, as clusters often are. "Use"
sent such a condition as one on numbers, which no text passes: 0 cells where the table kept 11. The spec the dialog sends is
taken here from its own request, and the cells the server answers with are compared with numpy, and with the table's rows.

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

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N_CELLS = 60
CELLS = [f"c{i:02d}" for i in range(N_CELLS)]
SPELLED = ["0", "1", "01", "1.0", " 1", "2", "10", "-3", "2.5", "4"]
COLUMNS = {                                                     # None: no value
    "clusters": [str(i % 5) for i in range(N_CELLS)],            # a category
    "gaps": [None if i % 9 == 0 else str(i % 5) for i in range(N_CELLS)],     # a category
    "spelled": [SPELLED[(i * 7) % 10] for i in range(N_CELLS)],   # text, numbers written in several ways
    "levels": [SPELLED[(i * 3) % 10] for i in range(N_CELLS)],    # a category, the same
    "mixed": [["1", "01", "B 2", "x", " 1"][i % 5] for i in range(N_CELLS)],   # text: not all are numbers
    "names": [None if i % 8 == 0 else ["B", "NK", "T"][i % 3] for i in range(N_CELLS)],       # a category
    "day": ["" if i % 6 == 2 else f"2024-{1 + i % 3:02d}-{1 + i % 20:02d}" for i in range(N_CELLS)],
    "flag": [None if i % 5 == 1 else "Yes" if i % 2 == 0 else "No" for i in range(N_CELLS)],      # true and false, shown as Yes and No
    "answer": [None if i % 7 == 3 else "Yes" if i % 3 == 0 else "No" for i in range(N_CELLS)],      # the same, stored as a category
    "visit": [None if i % 10 == 9 else ["2024-01-02T08:00", "2024/1/2", "2024-01-02", "2024-01-03", "2024-01-02T17:30"][i % 5] for i in range(N_CELLS)],
    "holiday": [["2024-02-29", "2024-02-30", "2024-03-01"][i % 3] for i in range(N_CELLS)],          # one day that no calendar has
    "counts": [float(i % 7) for i in range(N_CELLS)],
}
CATEGORIES = {"clusters", "gaps", "levels", "names", "answer"}
KIND = {"flag": "string", "answer": "string", "visit": "date", "holiday": "date", "mixed": "string", "names": "string", "day": "date"}       # the others are numbers to the table
TABLE = "cell-table-T"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _make_store(path):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": list(COLUMNS)})
    _encode(write_strings(obs, "_index", CELLS), "string-array")
    for name, values in COLUMNS.items():
        if name in CATEGORIES:
            levels = sorted({v for v in values if v is not None})
            group = _encode(obs.create_group(name), "categorical")
            group.attrs["ordered"] = False
            if name == "answer":
                _encode(write_array(group, "categories", np.array([v == "Yes" for v in levels])), "array")
            else:
                _encode(write_strings(group, "categories", levels), "string-array")
            _encode(write_array(group, "codes", np.array([-1 if v is None else levels.index(v) for v in values], dtype=np.int8)), "array")
        elif name == "flag":
            group = _encode(obs.create_group(name), "nullable-boolean", "0.1.0")
            _encode(write_array(group, "values", np.array([v == "Yes" for v in values])), "array")
            _encode(write_array(group, "mask", np.array([v is None for v in values])), "array")
        elif name == "counts":
            _encode(write_array(obs, name, np.array(values)), "array")
        else:
            _encode(write_strings(obs, name, [v or "" for v in values]), "string-array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": []})
    _encode(write_strings(var, "_index", ["g0", "g1"]), "string-array")
    grid = np.arange(N_CELLS * 2, dtype=np.float32).reshape(N_CELLS, 2)
    _encode(write_array(root, "X", grid), "array")
    obsm = _encode(root.create_group("obsm"), "dict", "0.1.0")
    _encode(write_array(obsm, "X_umap", grid), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _make_store(str(d / "filters.zarr")))
    yield root, str(data / "filters.zarr")
    proc.terminate()
    proc.wait(10)


#: what the dialog says under the form: what "Use" could not copy, and the count
SAID = "() => [...document.querySelectorAll('#subset-modal .subset-preview')].map(e => e.textContent).join('')"

#: keeps each answer to a count of a filter: the request that holds `where`, and not the count the dialog makes when it opens
KEEP_COUNTS = """(() => { window.__counts = []; const real = window.fetch;
    window.fetch = async (...args) => {
        const reply = await real.apply(window, args), url = String(args[0]?.url ?? args[0]);
        const spec = url.includes('/api/v1/data/subset?') ? new URL(url, location.href).searchParams.get('subset') : null;
        if (reply.ok && spec && spec.startsWith('{') && JSON.parse(spec).where) window.__counts.push({ spec, n: (await reply.clone().json()).n_eligible });
        return reply;
    }; })()"""


@pytest.fixture
def page(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1500, "height": 1200}, accept_downloads=True).new_page()
        page.add_init_script(KEEP_COUNTS)
        yield page
        browser.close()


def _open(page, server):
    root, store = server
    table = {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": k, "column": ""} for k in COLUMNS],
             "searchBuilderConfig": {"logic": "AND", "criteria": []}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": TABLE, "controlsVisible": True}],
            "controlState": {TABLE: True}, "panelConfigs": {TABLE: table}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table');"
                           f" return t && {DT}.columns().count() === {len(COLUMNS) + 1} && {DT}.rows().count() === {N_CELLS}; }}", timeout=90000)
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    for box in ("#subset-enabled", "#subset-n-all"):
        if not page.is_checked(box):
            page.check(box)


def _condition(column, condition, *value):
    return {"condition": condition, "data": column, "origData": f"obs_{column}_main", "type": KIND.get(column, "num"), "value": list(value)}


def _table_and_use(page, server, *criteria, logic="AND"):
    """(the rows the table keeps, the cells the server gives for what "Use" sends, the spec sent) of a filter; None and the dialog's
    words for one it does not copy."""
    page.evaluate(f"(d) => {{ {DT}.searchBuilder.rebuild(d); {DT}.draw(); }}", {"logic": logic, "criteria": list(criteria)})
    kept = sorted(page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).data().toArray().map(r => r._index)"))
    page.evaluate("() => { window.__counts = []; }")
    page.click("#subset-import")
    # one look at the page gives what was waited for: the dialog's words for a filter it does not copy, else the count of what it sent
    look = page.wait_for_function(f"() => {{ const said = ({SAID})(); return said.includes('Not copied') ? {{ said }} : window.__counts.at(-1); }}",
                                  timeout=20000).json_value()
    if "said" in look:
        return kept, None, look["said"]
    spec, n = look["spec"], look["n"]
    page.wait_for_function(f"(n) => ({SAID})().startsWith(`${{n}} of {N_CELLS} cells`)", arg=n, timeout=20000)
    cells = page.evaluate("""async ([dataset_path, subset]) => (await (await fetch('/api/v1/data/cells?'
        + new URLSearchParams({dataset_path, subset}))).json()).cells""", [server[1], spec]) if n else []
    assert len(cells) == n, spec
    return kept, sorted(cells), spec


def _truth(column, condition, *value):
    """The cells by numpy: the table's rule written out."""
    values = COLUMNS[column]
    none = np.array([v is None or v == "" for v in values])
    if condition in ("null", "!null"):
        keep = none if condition == "null" else ~none
    elif KIND.get(column, "num") == "num":
        x, w = np.array([np.nan if v is None else float(v) for v in values]), sorted(float(v) for v in value)
        inside = (x >= w[0]) & (x <= w[-1])
        keep = {"=": x == w[0], "!=": x != w[0], "<": x < w[0], "<=": x <= w[0], ">": x > w[0], ">=": x >= w[0],
                "between": inside, "!between": ~inside}[condition] & ~none
    else:
        same = np.array([(v or "") == value[0] for v in values])
        keep = same if condition == "=" else ~same & ~(none if KIND[column] == "date" else False)
    return [c for c, k in zip(CELLS, keep) if k]


COMPARED = [("=", "1"), ("!=", "1"), ("<", "2"), ("<=", "2"), (">", "1"), (">=", "1"), ("between", "2", "1"), ("!between", "1", "2"),
            ("null",), ("!null",)]


@pytest.mark.parametrize("column", ["clusters", "spelled", "levels", "counts", "gaps"])
def test_use_sends_what_the_table_keeps_of_numbers(page, server, column):
    _open(page, server)
    wrong, marked = [], []
    for condition in COMPARED:
        want = _truth(column, *condition)
        kept, used, spec = _table_and_use(page, server, _condition(column, *condition))
        if used != want or (column != "gaps" and kept != want):     # how the table itself treats a missing number is tested with its filter
            wrong.append((condition, len(want), len(kept), None if used is None else len(used), spec))
        marked.append(('"as":"number"' in spec) == (column != "counts" and "null" not in condition[0]))
    assert not wrong, wrong
    assert all(marked), "only a column not stored as numbers is marked to be read as numbers"
    assert column != "clusters" or len(_truth(column, "=", "1")) == 12


def test_a_number_spelled_in_several_ways_is_one_value_of_the_list(page, server):
    _open(page, server)
    for pick in ("01", "1.0", " 1"):
        want = _truth("spelled", "=", "1")
        assert len(want) == 24
        assert _table_and_use(page, server, _condition("spelled", "=", pick))[:2] == (want, want)


@pytest.mark.parametrize("column, value", [("mixed", "1"), ("mixed", "01"), ("names", "T"), ("flag", "Yes"), ("answer", "Yes"), ("day", "2024-02-05")])
def test_use_sends_what_the_table_keeps_of_text_and_dates(page, server, column, value):
    _open(page, server)
    for condition in ("=", "!="):
        want = _truth(column, condition, value)
        assert 0 < len(want) < N_CELLS
        kept, used, spec = _table_and_use(page, server, _condition(column, condition, value))
        assert (kept, used) == (want, want), (condition, len(want), len(kept), len(used), spec)


@pytest.mark.parametrize("column, value, days", [
    ("visit", "2024-01-02", {"2024-01-02T08:00", "2024/1/2", "2024-01-02", "2024-01-02T17:30"}), ("holiday", "2024-02-29", {"2024-02-29"})])
def test_dates_written_in_another_way_are_not_copied_and_the_dialog_says_so(page, server, column, value, days):
    _open(page, server)
    for condition in ("=", "!="):
        kept, used, words = _table_and_use(page, server, _condition(column, condition, value))
        no_day = {"", None, "2024-02-30"}              # passes no comparison in the table
        assert kept == [c for c, v in zip(CELLS, COLUMNS[column]) if v not in no_day and (v in days) == (condition == "=")]
        assert used is None, (condition, len(kept), len(used), words)
        assert f"{column} {condition} (not all its dates are written as YYYY-MM-DD)" in words
    # Empty compares no day: it is copied
    want = _truth(column, "!null")
    assert _table_and_use(page, server, _condition(column, "!null"))[:2] == (want, want)


def test_an_or_with_a_group_that_cannot_be_copied_is_not_copied(page, server):
    _open(page, server)
    group = {"logic": "AND", "criteria": [_condition("visit", "<", "2024-01-03"), _condition("holiday", ">", "2024-02-29")]}
    kept, _, words = _table_and_use(page, server, _condition("clusters", "=", "1"), group, logic="OR")
    assert len(kept) > len(_truth("clusters", "=", "1"))
    assert "visit <" in words and "holiday >" in words
    # the one condition left would keep fewer cells than the table
    assert page.locator("#subset-conditions .subset-condition").count() == 0


def test_what_was_not_copied_stays_readable_when_a_count_comes_late(page, server):
    _open(page, server)
    page.evaluate(f"(d) => {{ {DT}.searchBuilder.rebuild(d); {DT}.draw(); }}", {"logic": "AND", "criteria": [_condition("visit", "=", "2024-01-02")]})
    held, hold = [], [True]
    page.route("**/api/v1/data/subset?*", lambda route: held.append(route) if hold[0] else route.continue_())
    with page.expect_request("**/api/v1/data/subset?*"):
        page.fill("#subset-seed", "5")                  # a count is asked for, and its answer is kept back
    page.click("#subset-import")
    page.wait_for_function(f"() => ({SAID})().includes('Not copied')", timeout=20000)
    assert held, 'no answer was kept back'
    hold[0] = False
    for route in held:
        route.continue_()                               # now it comes
    counted = f"() => {{ const said = ({SAID})(); return said.includes(' of {N_CELLS} cells') && said; }}"
    said = page.wait_for_function(counted, timeout=20000).json_value()
    assert "Not copied" in said and "visit =" in said, said
    # and after the next count, which the user asks for
    with page.expect_response("**/api/v1/data/subset?*"):
        page.fill("#subset-seed", "6")
    said = page.wait_for_function(counted, timeout=20000).json_value()
    assert "Not copied" in said, said
    # it is of that "Use": one that copies everything takes it away
    _, used, _ = _table_and_use(page, server, _condition("clusters", "=", "1"))
    assert used == _truth("clusters", "=", "1")


def test_a_column_that_cannot_be_read_is_not_copied(page, server):
    _open(page, server)
    page.evaluate(f"(d) => {{ {DT}.searchBuilder.rebuild(d); {DT}.draw(); }}", {"logic": "AND", "criteria": [_condition("answer", "=", "Yes")]})
    # the values are dropped from the page's memory, and the server does not answer for them
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.clearCache()")
    page.route("**/api/v1/data/obs?*", lambda route: route.abort())
    page.click("#subset-import")
    page.wait_for_function(f"() => ({SAID})().includes('Not copied: the values of answer could not be read')", timeout=20000)
    assert page.locator("#subset-conditions .subset-condition").count() == 0


def test_groups_and_the_row_that_is_edited(page, server):
    _open(page, server)
    either = set(_truth("clusters", "!between", "1", "3")) | set(_truth("names", "!=", "T"))
    kept, used, _ = _table_and_use(page, server, _condition("clusters", "!between", "1", "3"), _condition("names", "!=", "T"), logic="OR")
    assert kept == used == sorted(either)
    # a condition copied as numbers is an ordinary row: another operator and number keep reading the text as numbers
    _table_and_use(page, server, _condition("clusters", "=", "1"))
    with page.expect_response(lambda r: "/api/v1/data/subset?" in r.url and "%3E%3D" in r.url, timeout=20000) as reply:
        page.select_option("#subset-conditions .subset-op", value=">=")
    assert reply.value.json()["n_eligible"] == len(_truth("clusters", ">=", "1"))


def test_a_subset_of_an_old_link_keeps_its_cells(page, server):
    _open(page, server)
    counts = page.evaluate("""async (dataset_path) => Promise.all([{col: 'clusters', op: '==', value: 1}, {col: 'names', op: 'not_in', values: ['T']}].map(async (c) =>
        (await (await fetch('/api/v1/data/subset?' + new URLSearchParams({dataset_path, subset: JSON.stringify({n: null, seed: 0, where: [c]})}))).json()).n_eligible))""",
                           server[1])
    assert counts == [0, sum(v is not None and v != "T" for v in COLUMNS["names"])]
