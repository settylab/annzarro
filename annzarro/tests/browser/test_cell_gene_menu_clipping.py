"""Add genes ▾ is a menu nothing clips (0.8.2, operator screenshot at 8619d6f7).

A new Cell-Gene Plot with groups chosen and no genes has a short plot area. The toolbar's Add genes menu was absolutely
positioned inside the panel's scrolling controls, so it was cut off at the controls' bottom edge. Every menu item must be
at its centre the element the user would hit, inside the viewport, and not clipped by any ancestor; the onboarding's own
Add genes button opens the same menu; and so does every other dropdown button of the toolbar.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    served, page, _open, _plot, _sig, _config, P, TP, S1, GENES)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

# the menu a button opens: its items, and for each whether the user could hit it
REACH = """(sel) => {
  const surface = document.querySelector(sel);
  if (!surface || surface.hidden) return { open: false };
  const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
  // a menu: every item; a dialog scrolls its own body, so its surface as a whole is what must be reachable
  const items = surface.getAttribute('role') === 'menu' ? [...surface.querySelectorAll('[role^="menuitem"]')] : [surface];
  const clippedBy = (node) => {
    const r = node.getBoundingClientRect();
    for (let a = node.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.position === 'fixed' || a.classList.contains('az-popover-body')) break;   // a pop-over's own body scrolls by design
      if (/(hidden|auto|scroll|clip)/.test(cs.overflowX + cs.overflowY)) {
        const b = a.getBoundingClientRect();
        if (r.left < b.left - 1 || r.right > b.right + 1 || r.top < b.top - 1 || r.bottom > b.bottom + 1) return a.className || a.tagName;
      }
    }
    return null;
  };
  return { open: true, items: items.map((it) => {
    const r = it.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    const hit = document.elementFromPoint(x, y);
    return { text: it.textContent.trim(), tag: it.tagName + '.' + it.className + '|' + (it.getAttribute('aria-label') || it.type || ''), inViewport: r.width > 0 && r.left >= 0 && r.top >= 0 && r.right <= vw && r.bottom <= vh,
             hit: !!hit && (hit === it || it.contains(hit)),
             // a menu item must be what is hit; a control of a dialog may sit under its own slider overlay, but never under what is outside
             reached: !!hit && (hit === it || it.contains(hit) || (!it.matches('[role^="menuitem"]') && surface.contains(hit))), clippedBy: clippedBy(it) };
  }) };
}"""
ADD_MENU = '.cgene-add-menu, [data-popover="add-genes"]'


def _plot_no_genes(page, served, width):
    page.set_viewport_size({"width": width, "height": 900})
    _open(page, served, {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[]),
                         S1: _sig(S1, "Markers", GENES[:4]), "gene-signature-S2": _sig("gene-signature-S2", "Gene Signature 2", GENES[4:7])},
          open_ids=(P,))


def _assert_reachable(page, sel, minimum):
    until(page, "(sel) => { const s = document.querySelector(sel); return !!s && !s.hidden && s.getBoundingClientRect().height > 0; }", sel)
    got = page.evaluate(REACH, sel)
    assert got["open"] and len(got["items"]) >= minimum, got
    for it in got["items"]:
        assert it["inViewport"] and it["reached"] and not it["clippedBy"], (it, got)


@pytest.mark.parametrize("width", [1400, 520])
def test_add_genes_menu_items_are_all_reachable_and_one_takes_effect(page, served, width):
    _plot_no_genes(page, served, width)
    page.click(f"{TP} .cgene-add")
    _assert_reachable(page, ADD_MENU, 2)
    page.locator(f"{ADD_MENU} [role='menuitem']", has_text="Markers").click()
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().sections.length === 1", P)


@pytest.mark.parametrize("width", [1400, 520])
def test_the_onboardings_add_genes_opens_the_same_reachable_menu(page, served, width):
    _plot_no_genes(page, served, width)
    page.locator(f"{TP} .cgene-checklist li").nth(1).locator(".cgene-checklist__go").click()
    _assert_reachable(page, ADD_MENU, 2)
    page.keyboard.press("Escape")


@pytest.mark.parametrize("width", [1400, 520])
def test_every_toolbar_dropdown_button_opens_a_reachable_menu(page, served, width):
    _plot_no_genes(page, served, width)
    buttons = page.locator(f"{TP} .cgene-panel button[aria-haspopup]:visible")
    n = buttons.count()
    assert n >= 3, n
    for i in range(n):
        b = buttons.nth(i)
        b.scroll_into_view_if_needed()
        b.click()
        sel = page.evaluate("(el) => '#' + CSS.escape(el.getAttribute('aria-controls'))", b.element_handle())
        _assert_reachable(page, sel, 1)
        page.keyboard.press("Escape")
