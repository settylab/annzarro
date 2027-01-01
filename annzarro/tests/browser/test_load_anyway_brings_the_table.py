"""A table refused for want of memory comes with one press of "Load anyway", whatever its filter reads and with the memory as short as it
was; what the press allowed ends with the cells it was pressed for."""
import pytest

from annzarro.tests.browser.test_condition_at_rest import CELLS
from annzarro.tests.browser.test_condition_names import PL, TA, page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_condition_other_cells import browser  # noqa: F401 (fixture)
from annzarro.tests.browser.test_memory_guard import SET_FREE, until
from annzarro.tests.browser.test_table_and_its_readers import BY, HALF, ROW, TOLD, _all_right, _open
from annzarro.tests.browser.test_table_values_and_their_rows import truths  # noqa: F401 (fixture)
from annzarro.tests.browser.waits import expect_stays

ROWS = """([id, n]) => { const t = document.querySelector(`#table-container-${id} .dataTables_scrollBody table`);
    return !!t && jQuery.fn.DataTable.isDataTable(t) && jQuery(t).DataTable().rows().count() === n; }"""
REFUSED = "(id) => { const box = document.getElementById('table-container-' + id); return !!box && box.innerText.includes('Load anyway') && !box.querySelector('.dataTables_scrollBody'); }"
#: the name of the first cell the page is on
FIRST = "async () => String((await import('/static/js/data-manager.js')).DataManager.getCells()[0])"
SHORT = 5 * 10**7


def _short(page):
    """A row counts as 120 kB, so 600 do not fit."""
    page.evaluate(ROW, 120_000)
    page.evaluate(SET_FREE, SHORT)


def _press(page, table, n):
    page.locator(f"#table-container-{table} button", has_text="Load anyway").click()
    try:
        until(page, ROWS, [table, n])
    except AssertionError as error:
        raise AssertionError(page.inner_text(f"#table-container-{table}")[:300]) from error
    expect_stays(lambda: page.evaluate(ROWS, [table, n]), "a build that comes later is not refused", page=page)


@pytest.mark.parametrize("by", BY)
def test_one_press_loads_the_table_on_the_cells_it_was_refused_for(page, served, truths, tmp_path, by):  # noqa: F811
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    _short(page)
    page.evaluate(CELLS, HALF[1])
    until(page, TOLD, "Not loaded")
    until(page, REFUSED, TA)
    _press(page, TA, 600)
    page.evaluate(SET_FREE, 10**9)              # room for the plot beside it, which is asked for itself
    page.evaluate("(id) => window.PanelManager.getPanel(id).refreshPlot()", PL)
    _all_right(page, by, truths, 600, tmp_path)


@pytest.mark.parametrize("then", ["other cells", "other cells and these again", "a Refresh", "the table opened anew"])
def test_what_the_press_allowed_ends_with_the_cells_it_was_pressed_for(page, served, truths, tmp_path, then):  # noqa: F811
    by = "a column of the dataset"
    _open(page, served, by, HALF[0])
    _all_right(page, by, truths, 600, tmp_path)
    _short(page)
    page.evaluate(CELLS, HALF[1])
    until(page, REFUSED, TA)
    _press(page, TA, 600)
    first = page.evaluate(FIRST)
    if then == "the table opened anew":
        page.evaluate("(id) => window.PanelManager.closePanel(id)", TA)
        page.wait_for_selector(f'.panel-closed-btn[data-id="{TA}"]', state="attached")
        page.evaluate(SET_FREE, SHORT)
        page.evaluate("(id) => document.querySelector(`.panel-closed-btn[data-id='${id}']`).click()", TA)
    elif then == "a Refresh":
        page.click("#refresh-dataset")
    else:
        page.evaluate(CELLS, HALF[0])
        if "these again" in then:
            until(page, REFUSED, TA)
            page.evaluate(CELLS, HALF[1])       # their names may be the same list as before
            assert page.evaluate(FIRST) == first, "the case: the page is on the cells of the press again"
    until(page, REFUSED, TA)
    expect_stays(lambda: page.evaluate(REFUSED, TA), "no table comes without a new press", page=page)


def test_the_press_at_one_table_allows_no_other(page, served, truths, tmp_path):  # noqa: F811
    other = "cell-table-other"
    _open(page, served, "a column of the dataset", HALF[0])
    _all_right(page, "a column of the dataset", truths, 600, tmp_path)
    _short(page)
    page.evaluate(CELLS, HALF[1])
    until(page, REFUSED, TA)
    _press(page, TA, 600)
    page.evaluate("""(id) => window.PanelManager.createPanel('cell-table', { id, title: 'Another', columns: [{ type: 'obs', key: 'words', column: '' }] })""", other)
    until(page, REFUSED, other)
    assert page.evaluate(ROWS, [TA, 600]), "the first stays"
