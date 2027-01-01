"""A Gene Table refused for want of memory, filtered on a column, comes with one press of "Load anyway" with the memory as short as it was."""
from annzarro.tests.browser.test_cell_gene_panel import page, served  # noqa: F401 (fixtures)
from annzarro.tests.browser.test_load_anyway_brings_the_table import REFUSED, ROWS, _press
from annzarro.tests.browser.test_memory_guard import SET_FREE, until
from annzarro.tests.browser.test_table_consumers_wait import CG, CP, FILLED, GP, GS, ROOM, TG, P, _open


def test_one_press_loads_a_gene_table_filtered_on_a_column(page, served):  # noqa: F811
    _open(page, served)
    until(page, FILLED, [CP, GP, GS, CG, P], timeout=60)
    n = page.evaluate("(id) => jQuery(`#table-container-${id} .dataTables_scrollBody table`).DataTable().rows().count()", TG)
    page.evaluate(ROOM, 3 * 10**6)
    page.evaluate(SET_FREE, 10**8)
    page.click("#refresh-dataset")
    until(page, REFUSED, TG)
    _press(page, TG, n)
