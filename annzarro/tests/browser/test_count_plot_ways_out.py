"""T-CAP (aggregation-unify-080.md 14.8): a Cell Count Plot refused for a size cap offers ways out, each one an
ordinary undoable edit that draws; never an automatic change, never Try anyway, and no seconds in the sentence.

The store is the grouping fixture: cell_type (6 levels), sample (30), many (2,001), depth and score numeric. A 2D
histogram's Color by takes up to 8 levels, so `sample` is refused with its count and the limit.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_count_states import (  # noqa: E402,F401
    CC, NOTICE, S, _config, _count, _drawn, _grid_requests, _open, _route_refused, _state, _undo_label, obs, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

SPLIT_TEXT = "sample has 30 levels. More than 8 can't be drawn; choose a subset."
WAYS = ["Remove Color by", "Choose another"]


def _over_split(page, served):
    # Color by of a 2D histogram is optional for a column (it is left out with a tag), but its most frequent level is what the plot draws:
    # a required input over its cap is refused, with the one sentence
    _open(page, served, {CC: _count(mode="hist2d", x=obs("depth"), y=obs("score"), value={"kind": "top_level", "factor": obs("sample")})})
    assert _route_refused(page, SPLIT_TEXT) == WAYS      # the most frequent level's factor has no chooser: Remove Color by, then the generic one


def test_the_notice_names_the_count_and_the_limit_and_offers_the_ways_that_draw(page, served):
    _over_split(page, served)
    text = page.inner_text(NOTICE)
    assert "30" in text and "8" in text and "second" not in text and "minute" not in text
    assert page.locator(f"{NOTICE} button:has-text('Try anyway')").count() == 0
    assert len(page.locator(f"{NOTICE} button").all()) <= 3


def test_fewer_bins_sets_the_bins_to_the_cap_in_one_step(page, served):
    _open(page, served, {CC: _count(mode="hist2d", x=obs("depth", binning={"method": "equal_width", "bins": 600}), y=obs("score"))})
    until(page, "(s) => { const b = document.querySelector(s + ' .ccnt-state'); return b && !b.hidden; }", S)
    assert _state(page)["text"] == "depth × score is 600 × 100; 2D histogram shows up to 512 × 512."
    assert _state(page)["actions"][0] == "Fewer bins"
    page.click(f"{S} .ccnt-state-box button:has-text('Fewer bins')")
    _drawn(page, "hist2d", "c.x.binning && c.x.binning.bins === 512")
    assert _undo_label(page) == "Undo: bins set to x 512"
    assert page.inner_text(f"{S} .ccnt-view-note") == "Bins set to X 512."
    page.click(f"{S} .ccnt-undo")
    assert _config(page)["x"]["binning"]["bins"] == 600


SPLIT_OVER = "sample has 30 levels. More than 8 can't be drawn; choose a subset."


def _split_over(page, served):
    _open(page, served, {CC: _count(mode="hist2d", x=obs("depth"), y=obs("score"), split=obs("sample"))})
    return _route_refused(page, SPLIT_OVER)


def test_a_split_over_its_cap_waits_with_its_sentence_and_its_ways(page, served):
    labels = _split_over(page, served)
    assert labels[:4] == ["Choose levels", "Remove Color by", "Split by another column ▾", "Switch to Bar"], labels
    assert "Try anyway" not in labels and "Retry" not in labels
    until(page, "(s) => document.querySelector(s + ' [data-input=split] .ccnt-choose').textContent.trim() === '⚠ Choose levels ▾'", S)


def test_removing_a_split_over_its_cap_is_one_undo_step_and_draws(page, served):
    _split_over(page, served)
    page.click(f"{NOTICE} button:has-text('Remove Color by')")
    _drawn(page, "hist2d", "!c.split")
    assert _undo_label(page) == "Undo: no Color by"
    page.click(f"{S} .ccnt-undo")
    _route_refused(page, SPLIT_OVER)
    assert _config(page)["split"] == obs("sample")


def test_ticking_a_subset_of_a_split_over_its_cap_draws_with_only_those_levels(page, served):
    _split_over(page, served)
    page.click(f"{NOTICE} button:has-text('Choose levels')")
    until(page, "() => document.querySelectorAll('[data-popover=levels] .ccnt-level').length === 30", timeout=60)
    ids = page.evaluate("() => [...document.querySelectorAll('[data-popover=levels] .ccnt-level')].slice(0, 3).map((l) => l.dataset.id)")
    for one in ids:
        page.check(f"[data-popover='levels'] .ccnt-level[data-id='{one}'] input[type=checkbox]")
    _drawn(page, "hist2d", "c.split.ticked && c.split.ticked.length === 3")
    assert sorted(_grid_requests(page)[-1]["partitionings"][2]["levels"]) == sorted(ids)
