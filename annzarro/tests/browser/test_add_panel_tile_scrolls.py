"""The "Add New Panel" tile takes the height the layout gives it and scrolls inside (0.8.0, operator: "does not need to have
a minimum size to show all panels and can instead be scrollable. Otherwise the minimum size can grow indefinitely and it is
disruptive to the layout when spawned").

Splitting a tile spawns the tile in the new pane. Its height is the pane's, its content scrolls, and the row (and the tile it
was split from) keep their height. Split side by side that is a pane; split top and bottom, on a panel as wide as the page that
has a row below it, it is a row of its own (0.9.0: a stack with nothing beside it is rows).
"""
import urllib.parse

import pytest

from annzarro.tests.browser.test_nested_split_links import (  # noqa: E402,F401
    _choose, _open, browser, server)

CHOOSERS = {"horizontal": ".split-pane > .tile-selector:not([data-is-bottom-selector='true'])",
            "vertical": ".tile-container > .panel-wrapper > .tile-selector"}
GEOMETRY = """() => { const r = (e) => e.getBoundingClientRect();
  const row = document.querySelector('.tile-container > .panel-wrapper');
  const pane = document.querySelector("CHOOSER");
  const tile = document.querySelector('.tile[data-tile-id]');
  const box = pane.querySelector('.tile-selection-container');
  return {row: r(row).height, tile: r(tile).height, chooser: r(pane).height, pane: r(pane.parentElement).height,
          scrolls: box.scrollHeight > box.clientHeight + 1, overflow: getComputedStyle(box).overflowY,
          heading: r(pane.querySelector('.tile-selection-header')).bottom <= r(pane).bottom, entries: pane.querySelectorAll('.panel-type-option').length}; }"""


# a layout change made as a view transition holds the pointer until it ends (the page is not hit-testable meanwhile, and the
# transition names are on the panels): raw mouse steps wait for it to end, on that real condition
TRANSITION_OVER = "() => !document.querySelector('[style*=\"view-transition-name\"]')"

@pytest.mark.parametrize("direction", ["horizontal", "vertical"])
@pytest.mark.parametrize("viewport", [{"width": 1400, "height": 1000}, {"width": 1400, "height": 520}])
def test_a_spawned_add_panel_tile_has_the_pane_height_and_scrolls(server, browser, direction, viewport):
    server, store = server
    ctx = browser.new_context(viewport=viewport)
    try:
        page = ctx.new_page()
        _open(page, f"{server}/?dataset_path={urllib.parse.quote(store, safe='/')}")
        page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=30000)
        tile = _choose(page, ".tile-selector", "cell-plot")
        if direction == "vertical":
            # a stack of a panel with nothing beside it is a row below it: that needs a row below (on the last row the chooser at
            # the bottom of the page is the place), so a second panel comes first
            _choose(page, ".tile-container > .tile-selector", "cell-plot")
        before = page.evaluate(GEOMETRY.replace("const pane = document.querySelector(\"CHOOSER\")", "const pane = document.querySelector('.tile-container .tile')")
                               .replace("pane.querySelector('.tile-selection-header')", "pane").replace("box = pane.querySelector('.tile-selection-container')", "box = pane"))
        page.locator(f".tile[data-tile-id='{tile}'] .tile-split-{direction[0]}").first.click()
        chooser = CHOOSERS[direction]
        page.wait_for_selector(chooser, state="visible")
        if direction == "vertical":
            # a row of its own opens at the page's row height, which this page may give room for every entry; the row is dragged to
            # the least height (its handle, as a user does) so that the tile is what the layout gives it and the entries overflow
            handle = page.locator(".tile-container > .split-handle[data-panel-handle='true']").nth(1)
            page.wait_for_function(TRANSITION_OVER)
            handle.scroll_into_view_if_needed()
            at = handle.bounding_box()
            room = page.evaluate("() => document.querySelectorAll('.tile-container > .panel-wrapper')[1].getBoundingClientRect().height")
            x, y = at["x"] + at["width"] / 2, at["y"] + at["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x, y - (room - 360), steps=6)
            page.mouse.up()
            page.wait_for_function("() => document.querySelectorAll('.tile-container > .panel-wrapper')[1].getBoundingClientRect().height <= 365")
        got = page.evaluate(GEOMETRY.replace("CHOOSER", chooser))
        assert got["entries"] > 3
        assert abs(got["chooser"] - got["pane"]) <= 1, f"the tile is as tall as its pane, not as its content: {got}"
        if viewport["height"] >= 1000:     # room for it: the layout does not move (a short row may grow by the tile's bounded minimum)
            assert abs(got["row"] - before["row"]) <= 1, f"spawning the tile resized the row: {before['row']} -> {got['row']}"
        else:
            assert got["row"] - before["row"] <= 200, f"the minimum of the tile is bounded: {before['row']} -> {got['row']}"
            assert got["chooser"] >= 170, got
        assert got["scrolls"] and got["overflow"] in ("auto", "scroll"), got
        assert got["heading"], f"the heading is in view: {got}"
    finally:
        ctx.close()
