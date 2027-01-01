"""Undo builds a table anew from its settings: the order, the page and the scroll position, which are no part of a step, stay where the user left them.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.table_columns import add_column
from annzarro.tests.browser.table_filter import search
from annzarro.tests.browser.test_condition_names import DATA, TA, browser, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import READY
from annzarro.tests.browser.test_gene_score_plots import _url
from annzarro.tests.browser.test_memory_guard import until

TG = "gene-table-G"
COLUMN = {TA: {"type": "obs", "key": "depth", "column": ""}, TG: {"type": "var", "key": "tag", "column": ""}}
BOX = "#table-container-{} .dataTables_scrollBody"
#: the order, the first row of the page, the scroll position, the columns and the search of a table that stands
VIEW = """(id) => { const body = document.querySelector(`#table-container-${id} .dataTables_scrollBody`), t = body?.querySelector('table');
    if (!t || !jQuery.fn.dataTable.isDataTable(t) || !document.querySelector(`.tile[data-tile-id="${id}"] .table-undo`)) return null;
    const d = jQuery(t).DataTable(); return { order: d.order().map((o) => [...o].slice(0, 2)), start: d.page.info().start, top: Math.round(body.scrollTop),
        length: d.page.len(), columns: d.columns().count(), search: d.search() }; }"""


def _view(page, tid):  # noqa: F811
    until(page, READY)
    until(page, f"(id) => !!({VIEW})(id)", tid)
    return page.evaluate(VIEW, tid)


def _placed(page, served, tid, start=0):  # noqa: F811
    """A table sorted by its column from the top down, on a later page (`start`), and scrolled."""
    page.set_viewport_size({"width": 1200, "height": 500})
    page.goto(_url(served, [tid], {tid: {"id": tid, "title": "Rows", "columns": [COLUMN[tid]]}}), wait_until="commit")
    _view(page, tid)
    page.evaluate("""([id, start]) => { const d = jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable(); d.order([1, 'desc']).draw();
        if (start) d.page(start).draw('page'); document.querySelector(`#table-container-${id} .dataTables_scrollBody`).scrollTop = 40; }""", [tid, start])
    was = _view(page, tid)
    assert was["order"] == [[1, "desc"]] and bool(was["start"]) == bool(start), was
    return was


def _undone(page, tid, was):  # noqa: F811
    page.click(f'.tile[data-tile-id="{tid}"] .table-undo:not([disabled])')
    until(page, f"([id, was]) => {{ const v = ({VIEW})(id); return !!v && v.columns === was.columns && v.search === was.search && v.length === was.length; }}", [tid, was])
    return _view(page, tid)


@pytest.mark.parametrize("tid", [TA, TG], ids=["a cell table", "a gene table"])
def test_the_order_stays_when_a_search_is_undone(page, served, tid):  # noqa: F811
    was = _placed(page, served, tid)
    search(page, tid, str((DATA.obs_names if tid == TA else DATA.var_names)[0]))
    until(page, f"(id) => ({VIEW})(id)?.search", tid)
    assert _undone(page, tid, was)["order"] == was["order"]


def test_the_page_and_the_scroll_position_stay_when_a_column_is_undone(page, served):  # noqa: F811
    was = _placed(page, served, TA, start=2)
    assert was["top"] > 0, "the case: it is scrolled"
    add_column(page, TA, "tick", "kind")
    until(page, f"([id, n]) => ({VIEW})(id)?.columns === n + 1", [TA, was["columns"]])
    assert _undone(page, TA, was) == was


def test_the_page_starts_where_a_page_starts_when_the_rows_per_page_are_undone(page, served):  # noqa: F811
    was = _placed(page, served, TA, start=1)
    page.evaluate("([id, n]) => { jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable().page.len(n).draw(false); }", [TA, was["length"] * 2])
    until(page, f"([id, n]) => ({VIEW})(id)?.length === n", [TA, was["length"] * 2])
    page.evaluate("(id) => { const d = jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable(); d.page(1).draw('page'); }", TA)
    got = _undone(page, TA, was)
    assert got["order"] == was["order"] and got["start"] % got["length"] == 0, got


def test_a_sort_is_no_step_and_an_undo_leaves_it(page, served):  # noqa: F811
    """The last sort stands: Undo takes back the search before it, and never the sort."""
    was = _placed(page, served, TA)
    search(page, TA, "c")
    until(page, f"(id) => ({VIEW})(id)?.search", TA)
    page.evaluate("(id) => { jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable().order([1, 'asc']).draw(); }", TA)
    assert _undone(page, TA, was)["order"] == [[1, "asc"]]
    page.wait_for_selector(f'.tile[data-tile-id="{TA}"] .table-undo[disabled]')


def test_an_undo_that_takes_the_sorted_column_away_leaves_the_order_a_table_starts_with(page, served):  # noqa: F811
    was, errors = _placed(page, served, TA), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    add_column(page, TA, "tick", "kind")
    until(page, f"([id, n]) => ({VIEW})(id)?.columns === n + 1", [TA, was["columns"]])
    page.evaluate("([id, n]) => { jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable().order([n, 'desc']).draw(); }", [TA, was["columns"]])
    assert _undone(page, TA, was)["order"] == [[0, "asc"]] and not errors, errors
    arrows = page.evaluate("(id) => [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`)].map((th) => (/sorting_(asc|desc)(?!_)/.exec(th.className) || [])[1] || '')", TA)
    assert arrows == ["asc", ""], "the header says so"
