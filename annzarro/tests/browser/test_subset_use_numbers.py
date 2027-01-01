""""Use" in the cell subset dialog sends what the cell table keeps, in a real browser.

What a column is comes from its type in the dataset: one of text or of categories holds names, also where all of them look like numbers, as
clusters do. "Equals" and "Not" ask for the name as it is written; an order is that of the numbers. "Not" leaves out what it names and nothing
else: the cells without a value stay, in every kind of column. The spec the dialog sends is
taken here from its own request, and the cells the server answers with are compared with numpy, and with the table's rows.

Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import json
import os
import urllib.parse

import anndata as ad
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
SPELLED = ["0", "1", "01", "1.0", " 1", "2", "10", "-3", "2.5", "4", "1e1", "2 "]
COLUMNS = {                                                     # None: no value
    "clusters": [str(i % 5) for i in range(N_CELLS)],            # a category
    "gaps": [None if i % 9 == 0 else str(i % 5) for i in range(N_CELLS)],     # a category
    "spelled": [SPELLED[(i * 7) % 12] for i in range(N_CELLS)],   # text, numbers written in several ways
    "levels": [SPELLED[(i * 5) % 12] for i in range(N_CELLS)],    # a category, the same
    "mixed": [["1", "01", "B 2", "x", " 1"][i % 5] for i in range(N_CELLS)],   # text: not all are numbers
    "names": [None if i % 8 == 0 else ["B", "NK", "T"][i % 3] for i in range(N_CELLS)],       # a category
    "day": ["" if i % 6 == 2 else f"2024-{1 + i % 3:02d}-{1 + i % 20:02d}" for i in range(N_CELLS)],
    "flag": [None if i % 5 == 1 else "Yes" if i % 2 == 0 else "No" for i in range(N_CELLS)],      # true and false, shown as Yes and No
    "answer": [None if i % 7 == 3 else "Yes" if i % 3 == 0 else "No" for i in range(N_CELLS)],      # the same, stored as a category
    "visit": [None if i % 10 == 9 else ["2024-01-02T08:00", "2024/1/2", "2024-01-02", "2024-01-03", "2024-01-02T17:30"][i % 5] for i in range(N_CELLS)],
    "holiday": [["2024-02-29", "2024-02-30", "2024-03-01"][i % 3] for i in range(N_CELLS)],          # one day that no calendar has
    "counts": [float(i % 7) for i in range(N_CELLS)],
    "measured": [None if i % 11 == 0 else ["7", "-", "12", "5", "3"][i % 5] for i in range(N_CELLS)],       # a category: "-" among numbers
    "parts": [None if i % 9 == 4 else ["1.1", "1.10", "1.2", "2", "1.1"][i % 5] for i in range(N_CELLS)],     # a category: sub-clusters, no two of one size
    "noted parts": [["1.10", "1.1", "1.2", "2", "1.1"][i % 5] for i in range(N_CELLS)],                       # text, the same
    "ids": [["9007199254740993", "9007199254740992", "9007199254740999"][i % 3] for i in range(N_CELLS)],      # a category: longer than a number holds
    "noted ids": [["9007199254740992", "9007199254740993", "9007199254740993"][i % 3] for i in range(N_CELLS)],
    "whole": [None if i % 7 == 5 else i % 13 for i in range(N_CELLS)],                                        # a category stored as whole numbers
    "noted whole": ["" if i % 7 == 5 else str(i % 13) for i in range(N_CELLS)],                               # text, the same
    "signs": [["10%", "10.0%", "5%", "7%", "10%"][i % 5] for i in range(N_CELLS)],                                 # text: numbers with a sign
    "dotted": [["10.1.1", "10.1.2", "11.2.1", "10.1.1"][i % 4] for i in range(N_CELLS)],                             # a category: sub-clusters of sub-clusters
    "dashes": [["10-1-1", "10-1-2", "11-2-1", "10-1-1"][i % 4] for i in range(N_CELLS)],                             # text, written otherwise
    "dotted and more": [["10.1.1", "10.1.2", "B", "10.1.1"][i % 4] for i in range(N_CELLS)],                         # text: not all have that shape
    "short days": [["10/11/24", "11/02/23", "01/05/25"][i % 3] for i in range(N_CELLS)],                   # text: days with a year of two digits
    "lines": [["two\nlines", "two lines", "1.1", None][i % 4] for i in range(N_CELLS)],                        # a category: a line break and a blank
    "lanes": [None if i % 6 == 1 else i % 4 for i in range(N_CELLS)],                                       # whole numbers, some missing
    "decimals": [float("nan") if i % 8 == 3 else (i % 5) / 2 for i in range(N_CELLS)],                      # numbers with a fraction, some missing
    "noted": [["7", "-", "12", "5", "3"][i % 5] for i in range(N_CELLS)],                                   # text, the same
}
CATEGORIES = {"clusters", "gaps", "levels", "names", "answer", "measured", "parts", "ids", "whole", "lines", "dotted"}
KIND = {"signs": "num-fmt", "lines": "string", "dotted": "string", "dashes": "string", "dotted and more": "string", "short days": "string", "flag": "string", "answer": "string", "visit": "date", "holiday": "date", "mixed": "string", "names": "string", "day": "date"}       # the others look like numbers
NUMBERS = {"counts", "whole", "lanes", "decimals"}          # stored as numbers
MANY = 10050          # more values than a list holds
NUMBERED = [f"1.{i}" for i in range(N_CELLS)]          # cells whose names look like numbers: 1.1 and 1.10
TABLE = "cell-table-T"
TAB = f'.tile[data-tile-id="{TABLE}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"


def _encode(node, kind, version="0.2.0"):
    node.attrs.update({"encoding-type": kind, "encoding-version": version})
    return node


def _as_h5ad(path):
    """The same cells and columns in one file."""
    ad.read_zarr(path).write_h5ad(path.replace(".zarr", ".h5ad"), convert_strings_to_categoricals=False)


def _make_store(path, cells=CELLS, columns=COLUMNS):
    root = _encode(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = _encode(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": list(columns)})
    _encode(write_strings(obs, "_index", cells), "string-array")
    for name, values in columns.items():
        if name in CATEGORIES:
            levels = sorted({v for v in values if v is not None})
            group = _encode(obs.create_group(name), "categorical")
            group.attrs["ordered"] = False
            if name == "answer":
                _encode(write_array(group, "categories", np.array([v == "Yes" for v in levels])), "array")
            elif name == "whole":
                _encode(write_array(group, "categories", np.array(levels)), "array")
            else:
                _encode(write_strings(group, "categories", levels), "string-array")
            _encode(write_array(group, "codes", np.array([-1 if v is None else levels.index(v) for v in values], dtype=np.int8)), "array")
        elif name == "flag":
            group = _encode(obs.create_group(name), "nullable-boolean", "0.1.0")
            _encode(write_array(group, "values", np.array([v == "Yes" for v in values])), "array")
            _encode(write_array(group, "mask", np.array([v is None for v in values])), "array")
        elif name == "lanes":
            group = _encode(obs.create_group(name), "nullable-integer", "0.1.0")
            _encode(write_array(group, "values", np.array([v or 0 for v in values])), "array")
            _encode(write_array(group, "mask", np.array([v is None for v in values])), "array")
        elif name in ("counts", "depth", "decimals"):
            _encode(write_array(obs, name, np.array(values)), "array")
        else:
            _encode(write_strings(obs, name, [v or "" for v in values]), "string-array")
    var = _encode(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": ["family"]})
    _encode(write_strings(var, "family", ["1.1", "1.10"]), "string-array")
    _encode(write_strings(var, "_index", ["g0", "g1"]), "string-array")
    grid = np.arange(len(cells) * 2, dtype=np.float32).reshape(len(cells), 2)
    _encode(write_array(root, "X", grid), "array")
    obsm = _encode(root.create_group("obsm"), "dict", "0.1.0")
    _encode(write_array(obsm, "X_umap", grid), "array")
    _encode(root.create_group("uns"), "dict", "0.1.0")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: (_make_store(str(d / "filters.zarr")), _as_h5ad(str(d / "filters.zarr")), _make_store(str(d / "numbered.zarr"), NUMBERED),
                                                                      _make_store(str(d / "many.zarr"), [f"m{i}" for i in range(MANY)], {"depth": [i / 2 for i in range(MANY)]})))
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


def _open(page, server, subset=None, rows=N_CELLS):
    root, store = server
    table = {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": k, "column": ""} for k in COLUMNS],
             "searchBuilderConfig": {"logic": "AND", "criteria": []}}
    view = {"v": 1, "subset": subset, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": TABLE, "controlsVisible": True}],
            "controlState": {TABLE: True}, "panelConfigs": {TABLE: table}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table');"
                           f" return t && {DT}.columns().count() === {len(COLUMNS) + 1} && {DT}.rows().count() === {rows}; }}", timeout=90000)
    # a column whose values are still on their way is not offered to a filter: a condition set by the program would stand without its column
    page.wait_for_function(f"() => {{ const heads = [...document.querySelectorAll('{TAB} .dataTables_scrollHead th[data-score-state]')];"
                           " return heads.length > 0 && heads.every((th) => th.dataset.scoreState === 'ready'); }", timeout=90000)
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    for box in ("#subset-enabled", "#subset-n-all"):         # shown already where the view has a subset
        if not page.is_checked(box):
            page.check(box)


def _condition(column, condition, *value):
    return {"condition": condition, "data": column, "origData": f"obs_{column.replace(' ', '_')}_main", "type": KIND.get(column, "num"), "value": list(value)}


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


def _conditions_said(page):
    """The words of each condition in the dialog: the comparison chosen in its list (Firefox leaves a list's entries out of a row's text),
    or the line of one that is several conditions."""
    return page.eval_on_selector_all("#subset-conditions .subset-condition", """(rows) => rows.map((row) =>
        row.querySelector('.subset-op')?.selectedOptions[0].textContent ?? row.querySelector('.subset-group').textContent)""")


def _truth(column, condition, *value):
    """The cells by numpy: the table's rule written out."""
    values = COLUMNS[column]
    none = np.array([v is None or v == "" or v != v for v in values])
    if condition in ("null", "!null"):
        keep = none if condition == "null" else ~none
    elif column not in NUMBERS and KIND.get(column) != "date" and condition in ("=", "!="):        # a name: "1" is not "01"
        return [c for c, v in zip(CELLS, values) if ((v or "") == value[0]) == (condition == "=")]
    elif KIND.get(column, "num") == "num":
        x, w = np.array([np.nan if v in (None, "") else float(v) for v in values]), sorted(float(v) for v in value)
        if condition == "!=":
            return [c for c, v in zip(CELLS, x) if v != w[0]]             # one without a value is not the number named
        inside = (x >= w[0]) & (x <= w[-1])
        keep = {"=": x == w[0], "<": x < w[0], "<=": x <= w[0], ">": x > w[0], ">=": x >= w[0],
                "between": inside, "!between": ~inside}[condition] & ~none
    else:
        same = np.array([(v or "") == value[0] for v in values])
        keep = same if condition == "=" else ~same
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
        if used != want or kept != want:
            wrong.append((condition, len(want), len(kept), None if used is None else len(used), spec))
        marked.append(('"as":"number"' in spec) == (column != "counts" and condition[0] not in ("=", "!=", "null", "!null")))
    assert not wrong, wrong
    assert all(marked), "only an order on a column of names is marked to be read as numbers"
    assert column != "clusters" or len(_truth(column, "=", "1")) == 12


@pytest.mark.parametrize("column", ["measured", "noted"])
def test_a_dash_among_numbers_is_a_name_to_the_table_and_to_the_subset(page, server, column):
    _open(page, server)
    of = lambda keep: [c for c, v in zip(CELLS, COLUMNS[column]) if keep(v)]      # noqa: E731
    for condition, keep in ((("!=", "5"), lambda v: v != "5"), (("=", "-"), lambda v: v == "-"), (("!=", "-"), lambda v: v != "-"),
                            (("<", "6"), lambda v: v in ("5", "3")), (("!between", "4", "8"), lambda v: v in ("12", "3"))):
        want = of(keep)
        assert 0 < len(want) < N_CELLS
        kept, used, spec = _table_and_use(page, server, _condition(column, *condition))
        assert (kept, used) == (want, want), (condition, len(want), len(kept), used if used is None else used and len(used), spec)


@pytest.mark.parametrize("column", ["measured", "noted"])
def test_a_dash_in_none_of_the_cells_shown_is_kept_among_all_cells(page, server, column):
    shown = [c for c, v in zip(CELLS, COLUMNS[column]) if v in ("7", "5")]
    _open(page, server, {"n": None, "seed": 0, "where": [{"col": column, "op": "in", "values": ["7", "5"]}]}, len(shown))
    # the dialog counts the subset that stands first: that answer is none to what "Use" sends
    page.wait_for_function(f"(n) => window.__counts.length && ({SAID})().startsWith(`${{n}} of {N_CELLS} cells`)", arg=len(shown), timeout=20000)
    kept, used, spec = _table_and_use(page, server, _condition(column, "!=", "5"))
    assert kept == [c for c, v in zip(CELLS, COLUMNS[column]) if v == "7"]
    assert used == [c for c, v in zip(CELLS, COLUMNS[column]) if v != "5"], (spec, page.evaluate(SAID))


@pytest.mark.parametrize("column", ["spelled", "levels", "parts", "noted parts", "ids", "noted ids"])
def test_names_that_are_one_number_are_two_in_the_filter_and_in_the_subset(page, server, column):
    _two_names(page, server, column)


@pytest.mark.parametrize("column", ["spelled", "levels"])
def test_so_they_are_in_an_h5ad_file(page, server, column):
    _two_names(page, (server[0], server[1].replace(".zarr", ".h5ad")), column)


def _two_names(page, server, column):
    _open(page, server)
    names = sorted({v for v in COLUMNS[column] if v})
    twins = [v for v in names if any(w != v and float(w) == float(v) for w in names)]
    assert len(twins) >= 2
    for name in twins:
        for condition in ("=", "!="):
            want = _truth(column, condition, name)
            assert 0 < len(want) < N_CELLS
            kept, used, spec = _table_and_use(page, server, _condition(column, condition, name))
            assert (kept, used) == (want, want), (condition, name, len(want), len(kept), used and len(used), spec)
            said = _conditions_said(page)
            assert len(said) == 1 and said[0].strip() and "as a number" not in said[0], ("a choice made now holds the name", said)
    # the order is that of the numbers, as before
    for condition in (("<", names[-1]), (">=", twins[0]), ("between", twins[0], names[-1])):
        want = _truth(column, *condition)
        assert _table_and_use(page, server, _condition(column, *condition))[:2] == (want, want), condition


@pytest.mark.parametrize("column", ["whole", "noted whole"])
def test_clusters_0_to_12_with_cells_without_one(page, server, column):
    _open(page, server)
    for condition in (("=", "0"), ("!=", "0"), ("=", "1"), ("!=", "1"), ("=", "10"), ("<", "2")):
        want = _truth(column, *condition)
        assert 0 < len(want) < N_CELLS
        kept, used, spec = _table_and_use(page, server, _condition(column, *condition))
        assert (kept, used) == (want, want), (condition, len(want), len(kept), used if used is None else used and len(used), spec)


@pytest.mark.parametrize("column", ["parts", "noted parts"])
def test_a_name_that_no_cell_shown_has_is_kept_apart_among_all_cells(page, server, column):
    shown = [c for c, v in zip(CELLS, COLUMNS[column]) if v in ("1.1", "1.2")]
    _open(page, server, {"n": None, "seed": 0, "where": [{"col": column, "op": "in", "values": ["1.1", "1.2"]}]}, len(shown))
    page.wait_for_function(f"(n) => window.__counts.length && ({SAID})().startsWith(`${{n}} of {N_CELLS} cells`)", arg=len(shown), timeout=20000)
    for name, there in (("1.1", True), ("1.10", False)):
        kept, used, spec = _table_and_use(page, server, _condition(column, "=", name))
        assert (kept, used) == (_truth(column, "=", name) if there else [], _truth(column, "=", name)), (name, spec)


@pytest.mark.parametrize("column, value", [("mixed", "1"), ("mixed", "01"), ("names", "T"), ("dotted", "10.1.1"), ("dashes", "10-1-2"), ("flag", "Yes"), ("answer", "Yes"), ("day", "2024-02-05")])
def test_use_sends_what_the_table_keeps_of_text_and_dates(page, server, column, value):
    _open(page, server)
    for condition in ("=", "!="):
        want = _truth(column, condition, value)
        assert 0 < len(want) < N_CELLS
        kept, used, spec = _table_and_use(page, server, _condition(column, condition, value))
        assert (kept, used) == (want, want), (condition, len(want), len(kept), used and len(used), spec)


@pytest.mark.parametrize("column, value, days", [
    ("visit", "2024-01-02", {"2024-01-02T08:00", "2024/1/2", "2024-01-02", "2024-01-02T17:30"}), ("holiday", "2024-02-29", {"2024-02-29"})])
def test_dates_written_in_another_way_are_not_copied_and_the_dialog_says_so(page, server, column, value, days):
    _open(page, server)
    for condition in ("=", "!="):
        kept, used, words = _table_and_use(page, server, _condition(column, condition, value))
        assert kept == [c for c, v in zip(CELLS, COLUMNS[column]) if (v in days) == (condition == "=")]        # what is no day is not the one named
        assert used is None, (condition, len(kept), len(used), words)
        assert f"{column} {condition} (not all its dates are written as YYYY-MM-DD)" in words
    # Empty compares no day: it is copied
    want = _truth(column, "!null")
    assert _table_and_use(page, server, _condition(column, "!null"))[:2] == (want, want)


def test_not_between_days_takes_no_cell_without_a_day(page, server):
    """It finds the days outside: a cell without one does not lie there. "Not" beside it leaves out one day alone."""
    _open(page, server)
    outside = [c for c, v in zip(CELLS, COLUMNS["day"]) if v and not "2024-01-05" <= v <= "2024-02-20"]
    assert len(outside) + len(_truth("day", "null")) < N_CELLS
    kept, used, words = _table_and_use(page, server, _condition("day", "!between", "2024-01-05", "2024-02-20"))
    assert (kept, used) == (outside, None) and "day !between (no equivalent in a subset)" in words, words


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
    _table_and_use(page, server, _condition("clusters", "<", "1"))
    with page.expect_response(lambda r: "/api/v1/data/subset?" in r.url and "%3E%3D" in r.url, timeout=20000) as reply:
        page.select_option("#subset-conditions .subset-op", value=">=")
    assert reply.value.json()["n_eligible"] == len(_truth("clusters", ">=", "1"))


def test_names_with_a_sign_are_copied_as_they_are(page, server):
    _open(page, server)
    for condition in (("=", "10%"), ("=", "10.0%"), ("!=", "10%")):
        want = _truth("signs", *condition)
        kept, used, spec = _table_and_use(page, server, _condition("signs", *condition))
        assert (kept, used) == (want, want), (condition, len(want), len(kept), spec)


@pytest.mark.parametrize("column", ["parts", "whole", "lanes", "noted whole"])
def test_where_no_cell_shown_has_a_value_not_keeps_them_and_use_says_what_it_cannot_know(page, server, column):
    """The values say whether a column holds names or numbers. With none among the cells shown it is one of names, and what a condition means
    for all cells is known only where the dataset says that the column is text."""
    text = column == "noted whole"
    shown = [c for c, v in zip(CELLS, COLUMNS[column]) if v in (None, "")]
    _open(page, server, {"n": None, "seed": 0, "where": [{"col": column, "op": "empty"}]}, len(shown))
    page.wait_for_function(f"(n) => window.__counts.length && ({SAID})().startsWith(`${{n}} of {N_CELLS} cells`)", arg=len(shown), timeout=20000)
    for condition, there in (("!=", shown), ("=", [])):
        kept, used, said = _table_and_use(page, server, _condition(column, condition, "3.0"))
        assert kept == there, (condition, len(kept))
        if text:
            assert used == _truth(column, condition, "3.0"), said
        else:
            assert used is None and "Not copied" in said and column in said, (condition, said)


@pytest.mark.parametrize("column", ["whole", "lanes", "decimals", "counts"])
def test_a_column_of_numbers_is_compared_by_number(page, server, column):
    _open(page, server)
    for condition in (("=", "3"), ("=", "3.0"), ("!=", "3"), ("!=", "3.0"), ("=", "0"), ("!=", "0"), ("<", "2"), ("between", "1", "2"), ("!between", "1", "2"), *([("=", "0.5"), ("!=", "1.50")] if column == "decimals" else [])):
        if column == "decimals" and condition[-1] in ("3", "3.0"):
            continue            # none of them
        want = _truth(column, *condition)
        assert 0 < len(want) < N_CELLS
        kept, used, spec = _table_and_use(page, server, _condition(column, *condition))
        assert (kept, used) == (want, want), (condition, len(want), len(kept), used if used is None else used and len(used), spec)
        assert '"as"' not in spec, "numbers need not be read from a text"


@pytest.mark.parametrize("condition", ["=", "!="], ids=["is", "not"])
def test_a_name_whose_filter_was_saved_as_one_of_days_goes_to_the_subset(page, server, condition):
    _open(page, server)
    want = _truth("dotted", condition, "10.1.1")
    assert _table_and_use(page, server, {**_condition("dotted", condition, "10.1.1"), "type": "date"})[:2] == (want, want)


def test_two_names_with_a_line_break_or_a_blank_in_its_place_are_one(page, server):
    """The table's list shows a line break as a blank. Two names that differ in that alone are one to the filter, and the subset takes the same cells."""
    _open(page, server)
    both = [c for c, v in zip(CELLS, COLUMNS["lines"]) if v and v.startswith("two")]
    for name in ("two lines", "two\nlines"):
        assert _table_and_use(page, server, _condition("lines", "=", name))[:2] == (both, both), name
    assert _table_and_use(page, server, _condition("lines", "=", "1.1"))[:2] == (_truth("lines", "=", "1.1"),) * 2


def test_numbers_too_many_to_list_go_as_numbers(page, server):
    """A column of more values than a list holds is filtered by typing: to the subset it is one of numbers like any other."""
    root, store = server[0], server[1].replace("filters.zarr", "many.zarr")
    table = {"id": TABLE, "title": "cells", "columns": [{"type": "obs", "key": "depth", "column": ""}], "searchBuilderConfig": {"logic": "AND", "criteria": []}}
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": TABLE, "controlsVisible": True}],
            "controlState": {TABLE: True}, "panelConfigs": {TABLE: table}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_function(f"() => {{ const t = document.querySelector('{TAB} .dataTables_scrollBody table'); return t && jQuery.fn.dataTable.isDataTable(t)"
                           f" && {DT}.rows().count() === {MANY} && {DT}.cell(3, 1).render('export') === 1.5; }}", timeout=90000)
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    for box in ("#subset-enabled", "#subset-n-all"):
        if not page.is_checked(box):
            page.check(box)
    for condition, value, want in (("=", "3.0", 1), ("!=", "3", MANY - 1), ("<", "3", 6)):
        saved = {"condition": condition, "data": "depth", "origData": "obs_depth_main", "type": "az-num", "value": [value]}
        page.evaluate(f"(d) => {{ {DT}.searchBuilder.rebuild(d); {DT}.draw(); window.__counts = []; }}", {"logic": "AND", "criteria": [saved]})
        assert page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).count()") == want, condition
        page.click("#subset-import")
        look = page.wait_for_function(f"() => {{ const said = ({SAID})(); return said.includes('Not copied') ? {{ said }} : window.__counts.at(-1); }}", timeout=20000).json_value()
        assert look.get("n") == want, (condition, look)


def test_more_conditions_than_a_choice_of_cells_holds_are_said(page, server):
    _open(page, server)
    page.evaluate(f"(d) => {{ {DT}.searchBuilder.rebuild(d); {DT}.draw(); }}", {"logic": "AND", "criteria": [
        _condition(column, "!=", name) for column, names in (("clusters", "01234"), ("gaps", "01234"), ("levels", "0124"), ("spelled", "0124")) for name in names]})
    page.click("#subset-import")
    page.wait_for_function(f"() => ({SAID})().includes('at most 16 conditions')", timeout=20000)


def test_a_not_deep_in_groups_is_copied(page, server):
    _open(page, server)
    group = {"logic": "AND", "criteria": [_condition("clusters", "!=", "1"), _condition("names", "=", "T")]}
    kept, used, spec = _table_and_use(page, server, _condition("counts", "=", "3"), group, logic="OR")
    want = sorted(set(_truth("counts", "=", "3")) | set(_truth("clusters", "!=", "1")) & set(_truth("names", "=", "T")))
    assert (kept, used) == (want, want), spec


def test_a_choice_of_cells_that_was_kept_as_a_number_takes_every_name_that_is_it(page, server):
    """What "Use" sent before says a number: which name was picked is not in it."""
    _open(page, server)
    spec = {"n": None, "seed": 0, "where": [{"col": "parts", "op": "==", "value": 1.1, "as": "number"}]}
    n = page.evaluate("async ([dataset_path, subset]) => (await (await fetch('/api/v1/data/subset?' + new URLSearchParams({dataset_path, subset}))).json()).n_eligible",
                      [server[1], json.dumps(spec)])
    assert n == sum(v in ("1.1", "1.10") for v in COLUMNS["parts"])
    # and it is shown as the number it is, over the page and in the dialog
    _open(page, server, spec, n)
    page.wait_for_function("() => (document.querySelector('#subset-button').title || '').includes('as a number')", timeout=20000)
    said = _conditions_said(page)
    assert len(said) == 1 and "as a number" in said[0], said


def _answers(page, server, *conditions):
    """How many cells the server gives for each of these conditions of a choice of cells, sent as they stand."""
    return page.evaluate("""async ([dataset_path, conditions]) => Promise.all(conditions.map(async (c) =>
        (await (await fetch('/api/v1/data/subset?' + new URLSearchParams({dataset_path, subset: JSON.stringify({n: null, seed: 0, where: [c]})}))).json()).n_eligible))""",
                         [server[1], list(conditions)])


def test_a_subset_of_an_old_link_goes_by_the_same_rule(page, server):
    _open(page, server)
    is_not = {"col": "names", "op": "not_in", "values": ["T"]}
    kept = len(_truth("names", "!=", "T"))
    # a number asked of names finds none of them; the last two are what "Use" sent for a "Not", on names and on days
    assert _answers(page, server, {"col": "clusters", "op": "==", "value": 1}, is_not, {"any": [is_not, {"col": "names", "op": "empty"}]},
                    {"all": [is_not, {"col": "names", "op": "not_empty"}]}) == [0, kept, kept, kept - len(_truth("names", "null"))]
