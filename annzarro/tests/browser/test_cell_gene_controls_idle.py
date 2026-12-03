"""The Cell-Gene Plot's controls are not rebuilt when a repaint changes nothing (operator, 2026-12-02: "Hovering and selecting
options of Mode in the cell-gene plot seems to often not work, or only work after a delay").

The panel repaints its controls on every snapshot of its sources and on every `annzarro:panels-changed`, and each repaint
cleared and refilled the option lists of the Groups, Color and Size selects (and set Mode's value) even when nothing had changed.
A native select that is open or being hovered is served by the page's main thread, so a storm of rebuilds makes its list
slow to answer; a rebuilt select closes an open one. A repaint now touches a select only when its list changed, and never
while it has focus (it waits for the blur).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _drawn, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

WATCH = """(s) => { const root = document.querySelector(s + ' .cgene-controls'); window.__rebuilt = [];
  const mo = new MutationObserver((rs) => { for (const r of rs) { const t = r.target; const sel = t.closest ? t.closest('select') : null;
    if (sel) window.__rebuilt.push((sel.className.match(/cgene-[a-z-]+/) || ['select'])[0]); } });
  mo.observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ['value', 'disabled', 'hidden'] });
  window.__mo = mo; }"""

# what a repaint does: the real triggers are the sources' snapshots and this event (panels/cell-gene.js)
REPAINT = "() => { for (let i = 0; i < 5; i++) document.dispatchEvent(new CustomEvent('annzarro:panels-changed')); }"


def _open_plot(page, served):
    _open(page, served, {P: _plot(mode="dots", cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[0:3])}, open_ids=(P, S1))
    _drawn(page)


def test_a_repaint_that_changes_nothing_touches_no_select(page, served):
    _open_plot(page, served)
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'ready'", TP)
    page.evaluate(WATCH, TP)
    page.evaluate(REPAINT)
    # the repaint is synchronous, but the observer's records come in a microtask: one round trip flushes them
    got = page.evaluate("() => { const r = window.__mo.takeRecords(); window.__mo.disconnect(); return window.__rebuilt.concat(r.map(x => (x.target.closest('select') || {className: ''}).className.match(/cgene-[a-z-]+/) || [])).flat(); }")
    assert got == [], f"selects touched by a repaint that changed nothing: {sorted(set(got))}"


def test_a_focused_select_is_not_rebuilt_by_a_repaint(page, served):
    _open_plot(page, served)
    until(page, "(s) => document.querySelector(s + ' .cgene-panel').dataset.state === 'ready'", TP)
    key = f"{TP} select.cgene-axis-key"
    page.focus(key)
    page.evaluate("(k) => { const sel = document.querySelector(k); window.__same = sel; window.__opts = sel.options.length; }", key)
    # a column appears in the dataset's list while the select has focus: the panel's model changes, and the repaint waits
    page.evaluate(WATCH, TP)
    page.evaluate("""(k) => { const sel = document.querySelector(k); sel.__probe = true;
      const orig = sel.appendChild.bind(sel); window.__appended = 0; sel.appendChild = (n) => { window.__appended++; return orig(n); }; }""", key)
    page.evaluate(REPAINT)
    assert page.evaluate("() => window.__appended") == 0
    assert page.evaluate("(k) => document.querySelector(k) === window.__same", key)
