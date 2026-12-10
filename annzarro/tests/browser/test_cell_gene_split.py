"""Split (design 0.9.1, 2.2): one section shown as its genes AND as one row, as one linked entry `{source, rows: 'both'}`.

One card with a Genes half and a One-row half, no toggle and no Split in it; the figure is the one of the same source added as a Genes
section followed by a One-row section; removing a half merges the card back into the other form; each step is one undo step.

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
    served, page, _config, _state, P, TP, S1)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CARD = f"{TP} .cgene-section[data-index='0']"
# the drawn rows' labels in order, and the titles of the brackets
FIGURE = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  const titles = (p.layout.annotations || []).filter(a => a.name === 'section title').map(a => a.text);
  const rows = (p.data || []).filter(t => t.type === 'heatmap' || t.type === 'scattergl' || t.type === 'scatter').flatMap(t => t.y ? Array.from(new Set(t.y)) : []);
  return { titles, rows: rows.length }; }"""


def _undo(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P)


def test_split_stands_after_the_toggle_and_gives_one_card_with_two_halves(page, served):
    go(page, served, [{"source": S1, "rows": "genes"}])
    assert page.get_attribute(f"{CARD} .cgene-section__split", "aria-label") == "Split Pathway into Genes and One row"
    steps = _undo(page)
    page.click(f"{CARD} .cgene-section__split")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'both'", P)
    assert _undo(page) == steps + 1
    assert page.locator(f"{CARD} [role=radiogroup], {CARD} .cgene-section__split").count() == 0
    assert page.locator(f"{CARD} .cgene-halves .cgene-half").count() == 2
    assert page.get_attribute(f"{CARD} .cgene-halves", "aria-label") == "Halves of Pathway"
    assert page.locator(f"{TP} .cgene-section").count() == 1, "one list position"
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", f"{CARD} .az-card__head")
    until(page, "(s) => document.querySelector(s + ' .cgene-message').textContent.includes('is split: its genes, and one row.')", TP)


def test_the_figure_of_a_split_equals_the_figure_of_a_genes_section_then_a_one_row_section(page, served):
    go(page, served, [{"source": S1, "rows": "both"}])
    split = page.evaluate(FIGURE, TP)
    rows_split = _state(page)["rows"]
    other = page.context.browser.new_context(viewport=page.viewport_size).new_page()      # a second page of the same size: the first one's address only changes its hash
    go(other, served, [{"source": S1, "rows": "genes"}, {"source": S1, "rows": "set"}])
    pair = other.evaluate(FIGURE, TP)
    assert rows_split == _state(other)["rows"] == 3 + 1
    assert split == pair, (split, pair)
    assert split["titles"], "the bracket titled with the section's name is drawn"


def test_removing_the_genes_half_leaves_a_one_row_section_with_its_toggle_and_removing_the_other_leaves_genes(page, served):
    go(page, served, [{"source": S1, "rows": "both"}])
    steps = _undo(page)
    page.click(f"{CARD} .cgene-half[data-rows='genes'] .cgene-half__x")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'set'", P)
    assert _undo(page) == steps + 1
    assert page.locator(f"{CARD} .cgene-halves").count() == 0
    assert page.locator(f"{CARD} .cgene-section__rows [aria-checked='true']").get_attribute("data-rows") == "set"
    assert page.locator(f"{CARD} .cgene-section__split").count() == 1
    assert page.evaluate("(s) => document.activeElement === document.querySelector(s)", f"{CARD} .cgene-section__rows [aria-checked='true']")
    # Undo restores the split
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'both'", P)
    page.click(f"{CARD} .cgene-half[data-rows='set'] .cgene-half__x")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[0].rows === 'genes'", P)
    tip = "becomes a normal section again"
    assert page.locator(f"{CARD} .cgene-section__rows").count() == 1 and tip not in page.inner_text(CARD)


def test_the_x_of_a_half_says_what_the_other_half_becomes(page, served):
    go(page, served, [{"source": S1, "rows": "both"}])
    genes = page.get_attribute(f"{CARD} .cgene-half[data-rows='genes'] .cgene-half__x", "title")
    one = page.get_attribute(f"{CARD} .cgene-half[data-rows='set'] .cgene-half__x", "title")
    assert genes == "Remove the Genes half. Pathway becomes a normal section again, shown as one row."
    assert one == "Remove the One-row half. Pathway becomes a normal section again, shown as its genes."


def test_a_split_moves_and_is_removed_as_one_and_the_link_round_trips(page, served):
    go(page, served, [{"source": S1, "rows": "both"}, {"gene": "X"}])
    cfg = _config(page)
    assert cfg["sections"][0]["rows"] == "both"
    link = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs")
    assert link[P]["sections"][0]["rows"] == "both"
    page.focus(f"{CARD} .az-card__head")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections[1].rows === 'both'", P)
    page.click(f"{TP} .cgene-section .az-card__more")
    page.locator(".az-card__op[data-op='remove']:visible").click()
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 1", P)
