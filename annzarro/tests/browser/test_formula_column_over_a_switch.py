"""A formula column that failed does not hold up the table when another dataset opens."""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.table_columns import remove_column  # noqa: E402
from annzarro.tests.browser.test_names_of_another_dataset import _open, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_set_and_column_names_of_another_dataset import TABLE, _panels, _table  # noqa: E402
from annzarro.tests.ui_helpers import open_dataset  # noqa: E402


def _formula(name, reads):
    return {"type": "derived", "key": name, "column": "", "formula": {"f": "$0 * 2", "of": [{"col": reads}], "text": f"{name} text"}}


HEADS = """([id, heads]) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`);
    return !!t && JSON.stringify([...t.querySelectorAll('.dataTables_scrollHead th')].map((h) => h.textContent).slice(1)) === JSON.stringify(heads)
        && t.querySelectorAll('.dataTables_scrollBody tbody tr').length === 3; }"""


@pytest.mark.parametrize("columns", [
    [_formula("one", "var_not_there_main")],
    [_formula("one", "derived_two_main"), _formula("two", "derived_one_main")],
], ids=["its-column-is-gone", "they-read-each-other"])
def test_a_switch_ends_with_a_failed_formula_in_a_table(page, served, columns):
    base, a, b = served
    _, view = _table([{"type": "var", "key": "mean", "column": ""}, *columns])
    heads = ["mean", *[f"{c['formula']['text']} (failed)" for c in columns]]
    _open(page, base, a, view)
    page.wait_for_function(HEADS, arg=[TABLE, heads], timeout=30000)
    for path in (b, a):
        open_dataset(page, path, timeout=20_000)
        page.wait_for_function(HEADS, arg=[TABLE, heads], timeout=30000)


def test_a_switch_ends_after_the_column_a_formula_reads_was_removed(page, served):
    base, a, b = served
    _, view = _table([{"type": "var", "key": "mean", "column": ""}, _formula("one", "var_mean_main")])
    _open(page, base, a, view)
    page.wait_for_function(HEADS, arg=[TABLE, ["mean", "one text"]], timeout=30000)
    remove_column(page, TABLE, "mean")
    page.wait_for_function(HEADS, arg=[TABLE, ["one text (failed)"]], timeout=30000)
    open_dataset(page, b, timeout=20_000)
    page.wait_for_function(HEADS, arg=[TABLE, ["one text (failed)"]], timeout=30000)


#: whether the Cell Table shows the failed formula beside its column, over so many cells
CELLS = """([id, n]) => { const t = document.querySelector(`.tile[data-tile-id="${id}"]`), info = t && t.querySelector('.dataTables_info');
    return !!info && info.textContent.includes(`of ${n} entries`)
        && [...t.querySelectorAll('.dataTables_scrollHead th')].slice(1).map((h) => h.textContent).join() === 'score,one text (failed)'; }"""


def test_a_table_with_a_failed_formula_takes_the_cells_shown_when_they_change(page, served):
    base, a, _ = served
    table = "cell-table-C"
    columns = [{"type": "obs", "key": "score", "column": ""}, _formula("one", "obs_not_there_main")]
    _open(page, base, a, _panels({table: {"id": table, "title": "Cells", "columns": columns}}, [table]))
    page.wait_for_function(CELLS, arg=[table, 200], timeout=30000)
    page.click("#subset-button")
    page.wait_for_selector("#subset-apply", state="visible")
    page.check("#subset-enabled")
    page.fill("#subset-n", "50")
    page.press("#subset-n", "Tab")
    page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
    page.click("#subset-apply")
    page.wait_for_function(CELLS, arg=[table, 50], timeout=20000)
