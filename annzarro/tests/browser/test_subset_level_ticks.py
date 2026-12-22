"""The tick list of "is one of" in the Cell subset dialog (0.9.x patch, f-filter audit 2026-12-11, F1, F2, F4).

On store A (600 cells; ``cell_type`` of 40 levels, every name holding a comma, ``donor`` of 6) and store B (400 cells; a ``barcode`` column of
10,001 levels, over the 10,000 the dialog lists):

- a level named "CD00+ T cell, subtype 0" is one value: ticking it keeps its 15 cells (typed, the comma split it into two values and no cell passed);
- a long list has a search field and "showing n of m"; Tick all and Tick none act on every level, also the ones the search hides;
- a typo cannot be applied: a value is a level or it is not in the list;
- a column over the limit keeps the text box;
- Apply writes the same intent as before: ``{col, op, values}``, with the comma name whole.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.subset_menu_helpers import (
    make_stores, open_dialog, open_view, preview, row, tick_levels, wait_count, wait_preview)
from annzarro.tests.e2e.dsb_servers import Session, start

LEVEL = "CD00+ T cell, subtype 0"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("subset_ticks")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    assert not base.endswith(":8798")
    yield base, str(data / "a.zarr"), str(data / "b.zarr")
    proc.terminate()
    proc.wait(20)


@pytest.fixture
def page(server):
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[1], "600")
        yield s.page
        wait_for_late_errors(s.page)
        assert not s.errors, s.errors
    finally:
        s.close()


def test_a_level_with_a_comma_is_one_value(page):
    open_dialog(page)
    page.click("#subset-add-condition")           # the list of a new row opens with it
    page.locator("#subset-conditions .subset-col").first.select_option("cell_type")
    page.wait_for_selector("#subset-conditions .sub-level__label >> text=subtype 0")
    body = tick_levels(page, 0, on=[LEVEL])
    wait_preview(page, "pass the filter")
    assert "15 pass the filter" in preview(page)
    assert row(page).locator(".subset-summary").inner_text() == f"1 of 40 levels: {LEVEL}"
    assert body.get_by_label(LEVEL, exact=True).is_checked()
    page.click("#subset-apply")
    wait_count(page, "15 of 600")
    intent = page.evaluate("() => { const k = Object.keys(sessionStorage).find((x) => x.startsWith('annzarro.subsetSize:')); return JSON.parse(sessionStorage.getItem(k)); }")
    assert intent["where"] == [{"col": "cell_type", "op": "in", "values": [LEVEL]}]


def test_search_and_tick_all_or_none(page):
    open_dialog(page)
    page.click("#subset-add-condition")
    page.locator("#subset-conditions .subset-col").first.select_option("cell_type")
    page.wait_for_selector("#subset-conditions .sub-level__label >> text=subtype 0")
    body = page.locator("#subset-conditions .subset-ticks").first
    assert body.locator(".sub-level").count() == 40
    body.locator(".sub-levels__search").fill("subtype 3")
    # "subtype 3", "subtype 30" ... "subtype 39": eleven levels; the focus stays in the field while the list is drawn again
    assert body.locator(".sub-level").count() == 11
    assert page.evaluate("() => document.activeElement.className").endswith("sub-levels__search")
    body.get_by_label("CD03+ T cell, subtype 3", exact=True).check()
    body.get_by_role("button", name="Tick all").click()        # every level, also the ones the search hides
    assert row(page).locator(".subset-summary").inner_text().startswith("40 of 40 levels")
    body.locator(".sub-levels__search").fill("")
    body.get_by_label(LEVEL, exact=True).uncheck()
    assert row(page).locator(".subset-summary").inner_text().startswith("39 of 40 levels")
    wait_preview(page, "pass the filter")
    assert "585 pass the filter" in preview(page)
    body.get_by_role("button", name="Tick none").click()
    assert row(page).locator(".subset-summary").inner_text().startswith("Choose levels")
    assert page.is_disabled("#subset-apply") and "Choose at least one value" in preview(page)


def test_a_value_is_a_level_and_nothing_else(page):
    open_dialog(page)
    page.click("#subset-add-condition")
    page.locator("#subset-conditions .subset-col").first.select_option("donor")
    page.wait_for_selector("#subset-conditions .sub-level")
    # there is no box to type a donor_99 into
    assert page.locator("#subset-conditions .subset-value").count() == 0
    assert page.locator("#subset-conditions .sub-level").count() == 6


def test_a_column_over_the_limit_keeps_the_text_box(server):
    s = Session(server[0], width=1400, height=900)
    try:
        open_view(s.page, server[0], server[2], "400")
        open_dialog(s.page)
        s.page.click("#subset-add-condition")
        s.page.locator("#subset-conditions .subset-col").first.select_option("barcode")
        assert s.page.locator("#subset-conditions .subset-value").count() == 1
        assert s.page.locator("#subset-conditions .subset-summary").count() == 0
        s.page.locator("#subset-conditions .subset-col").first.select_option("donor")
        s.page.wait_for_selector("#subset-conditions .sub-level")
        assert s.page.locator("#subset-conditions .subset-summary").count() == 1
        assert not s.errors, s.errors
    finally:
        s.close()
