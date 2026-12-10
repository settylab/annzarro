"""Add genes ▾ starts with the focused gene (design 0.9.1): one click adds it as a single gene, a row of its own.

The item's label names the gene; a state that cannot be taken is `aria-disabled` with its reason under the label and a click does nothing
(the menu stays open); the keyboard loop Enter, Enter adds; every add is one undo step.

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
    served, page, _config, _state, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

ITEM = ".az-popover-menu .cgene-add-focused"


def _focus_gene(page, gene):
    page.evaluate("async (g) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene(g); }", gene)


def _open_menu(page):
    page.click(f"{TP} .cgene-add")
    page.wait_for_selector(ITEM)


def _genes(page):
    return [e.get("gene") for e in _config(page)["sections"] if "gene" in e]


def test_the_first_item_names_the_focused_gene_and_a_click_adds_it_closes_the_menu_and_returns_the_focus(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    _focus_gene(page, GENES[5])
    _open_menu(page)
    assert page.inner_text(f"{ITEM} span") == f"{GENES[5]} (focused gene)"
    assert page.get_attribute(ITEM, "aria-disabled") == "false"
    page.click(ITEM)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 2", P)
    assert _genes(page) == [GENES[5]]
    page.wait_for_selector(".az-popover-menu", state="detached")
    assert page.locator(f"{TP} .cgene-chip").count() == 1
    until(page, "(s) => document.querySelector(s + ' .cgene-message').textContent.includes('Added')", TP)
    assert f"Added {GENES[5]} as row 2." in page.inner_text(f"{TP} .cgene-message")
    assert page.evaluate("() => document.activeElement && document.activeElement.classList.contains('cgene-add')")
    _state_rows = _state(page)["rows"]
    assert _state_rows == 3 + 1
    # Undo takes the chip and the row away in one step
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 1", P)


def test_a_gene_that_is_already_single_is_disabled_with_its_position_and_a_click_adds_nothing(page, served):
    go(page, served, [{"gene": GENES[5]}])
    _focus_gene(page, GENES[5])
    _open_menu(page)
    assert page.get_attribute(ITEM, "aria-disabled") == "true"
    assert "Already a row of its own (position 1)." in page.inner_text(ITEM)
    steps = page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P)
    page.click(ITEM, force=True)          # aria-disabled, not disabled: the press lands and does nothing
    assert page.is_visible(ITEM), "the menu stays open"
    assert _genes(page) == [GENES[5]]
    assert page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P) == steps


def test_a_changed_focus_changes_the_label_and_the_second_add_is_a_second_step(page, served):
    go(page, served, [])
    _focus_gene(page, GENES[5])
    _open_menu(page)
    page.click(ITEM)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 1", P)
    _focus_gene(page, GENES[6])
    _open_menu(page)
    assert page.inner_text(f"{ITEM} span") == f"{GENES[6]} (focused gene)"
    page.click(ITEM)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 2", P)
    assert _genes(page) == [GENES[5], GENES[6]]


def test_with_no_focused_gene_the_item_says_so(page, served):
    go(page, served, [])
    page.evaluate("async () => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager.setFocusedGene(''); }")
    _open_menu(page)
    assert page.inner_text(f"{ITEM} span") == "Focused gene"
    assert page.get_attribute(ITEM, "aria-disabled") == "true"
    assert "No gene is focused." in page.inner_text(ITEM)


def test_the_keyboard_loop_enter_enter_adds(page, served):
    go(page, served, [])
    _focus_gene(page, GENES[7])
    page.focus(f"{TP} .cgene-add")
    page.keyboard.press("Enter")
    page.wait_for_selector(ITEM)
    page.keyboard.press("Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 1", P)
    assert _genes(page) == [GENES[7]]
