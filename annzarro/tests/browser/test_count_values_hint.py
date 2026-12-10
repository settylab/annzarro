"""The Count Plot's Values pop-over says where the numbers in the cells are chosen (0.9.1).

A heatmap and a 2D histogram print numbers through Labels in the plot's own controls; the Cell-Gene Plot has a Print values box in
its Values pop-over, so the Count Plot's Values has a help line with a link to Labels. The link closes the pop-over and focuses
Labels; the line stores nothing and is not there in a mode without cells.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser import test_cell_count_panel as cc
from annzarro.tests.browser.test_cell_count_popovers import obs  # noqa: F401

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
_count, _open, _drawn, _config = cc._count, cc._open, cc._drawn, cc._config

HINT = "[data-popover='color'] .ccnt-print-hint"


def open_values(page):
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color']")


@pytest.mark.parametrize("mode, config", [
    ("heatmap", dict(x=cc.CELL_TYPE, y=cc.CONDITION)),
    ("hist2d", dict(x=obs("depth"), y=obs("score"))),
])
def test_values_points_to_labels_in_a_mode_with_cells_and_the_link_focuses_it(page, served, mode, config):
    _open(page, served, {CC: _count(mode=mode, **config)})
    _drawn(page, mode)
    open_values(page)
    page.wait_for_selector(HINT, state="visible")
    assert page.inner_text(HINT) == "Numbers in the cells: Labels, in the plot's controls."
    before = _config(page)
    page.click(f"{HINT} .ccnt-print-hint__link")
    page.wait_for_selector("[data-popover='color']", state="detached")
    page.wait_for_function("(s) => document.activeElement === document.querySelector(s + ' .ccnt-labels')", arg=S)
    assert _config(page) == before, "the hint stores nothing"


def test_values_has_no_hint_in_a_mode_without_cells(page, served):
    _open(page, served, {CC: _count(mode="density2d", x=obs("depth"), y=obs("score"), split=cc.CONDITION)})
    _drawn(page, "density2d")
    open_values(page)
    assert page.query_selector(HINT) is not None and not page.is_visible(HINT)
