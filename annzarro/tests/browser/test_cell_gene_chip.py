"""A single gene in the entry list is a chip: `[n] CD3E [×] [⋯]` (design 0.9.1). No toggle, no Split, no Rename; × removes it and the
focus lands on a neighbour; Alt+Up moves it and the status line says so; ⋯ offers Move up, Move down, Remove.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_single_gene import AXIS, go  # noqa: E402,F401
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _config, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def _ids(page):
    return [e.get("gene") or e.get("source") for e in _config(page)["sections"]]


def _chip(i):
    return f"{TP} .cgene-chip[data-index='{i}']"


def test_a_chip_has_no_toggle_no_split_and_no_rename(page, served):
    go(page, served, [{"gene": GENES[5]}])
    assert page.locator(f"{_chip(0)} select, {_chip(0)} [role=radiogroup], {_chip(0)} .cgene-section__rows").count() == 0
    page.click(f"{_chip(0)} .az-card__more")
    ops = page.locator(".az-card__op:visible").evaluate_all("els => els.map(e => e.textContent)")
    assert ops == ["Move up", "Move down", "Remove"], ops
    page.keyboard.press("Escape")


def test_the_cross_removes_a_chip_and_the_focus_lands_on_the_next_entry_then_the_previous_then_add_genes(page, served):
    go(page, served, [{"gene": GENES[5]}, {"gene": GENES[6]}, {"gene": GENES[7]}])
    page.click(f"{_chip(0)} .cgene-chip__x")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 2", P)
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", f"{_chip(0)} .az-card__head")
    page.click(f"{_chip(1)} .cgene-chip__x")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 1", P)
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", f"{_chip(0)} .az-card__head")
    page.click(f"{_chip(0)} .cgene-chip__x")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 0", P)
    assert page.evaluate("() => document.activeElement && document.activeElement.classList.contains('cgene-add')")


def test_alt_up_moves_a_chip_past_a_section_and_the_status_line_says_so(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}, {"gene": GENES[5]}])
    page.focus(f"{_chip(1)} .az-card__head")
    page.keyboard.press("Alt+ArrowUp")
    until(page, f"(id) => window.PanelManager.getPanel(id).getConfig().sections[0].gene === '{GENES[5]}'", P)
    assert _ids(page) == [GENES[5], S1]
    until(page, "(s) => document.querySelector(s + ' .cgene-message').textContent.includes('moved to position 1 of 2')", TP)
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", f"{_chip(0)} .az-card__head")
