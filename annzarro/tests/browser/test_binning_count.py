"""The shared binning editor in a Cell Count Plot, in a real browser, against the real grid route (design-shared-binning-editor.md).

The store is the grouping fixture (tests/core/grouping_store.py): ``depth`` has 60% exact zeros, ``signed`` both signs,
``score`` is continuous.

1.  (step 5) The distribution with the edges, thresholds that move by the keyboard, one undo step.
2.  A zero-heavy input the user chooses gets the zero bin once, as one undoable step; a link, a reload and an undo never
    decide it again (A1).
3.  (step 4) A range typed on a plot keeps the cells outside it in the end bins, and a stored plot keeps leaving them out (A2).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import _captured_url  # noqa: E402

served = cc.served
page = cc.page

CC, S = cc.CC, cc.S
_count, _open, _drawn, _config = cc._count, cc._open, cc._drawn, cc._config


def obs(key, **extra):
    return {"source": {"type": "obs", "key": key}, **extra}


def _row(field):
    return f"{S} [data-row='{field}']"


def _choose(page, field, key):
    """Choose an obs column for an input, as a user does: the type, then the column."""
    page.select_option(f"{_row(field)} select.axis-type-select", "obs")
    page.select_option(f"{_row(field)} select.axis-key-select", key)


def _undo_label(page):
    return page.get_attribute(f"{S} .ccnt-undo", "aria-label")


# ------------------------------------------------------------------ 2. the zero bin of a new input

def test_a_zero_heavy_input_the_user_chooses_gets_the_zero_bin_once_as_one_undoable_step(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("score"))})
    _drawn(page, "histogram")
    _choose(page, "x", "depth")
    _drawn(page, "histogram", "c.x.source.key === 'depth' && c.x.binning && c.x.binning.zero_bin === true")
    assert _config(page)["x"]["binning"] == {"method": "equal_width", "zero_bin": True}
    assert _undo_label(page) == "Undo: zero as its own bin of depth"
    # one step: Undo takes the zero bin away and the column stays; it is not put back on by the redraw
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "histogram", "c.x.source.key === 'depth' && !c.x.binning")
    waits.expect_stays(lambda: "binning" not in _config(page)["x"], "an undone zero bin is not decided again", page=page)
    assert _undo_label(page) != "Undo: zero as its own bin of depth"


def test_unticking_the_zero_bin_and_reloading_keeps_it_off(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("score"))})
    _drawn(page, "histogram")
    _choose(page, "x", "depth")
    _drawn(page, "histogram", "c.x.binning && c.x.binning.zero_bin === true")
    page.click(f"{_row('x')} .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .pbc-zero")
    page.uncheck("[data-popover='binning'] .pbc-zero")
    _drawn(page, "histogram", "!c.x.binning")
    page.keyboard.press("Escape")
    link = _captured_url(page, served)
    page.goto("about:blank")
    page.goto(link)
    page.wait_for_selector(f"{S} .ccnt-panel[data-state]", timeout=30000)
    _drawn(page, "histogram", "c.x.source.key === 'depth'")
    waits.expect_stays(lambda: "binning" not in _config(page)["x"], "a reload does not decide the zero bin", page=page)


def test_a_link_with_the_same_input_and_no_binning_opens_with_no_zero_bin_and_a_signed_input_offers_none(page, served):
    _open(page, served, {CC: _count(mode="histogram", x=obs("depth"))})
    _drawn(page, "histogram", "c.x.source.key === 'depth'")
    waits.expect_stays(lambda: "binning" not in _config(page)["x"], "a link's input is the link's", page=page)
    _choose(page, "x", "signed")
    _drawn(page, "histogram", "c.x.source.key === 'signed'")
    page.click(f"{_row('x')} .ccnt-bins")
    page.wait_for_selector("[data-popover='binning'] .pbc")
    assert page.locator("[data-popover='binning'] .pbc-zero").count() == 0, "a negative value: no zero bin to offer"
    assert "binning" not in _config(page)["x"]
