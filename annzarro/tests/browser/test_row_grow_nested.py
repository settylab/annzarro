"""A row that grows or shrinks shares the change over the stack inside it, by the stack's own proportions (0.9.1).

A row split side by side whose left half is a stack: dragging the row's height handle gives every child of the stack its share
of the change (a 50/50 stack stays 50/50, a 30/70 stack stays 30/70), however deep the stack sits; the panel beside the stack
takes the whole row.

Real pointer events on the app page. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_layout_normal_form import (  # noqa: F401  (fixtures and helpers)
    A, B, C, D, browser, drag_row_handle, drawn, make_page, open_link, scrolled, server, split, tile, tile_box)

ROW = "document.querySelector('.tile-container > .panel-wrapper')"


def height(page, pid):
    return tile_box(page, pid)["height"]


def row_height(page):
    return page.evaluate(f"() => {ROW}.getBoundingClientRect().height")


def drag_and_settle(page, dy, row_before):
    """Drag the row's handle by dy; returns the row's change once the row has taken it."""
    drag_row_handle(page, 0, dy)
    page.wait_for_function(f"([before, dy]) => Math.abs({ROW}.getBoundingClientRect().height - before - dy) <= 2", arg=[row_before, dy])
    scrolled(page)
    return row_height(page) - row_before


@pytest.mark.parametrize("dy", [200, -150])
@pytest.mark.parametrize("shares", [(50, 50), (30, 70)])
def test_a_stack_beside_a_panel_shares_the_rows_change_by_its_proportions(server, make_page, shares, dy):
    """Rows tall enough that no panel is held at its own minimum height: the shares are what decides."""
    stack = split("vertical", [tile(A), tile(B)], list(shares))
    page = open_link(server, make_page, [dict(split("horizontal", [tile(D), stack]), height=1600)], [A, B, D])
    drawn(page, (A, B, D))
    scrolled(page)
    a0, b0, d0, row0 = height(page, A), height(page, B), height(page, D), row_height(page)
    gain = drag_and_settle(page, dy, row0)
    a1, b1 = height(page, A), height(page, B)
    assert abs((a1 - a0) - gain * a0 / (a0 + b0)) <= 2, (a0, b0, a1, b1, gain)
    assert abs((b1 - b0) - gain * b0 / (a0 + b0)) <= 2, (a0, b0, a1, b1, gain)
    assert abs(a1 / (a1 + b1) - shares[0] / 100) <= 0.01, (a1, b1)
    assert abs(height(page, D) - (d0 + gain)) <= 2, "the panel beside takes the whole row"


def test_a_stack_in_a_split_in_a_stack_shares_too(server, make_page):
    """A panel above a side by side pair, beside a panel: the row's change goes to the stack's two children, 50/50."""
    inner = split("horizontal", [tile(C), tile(B)])
    stack = split("vertical", [tile(A), inner])
    page = open_link(server, make_page, [dict(split("horizontal", [tile(D), stack]), height=1600)], [A, B, C, D])
    drawn(page, (A, B, C, D))
    scrolled(page)
    a0, b0, row0 = height(page, A), height(page, B), row_height(page)
    gain = drag_and_settle(page, 200, row0)
    assert abs((height(page, A) - a0) - gain / 2) <= 2 and abs((height(page, B) - b0) - gain / 2) <= 2, (a0, b0, gain)
    assert abs(height(page, C) - height(page, B)) <= 1
