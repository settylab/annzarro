"""Make a signature from these N genes (design 0.9.1, section 6): the single genes become one Gene Signature and one section.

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

BUTTON = f"{TP} .cgene-make__button"


def _undo(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P)


def test_the_line_is_absent_with_no_chip_disabled_with_one_and_reads_the_count_at_three(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    assert page.locator(BUTTON).count() == 0
    go(page, served, [{"gene": GENES[5]}])
    assert page.is_disabled(BUTTON)
    assert "at least 2 genes" in page.get_attribute(BUTTON, "title")
    assert page.inner_text(BUTTON) == "Make a signature (needs 2 genes)"
    # off, and still under the pointer, so its tooltip shows
    assert page.eval_on_selector(BUTTON, "b => getComputedStyle(b).pointerEvents") == "auto"
    page.set_viewport_size({"width": 1000, "height": 700})
    assert page.eval_on_selector_all(f"{TP} .cgene-field__label", "els => els.filter(e => e.scrollWidth > e.clientWidth).map(e => e.textContent)") == []
    go(page, served, [{"gene": GENES[5]}, {"gene": GENES[6]}, {"gene": GENES[7]}])
    assert page.inner_text(BUTTON) == "Make a signature from these 3 genes"
    assert page.is_enabled(BUTTON)


def test_escape_leaves_everything_as_it_was(page, served):
    go(page, served, [{"gene": GENES[5]}, {"gene": GENES[6]}])
    steps = _undo(page)
    page.click(BUTTON)
    box = f"{TP} .cgene-make__input"
    page.wait_for_selector(box)
    assert page.input_value(box).startswith("Genes of ")
    page.keyboard.press("Escape")
    page.wait_for_selector(BUTTON)
    assert _undo(page) == steps and len(_config(page)["sections"]) == 2
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", BUTTON)


def test_a_name_makes_the_signature_and_one_section_and_undo_brings_the_chips_back(page, served):
    go(page, served, [{"gene": GENES[5]}, {"source": S1, "rows": "genes"}, {"gene": GENES[6]}, {"gene": GENES[7]}])
    page.click(BUTTON)
    box = f"{TP} .cgene-make__input"
    page.wait_for_selector(box)
    page.fill(box, "My three")
    page.keyboard.press("Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.every((e) => !e.gene)", P)
    sections = _config(page)["sections"]
    assert len(sections) == 2 and sections[1]["source"] == S1, sections
    made = sections[0]["source"]
    assert made != S1 and sections[0]["rows"] == "genes"
    sig = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", made)
    assert sig["title"] == "My three" and sorted(sig["genes"]) == sorted([GENES[5], GENES[6], GENES[7]]), sig
    until(page, "(s) => document.querySelector(s + ' .cgene-message').textContent.includes('Made signature My three from 3 genes.')", TP)
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.filter((e) => e.gene).length === 3", P)
    assert [e.get("gene") or e.get("source") for e in _config(page)["sections"]] == [GENES[5], S1, GENES[6], GENES[7]]
