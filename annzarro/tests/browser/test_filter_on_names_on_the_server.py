"""A table's filter on the cells' names while they are on the server: the rows and the plot of the table wait until every name is loaded, or say
that they cannot be, and are the right cells then. "By hand" is the filter set in the open table by its own call, not by the mouse.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI), where a missing Playwright is an error.
"""
import json

import pytest

from annzarro.tests.browser.test_condition_names import PL, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import browser  # noqa: F401 (fixture)
from annzarro.tests.browser.test_condition_refused import HAS, NOTE, PLACED, TILE
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_table_and_its_readers import DRAWN
from annzarro.tests.browser.test_table_values_and_their_rows import NAMES, WORDS

DT = "jQuery('.dataTables_scrollBody table').DataTable()"
#: the places of the rows that pass, in the dataset's order
PASS = f"() => window.jQuery && jQuery('.dataTables_scrollBody table').length ? {DT}.rows({{ search: 'applied', order: 'index' }}).indexes().toArray() : null"
IS = "([want, js]) => { const now = eval(js)(); return !!now && now.length === want.length && now.every((c, i) => c === want[i]); }"
ALL_NAMES = "**/api/v1/data/cells?*"
ONE = str(NAMES[PLACED][700])          # far below the rows on the page: its name is not in the browser
FILTERS = {"=": [i for i, name in enumerate(NAMES) if name == ONE], "!=": [i for i, name in enumerate(NAMES) if name != ONE],
           "contains": [i for i, name in enumerate(NAMES) if ONE in name]}


def _condition(condition):
    return {"condition": condition, "data": "Cell ID", "origData": "_index", "type": "string", "value": [ONE]}


def _open(page, served, *criteria):
    def lower(route):
        reply = route.fetch()
        config = reply.json()
        config.setdefault("ui", {}).setdefault("defaults", {})["names_on_demand_above"] = 100
        route.fulfill(response=reply, body=json.dumps(config))
    page.route("**/api/v1/config", lower)
    axis = lambda key: {"type": "obs", "key": key, "column": ""}  # noqa: E731
    page.goto(_url(served, [TA, PL], {
        TA: {"id": TA, "title": "Table 1", "columns": [WORDS], "searchBuilderConfig": {"logic": "AND", "criteria": list(criteria)}},
        PL: {"id": PL, "title": "Plot 1", "z": None, "x": axis("pseudotime"), "y": axis("depth"), "color": {"type": "none", "key": "", "column": ""},
             "tableFilter": TA, "removeNonTableEntries": True}}), wait_until="commit")


def _answers(page, fail):
    """Every name of the cells is held until `go`; a read of them fails while `fail` holds something."""
    held, on = [], [True]

    def way(route):
        if fail:
            route.fulfill(status=500, body="{}")
        elif on[0]:
            held.append(route)
        else:
            route.continue_()
    page.route(ALL_NAMES, way)

    def go():
        on[0] = False
        while held:
            held.pop(0).continue_()
    return held, go


def _right(page, condition):
    want = FILTERS[condition]
    assert want
    until(page, IS, [want, PASS])
    until(page, f"(n) => ({DRAWN})()?.length === n", sum(bool(PLACED[i]) for i in want))
    until(page, "(s) => !document.querySelector(s)", NOTE)


@pytest.mark.parametrize("made", ["saved", "by hand"])
@pytest.mark.parametrize("condition", FILTERS)
def test_nothing_is_taken_before_every_name_is_there(page, served, condition, made):  # noqa: F811
    held, go = _answers(page, [])
    _open(page, served, *([_condition(condition)] if made == "saved" else []))
    if made == "by hand":
        until(page, f"(n) => ({DRAWN})()?.length === n", int(PLACED.sum()))
        assert page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.cellNamesOnDemand()"), "the case: the names are on the server"
        page.evaluate(f"(d) => {{ {DT}.searchBuilder.rebuild(d); {DT}.draw(); }}", {"logic": "AND", "criteria": [_condition(condition)]})
    until(page, HAS, [NOTE, "Filter on 'Cell ID' not applied yet. Rows appear when the cell names are loaded."])
    until(page, f"() => !({DRAWN})()?.length")
    until(page, HAS, [f"{TILE} .filter-notice", "Cell ID"])
    assert held, "the case: the names are asked for, and not there"
    go()
    _right(page, condition)


@pytest.mark.parametrize("condition", FILTERS)
def test_names_that_cannot_be_loaded_are_said_and_another_try_brings_the_cells(page, served, condition):  # noqa: F811
    fail = [True]
    _answers(page, fail)[1]()
    _open(page, served, _condition(condition))
    until(page, HAS, [NOTE, "The cell names could not be loaded"])
    until(page, f"() => !({DRAWN})()?.length")
    until(page, HAS, [f"{TILE} .filter-notice", "Cell ID"])
    fail.clear()
    page.evaluate(f"() => {DT}.draw()")          # any change of the filter draws
    _right(page, condition)
