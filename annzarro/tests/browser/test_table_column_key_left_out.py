"""A saved table column may leave out `column`: an obs or a var column has no sub-key to name.

A link or a panel set written by hand may hold `{"type": "obs", "key": "score"}`. The table dropped such a column, and with it
the filter on it, without a word: every row passed. It has to open as the entry with `"column": ""` does, in both tables.

The store is the one of test_gene_score_plots.py: 60 cells (`obs.score` is the cell's position) and 3,000 genes (`var.mean` is
the gene's position), so "below 5" passes five rows.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.table_columns import listed  # noqa: E402
from annzarro.tests.browser.test_gene_score_plots import _url, page, served  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until

TABLES = {"cell-table-T": ("obs", "score"), "gene-table-T": ("var", "mean")}
DRAWN = """(id) => { const t = $(`#table-container-${id} .dataTables_scrollBody table`);
    return t.length === 1 && $.fn.DataTable.isDataTable(t[0]) && !!t.DataTable().settings()[0]._bInitComplete
    && !document.querySelector(`#table-container-${id}.az-score-held`); }"""
SHOWN = """([id, type, key]) => ({
    headers: [...document.querySelectorAll(`#table-container-${id} .dataTables_scrollHead th`)].map(th => th.textContent.trim()),
    passing: $(`#table-container-${id} .dataTables_scrollBody table`).DataTable().rows({ search: 'applied' }).count() })"""


@pytest.mark.parametrize("column", [
    pytest.param({"column": ""}, id="written"), pytest.param({}, id="left_out"), pytest.param({"column": None}, id="null")])
@pytest.mark.parametrize("table", list(TABLES))
def test_a_column_saved_without_its_column_key_is_shown_and_filters(page, served, table, column):  # noqa: F811
    slot, key = TABLES[table]
    below = {"condition": "<", "data": key, "origData": f"{slot}_{key}_main", "type": "num", "value": ["5"]}
    page.goto(_url(served, [table], {table: {
        "id": table, "title": "Table 1", "columns": [{"type": slot, "key": key, **column}],
        "searchBuilderEnabled": True, "searchBuilderConfig": {"logic": "AND", "criteria": [below]}}}))
    until(page, DRAWN, table)
    shown = page.evaluate(SHOWN, [table, slot, key])
    assert {**shown, "headers": shown["headers"][1:]} == {"headers": [key], "passing": 5}
    assert [name for name, on in listed(page, table, slot) if on] == [key], "and it is ticked in the list"
