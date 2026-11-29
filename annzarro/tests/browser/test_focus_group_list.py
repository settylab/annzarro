"""``focusGroupList(panelId)`` (panels/cell-grouping.js, U0 of the 0.8.2 category-order UX): from the cards of a factor and from
both plots, the grouping's list is shown and its first row takes the focus.

A grouping that is open and in view; one whose list is scrolled down with a later row focused (the first row comes back into
view and takes the focus); one that is closed (it reopens with the same id and the focus lands once its groups are drawn).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixtures: served, page)
    A, CELL_TYPE, CONDITION, GA, _grouping, _open, _ready, served, page)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

GO = """async (id) => (await import('/static/js/panels/cell-grouping.js')).focusGroupList(id)"""
FOCUSED = """(sel) => { const e = document.activeElement; const row = e && e.closest && e.closest('.cgg-row');
    return { inRow: !!row && !!document.querySelector(sel).contains(row), index: row ? row.dataset.index : null }; }"""


def _grid_ready(page):
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


def test_it_focuses_the_first_row_of_an_open_grouping(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])})
    _ready(page)
    _grid_ready(page)
    assert page.evaluate(GO, GA) is True
    until(page, "(sel) => { const e = document.activeElement; return !!e && !!e.closest && !!e.closest('.cgg-row') && document.querySelector(sel).contains(e); }", A)
    got = page.evaluate(FOCUSED, A)
    assert got == {"inRow": True, "index": "0"}, got


def test_it_brings_the_first_row_back_when_the_list_was_scrolled_down_and_a_later_row_has_the_focus(page, served):
    # cell type by condition by sample: well over a screenful of groups
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE, CONDITION, {"source": {"type": "obs", "key": "sample"}}])})
    _ready(page)
    _grid_ready(page)
    page.evaluate("""(sel) => { const grid = document.querySelector(sel + ' .cgg-grid'); grid.scrollTop = grid.scrollHeight; }""", A)
    until(page, "(sel) => [...document.querySelectorAll(sel + ' .cgg-row')].every((r) => Number(r.dataset.index) > 0)", A)
    page.evaluate("() => { document.activeElement && document.activeElement.blur(); }")
    assert page.evaluate(GO, GA) is True
    until(page, "(sel) => { const e = document.activeElement; const r = e && e.closest && e.closest('.cgg-row'); return !!r && r.dataset.index === '0' && document.querySelector(sel).contains(r); }", A)
    assert page.evaluate("(sel) => document.querySelector(sel + ' .cgg-grid').scrollTop", A) == 0


def test_it_reopens_a_closed_grouping_and_focuses_its_first_row_once_the_groups_are_drawn(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])})
    _ready(page)
    page.evaluate("(id) => window.PanelManager.closePanel(id)", GA)
    page.wait_for_selector(A, state="detached")
    assert page.evaluate(GO, GA) is True
    until(page, "(sel) => { const e = document.activeElement; const r = e && e.closest && e.closest('.cgg-row'); return !!r && r.dataset.index === '0' && !!document.querySelector(sel) && document.querySelector(sel).contains(r); }", A)


def test_it_says_no_for_a_panel_that_is_not_a_grouping(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE])})
    _ready(page)
    assert page.evaluate(GO, "no-such-panel") is False
