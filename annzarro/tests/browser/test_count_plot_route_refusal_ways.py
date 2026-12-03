"""A Count Plot axis the ROUTE refuses after reading its column (T-CAP, aggregation-unify-080.md 14.8): a whole-number column read by its
values has as many levels as it has values, which the page cannot know before the read. The notice offers the ways out that draw, in the
design's words: Bin it (a number) and Choose levels, each one ordinary edit or a control opened in place; never Try anyway.

The store is the grouping fixture: ``batch`` has 12 distinct whole numbers. The server's categorical limit is 8.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_cell_count_states import (  # noqa: E402,F401
    CC, S, _config, _count, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

BY_VALUES = {"source": {"type": "obs", "key": "batch"}, "binning": {"method": "categories"}}


@pytest.fixture
def served_8(tmp_path_factory):
    from annzarro.tests.browser import test_focus_outside_subset as focus
    from annzarro.tests.browser.test_names_dataset_scope import _serve
    original = focus._make_store
    focus._make_store = cc._make_store
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  grid_categorical_levels: 8\n")
    finally:
        focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


def _refused(page):
    until(page, "(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'refused'", S, timeout=60)
    until(page, "(s) => /12/.test(document.querySelector(s).innerText) && /8/.test(document.querySelector(s).innerText)", S, timeout=30)


def _buttons(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .score-notice .ps-action')].map((b) => b.textContent.trim())", S)


def test_a_route_refusal_of_a_number_read_by_its_values_offers_bin_it(page, served_8):
    cc._open(page, served_8, {CC: _count(mode="bar", x=BY_VALUES)})
    _refused(page)
    labels = _buttons(page)
    # a number read by its values is binned; it has no levels chooser, so Choose levels is not offered for it
    assert "Bin it" in labels and "Choose levels" not in labels, labels
    assert len(labels) <= 3 and "Try anyway" not in labels, labels


def test_bin_it_draws_and_is_one_undo_step(page, served_8):
    cc._open(page, served_8, {CC: _count(mode="bar", x=BY_VALUES)})
    _refused(page)
    page.click(f"{S} .score-notice .ps-action:has-text('Bin it')")
    until(page, "(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'ready'", S, timeout=60)
    assert "binning" not in _config(page)["x"] or _config(page)["x"]["binning"].get("method") != "categories"


NAMES = {"source": {"type": "obs", "key": "_index"}}


def test_a_route_refusal_of_a_text_column_offers_choose_levels_and_opens_the_chooser(page, served_8):
    # the 1,200 cell names: the page does not count them, the route does, once it has read them
    cc._open(page, served_8, {CC: _count(mode="bar", x=NAMES)})
    until(page, "(s) => document.querySelector(s + ' .ccnt-panel').dataset.state === 'refused'", S, timeout=60)
    until(page, "(s) => /1,200/.test(document.querySelector(s).innerText)", S, timeout=30)
    labels = _buttons(page)
    assert "Choose levels" in labels and "Bin it" not in labels and len(labels) <= 3, labels
    page.click(f"{S} .score-notice .ps-action:has-text('Choose levels')")
    until(page, "() => document.querySelectorAll('[data-popover=levels] .ccnt-level').length > 0", timeout=60)
    assert page.is_visible("[data-popover='levels'] .ccnt-levels")
