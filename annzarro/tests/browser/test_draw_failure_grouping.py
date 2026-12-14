"""The Cell Grouping, which shares the consumer of group sources, also ends "computing" when its paint throws: the status says the grouping
could not be drawn and the console has the details. The throw is made from the page (the setter of `hidden` on the grouping's empty-state
element fails); nothing in the product is hooked for it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_binning_control import A, GA, _binned, _open_binned, _ready, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def test_a_grouping_whose_paint_throws_says_so_and_clears_when_it_paints(page, served):
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    _open_binned(page, served, [_binned("score", method="equal_width")], expand=False)
    _ready(page)
    page.evaluate("""(id) => {
        const own = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'hidden');
        window.__hidden = own;
        Object.defineProperty(HTMLElement.prototype, 'hidden', { configurable: true, get: own.get,
            set(v) { if (this.classList.contains('cgrp-empty') && window.__throwHidden) throw new Error('paint failed for the test'); own.set.call(this, v); } });
        window.__throwHidden = true;
        const p = window.PanelManager.getPanel(id);
        p.setConfig({ ...p.getConfig() });
    }""", GA)
    until(page, "(s) => /could not be drawn/.test((document.querySelector(s + ' .cgrp-status') || {}).textContent || '')", A)
    assert "The grouping could not be drawn: paint failed for the test." in page.inner_text(f"{A} .cgrp-status")
    assert page.get_attribute(f"{A} .cgrp-status", "data-state") == "failed"
    assert any("could not be drawn" in e for e in errors)
    page.evaluate("(id) => { window.__throwHidden = false; const p = window.PanelManager.getPanel(id); p.setConfig({ ...p.getConfig(), title: 'again' }); }", GA)
    until(page, "(s) => !/could not be drawn/.test((document.querySelector(s + ' .cgrp-status') || {}).textContent || '')", A)
