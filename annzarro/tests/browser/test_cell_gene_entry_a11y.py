"""The Cell-Gene entry list is usable without a mouse or a look (design 0.9.1, section 3): every control has a name, every head a
description, the targets are at least 24 by 24 CSS px, the tab order is head, toggle (one stop), Split, ⋯ and per chip head, ×, ⋯, and at a
narrow tile the title is still shown and the toggle still reads both words.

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
    served, page, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

ENTRIES = [{"source": S1, "rows": "genes"}, {"gene": GENES[5]}, {"gene": GENES[6]}, {"source": S1, "rows": "both"}]
NAMED = """(s) => [...document.querySelectorAll(s + ' .cgene-entries button')].map((b) => ({ text: b.textContent.trim(), name: b.getAttribute('aria-label') || b.title || b.textContent.trim(),
    desc: b.classList.contains('az-card__head') ? (document.getElementById(b.getAttribute('aria-describedby')) || { textContent: '' }).textContent : null }))"""


def test_every_button_has_a_name_and_every_head_a_description(page, served):
    go(page, served, ENTRIES)
    for b in page.evaluate(NAMED, TP):
        assert b["name"].strip(), b
        if b["desc"] is not None:
            assert "Position" in b["desc"] and "move it" in b["desc"], b
    split = page.locator(f"{TP} .cgene-section[data-index='3'] .az-card__head")
    desc = page.evaluate("(s) => document.getElementById(document.querySelector(s).getAttribute('aria-describedby')).textContent", f"{TP} .cgene-section[data-index='3'] .az-card__head")
    assert "Split: shown as its genes and as one row." in desc


def test_the_add_genes_menu_items_have_names(page, served):
    go(page, served, [])
    page.click(f"{TP} .cgene-add")
    page.wait_for_selector(".az-popover-menu [role=menuitem]")
    names = page.locator(".az-popover-menu [role=menuitem]").evaluate_all("els => els.map((e) => (e.getAttribute('aria-label') || e.textContent).trim())")
    assert names and all(names), names


def test_the_controls_are_at_least_24_by_24(page, served):
    go(page, served, ENTRIES)
    small = page.evaluate("""(s) => [...document.querySelectorAll(s + ' .cgene-entries .az-card__more, ' + s + ' .cgene-chip__x, ' + s + ' .cgene-half__x, ' + s + ' .az-seg__btn, ' + s + ' .cgene-section__split')]
        .map((e) => { const r = e.getBoundingClientRect(); return [e.className, Math.round(r.width), Math.round(r.height)]; }).filter(([, w, h]) => w < 24 || h < 24)""", TP)
    assert small == [], small


def test_the_tab_order_of_a_section_and_of_a_chip(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}, {"gene": GENES[5]}])
    order = []
    page.focus(f"{TP} .cgene-section[data-index='0'] .az-card__head")
    for _ in range(4):
        order.append(page.evaluate("() => document.activeElement.className"))
        page.keyboard.press("Tab")
    assert "az-card__head" in order[0] and "az-seg__btn" in order[1] and "cgene-section__split" in order[2] and "az-card__more" in order[3], order
    chip = []
    page.focus(f"{TP} .cgene-chip .az-card__head")
    for _ in range(3):
        chip.append(page.evaluate("() => document.activeElement.className"))
        page.keyboard.press("Tab")
    assert "az-card__head" in chip[0] and "cgene-chip__x" in chip[1] and "az-card__more" in chip[2], chip


def test_at_a_narrow_tile_the_title_is_visible_and_the_toggle_keeps_both_words(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    page.evaluate("(s) => { document.querySelector(s).style.width = '300px'; document.querySelector(s).style.maxWidth = '300px'; }", f"{TP} .cgene-sections")
    title = page.locator(f"{TP} .cgene-section .az-card__title")
    until(page, "(s) => { const e = document.querySelector(s); const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }", f"{TP} .cgene-section .az-card__title")
    assert title.inner_text() == "Pathway"
    assert [b.inner_text() for b in page.locator(f"{TP} .az-seg__btn").all()] == ["Genes", "One row"]
