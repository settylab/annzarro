"""A formula column that failed does not hold up the table when another dataset opens."""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_names_of_another_dataset import _open, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_set_and_column_names_of_another_dataset import TABLE, _table  # noqa: E402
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
    heads = ["mean", *[c["formula"]["text"] for c in columns]]
    _open(page, base, a, view)
    page.wait_for_function(HEADS, arg=[TABLE, heads], timeout=30000)
    for path in (b, a):
        open_dataset(page, path, timeout=20_000)
        page.wait_for_function(HEADS, arg=[TABLE, heads], timeout=30000)
