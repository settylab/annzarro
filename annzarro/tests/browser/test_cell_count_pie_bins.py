"""The pie's slices (design-pie-rings.md 12d, 12d-A): a pie's own default is 10 bins; slices thinner than a share of the pie (Plot Options,
Pie, Smallest slice, 0.5%) are drawn together, categories into other and bins with their thin neighbors where they are, never by count;
Most slices is an optional cap for categories; and the binning editor, Choose levels and the strip say what is drawn together, with a
swatch of each level's colour.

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


def test_a_number_on_slices_draws_ten_bins_and_no_other_and_typed_bins_are_all_drawn_with_smallest_slice_0(opened):
    page = opened
    _pie(page, x=obs("score"), sliceMin=0)
    got = _slices(page)
    assert got["n"] == 10 and not any(str(label).startswith("other") for label in got["labels"]), got
    _open_bins(page)
    assert page.get_attribute("[data-popover='binning'] .pbc-bins", "title") == "2 to 200. Every bin is a slice."
    page.fill("[data-popover='binning'] .pbc-bins", "40")
    page.press("[data-popover='binning'] .pbc-bins", "Enter")
    cc._drawn(page, "pie", "c.x.binning && c.x.binning.bins === 40")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').values.length === 40", S)
    assert not any(str(label).startswith("other") for label in _slices(page)["labels"])


def test_a_stored_link_with_forty_bins_draws_forty_slices_when_none_is_thin(opened):
    page = opened
    _pie(page, x=obs("score", binning={"method": "equal_width", "bins": 40}), sliceMin=0)
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').values.length === 40", S)


def test_thin_bins_are_drawn_together_in_place_and_the_list_says_so_with_swatches(opened):
    page = opened
    _pie(page, x=obs("score", binning={"method": "equal_width", "bins": 40}))
    got = _slices(page)
    assert got["n"] < 40 and not any(str(label).startswith("other") for label in got["labels"]), got
    n_cells = int(cc.DATA.obs["score"].notna().sum())
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').hovertext.some((t) => /bins/.test(t))", S)
    _open_bins(page)
    until(page, "() => /are drawn together with their thin neighbors/.test(document.querySelector(\"[data-popover='binning'] .pbc-notes\").textContent)")
    until(page, "() => document.querySelectorAll(\"[data-popover='binning'] .ccnt-bin-list .is-merged\").length > 0")
    assert page.locator("[data-popover='binning'] .ccnt-bin-list .ccnt-bin-list__run").count() >= 1, "a line names each drawn range"
    assert page.locator("[data-popover='binning'] .ccnt-bin-list .ccnt-level__other").first.inner_text() == "merged"
    # every row has a swatch, filled with the colour the plot draws it in
    swatches = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='binning'] .ccnt-bin-list li[data-id] .ccnt-swatch\")].map((e) => e.classList.contains('is-empty') ? '' : e.style.background)")
    assert len(swatches) == 40 and all(swatches), swatches
    assert sum(int(t.replace(",", "")) for t in page.evaluate("() => [...document.querySelectorAll(\"[data-popover='binning'] .ccnt-bin-list .cgrp-level__n\")].map((e) => e.textContent)")) == n_cells


def test_a_column_of_thirty_levels_says_what_goes_into_other_in_choose_levels_and_most_slices_takes_it_away_in_one_step(opened):
    page = opened
    levels = int(cc.DATA.obs["sample"].nunique())
    assert levels > 12
    _pie(page, x=obs("sample"), slicesMax=12)
    assert _slices(page)["n"] == 13, "the 12 largest and the grey other slice (the column has a level called 'other' of its own, so labels say nothing)"
    until(page, "(s) => !!document.querySelector(s + ' .plot-status .ps-tag')", S)
    tags = page.evaluate("(s) => [...document.querySelectorAll(s + ' .plot-status .ps-tag')].map((e) => e.textContent.trim())", S)
    assert f"Other: {levels - 12} levels" in tags, tags
    page.click(f"{S} [data-row='x'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .ccnt-levels__slices")
    assert page.inner_text("[data-popover='levels'] .ccnt-levels__slices").startswith(f"Levels under 0.5% of the pie go into other: {levels - 12} levels. The pie shows at most 12.")
    assert page.locator("[data-popover='levels'] .ccnt-level.is-collected").count() == levels - 12
    swatches = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='levels'] li[data-id] .ccnt-swatch\")].map((e) => e.classList.contains('is-empty') ? '' : e.style.background)")
    assert len(swatches) == levels and all(swatches), "a swatch on every row, the other slice's grey on the collected ones"
    # the link to Smallest slice opens Plot Options at that field and focuses it
    page.click("[data-popover='levels'] .ccnt-slices-link")
    page.wait_for_selector(f"{POP} [data-option='sliceMin']")
    until(page, "() => document.activeElement && document.activeElement.dataset.option === 'sliceMin'")
    assert page.is_visible(f"{POP} [data-option='sliceMin']"), "the section is open and the field in view"
    page.fill(f"{POP} [data-option='slicesMax']", str(levels))
    page.press(f"{POP} [data-option='slicesMax']", "Enter")
    cc._drawn(page, "pie", f"c.slicesMax === {levels}")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'pie' && d.meta !== 'az-legend').labels.length === " + str(levels), S)
    assert page.locator(f"{S} .plot-status .ps-tag", has_text="Other:").count() == 0
    page.click(f"{S} .ccnt-undo")
    cc._drawn(page, "pie", "c.slicesMax === 12")


def test_most_slices_is_greyed_for_bins_and_says_why_and_smallest_slice_acts(opened):
    page = opened
    _pie(page, x=obs("score"))
    page.click(f"{S} .ccnt-options-btn")
    page.wait_for_selector(POP)
    page.evaluate("() => { const d = document.querySelector(\"[data-popover='plot-options'] details[data-section='panel:pie']\"); if (!d.open) d.querySelector('summary').click(); }")
    assert page.is_disabled(f"{POP} [data-option='slicesMax']")
    assert page.get_attribute(f"{POP} [data-option='slicesMax']", "title") == "Bins are never collected by count."
    assert page.is_enabled(f"{POP} [data-option='sliceMin']")
