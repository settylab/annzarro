"""A formula over a gene score reads the numbers the score's column shows, and follows the score."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.table_columns import SURFACE, apply_columns, open_columns  # noqa: E402
from annzarro.tests.browser.test_gene_score_tables import BOX, TID, _column, _ready_table, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def test_a_formula_over_a_score_shows_its_numbers_and_fails_when_the_score_leaves(page, served):
    _ready_table(page, served)
    open_columns(page, TID, "formula")
    page.select_option(f"{SURFACE} .az-fx-insert", "T cell score")
    page.press(f"{SURFACE} .az-fx-text", "Enter")
    apply_columns(page, TID)
    until(page, "(box) => document.querySelectorAll(box + ' .dataTables_scrollHead th').length === 4", BOX)
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].every(th => th.dataset.scoreState === 'ready')", BOX)
    assert _column(page, 3) == _column(page, 2)
    open_columns(page, TID)
    page.locator(f"{SURFACE} .az-col-cards .az-card").nth(1).locator(".az-card__more").click()
    page.click("[data-popover='card-menu'] [data-op='remove']")
    until(page, "(box) => [...document.querySelectorAll(box + ' th[data-score-state]')].some(th => th.dataset.scoreState === 'failed')", BOX)
