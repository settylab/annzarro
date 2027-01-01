"""An "Equals" or a "Not" whose value nobody has chosen yet filters nothing, also when its view is opened anew: it does not turn into "Empty".

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import copy
from pathlib import Path

import numpy as np
import pytest

from annzarro.tests.browser.table_columns import add_column
from annzarro.tests.browser.table_filter import close_filter, open_filter
from annzarro.tests.browser.test_a_condition_without_a_column import ALL, SAVED, _again, _is
from annzarro.tests.browser.test_a_filter_that_cannot_be_read import AXES, PL, TA, UNDO, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_names import COLUMNS, DATA, GA
from annzarro.tests.browser.test_condition_other_cells import SHOWN, _all_cells, _part, mixed  # noqa: F401 (fixture)
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.core import grouping_store as gstore

TYPES = {"gaps": "string", "measured": "html-num"}          # names, and numbers with marks among them; both have cells without a value
WITHOUT = {key: DATA.obs[key].isna() for key in TYPES}
LINE = f'.tile[data-tile-id="{TA}"] .az-filter-line'


def _go(page, served, *criteria, columns=tuple(TYPES)):  # noqa: F811
    page.goto(_url(served, [TA, PL], {
        TA: {"id": TA, "title": "Cells", "columns": [{"type": "obs", "key": key, "column": ""} if isinstance(key, str) else key for key in columns], "searchBuilderConfig": {"logic": "AND", "criteria": list(criteria)}},
        GA: {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "kind"}}]},
        PL: {"id": PL, "title": "Plot 1", **AXES, "color": {"type": "none", "key": "", "column": ""}, "tableFilter": TA, "removeNonTableEntries": True}}))


def _begun(key, condition):
    return {"condition": condition, "data": key, "origData": f"obs_{key}_main", "type": TYPES.get(key, "string"), "value": []}


def _filters_nothing(page, key, condition, shown=ALL):  # noqa: F811
    _is(page, shown, False)
    assert "empty" not in page.inner_text(LINE), "nobody chose it"
    assert page.evaluate(SAVED, TA) == [[key, condition, []]], "the condition is there, still without a value"


@pytest.mark.parametrize("by", ["reload", "saved set", "last session"])
@pytest.mark.parametrize("condition", ["=", "!="])
@pytest.mark.parametrize("key", list(TYPES))
def test_one_left_without_a_value_filters_nothing_when_its_view_is_opened(page, served, key, condition, by):  # noqa: F811
    assert 0 < WITHOUT[key].sum() < len(ALL)
    _go(page, served, _begun(key, condition))
    _filters_nothing(page, key, condition)
    _again(page, by)
    _filters_nothing(page, key, condition)


@pytest.mark.parametrize("condition", ["=", "!="])
def test_a_groupings_column_too(page, served, condition):  # noqa: F811
    column, title, key = COLUMNS["grouping"]
    _go(page, served, {"condition": condition, "data": title, "origData": key, "type": "string", "value": []}, columns=(column,))
    _filters_nothing(page, title, condition)
    _again(page)
    _filters_nothing(page, title, condition)


@pytest.mark.parametrize("condition", ["=", "!="])
def test_undo_goes_back_to_the_moment_before_the_value(page, served, condition):  # noqa: F811
    _go(page, served, columns=("partly",))
    _is(page, ALL, False)
    box = open_filter(page, TA)
    page.click(f"{box} .dtsb-add")
    page.select_option(f"{box} select.dtsb-data", label="partly")
    page.select_option(f"{box} select.dtsb-condition", value=condition)
    _wait(page, lambda: page.evaluate(SAVED, TA) == [["partly", condition, []]], "the condition begun is saved")
    expect_stays(lambda: page.evaluate(SAVED, TA) == [["partly", condition, []]], "changes within 1.5 s are one step of Undo (ui/panel-undo.js)", page=page, seconds=2)
    page.select_option(f"{box} select.dtsb-value", label="NK")
    chosen = (DATA.obs["partly"].astype(str) == "NK") == (condition == "=")
    _is(page, chosen, False)
    close_filter(page, TA)
    expect_stays(lambda: page.evaluate(SAVED, TA) == [["partly", condition, ["NK"]]], "the step is taken a moment after the last press", page=page, seconds=0.5)
    page.click(UNDO)
    _filters_nothing(page, "partly", condition)


@pytest.mark.parametrize("chosen", [{"condition": "null", "value": [], "chosen": True}, {"condition": "=", "value": [""], "chosen": True}], ids=["Empty", "no value, picked in the list"])
@pytest.mark.parametrize("key", list(TYPES))
def test_empty_that_was_chosen_stays_so(page, served, key, chosen):  # noqa: F811
    _go(page, served, {**_begun(key, "="), **chosen})
    _is(page, WITHOUT[key], False)
    _again(page)
    _is(page, WITHOUT[key], False)


@pytest.fixture(scope="module")
def two_kinds(served):  # noqa: F811
    """A column that is typed with every cell shown and listed with a part of them, and one that is typed (days) with the part alone."""
    data, at = copy.copy(DATA), np.arange(len(DATA.obs))
    data.obs = data.obs.copy()
    for key, part, rest in (("tags", [f"t{i % 5}" for i in at], [f"of {i}" for i in at]), ("dated", [f"2024-01-1{i % 5}" for i in at], ["B"] * len(at))):
        column = np.where(SHOWN, part, rest).astype(object)
        column[at % 7 == 0] = None
        data.obs[key] = column
        data.obs[key] = data.obs[key].astype("category")
    path = Path(served[1]).parent / "two_kinds.zarr"
    gstore.make_store(str(path), "csc", "zarr", data=data)
    return served[0], str(path), *served[2:]


@pytest.mark.parametrize("condition", ["=", "!="])
@pytest.mark.parametrize("key", ["tags", "dated"])
def test_a_blank_box_that_becomes_a_list_with_other_cells_is_still_no_value(page, two_kinds, key, condition):  # noqa: F811
    """The table keeps its filter as it stands when only the rows change; with one more column it is built anew."""
    def fewer(route):
        reply = route.fetch()
        text = reply.text()
        assert text.count("VALUE_LIST_MAX = 10000") == 1
        route.fulfill(response=reply, body=text.replace("VALUE_LIST_MAX = 10000", "VALUE_LIST_MAX = 100"))
    page.route("**/js/utils/categories.js*", fewer)
    _go(page, two_kinds, _begun(key, condition), columns=(key,))
    kinds = []
    for change, shown, more in ((None, ALL, None), (_part, SHOWN, "depth"), (_all_cells, ALL, "pseudotime")):
        if change:
            change(page)
            _filters_nothing(page, key, condition, shown)
            add_column(page, TA, "tick", more)
        _filters_nothing(page, key, condition, shown)
        box = open_filter(page, TA)
        kinds.append("box" if page.locator(f"{box} input.dtsb-value").count() else "list")
        close_filter(page, TA)
    assert kinds == {"tags": ["box", "list", "box"], "dated": ["list", "box", "list"]}[key], "the case: a box, then a list"


#: a comparison without its value; `mw` has only numbers in the part, and words with every cell
BEGUN = {"less than": ("<", "num", []), "between": ("between", "num", []), "between, one end": ("between", "num", ["1", ""]),
         "starts with": ("starts", "string", []), "contains, blank": ("contains", "string", [""])}


@pytest.mark.parametrize("case", list(BEGUN))
def test_a_comparison_without_its_value_filters_nothing_where_the_column_lacks_it(page, mixed, case):  # noqa: F811
    condition, kind, value = BEGUN[case]
    _go(page, mixed, {**_begun("mw", condition), "type": kind, "value": value}, columns=("mw",))
    _is(page, ALL, False)
    if kind == "string":
        _part(page)
        _is(page, SHOWN, False)
        _again(page)
    _is(page, SHOWN if kind == "string" else ALL, False)
    assert "cannot be" not in page.inner_text(f"#table-container-{TA}")


@pytest.mark.parametrize("case", ["less than", "between, one end", "starts with"])
def test_one_begun_by_hand_filters_nothing_with_other_cells(page, mixed, case):  # noqa: F811
    condition, kind, value = BEGUN[case]
    _go(page, mixed, columns=("mw",))
    _is(page, ALL, False)
    if kind == "num":
        _part(page)
        _is(page, SHOWN, False)
    box = open_filter(page, TA)
    page.click(f"{box} .dtsb-add")
    page.select_option(f"{box} select.dtsb-data", label="mw")
    page.select_option(f"{box} select.dtsb-condition", value=condition)
    if value:
        page.locator(f"{box} input.dtsb-value").first.fill(value[0])
    _wait(page, lambda: page.evaluate(SAVED, TA)[0][:2] == ["mw", condition], "the condition begun is saved")
    close_filter(page, TA)
    (_all_cells if kind == "num" else _part)(page)
    for _ in range(2):
        _is(page, ALL if kind == "num" else SHOWN, False)
        assert "cannot be" not in page.inner_text(f"#table-container-{TA}")
        _again(page)
