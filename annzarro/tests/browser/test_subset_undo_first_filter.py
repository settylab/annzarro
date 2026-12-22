"""Undo back to the cells before the first filter shows every cell again (f-filter audit 2026-12-11, F12).

The history entry written before the first filter has no ``subset`` key; ``app/history-apply.js`` read a missing key as "the same cells", so
Undo said "Undone: change the cells shown" and the cells stayed filtered (100 of 600). Redo brings the filter back.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser.subset_menu_helpers import make_stores, open_dialog, open_view, row, tick_levels, wait_count, wait_preview
from annzarro.tests.e2e.dsb_servers import Session, start


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("subset_undo")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    assert not base.endswith(":8798")
    yield base, str(data / "a.zarr")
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


def test_undo_goes_back_to_every_cell(page):
    open_dialog(page)
    page.click("#subset-add-condition")
    row(page).locator(".subset-col").select_option("donor")
    tick_levels(page, 0, on=["donor_1"])
    wait_preview(page, "pass the filter")
    page.click("#subset-apply")
    page.wait_for_function("() => !document.querySelector('#subset-modal').classList.contains('show')")
    wait_count(page, "100 of 600")
    page.click("#view-undo")
    # Undo says "Undone" and shows the cells before the filter: every one of them
    wait_count(page, "600")
    assert page.inner_text("#cell-count").strip() == "600"
    page.wait_for_function("() => document.getElementById('view-undo').getAttribute('aria-disabled') === 'true'")
    page.click("#view-redo")
    wait_count(page, "100 of 600")
