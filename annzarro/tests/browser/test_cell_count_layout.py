"""Layout of the Count Plot's controls in WebKit (Safari) and Chromium: the link of a row sits next to its selects.

A key select with one very long option is sized by the widest option up to its max-width (13rem). WebKit sized the group around it
from the unclamped width, so "Choose levels" (and the arrangement buttons after it) sat up to 70 px to the right of the last select.
Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402

served = cc.served
S = cc.S

LONG = "a_very_long_column_name_" + "x" * 80
GAPS = """(s) => [...document.querySelectorAll(s + ' .ccnt-row[data-row]')].filter(r => r.getClientRects().length).map(r => {
    const sels = [...r.querySelectorAll('.axis-selector > select')].filter(e => e.getClientRects().length);
    const extra = r.querySelector('.ccnt-row__extra');
    return [r.dataset.row, Math.round(extra.getBoundingClientRect().left - sels[sels.length - 1].getBoundingClientRect().right)]; })"""


@pytest.fixture(params=["chromium", "webkit"])
def page(served, request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        try:
            yield browser.new_page(viewport={"width": 1500, "height": 1100})
        finally:
            browser.close()


def test_the_choose_levels_link_sits_next_to_the_last_select(page, served):
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    cc._drawn(page, "bar")
    page.evaluate("([s, name]) => { for (const k of document.querySelectorAll(s + ' .axis-key-select')) k.appendChild(new Option(name, 'long')); }",
                  [S, LONG])
    gaps = dict(page.evaluate(GAPS, S))
    assert set(gaps) >= {"x", "split"}, gaps
    for row, gap in gaps.items():
        assert 0 <= gap <= 12, f"{row}: the link is {gap} px from its select ({page.context.browser.browser_type.name})"
