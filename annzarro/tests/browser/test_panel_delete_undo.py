"""Deleting a closed panel can be taken back for 10 seconds (0.8.3, panels-groups-083.md 2, slice X1).

Every delete goes through PanelManager.deletePanel: the opener's trash button on a closed panel, a second press on one that is in use, and
Clear closed panels (one notice and one Undo for the whole clear). The notice has an Undo that registers the panels again under their own
ids and titles, so what names them finds them: an open plot filtered by a deleted table is filtered again, with no reload. When the
notice has gone the panel stays gone, and what is saved afterwards does not hold it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_clear_closed_in_use import (  # noqa: E402,F401
    CLOSED, NONE, _clear, _open, page, server)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_restore_closed_panels import B, _panels  # noqa: E402

NOTICE = ".notification"
UNDO = ".notification .notification-action"


def _delete_button(id_):
    return f".tile-selector .delete-panel-btn[data-id='{id_}']"


def _notice_text(page):
    return page.evaluate("() => [...document.querySelectorAll('.notification .notification-message')].map((e) => e.textContent)")


def test_a_closed_panel_deleted_in_the_opener_comes_back_with_undo_under_its_own_id_and_title(page, server):  # noqa: F811
    _open(page, server, NONE)
    title = _panels(page)["gene-plot-D"]["title"]
    page.click(_delete_button("gene-plot-D"))
    until(page, "() => !window.PanelManager.getPanel('gene-plot-D')")
    page.wait_for_selector(UNDO)
    assert _notice_text(page) == [f"'{title}' was deleted."]
    page.wait_for_selector(_delete_button("gene-plot-D"), state="detached")
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('gene-plot-D')")
    back = _panels(page)["gene-plot-D"]
    assert back["open"] is False and back["title"] == title
    page.wait_for_selector(_delete_button("gene-plot-D"))
    assert _notice_text(page) == [f"Restored '{title}'."], "the notice that offered Undo has gone, and Undo said what it did"


def test_a_table_in_use_is_deleted_on_the_second_press_and_undo_brings_the_table_back_with_its_settings(page, server):  # noqa: F811
    _open(page, server, {"cell-table-A": CLOSED["cell-table-A"], "gene-signature-S": CLOSED["gene-signature-S"]})
    button = _delete_button("cell-table-A")
    page.click(button)
    until(page, "(b) => !!document.querySelector(b + '[data-armed=\"1\"]')", button)
    assert page.evaluate("() => !!window.PanelManager.getPanel('cell-table-A')"), "the first press only asks"
    page.click(button)
    until(page, "() => !window.PanelManager.getPanel('cell-table-A')")
    page.wait_for_selector(UNDO)
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('cell-table-A')")
    back = _panels(page)["cell-table-A"]
    assert back["open"] is False and back["config"]["searchText"] == "cell_01", "its settings are as they were"
    assert back["config"]["columns"] == CLOSED["cell-table-A"]["columns"]


def test_clear_closed_panels_is_one_notice_and_one_undo_for_the_whole_clear(page, server):  # noqa: F811
    _open(page, server, CLOSED)
    before = set(_panels(page))
    _clear(page)
    until(page, "() => !window.PanelManager.getPanel('gene-plot-D')")
    page.wait_for_selector(UNDO)
    assert page.locator(NOTICE).count() == 1
    assert _notice_text(page)[0].startswith("3 closed panels were deleted.")
    assert set(_panels(page)) == {"cell-plot-B", "cell-table-A", "gene-signature-S"}
    page.click(UNDO)
    until(page, "() => !!window.PanelManager.getPanel('gene-plot-D')")
    assert set(_panels(page)) == before
    assert _notice_text(page) == ["Restored 3 panels."]


def test_when_the_notice_has_gone_the_panel_stays_gone_and_what_is_saved_does_not_hold_it(page, server):  # noqa: F811
    _open(page, server, NONE)
    page.click(_delete_button("gene-plot-D"))
    page.wait_for_selector(UNDO)
    page.wait_for_selector(NOTICE, state="detached", timeout=20000)
    assert "gene-plot-D" not in _panels(page)
    saved = page.evaluate("() => Object.keys(window.sessionManager.captureView().layout.panelConfigs || {})")
    assert "gene-plot-D" not in saved
