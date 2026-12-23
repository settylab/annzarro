"""A column that arrives in a table already drawn: the rows are sorted and filtered again when, and only when, it takes part.

The other half (no draw for a column that takes no part) is in test_table_columns_async.py.
"""
import pytest

pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_gene_score_tables import (BOX, N_OBS, RAMP, _api, _column, _finish, _ready_table, _slow,  # noqa: E402,F401
                                                           page, served, until)

SORTED = "(box) => $(box + ' .dataTables_scrollBody table').DataTable().order()[0][0] === 2"


def test_an_updated_column_that_is_sorted_on_puts_the_rows_in_its_new_order(page, served):
    _ready_table(page, served, values=[float(i) for i in range(N_OBS)], sig_open=True)
    page.click(f"{BOX} .dataTables_scrollHead th:nth-child(3)")
    until(page, SORTED, BOX)
    assert _column(page, 0)[0] == "c0"
    _slow(page, "auto", 1)
    page.evaluate("() => window.PanelManager.getPanel('gene-signature-S').addGenes(['GENE0100'])")
    until(page, "() => window.__ctls.length === 2")
    _finish(page, 1, [float(N_OBS - i) for i in range(len(RAMP))])          # the order turned round
    until(page, "(box) => document.querySelector(box + ' .dataTables_scrollBody tbody tr').children[0].textContent.trim() !== 'c0'", BOX)
    shown = [float(v) for v in _column(page, 2)]
    assert shown == sorted(shown) and _api(page, "dt.order()[0][0]") == 2, shown
