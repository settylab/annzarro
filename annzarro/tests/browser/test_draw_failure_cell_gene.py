"""A third panel type, the Cell-Gene Plot: when building or painting its figure throws, it ends "drawing" and says "Not drawn" with the reason
in its strip (the way it already did when Plotly itself threw), and the details are in the console (utils/draw-failure.js). The throw is made
from the page (the setter of `hidden` on its all-off line fails); nothing in the product is hooked for it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_single_gene import go  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import served, page, P, TP, GENES  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def test_a_cell_gene_plot_whose_paint_throws_says_not_drawn_with_the_reason_and_clears_when_it_draws(page, served):
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    go(page, served, [{"gene": GENES[5]}])
    page.evaluate("""() => {
        const own = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'hidden');
        window.__own = own;
        window.__throw = true;
        Object.defineProperty(HTMLElement.prototype, 'hidden', { configurable: true, get: own.get,
            set(v) { if (window.__throw && this.classList.contains('cgene-alloff')) throw new Error('paint failed for the test'); own.set.call(this, v); } });
    }""")
    page.evaluate("""(args) => { const [id, gene] = args; const p = window.PanelManager.getPanel(id); const c = p.getConfig();
        p.updateConfig({ ...c, sections: [...c.sections, { gene }] }); }""", [P, GENES[6]])
    until(page, "(s) => /Not drawn/.test(document.querySelector(s).closest('.tile').textContent)", TP)
    assert page.get_attribute(f"{TP} .cgene-panel", "data-state") == "failed"
    assert any("could not be drawn" in e for e in errors), "the details are in the console"
    page.evaluate("() => { window.__throw = false; }")
    page.evaluate("""(args) => { const [id, gene] = args; const p = window.PanelManager.getPanel(id); const c = p.getConfig();
        p.updateConfig({ ...c, sections: c.sections.concat([{ gene }]) }); }""", [P, GENES[7]])
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state !== 'failed'", TP)
