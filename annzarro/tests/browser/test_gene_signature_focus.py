"""Clicking a gene's name in a Gene Signature panel's list focuses that gene, as a click in the Gene Table does (0.9.1).

The name is a button (Enter and Space press it), named "Focus <gene>"; it sets the focused gene through DataManager.setFocusedGene, the one
path of every gene click, so the plots and tables follow and the view history takes the change. A gene not in the dataset cannot be focused.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
from annzarro.tests.browser.test_gene_signature_panel import (  # noqa: E402,F401 (the fixtures)
    GENES, S, SIG, _open_signature, _sig_cfg, _url, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CELLS = "cell-plot-C"


def _cells_cfg(gene):
    return {"id": CELLS, "title": "Cell Plot 2", "z": None, "x": {"type": "obsm", "key": "X_umap", "column": "0"},
            "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "color": {"type": "layer", "key": "counts", "column": gene, "locked": False}}


def _focused(page):
    return page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.getFocusedGene()")


def _name(page, gene):
    return page.locator(f"{S} .gsig-row .gsig-name", has_text=gene)


def test_a_click_on_a_name_focuses_the_gene_and_the_plot_follows_and_undo_goes_back(page, served):
    a, b, c = GENES[0], GENES[1], GENES[2]
    page.goto(_url(served, [SIG, CELLS], {SIG: _sig_cfg([a, b, c]), CELLS: _cells_cfg(a)}))
    page.wait_for_selector(f"{S} .gsig-grid .gsig-row", timeout=30000)
    button = _name(page, b)
    assert button.get_attribute("aria-label") == f"Focus {b}"
    assert button.evaluate("e => e.tagName") == "BUTTON" and button.evaluate("e => getComputedStyle(e).cursor") == "pointer"
    ticked = page.locator(f"{S} .gsig-row input").evaluate_all("els => els.map(e => e.checked)")
    button.click()
    until(page, "async (g) => (await import('/static/js/data-manager.js')).DataManager.getFocusedGene() === g", b)
    assert page.locator(f"{S} .gsig-row input").evaluate_all("els => els.map(e => e.checked)") == ticked, "a click on a name does not tick or untick"
    assert _name(page, b).get_attribute("aria-pressed") == "true" and _name(page, a).get_attribute("aria-pressed") == "false"
    until(page, "([id, g]) => window.PanelManager.getPanel(id).getConfig().color.column === g", [CELLS, b])
    # the keyboard: Enter on a focused name
    _name(page, c).focus()
    page.keyboard.press("Enter")
    until(page, "async (g) => (await import('/static/js/data-manager.js')).DataManager.getFocusedGene() === g", c)
    # the view history takes the change: Back returns to the gene before
    page.evaluate("async () => (await import('/static/js/data-manager.js')).DataManager.navigateGeneHistoryBack()")
    until(page, "async (g) => (await import('/static/js/data-manager.js')).DataManager.getFocusedGene() === g", b)


def test_a_gene_that_is_not_in_the_dataset_cannot_be_focused(page, served):
    page.goto(_url(served, [SIG], {SIG: _sig_cfg([GENES[0], "NOT_A_GENE"])}))
    page.wait_for_selector(f"{S} .gsig-grid .gsig-row", timeout=30000)
    gone = _name(page, "NOT_A_GENE")
    until(page, "(s) => { const e = [...document.querySelectorAll(s + ' .gsig-name')].find((x) => x.textContent === 'NOT_A_GENE'); return !!e && e.disabled; }", S)
    assert "cannot be focused" in gone.get_attribute("aria-label")
