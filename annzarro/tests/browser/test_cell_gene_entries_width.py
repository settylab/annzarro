"""The Cell-Gene entry list shrinks with the window until its contents cannot (design 0.9.1; operator, 2026-12-09: "the rows stay too wide
when the window shrinks horizontally, so a sideways scrollbar appears").

A section, a split section, a run of chips and the signature line are drawn; the window is narrowed from wide to narrow in small steps and at
every step nothing of the list, its panel or its tile is wider than the box that holds it (scrollWidth <= clientWidth), light and dark. The
narrowest window tested is the app's documented minimum for a side-by-side tile.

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
    served, page, TP, S1, GENES)

ENTRIES = [{"source": S1, "rows": "genes"}, {"source": S1, "rows": "both"}, {"gene": GENES[5]}, {"gene": GENES[6]}, {"gene": GENES[7]},
           {"source": S1, "rows": "set"}]
# what of the entry list reaches past the box that holds it: the list itself, then every box inside it
OVERFLOW = """(s) => {
  const list = document.querySelector(s + ' .cgene-entries');
  const room = list.parentElement.getBoundingClientRect().right;
  const out = [];
  if (list.scrollWidth > list.clientWidth + 1) out.push('list scrolls ' + list.scrollWidth + '>' + list.clientWidth);
  for (const e of list.querySelectorAll('*')) {
    const r = e.getBoundingClientRect();
    if (r.width && r.right > room + 1 && getComputedStyle(e).display !== 'none') out.push(((e.getAttribute('class') || '').split(' ')[0] || e.tagName) + ' +' + Math.round(r.right - room));
  }
  return out.slice(0, 8);
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_entry_list_never_overflows_sideways_while_the_window_shrinks(page, served, theme):
    go(page, served, ENTRIES)
    page.evaluate("(t) => document.documentElement.setAttribute('data-theme', t)", theme)
    for width in range(1500, 399, -50):      # 400 px: the narrowest window of a side-by-side tile
        page.set_viewport_size({"width": width, "height": 1000})
        page.wait_for_function("(s) => { const e = document.querySelector(s); return !!e && e.clientWidth > 0; }", arg=f"{TP} .cgene-entries")
        wide = page.evaluate(OVERFLOW, TP)
        assert wide == [], (theme, width, wide)
    assert page.evaluate("(s) => document.querySelector(s + ' .az-seg__btn').offsetWidth > 0", TP), "the toggle is still there at the narrowest"
    assert page.locator(f"{TP} .cgene-chip").count() == 3


def test_the_one_row_half_truncates_and_keeps_its_full_text_on_hover(page, served):
    go(page, served, [{"source": S1, "rows": "both"}])
    page.set_viewport_size({"width": 500, "height": 1000})
    page.wait_for_function("(s) => { const e = document.querySelector(s); return !!e && e.clientWidth > 0; }", arg=f"{TP} .cgene-entries")
    half = f"{TP} .cgene-half[data-rows='set'] .cgene-half__text"
    full = page.evaluate("(s) => document.querySelector(s).textContent", half)
    assert len(full) > 40, "the rule is a long sentence"
    assert page.get_attribute(half, "title") == full, "the whole text is the hover"
    assert page.evaluate("(s) => getComputedStyle(document.querySelector(s)).textOverflow", half) == "ellipsis"
    assert page.evaluate(OVERFLOW, TP) == []
