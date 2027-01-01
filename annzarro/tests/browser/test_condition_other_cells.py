"""A saved condition that is refused with some cells shown and taken with others, or the other way round: each time the cells change, the table, its
line, the plot that takes its filter and the CSV say the same, and the condition stays as it was saved.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import base64
import copy
import csv
import json
from pathlib import Path

import numpy as np
import pytest

from annzarro.tests.browser.loading_helpers import table_action
from annzarro.tests.browser.subset_menu_helpers import open_dialog, row, tick_levels
from annzarro.tests.browser.table_filter import open_filter
from annzarro.tests.browser.test_condition_names import DATA, DRAWN, GA, LINE, PL, ROWS, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_refused import HAS, NOTE, PLACED, SAVED, TILE, _crit, _pick, browser  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_refused import _go as _go_all
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_table_groups_changed import _change, _start
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.core import grouping_store as gstore

#: a column of words; the cells of clusters 0 and 1 have only names that are numbers
MIXED = {"0": "1", "1": "21", "2": "a1", "3": "b", "4": "1 c", "5": "d"}
MW = DATA.obs["clusters"].astype(str).map(MIXED)
SHOWN = DATA.obs["clusters"].astype(str).isin(["0", "1"])
PART = {"n": None, "seed": 0, "where": [{"col": "clusters", "op": "in", "values": ["0", "1"]}]}
KIND, LEVEL = DATA.obs["kind"].astype(str), DATA.obs["level"].astype(str)
TOLD, OF_NUMBERS, OF_WORDS = "cannot be told", "cannot be used on a column of numbers", "cannot be used on a column of words"


def _mw(condition, value, type_="string"):
    return _crit("mw", condition, [value], type=type_)


#: the conditions, their logic, the cells due (None: refused) with every cell and with the part, and the words of the refusal
CASES = {
    "contains": ([_mw("contains", "1")], "AND", MW.str.contains("1"), None, OF_NUMBERS),
    "does not start with": ([_mw("!starts", "1")], "AND", ~MW.str.startswith("1"), None, OF_NUMBERS),
    "ends with": ([_mw("ends", "1")], "AND", MW.str.endswith("1"), None, OF_NUMBERS),
    "less than": ([_mw("<", "3", "num")], "AND", None, MW == "1", OF_WORDS),
    "two, and": ([_mw("contains", "1"), _mw("starts", "a")], "AND", MW == "a1", None, OF_NUMBERS),
    "two, or": ([_mw("=", "b"), _mw("contains", "1")], "OR", MW.str.contains("1") | (MW == "b"), None, OF_NUMBERS),
    "empty": ([_crit("level", "=", [""])], "AND", LEVEL == "<low>", None, TOLD),
    "not empty": ([_crit("level", "!=", [""])], "AND", LEVEL != "<low>", None, TOLD),
    "a name": ([_crit("plain", "=", ["T "])], "AND", KIND == "T <new>", None, TOLD),
    "not a name": ([_crit("plain", "!=", ["T "])], "AND", KIND != "T <new>", None, TOLD),
}
READY = "async () => !(await import('/static/js/utils/load-scope.js')).notFinal()"


@pytest.fixture(scope="module")
def mixed(served):
    """The dataset of these rows beside the one with names: the same cells, with the column of both."""
    data = copy.copy(DATA)
    data.obs = data.obs.copy()
    data.obs["mw"] = MW.astype("category").to_numpy()
    data.obs["mw"] = data.obs["mw"].astype("category")
    path = Path(served[1]).parent / "mixed_kinds.zarr"
    gstore.make_store(str(path), "csc", "zarr", data=data)
    return served[0], str(path), *served[2:]


def _go(page, served, key, *criteria, subset=None, **more):
    """`_go` of the rows on refused conditions, with only some of the cells shown."""
    if subset is None:
        return _go_all(page, served, key, *criteria, **more)
    goto = page.goto

    def with_part(url, **kw):
        if "#view=" in url:
            head, view = url.split("#view=")
            view = {**json.loads(base64.urlsafe_b64decode(view + "=" * (-len(view) % 4))), "subset": subset}
            url = head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
        return goto(url, **kw)
    page.goto = with_part
    try:
        _go_all(page, served, key, *criteria, **more)
    finally:
        page.goto = goto


def _all_cells(page):
    """By the page's own dialog."""
    page.click("#subset-button")
    page.wait_for_selector("#subset-modal", state="visible")
    page.uncheck("#subset-enabled")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.press("#subset-apply", "Enter")
    page.wait_for_selector("#subset-modal", state="hidden")


def _part(page, clusters=("0", "1")):
    """The cells of these clusters, by the page's own dialog."""
    open_dialog(page)
    page.check("#subset-n-all")
    if not page.locator("#subset-conditions .subset-condition").count():
        page.click("#subset-add-condition")
        row(page).locator(".subset-col").select_option("clusters")
    tick_levels(page, 0, on=clusters)
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.press("#subset-apply", "Enter")
    page.wait_for_selector("#subset-modal", state="hidden")


def _is(page, criteria, due, why, shown=None, tmp_path=None):
    """The table, its line, the plot and the CSV: the cells `due`, or, for None, no cell and the reason."""
    if due is None:
        until(page, HAS, [NOTE, why])
        until(page, HAS, [LINE, why])
        until(page, HAS, [f"{TILE} .filter-notice", why])
        until(page, DRAWN, 0)
        assert page.is_disabled(f"#export-csv-{TA}")
    else:
        due = due.to_numpy() & (True if shown is None else shown.to_numpy())
        until(page, ROWS, int(due.sum()))
        until(page, DRAWN, int((due & PLACED).sum()))
        until(page, "(s) => !document.querySelector(s)", NOTE)
        until(page, READY)
        assert "cannot be" not in page.text_content(LINE)
        with page.expect_download() as got:
            page.click(f"#export-csv-{TA}")
        got.value.save_as(tmp_path / "t.csv")
        with open(tmp_path / "t.csv", newline="") as f:
            assert sorted(row[0] for row in list(csv.reader(f))[1:]) == sorted(np.asarray(DATA.obs_names)[due])
    kept = page.evaluate(SAVED, TA)["criteria"]
    if "chosen" not in kept[0] and why != TOLD:
        assert [(c["condition"], c["value"]) for c in kept] == [(c["condition"], c["value"]) for c in criteria]


@pytest.mark.parametrize("case", CASES)
def test_a_condition_is_judged_anew_each_time_the_cells_change(page, served, mixed, tmp_path, case):
    criteria, logic, every, part, why = CASES[case]
    where, key = (mixed if criteria[0]["data"] == "mw" else served), criteria[0]["data"]
    _go(page, where, key, *criteria, logic=logic, subset=PART)
    _is(page, criteria, part, why, SHOWN, tmp_path)
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)
    _part(page)
    _is(page, criteria, every if why == TOLD else part, why, SHOWN, tmp_path)        # told once, a name is the name from there on
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)


@pytest.mark.parametrize("case", ["empty", "not empty", "a name", "not a name"])
def test_a_name_that_is_not_in_the_part_is_found_with_every_cell(page, served, tmp_path, case):
    """Nothing is refused in the part: no cell there has such a name."""
    criteria, _, every, _, why = CASES[case]
    clusters = DATA.obs["clusters"].astype(str).isin(["2", "3"])
    assert not ((every if "not" not in case else ~every) & clusters).any()
    _go(page, served, criteria[0]["data"], *criteria, subset={**PART, "where": [{**PART["where"][0], "values": ["2", "3"]}]})
    until(page, ROWS, int((every & clusters).sum()))
    until(page, READY)
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)


@pytest.mark.parametrize("case", [case for case, (*_, why) in CASES.items() if why != TOLD])
def test_a_condition_is_judged_anew_where_every_cell_was_shown_first(page, mixed, tmp_path, case):
    criteria, logic, every, part, why = CASES[case]
    _go(page, mixed, "mw", *criteria, logic=logic)
    _is(page, criteria, every, why, None, tmp_path)
    _part(page)
    _is(page, criteria, part, why, SHOWN, tmp_path)
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)


@pytest.mark.parametrize("case", ["contains", "two, and", "empty", "not empty", "a name", "not a name"])
def test_a_view_kept_while_a_condition_is_refused_has_it_as_it_came(page, served, mixed, tmp_path, case):
    criteria, logic, every, _, why = CASES[case]
    where, key = (mixed if criteria[0]["data"] == "mw" else served), criteria[0]["data"]
    _go(page, where, key, *criteria, logic=logic, subset=PART)
    _is(page, criteria, None, why)
    config = page.evaluate("() => window.sessionManager.captureView()")["layout"]["panelConfigs"][TA]["searchBuilderConfig"]
    assert [(c["condition"], c["value"]) for c in config["criteria"]] == [(c["condition"], c["value"]) for c in criteria]
    _go(page, where, key, config)
    _is(page, criteria, every, why, None, tmp_path)


def test_a_reload_and_an_undo_judge_the_condition_anew(page, mixed, tmp_path):
    criteria, _, every, _, why = CASES["contains"]
    _go(page, mixed, "mw", *criteria, subset=PART)
    _is(page, criteria, None, why)
    until(page, READY)
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)
    page.reload()
    _is(page, criteria, every, why, None, tmp_path)
    page.go_back()
    _is(page, criteria, None, why)
    page.go_forward()
    _is(page, criteria, every, why, None, tmp_path)


@pytest.mark.parametrize("condition", ["=", "null", "!=", "!null"])
def test_an_empty_refused_with_every_cell_counts_in_a_part_without_such_a_name(page, served, tmp_path, condition):
    """The part has "B" and cells without a value; the other cells have "<low>"."""
    groups, missing = DATA.obs["clusters"].astype(str).isin(["0", "2"]), DATA.obs["partly"].isna()
    criteria, due = [_crit("partly", condition, [""] if "null" not in condition else [])], missing if condition in ("=", "null") else ~missing
    assert 0 < int((due & groups).sum()) < int(groups.sum())
    _go(page, served, "partly", *criteria)
    _is(page, criteria, None, TOLD)
    page.evaluate(f"(n) => {{ window.__all = 0; const look = () => {{ if (({DRAWN})(n)) window.__all++; requestAnimationFrame(look); }}; look(); }}",
                  int((groups.to_numpy() & PLACED).sum()))
    _part(page, ("0", "2"))
    _is(page, criteria, due, TOLD, groups, tmp_path)
    assert page.evaluate("window.__all") == 0, "the plot never had every cell of the part"
    _all_cells(page)
    _is(page, criteria, None, TOLD)


@pytest.mark.parametrize("value", ["T <new>", ""], ids=["a name", "empty"])
def test_a_condition_changed_by_hand_keeps_the_table_and_its_page_with_other_cells(page, served, value):
    """Nothing means another thing there: the rows are put into the table that stands."""
    column = DATA.obs["gaps"]
    due = (column != "T <new>") if value else column.notna()
    _go(page, served, "gaps", _crit("gaps", "!=", ["x & y"]))
    until(page, ROWS, int((column != "x & y").sum()))
    _pick(page, value)
    until(page, ROWS, int(due.sum()))
    until(page, READY)
    page.evaluate("() => { const t = jQuery('.dataTables_scrollBody table'); t[0].dataset.stood = 'yes'; t.DataTable().page(1).draw(false); }")
    _part(page)
    until(page, ROWS, int((due & SHOWN).sum()))
    until(page, READY)
    assert page.evaluate("() => { const t = jQuery('.dataTables_scrollBody table'); return [t[0].dataset.stood, t.DataTable().page()]; }") == ["yes", 1]


def test_a_table_built_again_for_what_a_condition_means_keeps_its_order(page, mixed, tmp_path):
    criteria, _, every, _, why = CASES["contains"]
    order = "() => jQuery('.dataTables_scrollBody table').DataTable().order()"
    width = "() => [...document.querySelectorAll('.dataTables_scrollHead th')].map((th) => Math.round(th.getBoundingClientRect().width))"
    _go(page, mixed, "mw", *criteria)
    _is(page, criteria, every, why, None, tmp_path)
    page.evaluate("() => jQuery('.dataTables_scrollBody table').DataTable().order([1, 'desc']).page.len(10).draw()")
    wide = page.evaluate(width)
    first = page.evaluate("() => jQuery('.dataTables_scrollBody table').DataTable().cells({ page: 'current' }, 0).data().toArray()")
    _part(page)
    _is(page, criteria, None, why)
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)
    assert page.evaluate(order) == [[1, "desc"]]
    assert page.evaluate("() => jQuery('.dataTables_scrollBody table').DataTable().cells({ page: 'current' }, 0).data().toArray()") == first
    assert page.evaluate(width) == wide


def test_a_condition_half_made_by_hand_stays_with_other_cells(page, served):
    _go(page, served, "kind", _crit("kind", "!=", ["B"]))
    until(page, ROWS, int((KIND != "B").sum()))
    pop = open_filter(page, TA)
    page.locator(f"{pop} .dtsb-add").first.click()
    column = page.locator(f"{pop} select.dtsb-data").last
    column.select_option(label="kind")
    page.evaluate("(s) => { [...document.querySelectorAll(s)].pop().dataset.stood = 'yes'; }", f"{pop} select.dtsb-data")
    page.keyboard.press("Escape")
    _part(page)
    until(page, ROWS, int(((KIND != "B") & SHOWN).sum()))
    until(page, READY)
    left = page.evaluate("(s) => [...document.querySelectorAll(s)].map((e) => [e.dataset.stood || '', e.selectedOptions[0]?.textContent])", f"{open_filter(page, TA)} select.dtsb-data")
    assert left == [["", "kind"], ["yes", "kind"]]


#: how many tables were built since the page was opened
BUILT = """(() => { window.__built = 0; const wait = () => (window.jQuery ? jQuery(document).on('preInit.dt', () => { window.__built++; }) : setTimeout(wait, 5)); wait(); })();"""


def _at_rest(page):
    """How many tables were built, once no other is on its way: the one for a column that came late may still be owed."""
    for _ in range(20):
        built = page.evaluate("window.__built")
        try:
            expect_stays(lambda: page.evaluate("window.__built") == built, "a build that is owed has no sign on the page", page=page, seconds=1)
            return built
        except AssertionError:
            continue
    raise AssertionError("the table is built again and again")


OF_KIND = {"source": {"type": "obs", "key": "kind"}}
RENAMED = {"partitionings": [{**OF_KIND, "labels": {"c:A <2>": "C"}}]}


def _group_is(name):
    return {"logic": "AND", "criteria": [{"condition": "=", "data": "Grouping 1", "origData": f"cell-group_{GA}_main", "type": "string", "value": [name]}]}


@pytest.mark.parametrize("first", ["two fit", "one fits"])
def test_a_group_renamed_under_a_condition_that_two_names_fit(page, served, first):
    """"A " can be "A <1>" or "A <2>": refused, until one of them has another name; the name it was told for stays."""
    one = KIND == "A <1>"
    page.add_init_script(BUILT)
    _start(page, served, _group_is("A "), ids=(TA, GA, PL), recipe={"partitionings": [OF_KIND]} if first == "two fit" else RENAMED)
    if first == "two fit":
        until(page, HAS, [NOTE, TOLD])
        until(page, DRAWN, 0)
        until(page, READY)
        built = _at_rest(page)
        _change(page, RENAMED)
    for recipe in (None, {"partitionings": [OF_KIND]}):
        if recipe:
            built = _at_rest(page)
            _change(page, recipe)
            until(page, "() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.column(1).data().length > 0 && "
                        "new Set(d.rows().indexes().toArray().map((i) => d.cell(i, 1).render('export'))).has('A <2>'); }")
        until(page, ROWS, int(one.sum()))
        until(page, DRAWN, int((one.to_numpy() & PLACED).sum()))
        until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, "Grouping 1 = A <1>"])
        until(page, READY)
        if recipe:
            assert _at_rest(page) == built, "the name stands: nothing is built"
        elif first == "two fit":
            assert _at_rest(page) == built + 1, "built once"


def test_a_grouping_that_comes_late_is_refused_and_other_cells_build_nothing_while_it_is_awaited(page, served):
    held, gate = [], {"open": False}

    def hold(route):
        route.continue_() if gate["open"] else held.append(route)
    page.add_init_script(BUILT)
    page.route("**/api/v1/data/cell_groups*", hold)
    config = _group_is("A ")
    config["criteria"].append({**config["criteria"][0], "condition": "!=", "value": [""]})
    _start(page, served, config, recipe={"partitionings": [OF_KIND]})
    until(page, HAS, [NOTE, "not applied yet"])
    built = page.evaluate("window.__built")
    for change in (_part, _all_cells):
        change(page)
        until(page, "async (n) => (await import('/static/js/data-manager.js')).DataManager.getCells().length === n", int(SHOWN.sum()) if change is _part else len(DATA.obs))
        until(page, "(n) => jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n", int(SHOWN.sum()) if change is _part else len(DATA.obs))
    assert page.evaluate("window.__built") == built, "nothing means another thing"
    gate["open"] = True
    for route in held:
        route.continue_()
    until(page, HAS, [NOTE, TOLD])
    until(page, READY)
    assert page.evaluate("window.__built") <= built + 1


def test_a_grouping_that_joins_its_groups_otherwise_makes_a_refused_condition_certain(page, served):
    one = KIND == "A <1>"
    _start(page, served, _group_is("A "), ids=(TA, GA, PL), recipe={"partitionings": [OF_KIND]})
    until(page, HAS, [NOTE, TOLD])
    until(page, READY)
    _change(page, {"partitionings": [{**OF_KIND, "unticked": ["c:A <2>", "c:B"], "rest": "other"}]})
    until(page, "([s, t]) => document.querySelector(s)?.textContent.endsWith(t)", [LINE, "Grouping 1 = A <1>"])
    until(page, ROWS, int(one.sum()))
    until(page, DRAWN, int((one.to_numpy() & PLACED).sum()))


def test_a_column_that_failed_and_is_read_again_has_its_condition_judged(page, mixed, tmp_path):
    criteria, _, every, part, why = CASES["contains"]
    failed = []

    def once(route):
        if "mw" in route.request.url and not failed:
            failed.append(route.request.url)
            route.fulfill(status=500, body="{}")
        else:
            route.continue_()
    page.route("**/api/v1/data/obs?*", once)
    _go(page, mixed, "mw", *criteria, subset=PART)
    until(page, HAS, [NOTE, "not applied"])
    assert failed
    table_action(page, f"#table-container-{TA}", "score-retry")
    _is(page, criteria, part, why, SHOWN, tmp_path)
    _all_cells(page)
    _is(page, criteria, every, why, None, tmp_path)


#: Cancel, pressed while a table that takes other cells waits for the dataset's structure, which does not come
CANCELED = """async (id) => { const { DataManager } = await import('/static/js/data-manager.js'), { cancelLoads } = await import('/static/js/utils/load-scope.js');
    const real = DataManager.getDatasetStructure; window.__canceled = 0;
    window.__again = () => { DataManager.getDatasetStructure = real; };
    DataManager.getDatasetStructure = (...a) => { if (!/structureFor|tellKnown/.test(new Error().stack)) return real(...a);
        setTimeout(() => { window.__canceled++; cancelLoads(document.getElementById('table-container-' + id), true); }, 100);
        return new Promise(() => {}); }; }"""
#: what the table says of each cell, by the cell's name
SAYS = "() => { const d = jQuery('.dataTables_scrollBody table').DataTable(); return d.rows().indexes().toArray().map((i) => [d.cell(i, 0).data(), d.cell(i, 1).render('export')]); }"


def test_canceled_while_the_structure_is_awaited_no_cell_has_the_value_of_another(page, served):
    kind, is_b = dict(zip(np.asarray(DATA.obs_names), KIND)), KIND == "B"
    _go(page, served, "kind", _crit("kind", "=", ["B"]))
    until(page, ROWS, int(is_b.sum()))
    until(page, READY)
    page.evaluate(CANCELED, TA)
    _part(page, ("4", "5"))
    until(page, "() => window.__canceled > 0")
    until(page, READY)
    page.evaluate("() => { jQuery('.dataTables_scrollBody table').DataTable().rows().invalidate().order([1, 'desc']).draw(); }")
    says = page.evaluate(SAYS)
    assert len(says) == len(KIND) and all(value == kind[name] for name, value in says), "the rows stand whole"
    page.evaluate("(id) => document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } }))", TA)          # rows of other cells than the page's go into no file
    until(page, "() => /Not downloaded/.test(document.body.innerText)")
    page.evaluate("window.__again()")
    _all_cells(page)
    until(page, ROWS, int(is_b.sum()))
    _part(page, ("4", "5"))
    shown = DATA.obs["clusters"].astype(str).isin(["4", "5"])
    until(page, "(n) => jQuery('.dataTables_scrollBody table').DataTable().rows().count() === n", int(shown.sum()))
    until(page, ROWS, int((is_b & shown).sum()))
    assert all(kind[name] == value for name, value in page.evaluate(SAYS))


def test_a_table_held_while_its_filter_is_edited_gives_no_csv_and_then_the_filters_rows(page, served, tmp_path):
    """"is not A " fits no group until one is named "A <1>": the rows from before stay held as long as somebody types in the filter."""
    files = []
    page.on("download", lambda d: files.append(d))
    config = _group_is("A ")
    config["criteria"][0]["condition"] = "!="
    _start(page, served, config, ids=(TA, GA), recipe={"partitionings": [{**OF_KIND, "labels": {"c:A <1>": "C", "c:A <2>": "D"}}]})
    until(page, ROWS, len(KIND))
    until(page, READY)
    button = page.locator(f"#export-csv-{TA}")
    assert button.is_enabled()
    page.click(f"{open_filter(page, TA)} .az-filter-search input")
    page.keyboard.type("A")
    page.keyboard.press("Backspace")
    until(page, ROWS, len(KIND))
    _change(page, {"partitionings": [{**OF_KIND, "labels": {"c:A <2>": "D"}}]})
    until(page, HAS, [NOTE, "not applied yet"])
    until(page, "(s) => document.querySelector(s).disabled", f"#export-csv-{TA}")
    assert "Filter on 'Grouping 1' not applied yet." in button.get_attribute("title")
    page.evaluate("(id) => document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } }))", TA)      # as a script asks
    until(page, "() => /Not downloaded/.test(document.body.innerText)")
    box = button.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    until(page, ROWS, int((KIND != "A <1>").sum()))
    until(page, "(s) => !document.querySelector(s)", NOTE)
    assert files == [], "no file of rows that the filter leaves out"
    assert button.get_attribute("title") is None
    with page.expect_download() as got:
        button.click()
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="") as f:
        assert sorted(line[0] for line in list(csv.reader(f))[1:]) == sorted(np.asarray(DATA.obs_names)[(KIND != "A <1>").to_numpy()])


def test_the_csv_comes_on_again_where_the_filter_is_taken_off_a_table_held_for_a_new_name(page, served, tmp_path):
    config = _group_is("A ")
    config["criteria"][0]["condition"] = "!="
    _start(page, served, config, ids=(TA, GA), recipe={"partitionings": [{**OF_KIND, "labels": {"c:A <1>": "C", "c:A <2>": "D"}}]})
    until(page, ROWS, len(KIND))
    until(page, READY)
    page.click(f"{open_filter(page, TA)} .az-filter-search input")
    page.keyboard.type("A")
    page.keyboard.press("Backspace")
    _change(page, {"partitionings": [{**OF_KIND, "labels": {"c:A <2>": "D"}}]})
    until(page, "(s) => document.querySelector(s).disabled", f"#export-csv-{TA}")
    page.evaluate("(id) => document.querySelector(`.tile[data-tile-id='${id}'] .az-filter-line__clear`).click()", TA)
    until(page, "(s) => !document.querySelector(s).disabled", f"#export-csv-{TA}")
    until(page, "(s) => !document.querySelector(s)", NOTE)
    until(page, ROWS, len(KIND))
    with page.expect_download() as got:
        page.click(f"#export-csv-{TA}")
    got.value.save_as(tmp_path / "t.csv")
    with open(tmp_path / "t.csv", newline="") as f:
        assert len(list(csv.reader(f))) - 1 == len(KIND), "every row, with no filter"
