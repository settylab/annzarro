"""Single genes in the Cell-Gene Plot (design 0.9.1): a `{gene}` entry of `sections` is a row of its own under its gene name, with no
section title, no bracket and no form; a run of them is one untitled block; a gene the dataset lacks has a marked chip and no row.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, _config, _state, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}
AXIS = {"cellAxis": OBS}
# what the figure says of sections: the brackets' titles
TITLES = """(s) => { const p = document.querySelector(s + ' .cgene-plot');
  return (p.layout.annotations || []).filter(a => a.name === 'section title').map(a => a.text); }"""


def go(page, served, entries, **fields):
    """Open a plot over `entries` (and the signature S1 they may name) and wait for it to be drawn."""
    _open(page, served, {P: _plot(**AXIS, sections=entries, **fields), S1: _sig(S1, "Pathway", GENES[:3])}, open_ids=(P, S1))
    if not entries:                      # nothing to draw: the empty plot's checklist
        until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'empty'", TP, timeout=30)
        return _state(page)
    return _drawn(page)


@pytest.mark.parametrize("mode", ["dots", "heatmap"])
def test_a_link_with_single_genes_draws_a_row_per_gene_with_no_section_title(page, served, mode):
    state = go(page, served, [{"gene": GENES[5]}, {"gene": GENES[6]}, {"gene": GENES[7]}], mode=mode)
    assert state["rows"] == 3, state
    assert page.evaluate(TITLES, TP) == [], "no section title and no bracket for single genes"
    assert page.locator(f"{TP} .cgene-chip").count() == 3
    assert page.locator(f"{TP} select.cgene-section__rows").count() == 0


def test_a_section_beside_single_genes_is_the_only_one_with_a_title(page, served):
    state = go(page, served, [{"gene": GENES[5]}, {"source": S1, "rows": "genes"}, {"gene": GENES[6]}, {"gene": GENES[7]}])
    assert state["rows"] == 3 + 3, state
    titles = page.evaluate(TITLES, TP)
    assert len(titles) == 1 and "Pathway" in titles[0], titles
    assert page.locator(f"{TP} .cgene-section").count() == 1 and page.locator(f"{TP} .cgene-chip").count() == 3


def test_a_gene_the_dataset_lacks_keeps_its_chip_marked_and_has_no_row(page, served):
    state = go(page, served, [{"gene": GENES[5]}, {"gene": "NOT_A_GENE_OF_THIS_DATASET"}, {"gene": GENES[6]}])
    assert state["rows"] == 2, state
    chip = page.locator(f"{TP} .cgene-chip").nth(1)
    assert "is-missing" in chip.get_attribute("class")
    assert "not in this dataset" in chip.locator(".az-card__head").get_attribute("title")


def test_the_share_link_keeps_single_genes(page, served):
    go(page, served, [{"gene": GENES[5]}, {"source": S1, "rows": "set"}])
    cfg = _config(page)
    assert cfg["sections"][0] == {"gene": GENES[5]}
    link = page.evaluate("() => window.PanelManager.saveLayout().panelConfigs")
    assert link[P]["sections"][0] == {"gene": GENES[5]}
