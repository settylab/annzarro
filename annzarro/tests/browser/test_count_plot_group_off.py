"""A Count Plot on a grouping whose group is turned off (group-off-rev3-082.md 4): the group is not drawn or counted. No bar, no legend
entry, no heatmap row, and every share is over the cells left. The toggle is a display fact: nothing is asked of the server.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
BY_GROUPING = {"source": {"type": "cell-group", "key": GA}}
GROUPING_PANEL = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [cc.CELL_TYPE]}
OFF = {"name": "NK cell", "key": ["c:NK cell"], "off": True}
N = cc.N
NK = int((cc.DATA.obs["cell_type"] == "NK cell").sum())


def _open(page, served, count, entries=()):
    grouping = {**GROUPING_PANEL, **({"groupOverrides": list(entries)} if entries else {})}
    cc._open(page, served, {CC: count, GA: grouping}, open_ids=(CC, GA))


def _toggle(page, entries):
    """The groups turned off, as the grouping's menu writes them: an except list in `visible` (`entries` are in the 0.8.2 seed form)."""
    keys = [e["key"] for e in entries if e.get("off")]
    page.evaluate("([id, keys]) => window.PanelManager.getPanel(id).updateConfig({ visible: keys.length ? { mode: 'except', keys } : undefined })", [GA, keys])


def _strip(page):
    return page.evaluate("(s) => document.querySelector(s + ' .plot-status') ? document.querySelector(s + ' .plot-status').textContent : ''", S) + page.evaluate(
        "(s) => [...document.querySelectorAll(s + ' [title]')].map((e) => e.getAttribute('title')).join(' ')", S)


def test_a_bar_plot_has_no_bar_for_a_group_that_is_off_and_every_share_is_over_the_cells_left(page, served):
    count = cc._count(mode="bar", x=BY_GROUPING, value={"kind": "share", "of": "all"})
    _open(page, served, count)
    cc._drawn(page, "bar")
    before = cc._bars(page)
    assert ("NK cell", None) in before or any(k[0] == "NK cell" for k in before), before
    asked = len(cc._requests(page))
    _toggle(page, [OFF])
    cc._drawn(page, "bar", "true")
    until(page, "([s]) => !((document.querySelector(s + ' .ccnt-plot').layout.xaxis.ticktext || []).includes('NK cell'))", [S], timeout=30)
    bars = cc._bars(page)
    assert not any(k[0] == "NK cell" for k in bars), bars
    counts = cc.DATA.obs["cell_type"].value_counts()
    left = N - NK
    assert abs(bars[("B cell", None)] - int(counts["B cell"]) / left) < 1e-12, "B cell is 500 of the 1,000 cells left"
    assert abs(sum(v for v in bars.values()) - 1) < 1e-12, "the drawn bars sum to 1 again"
    waits.expect_stays(lambda: len(cc._requests(page)) == asked, "a toggle asks the server for nothing", page=page, seconds=0.8)
    text = _strip(page)
    assert f"{N - NK:,} of {N:,} cells shown" in text and "1 group of 'Grouping 1' turned off" in text, text
    # turned on: every number is back
    _toggle(page, [])
    until(page, "([s]) => (document.querySelector(s + ' .ccnt-plot').layout.xaxis.ticktext || []).includes('NK cell')", [S], timeout=30)
    back = cc._bars(page)
    assert abs(back[("B cell", None)] - int(counts["B cell"]) / N) < 1e-12 and abs(sum(back.values()) - 1) < 1e-12
    assert "turned off" not in _strip(page)


def test_a_heatmap_with_the_grouping_on_y_has_no_row_for_a_group_that_is_off(page, served):
    count = cc._count(mode="heatmap", x=cc.CONDITION, y=BY_GROUPING)
    _open(page, served, count, entries=[OFF])
    cc._drawn(page, "heatmap")
    ticks = page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').layout.yaxis.ticktext || []", S)
    assert ticks and "NK cell" not in ticks and "B cell" in ticks, ticks


def test_choose_levels_lists_a_group_that_is_off_under_its_heading_with_its_cells_and_it_is_not_tickable(page, served):
    count = cc._count(mode="bar", x=BY_GROUPING)
    _open(page, served, count, entries=[OFF])
    cc._drawn(page, "bar")
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .ccnt-levels__off-head", timeout=10000)
    pop = "[data-popover='levels']"
    assert page.inner_text(f"{pop} .ccnt-levels__off-head span") == "Turned off in 'Grouping 1'"
    row = page.locator(f"{pop} .ccnt-level--off")
    assert row.count() == 1 and "NK cell" in row.inner_text() and str(NK) in row.inner_text()
    assert row.locator("input[type=checkbox]").count() == 0, "not tickable"
    assert page.locator(f"{pop} .ccnt-levels__open").count() == 1
    # ticking another level never writes the group that is off into what the plot remembers
    page.click(f"{pop} .ccnt-level:first-child input[type=checkbox]")
    cc._drawn(page, "bar", "Array.isArray(c.x.unticked)")
    x = cc._config(page)["x"]
    assert "g:NK cell" not in "".join(x.get("unticked", []) + x.get("ticked", []))
