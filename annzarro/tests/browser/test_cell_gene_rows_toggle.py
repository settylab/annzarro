"""Genes / One row is a two-segment toggle, not a drop-down (design 0.9.1): a radiogroup of two radios with `aria-checked`, one tab stop,
click and arrow keys switch it, one undo step each, and the focus stays on the toggle after the list redraws.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_single_gene import go  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _config, P, TP, S1)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

GROUP = f"{TP} .cgene-section[data-index='0'] .cgene-section__rows"


def _rows(page):
    return _config(page)["sections"][0]["rows"]


def _undo(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P)


def test_the_toggle_is_a_radiogroup_with_two_radios_and_no_select_is_left(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    assert page.get_attribute(GROUP, "role") == "radiogroup"
    assert "Show" in page.get_attribute(GROUP, "aria-label")
    radios = page.locator(f"{GROUP} [role=radio]")
    assert radios.count() == 2
    assert [radios.nth(i).inner_text() for i in range(2)] == ["Genes", "One row"]
    assert [radios.nth(i).get_attribute("aria-checked") for i in range(2)] == ["true", "false"]
    assert [radios.nth(i).get_attribute("tabindex") for i in range(2)] == ["0", "-1"], "one tab stop"
    assert page.locator(f"{TP} select.cgene-section__rows, {TP} select.az-card__select").count() == 0


def test_a_click_switches_one_undo_step_and_the_focus_stays_on_the_toggle(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    steps = _undo(page)
    page.click(f"{GROUP} [data-rows='set']")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'set'", P)
    assert _undo(page) == steps + 1
    assert page.evaluate("(s) => { const a = document.activeElement; return !!a && a.matches(s + ' [aria-checked=\"true\"]') && a.dataset.rows === 'set'; }", GROUP) 
    # a click on the checked segment does nothing
    page.click(f"{GROUP} [data-rows='set']")
    assert _undo(page) == steps + 1


def test_the_arrow_keys_move_and_select_and_space_selects_the_focused_one(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    page.focus(f"{GROUP} [aria-checked='true']")
    page.keyboard.press("ArrowRight")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'set'", P)
    page.keyboard.press("ArrowLeft")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'genes'", P)
    page.keyboard.press("ArrowDown")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'set'", P)
    page.keyboard.press("Space")        # the checked one: nothing changes
    assert _rows(page) == "set"
