"""A filter whose conditions mean what the table was built with: other cells build nothing anew, and a table at rest stays as it is. And what is
being typed in the filter while the cells or the names change is there afterwards, and counts.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import copy
from pathlib import Path

import numpy as np
import pytest

from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_condition_names import DATA, GA, PL, ROWS, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import (BUILT, KIND, OF_KIND, PART, READY, RENAMED, SHOWN, _all_cells, _at_rest, _part, browser)  # noqa: F401
from annzarro.tests.browser.test_condition_refused import HAS, NOTE, _crit
from annzarro.tests.browser.test_condition_refused import _go as _go_all
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_table_groups_changed import _change
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core import grouping_store as gstore

DEC = np.where(np.arange(gstore.N_OBS) % 7 == 0, np.nan, (np.arange(gstore.N_OBS) % 50) * 0.25)
FLAG = np.arange(gstore.N_OBS) % 3 == 0


def _num(condition, *value):
    return _crit("dec", condition, list(value), type="num")


def _day(condition, *value):
    return _crit("day", condition, list(value), type="date")


GROUPED = {"logic": "AND", "criteria": [_crit("kind", "!=", ["zz"]), {"logic": "OR", "criteria": [_crit("kind", "=", ["B"]), {"logic": "AND", "criteria": [
    _crit("kind", "contains", ["T"], type="string"), _crit("kind", "!=", ["B"])]}]}]}
CONDITIONS = {
    "a number with decimals": [_num("<", "2.50")], "an exponent": [_num(">=", "1e0")], "a number, not a text": [_num("=", 5)], "between": [_num("between", "0.5", "7.25")],
    "not between": [_num("!between", "0.5", "7.25")], "numbers, empty": [_num("null")], "numbers, not empty": [_num("!null")],
    "a day": [_day("<", "2024-01-12")], "between days": [_day("between", "2024-01-10", "2024-01-12")], "days, empty": [_day("null")], "days, not empty": [_day("!null")],
    "a word": [_crit("kind", "=", ["B"])], "not a word": [_crit("kind", "!=", ["B"])], "part of a word": [_crit("kind", "contains", ["T"], type="string")],
    "a blank at its end": [_crit("kind", "contains", ["T "], type="string")], "words, empty": [_crit("gaps", "null", [])], "words, not empty": [_crit("gaps", "!null", [])],
    "words, empty as it was chosen": [{**_crit("gaps", "=", [""]), "chosen": True}], "words, not empty as it was chosen": [{**_crit("gaps", "!=", [""]), "chosen": True}],
    "Yes": [_crit("flag", "=", ["Yes"])], "not Yes": [_crit("flag", "!=", ["Yes"])], "Yes/No, empty": [_crit("flag", "null", [])], "Yes/No, not empty": [_crit("flag", "!null", [])],
    "half made": [_crit("kind", "!=", ["B"]), {"data": "kind", "origData": "obs_kind_main", "type": "string", "value": []}],
    "groups in groups": [GROUPED],
}


@pytest.fixture(scope="module")
def kinds(served):
    data = copy.copy(DATA)
    data.obs = data.obs.copy()
    data.obs["dec"], data.obs["flag"] = DEC, FLAG
    path = Path(served[1]).parent / "every_kind.zarr"
    gstore.make_store(str(path), "csc", "zarr", data=data)
    return served[0], str(path), *served[2:]


@pytest.mark.parametrize("case", list(CONDITIONS))
def test_other_cells_build_nothing_where_the_filter_means_the_same(page, kinds, case):
    criteria = CONDITIONS[case]
    page.add_init_script(BUILT)
    key = next(c for c in criteria if "data" in c)["data"] if "data" in criteria[0] else "kind"
    _go_all(page, kinds, key, *criteria)
    until(page, "(n) => window.jQuery && jQuery('.dataTables_scrollBody table').length && jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n", len(KIND))
    until(page, READY)
    passing = "() => jQuery('.dataTables_scrollBody table').DataTable().rows({ search: 'applied' }).count()"
    built, first = _at_rest(page), page.evaluate(passing)
    assert 0 < first < len(KIND) or case in ("days, empty", "days, not empty", "Yes/No, empty", "Yes/No, not empty", "a number, not a text"), first
    for change, rows in ((_part, int(SHOWN.sum())), (_all_cells, len(KIND))):
        change(page)
        until(page, "(n) => jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n", rows)
        until(page, READY)
        assert _at_rest(page) == built, change.__name__
    assert page.evaluate(passing) == first
    expect_stays(lambda: page.evaluate("window.__built") == built, "a table that is built without end does so at rest", page=page, seconds=2)


#: other cells, as the page changes them, without a click that would take the focus from the field
CELLS = """async (spec) => { const { DataManager } = await import('/static/js/data-manager.js');
    DataManager.setSubsetRequest(spec); await DataManager.reloadSubset();
    window.PanelManager.notifyPanels('subsetChanged', { dataset: DataManager.getCurrentDataset() }); }"""


def _typed(page, first, rest, change):
    """`first` is typed into the field of the condition on the grouping, and `rest` before its last letter once `change` has come."""
    field = f"{open_filter(page, TA)} input.dtsb-value"
    page.click(field)
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.type(first)
    page.keyboard.press("ArrowLeft")
    change()
    page.keyboard.type(rest)
    return field


#: the filter takes what is typed so late that every build comes before
LATE = """(() => { const at = () => { if (window.jQuery?.fn.dataTable?.defaults) jQuery.fn.dataTable.defaults.searchDelay = 6000; else setTimeout(at, 1); }; at(); })();"""


@pytest.mark.parametrize("slow", [False, True], ids=["taken", "not taken yet"])
@pytest.mark.parametrize("refused", [False, True], ids=["alone", "beside one that is refused"])
@pytest.mark.parametrize("what", ["a group is renamed", "other cells", "a late column"])
def test_what_is_typed_while_the_table_changes_is_there_and_counts(page, served, what, refused, slow):
    if slow:
        page.add_init_script(LATE)
    page.add_init_script(BUILT)
    renamed, late, held = what != "other cells", what == "a late column", []
    if late:
        page.route("**/api/v1/data/cell_groups*", lambda route: held.append(route) if late else route.continue_())
    typed = {"condition": "contains", "data": "Grouping 1", "origData": f"cell-group_{GA}_main", "type": "string", "value": ["zz"]}
    beside = {**typed, "condition": "=", "value": ["A "]} if renamed else _crit("plain", "=", ["T "])
    page.goto(_url(served, [TA, GA, PL], {
        TA: {"id": TA, "title": "Table 1", "columns": [{"type": "cell-group", "key": GA, "column": ""}, {"type": "obs", "key": "plain", "column": ""}],
             "searchBuilderConfig": {"logic": "AND", "criteria": [typed, beside] if refused else [typed]}},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [OF_KIND]}}, **({} if renamed else {"subset": PART})), wait_until="commit")
    until(page, "(n) => window.jQuery && jQuery('.dataTables_scrollBody table').length && jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n",
          len(KIND) if renamed else int(SHOWN.sum()))
    until(page, *([HAS, [NOTE, "not applied yet"]] if late else [READY]))

    def change():
        nonlocal late
        if late:
            late = False          # what is asked from now on is answered
            for route in held:
                route.continue_()
        elif renamed:
            _change(page, RENAMED)
        else:
            page.evaluate(CELLS, None)
    text = "A <1" if renamed else "T <ne"
    at = len(text) - 1
    field = _typed(page, text[:2] + text[-1], text[2:at], change)
    until(page, "(n) => jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n", len(KIND))
    until(page, "([f, t]) => document.querySelector(f)?.value === t", [field, text])
    due = KIND.str.contains(text, regex=False) & (KIND == "A <1>" if what == "a group is renamed" else KIND == "T <new>" if what == "other cells" else True)
    if what == "a late column" and refused:
        until(page, HAS, [NOTE, "cannot be told"])
    else:
        until(page, ROWS, int(due.sum()))
    until(page, READY)
    tiles = "() => [...document.querySelectorAll('.tile')].map((e) => [e.dataset.tileId, e.className]).join()"
    before = page.evaluate(tiles)
    assert page.evaluate("(f) => { const e = document.querySelector(f); return [document.activeElement === e, e.selectionStart]; }", field) == [True, at], "the field and the place in it"
    assert page.input_value(f"{open_filter(page, TA)} .az-filter-search input") == "", "nothing went into the search"
    page.keyboard.press("w")
    until(page, "([f, t]) => document.querySelector(f)?.value === t", [field, text[:at] + "w" + text[at:]])
    assert page.evaluate(tiles) == before, "the page has nothing of the key"


#: with every cell it cannot be told which "Empty" is meant; with these only one can be, and the condition has no list any more
CERTAIN = {"n": None, "seed": 0, "where": [{"col": "clusters", "op": "in", "values": ["0", "2"]}]}
CONTAINS = {"condition": "contains", "data": "Cell ID", "origData": "_index", "type": "string", "value": ["LL"]}
BETWEEN = {"condition": "between", "data": "depth", "origData": "obs_depth_main", "type": "num", "value": ["0", "9"]}


@pytest.mark.parametrize("field, typed", [(CONTAINS, "012"), (CONTAINS, "0 1"), (BETWEEN, "987")], ids=["a text", "a text with a blank", "the second of two numbers"])
@pytest.mark.parametrize("place", ["behind it", "before it", "between two"])
@pytest.mark.parametrize("to", ["certain", "refused"])
def test_typing_goes_on_in_the_same_field_where_another_condition_changes_its_kind(page, served, to, place, field, typed):
    held, on = [], [False]
    page.route("**/api/v1/data/obs?*", lambda route: held.append(route) if on[0] and "words" in route.request.url else route.continue_())
    other = _crit("partly", "null", [])
    criteria = {"behind it": [other, field], "before it": [field, other], "between two": [other, {"logic": "AND", "criteria": [field, other]}]}[place]
    start, cells = (None, CERTAIN) if to == "certain" else (CERTAIN, None)
    page.goto(_url(served, [TA], {TA: {"id": TA, "title": "Table 1", "searchBuilderConfig": {"logic": "AND", "criteria": criteria},
                                       "columns": [{"type": "obs", "key": key, "column": ""} for key in ("partly", "words", "depth")]}},
                   **({"subset": start} if start else {})), wait_until="commit")
    until(page, "() => window.jQuery && jQuery('.dataTables_scrollBody table').length > 0")
    until(page, READY)
    told = "(there) => /cannot be told/.test(document.querySelector('.az-score-held-note')?.textContent || '') === there"
    until(page, told, to == "certain")
    inputs = f"{open_filter(page, TA)} input.dtsb-value"
    page.locator(inputs).last.click()
    page.keyboard.press("End")
    on[0] = True
    page.evaluate(CELLS, cells)
    until(page, "() => !!document.querySelector('.tile .dataTables_scrollBody table')")
    page.keyboard.type(typed[0])
    n = page.evaluate("() => { const t = jQuery('.dataTables_scrollBody table').DataTable(); window.__old = t.table().node(); return t.rows().count(); }")
    on[0] = False
    for route in held:
        route.continue_()
    page.keyboard.type(typed[1], delay=60)
    until(page, "(n) => jQuery('.dataTables_scrollBody table').length > 0 && jQuery('.dataTables_scrollBody table').DataTable().rows().count() !== n", n)
    until(page, told, to == "refused")
    page.keyboard.type(typed[2])
    page.keyboard.press("Enter")
    whole = field["value"][-1] + typed
    try:
        until(page, "([s, t]) => { const f = [...document.querySelectorAll(s)].pop(); return f?.value === t && document.activeElement === f; }", [inputs, whole])
    except AssertionError as error:
        raise AssertionError(page.evaluate("""(s) => [[...document.querySelectorAll(s)].map((f) => f.value), document.activeElement.className, document.activeElement.outerHTML.slice(0, 200),
            document.querySelectorAll('.dtsb-criteria').length]""", inputs)) from error
    until(page, READY)
    until(page, "([id, t]) => JSON.stringify(window.PanelManager.getPanel(id).getConfig().searchBuilderConfig).includes(JSON.stringify(t))", [TA, whole])
    kept = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().searchBuilderConfig.criteria", TA)
    flat = [c for node in kept for c in node.get("criteria", [node])]
    assert len(flat) == (3 if place == "between two" else 2), "no condition was taken away by a key"
    assert [c["value"] for c in flat if c["condition"] == field["condition"]] == [[*field["value"][:-1], whole]]
