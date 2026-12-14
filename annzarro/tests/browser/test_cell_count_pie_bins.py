"""The pie's slices (design-pie-rings.md 12d): bins of a number are never collected into other and a pie's own default is 10 bins;
categories keep a limit that is a setting (Plot Options, Pie, Most slices), and the binning editor, Choose levels and the strip say what
goes into other before the grey slice is anywhere.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served, page = cc.served, cc.page
CC, S = cc.CC, cc.S
POP = "[data-popover='plot-options']"
PIE = "(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend'); return { n: t.values.length, labels: Array.from(t.labels) }; }"


def obs(key, **extra):
    return {"source": {"type": "obs", "key": key}, **extra}


def _pie(page, **config):
    cc._open(page, page._served, {CC: cc._count(mode="pie", **config)})
    cc._drawn(page, "pie")


@pytest.fixture
def opened(page, served):
    page._served = served
    return page


def _slices(page):
    return page.evaluate(PIE, S)


def _open_bins(page):
    page.click(f"{S} [data-row='x'] .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .pbc")


def test_a_number_on_slices_draws_ten_bins_and_no_other_and_typed_bins_are_all_drawn(opened):
    page = opened
    _pie(page, x=obs("score"))
    got = _slices(page)
    assert got["n"] == 10 and not any(str(label).startswith("other") for label in got["labels"]), got
    _open_bins(page)
    assert page.get_attribute("[data-popover='binning'] .pbc-bins", "title") == "2 to 200. Every bin is a slice."
    page.fill("[data-popover='binning'] .pbc-bins", "40")
    page.press("[data-popover='binning'] .pbc-bins", "Enter")
    cc._drawn(page, "pie", "c.x.binning && c.x.binning.bins === 40")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').values.length === 40", S)
    assert not any(str(label).startswith("other") for label in _slices(page)["labels"])


def test_a_stored_link_with_forty_bins_draws_forty_slices(opened):
    page = opened
    _pie(page, x=obs("score", binning={"method": "equal_width", "bins": 40}))
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').values.length === 40", S)


def test_a_column_of_thirty_levels_says_it_in_choose_levels_and_most_slices_takes_the_other_slice_away_in_one_step(opened):
    page = opened
    _pie(page, x=cc.CELL_TYPE | {"source": {"type": "obs", "key": "sample"}})
    levels = int(cc.DATA.obs["sample"].nunique())
    assert levels > 12
    assert _slices(page)["n"] == 13, "the 12 largest and the grey other slice (the column has a level called 'other' of its own, so labels say nothing)"
    until(page, "(s) => !!document.querySelector(s + ' .plot-status .ps-tag')", S)
    tags = page.evaluate("(s) => [...document.querySelectorAll(s + ' .plot-status .ps-tag')].map((e) => e.textContent.trim())", S)
    assert f"Other: {levels - 12} levels" in tags, tags
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .ccnt-levels__slices")
    assert page.inner_text("[data-popover='levels'] .ccnt-levels__slices").startswith(f"The pie shows the 12 largest levels; {levels - 12} more go into other.")
    assert page.locator("[data-popover='levels'] .ccnt-level.is-collected").count() == levels - 12
    page.keyboard.press("Escape")
    page.click(f"{S} .ccnt-options-btn")
    page.wait_for_selector(POP)
    page.evaluate("() => { const d = document.querySelector(\"[data-popover='plot-options'] details[data-section='panel:pie']\"); if (!d.open) d.querySelector('summary').click(); }")
    page.fill(f"{POP} [data-option='slicesMax']", str(levels))
    page.press(f"{POP} [data-option='slicesMax']", "Enter")
    cc._drawn(page, "pie", f"c.slicesMax === {levels}")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').labels.length === " + str(levels), S)
    assert _slices(page)["n"] == levels
    assert page.locator(f"{S} .plot-status .ps-tag", has_text="Other:").count() == 0
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "c.slicesMax === undefined")


def test_most_slices_is_greyed_for_bins_and_says_why(opened):
    page = opened
    _pie(page, x=obs("score"))
    page.click(f"{S} .ccnt-options-btn")
    page.wait_for_selector(POP)
    page.evaluate("() => { const d = document.querySelector(\"[data-popover='plot-options'] details[data-section='panel:pie']\"); if (!d.open) d.querySelector('summary').click(); }")
    assert page.is_disabled(f"{POP} [data-option='slicesMax']")
    assert page.get_attribute(f"{POP} [data-option='slicesMax']", "title") == "Bins are all drawn."
