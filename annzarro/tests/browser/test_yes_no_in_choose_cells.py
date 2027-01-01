"""A Yes/No column in Choose cells: "is one of" and "is not one of" take Yes and No, in any case, as they take true and false, however the column is
stored; what the page writes stays true and false.
The cells are held against the data one by one, in the table."""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest
import zarr

from annzarro.tests.browser import test_subset_use_numbers as U
from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

N = 40
CELLS = [f"c{i:02d}" for i in range(N)]
FLAG = [None if i % 5 == 1 else i % 2 == 0 for i in range(N)]
#: "late" has no value in its first cell: its levels are not known to the page
COLUMNS = {"plain": [i % 3 == 0 for i in range(N)], "nullable": FLAG, "late": [None, *FLAG[1:]], "category": FLAG,
           "words": ["true" if i % 2 else "false" for i in range(N)], "names": [["3", "Yes", "yes", ""][i % 4] for i in range(N)]}
TRUTHS = {"yes": True, "true": True, "no": False, "false": False}
T = "cell-table-T"
TAB = f'.tile[data-tile-id="{T}"]'
DT = f"jQuery(document.querySelector('{TAB} .dataTables_scrollBody table')).DataTable()"
ROW = "#subset-conditions .subset-condition"
LACKING = "#subset-conditions .subset-levels__absent"


def _store(path):
    e = U._encode
    root = e(open_group(path, mode="w"), "anndata", "0.1.0")
    obs = e(open_group(os.path.join(path, "obs"), mode="w"), "dataframe")
    obs.attrs.update({"_index": "_index", "column-order": list(COLUMNS)})
    e(write_strings(obs, "_index", CELLS), "string-array")
    for name, values in COLUMNS.items():
        if name in ("nullable", "late"):
            g = e(obs.create_group(name), "nullable-boolean", "0.1.0")
            e(write_array(g, "values", np.array([bool(v) for v in values])), "array")
            e(write_array(g, "mask", np.array([v is None for v in values])), "array")
        elif name == "category":
            g = e(obs.create_group(name), "categorical")
            g.attrs["ordered"] = False
            e(write_array(g, "categories", np.array([False, True])), "array")
            e(write_array(g, "codes", np.array([-1 if v is None else int(v) for v in values], dtype=np.int8)), "array")
        elif name == "plain":
            e(write_array(obs, name, np.array(values)), "array")
        else:
            e(write_strings(obs, name, values), "string-array")
    var = e(open_group(os.path.join(path, "var"), mode="w"), "dataframe")
    var.attrs.update({"_index": "_index", "column-order": []})
    e(write_strings(var, "_index", ["g0"]), "string-array")
    e(write_array(root, "X", np.ones((N, 1), dtype=np.float32)), "array")
    zarr.consolidate_metadata(path)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=lambda d: _store(str(d / "flags.zarr")))
    yield root, str(data / "flags.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    p = browser.new_context(viewport={"width": 1400, "height": 1000}).new_page()
    p.add_init_script(U.KEEP_COUNTS)
    yield p
    p.context.close()


def _open(page, server, column, where=None, criteria=(), rows=N):
    root, store = server
    table = {"id": T, "title": "cells", "columns": [{"type": "obs", "key": column, "column": ""}],
             "searchBuilderConfig": {"logic": "AND", "criteria": list(criteria)}}
    view = {"v": 1, "subset": where and {"n": None, "seed": 0, "where": where}, "layout": {"v": 1, "controlState": {T: True},
            "hierarchy": [{"type": "tile", "id": T, "controlsVisible": True}], "panelConfigs": {T: table}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    _shown(page, rows)


def _shown(page, rows):
    page.wait_for_function(f"""(n) => {{ const heads = [...document.querySelectorAll('{TAB} .dataTables_scrollHead th[data-score-state]')];
        return heads.length > 0 && heads.every((th) => th.dataset.scoreState === 'ready') && {DT}.rows().count() === n; }}""", arg=rows, timeout=60000)


def _cells(page):
    return page.evaluate(f"() => {DT}.rows({{search: 'applied'}}).data().toArray().map((r) => r._index).sort()")


def _dialog(page):
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal.show", state="visible")
    for box in ("#subset-enabled", "#subset-n-all"):
        if not page.is_checked(box):
            page.check(box)


def _condition(page, column, op):
    page.click("#subset-add-condition")
    page.locator(f"{ROW} .subset-col").select_option(column)
    page.locator(f"{ROW} .subset-op").select_option(op)


def _counted(page, n, typed=None):
    """The dialog's count is `n`, and it is that of the words `typed`: an older count can hold the same number."""
    page.wait_for_function("""([n, words]) => { const last = window.__counts.at(-1);
        return document.querySelector('#subset-preview').innerText.startsWith(`${n} of `)
            && (!words || !!last && words.join() === [...JSON.parse(last.spec).where[0].values].sort().join()); }""",
                           arg=[n, typed and sorted(typed.split(", "))])


def _apply(page, rows):
    page.click("#subset-apply")
    page.wait_for_selector("#subset-modal", state="hidden")
    _shown(page, rows)


def _truth(column, op, words):
    """The cells by the data: true and false by their words, a text as it is written; "is not one of" leaves out what is named, nothing else."""
    named = [any(v is TRUTHS.get(w.lower()) if isinstance(v, bool) else v == w for w in words) if v is not None else False for v in COLUMNS[column]]
    return [c for c, hit in zip(CELLS, named) if hit == (op == "in")]


def _lacking(page):
    """The values under "Not in this dataset", None where the block is not there."""
    return page.locator(LACKING).first.inner_text() if page.locator(LACKING).count() else None


@pytest.mark.parametrize("op", ["in", "not_in"])
@pytest.mark.parametrize("typed", ["Yes", "no", "TRUE", "false", "Yes, true"])
@pytest.mark.parametrize("column", ["plain", "nullable", "late"])
def test_a_typed_word_names_the_value_the_table_shows(page, server, column, typed, op):
    want = _truth(column, op, typed.split(", "))
    assert 0 < len(want) < N
    _open(page, server, column)
    _dialog(page)
    _condition(page, column, op)
    page.fill(f"{ROW} .subset-value", typed)
    _counted(page, len(want), typed)
    assert _lacking(page) is None
    _apply(page, len(want))
    assert _cells(page) == want
    _dialog(page)
    _counted(page, len(want))
    assert page.input_value(f"{ROW} .subset-value") == typed, "what was typed stays as it was typed"
    assert _lacking(page) is None


@pytest.mark.parametrize("word", ["Yes", "true", "no"])
def test_an_older_choice_opens_with_the_cells_its_word_names(page, server, word):
    want = _truth("nullable", "not_in", [word])
    _open(page, server, "nullable", where=[{"col": "nullable", "op": "not_in", "values": [word]}], rows=len(want))
    assert _cells(page) == want
    _dialog(page)
    _counted(page, len(want))
    assert (page.input_value(f"{ROW} .subset-value"), _lacking(page)) == (word, None)


def test_the_suggestions_write_true_and_false_and_say_yes_and_no(page, server):
    _open(page, server, "nullable")
    _dialog(page)
    _condition(page, "nullable", "in")
    page.wait_for_function(f"() => document.querySelectorAll('{ROW} datalist option').length === 2")
    assert page.eval_on_selector_all(f"{ROW} datalist option", "(all) => all.map((o) => [o.value, o.label])") == [["false", "No"], ["true", "Yes"]]


@pytest.mark.parametrize("word", ["Yes", "true"])
def test_the_tick_list_of_a_category_says_yes_and_no(page, server, word):
    want = _truth("category", "not_in", [word])
    _open(page, server, "category", where=[{"col": "category", "op": "not_in", "values": [word]}], rows=len(want))
    assert _cells(page) == want
    _dialog(page)
    page.click(f"{ROW} .subset-summary")
    ticks = lambda: page.eval_on_selector_all("#subset-conditions .sub-level", "(all) => all.map((r) => [r.innerText.trim(), r.querySelector('input').checked])")   # noqa: E731
    page.wait_for_selector("#subset-conditions .sub-level")
    assert ticks() == [["No", False], ["Yes", True]]
    assert page.inner_text(f"{ROW} .subset-summary") == "1 of 2 levels: Yes"
    assert _lacking(page) is None
    page.locator("#subset-conditions .sub-level input").nth(0).check()
    page.locator("#subset-conditions .sub-level input").nth(1).uncheck()
    want = _truth("category", "not_in", ["No"])
    _counted(page, len(want), "false")
    assert ticks() == [["No", True], ["Yes", False]]
    assert json.loads(page.evaluate("() => window.__counts.at(-1).spec"))["where"][0]["values"] == ["false"]
    _apply(page, len(want))
    assert _cells(page) == want


@pytest.mark.parametrize("condition, op", [("=", "in"), ("!=", "not_in")])
def test_use_copies_a_tables_yes_as_true(page, server, condition, op):
    want = _truth("nullable", op, ["Yes"])
    _open(page, server, "nullable", criteria=[{"condition": condition, "data": "nullable", "origData": "obs_nullable_main", "type": "string", "value": ["Yes"]}])
    page.wait_for_function(f"(n) => {DT}.rows({{search: 'applied'}}).count() === n", arg=len(want))
    assert _cells(page) == want
    _dialog(page)
    page.click("#subset-import")
    _counted(page, len(want))
    assert json.loads(page.evaluate("() => window.__counts.at(-1).spec"))["where"] == [{"col": "nullable", "op": op, "values": ["true"]}]
    _apply(page, len(want))
    assert _cells(page) == want


TEXT = {"contains", "not_contains", "starts_with", "not_starts_with", "ends_with", "not_ends_with"}
_OPS = f"() => [...document.querySelectorAll('{ROW} .subset-op option')].map((o) => o.value)"


@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_text_conditions_are_not_offered_on_a_yes_no_column(page, server, column):
    _open(page, server, column)
    _dialog(page)
    page.click("#subset-add-condition")
    page.locator(f"{ROW} .subset-col").select_option("names")
    page.locator(f"{ROW} .subset-op").select_option("contains")
    assert TEXT <= set(page.evaluate(_OPS))
    page.locator(f"{ROW} .subset-col").select_option(column)
    page.wait_for_function(f"() => !({_OPS})().includes('contains')")
    assert page.evaluate(_OPS) == ["in", "not_in", "empty", "not_empty"]
    assert page.input_value(f"{ROW} .subset-op") == "in"


@pytest.mark.parametrize("column", ["plain", "nullable", "category"])
def test_an_older_text_condition_on_a_yes_no_column_stays_and_is_shown(page, server, column):
    _open(page, server, column, where=[{"col": column, "op": "not_contains", "value": "Yes"}])
    _dialog(page)
    page.wait_for_function(f"() => !({_OPS})().includes('starts_with')")
    assert (page.input_value(f"{ROW} .subset-op"), page.input_value(f"{ROW} .subset-string")) == ("not_contains", "Yes")
    _counted(page, N)
