"""The layout is always in one normal form (0.9.0): rows of panels or side by side splits, splits of any number of panes.

* No split has one child, none sits in a split of its own direction, no row is a stacked split (a stack with nothing beside it
  is rows) and no chooser row is saved. Older links, panel sets and autosaves are put in that form when they load.
* The line under a row resizes that row and the line between two panes moves just those two: the line under the bottom panel
  resizes the bottom panel, however the pair was made.
* A new sibling takes an equal share, whichever panel was split.

Real pointer events on the app page. ANNZARRO_MOVE_BROWSER=webkit or firefox runs the file in that browser.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import pytest

from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_panel_move import (  # noqa: F401  (fixtures and helpers of the move tests)
    A, B, C, D, NEW, CHOOSER, MARK, KEPT, ROW_HEIGHT, ADDRESS, arrangement, at, box, browser, drag, drawn, h, history_calls,
    link, make_page, server, tile_box, v, wait_address)
from annzarro.tests.browser.waits import expect_stays

CELL = "cell-plot"
BOTTOM_OPTION = ".tile-container > .tile-selector .panel-type-option[data-type='cell-plot']"


def tile(pid, controls=False):
    return {"type": "tile", "id": pid, "controlsVisible": controls}


def split(direction, kids, shares=None):
    n = len(kids)
    return {"type": "split", "direction": direction, "children": list(kids),
            "panes": [{"percentage": (shares[i] if shares else 100 / n)} for i in range(n)]}


def cfg(pid):
    return {"id": pid, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": None, "color": {"type": "obs", "key": "cell_type", "column": ""}}


def view_of(rows, ids, version=1):
    layout = {"v": version, "hierarchy": rows + [{"type": "selector"}], "controlState": {i: False for i in ids},
              "panelConfigs": {i: cfg(i) for i in ids}}
    return {"v": version, "subset": None, "layout": layout}


def open_link(server, make_page, rows, ids, version=1, **options):
    return make_page(link(server, view_of(rows, ids, version)), ids=tuple(ids), **options)


ENTRY = """async () => { const m = await import('/static/js/utils/deeplink.js');
  const view = await m.decodeViewPayload(location.hash.replace(/^#view=/, ''));
  const strip = (n) => n.type === 'tile' ? n.id : n.type === 'selector' ? '-' : { d: n.direction[0], c: n.children.map(strip) };
  return [history.length, JSON.stringify(view.layout.hierarchy.map(strip))]; }"""


def entry(page):
    """How many history entries there are and what layout the address holds (a panel's own settings settling is not looked at)."""
    return page.evaluate(ENTRY)


def height_of(page, pid):
    return tile_box(page, pid)["height"]


STILL = """() => { const c = document.querySelector('.tile-container'); const w = window.__still || (window.__still = { at: null, n: 0 });
  const sig = c.scrollTop + '|' + [...document.querySelectorAll('.tile[data-tile-id]')].map(t => { const r = t.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].join(','); }).join(';');
  if (w.at === sig) w.n += 1; else { w.at = sig; w.n = 0; } return w.n >= 12; }"""


def scrolled(page):
    """A new panel scrolls itself into view smoothly and a closed panel's room is eased into: the page and every panel are still for a dozen frames."""
    page.evaluate("() => { delete window.__still; }")
    page.wait_for_function(STILL, polling="raf")


def drag_row_handle(page, index, dy):
    """Drag the height handle under row `index` by dy (a press, a move, a release)."""
    scrolled(page)
    handle = page.locator(".tile-container > .split-handle[data-panel-handle='true']").nth(index)
    handle.evaluate("(el) => el.scrollIntoView({ block: 'center' })")        # room to move on both sides: a pointer at the window's edge is clamped
    b = handle.bounding_box()
    x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + dy, steps=6)
    page.mouse.up()


def drag_split_handle(page, index, dx):
    scrolled(page)
    handle = page.locator(".tile-container .split-container > .split-handle").nth(index)
    handle.evaluate("(el) => el.scrollIntoView({ block: 'center' })")
    b = handle.bounding_box()
    x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=8)
    page.mouse.up()


def pane_widths(page):
    return page.evaluate("() => [...document.querySelectorAll('.tile-container .split-pane')].map(p => p.getBoundingClientRect().width)")


def rows(page):
    return page.evaluate("() => document.querySelectorAll('.tile-container > .panel-wrapper').length")


def wait_rows(page, n):
    page.wait_for_function("(n) => document.querySelectorAll('.tile-container > .panel-wrapper').length === n", arg=n)


def tile_ids(page):
    return page.evaluate("() => [...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId)")


def choose(page, chooser):
    """Pick a Cell Plot in a chooser; returns the new tile's id once it is drawn."""
    before = tile_ids(page)
    page.locator(f"{chooser} .panel-type-option[data-type='cell-plot']").first.click()
    page.wait_for_function("(n) => document.querySelectorAll('.tile[data-tile-id]').length > n", arg=len(before))
    new = [t for t in tile_ids(page) if t not in before][0]
    page.wait_for_selector(f".tile[data-tile-id='{new}'] .js-plotly-plot", timeout=30_000)
    return new


# ------------------------------------------------------------------------------------------------------ the operator's report

@pytest.mark.parametrize("how", ["split-then-choose", "bottom-chooser", "move-onto-the-bottom-edge"])
def test_the_line_under_the_bottom_panel_resizes_the_bottom_panel(server, make_page, how):
    """A pair of panels one above the other, built three ways, is two rows: the same page, the same lines."""
    if how == "move-onto-the-bottom-edge":
        page = open_link(server, make_page, [dict(split("horizontal", [tile(A), tile(B)]), height=500)], [A, B])
        drag(page, B, at(page, A, "bottom"), "beside:cell-plot-A:bottom")
        top, bottom = A, B
    else:
        page = open_link(server, make_page, [dict(tile(A), height=500)], [A])
        if how == "split-then-choose":
            page.locator(f".tile[data-tile-id='{A}'] .tile-split-v").click()      # the bottom chooser is the place below it
        page.locator(BOTTOM_OPTION).first.click()
        page.wait_for_function("() => document.querySelectorAll('.tile[data-tile-id] .js-plotly-plot').length >= 2")
        top, bottom = A, [t for t in tile_ids(page) if t != A][0]
    wait_rows(page, 2)
    drawn(page, (top, bottom))
    assert arrangement(page) == [top, bottom, CHOOSER]
    top_before, bottom_before = height_of(page, top), height_of(page, bottom)
    drag_row_handle(page, 1, 120)
    assert abs(height_of(page, bottom) - (bottom_before + 120)) <= 2, "the bottom panel took the drag"
    assert abs(height_of(page, top) - top_before) <= 1, "and only it"
    top_before, bottom_before = height_of(page, top), height_of(page, bottom)
    drag_row_handle(page, 0, 80)
    assert abs(height_of(page, top) - (top_before + 80)) <= 2
    assert abs(height_of(page, bottom) - bottom_before) <= 1


def test_an_old_link_with_a_stacked_row_opens_as_rows_and_behaves_the_same(server, make_page):
    """0.8.4 kept a stacked pair in one row with one height: dragging the line under the lower panel moved the upper one."""
    stacked = dict(split("vertical", [tile(A), tile(B, controls=True)]), height=1000)
    page = open_link(server, make_page, [stacked], [A, B])
    wait_rows(page, 2)
    assert arrangement(page) == [A, B, CHOOSER]
    top_before, bottom_before = height_of(page, A), height_of(page, B)
    drag_row_handle(page, 1, 120)
    assert abs(height_of(page, B) - (bottom_before + 120)) <= 2
    assert abs(height_of(page, A) - top_before) <= 1


# ------------------------------------------------------------------------------------------------------ close: rows

def test_closing_the_panel_beside_a_deep_stack_makes_rows_in_one_step(server, make_page):
    stack = split("vertical", [tile(A), split("vertical", [tile(B), tile(C)])])
    page = open_link(server, make_page, [dict(split("horizontal", [tile(D), stack]), height=1200)], [A, B, C, D])
    assert arrangement(page) == [h(D, v(A, B, C)), CHOOSER], "a stack in a stack is one stack"
    wait_address(page, [h(D, v(A, B, C)), CHOOSER])
    base = page.evaluate("() => history.length")
    page.evaluate(MARK)
    page.locator(f".tile[data-tile-id='{D}'] .tile-close").click()
    wait_rows(page, 3)
    drawn(page, (A, B, C))
    assert arrangement(page) == [A, B, C, CHOOSER]
    # the stack's 1200 px shared by its shares (50, 25, 25), each row at least 360
    heights = page.evaluate("() => [...document.querySelectorAll('.tile-container > .panel-wrapper')].map(w => w.getBoundingClientRect().height)")
    for got, want in zip(heights, (600, 360, 360)):
        assert abs(got - want) <= 2, heights
    wait_address(page, [A, B, C, CHOOSER])
    assert page.evaluate("() => history.length") == base + 1, "one close, one entry"
    page.go_back()
    wait_rows(page, 1)
    drawn(page, (A, B, C, D))
    assert arrangement(page) == [h(D, v(A, B, C)), CHOOSER]
    assert [row for row in page.evaluate(KEPT) if row[0] in (A, B, C)] == [[i, True, True] for i in (A, B, C)], "the kept plots were not drawn again"
    page.go_forward()
    wait_rows(page, 3)
    drawn(page, (A, B, C))
    # the line under the bottom row resizes the bottom panel only
    scrolled(page)
    c_before, a_before = height_of(page, C), height_of(page, A)
    drag_row_handle(page, 2, 100)
    assert abs(height_of(page, C) - (c_before + 100)) <= 2, "the bottom line resizes the bottom panel"
    assert abs(height_of(page, A) - a_before) <= 1


# ------------------------------------------------------------------------------------------------------ equal siblings

@pytest.mark.parametrize("which", ["always-the-first", "always-the-newest"])
def test_splitting_side_by_side_three_times_ends_in_four_equal_panes(server, make_page, which):
    page = open_link(server, make_page, [dict(tile(A), height=600)], [A])
    target = A
    for _ in range(3):
        page.locator(f".tile[data-tile-id='{target}'] .tile-split-h").click()
        new = choose(page, ".split-pane > .tile-selector:not([data-is-bottom-selector='true'])")
        if which == "always-the-newest":
            target = new
    assert page.evaluate("() => document.querySelectorAll('.tile-container .split-container').length") == 1
    assert page.evaluate("() => document.querySelectorAll('.tile-container .split-container > .split-handle').length") == 3
    widths = pane_widths(page)
    assert len(widths) == 4 and max(widths) - min(widths) <= 2, widths


def test_a_handle_moves_the_two_panes_it_separates_and_stops_at_the_minimum(server, make_page):
    page = open_link(server, make_page, [dict(split("horizontal", [tile(A), tile(B), tile(C)]), height=500)], [A, B, C], version=2)
    first, second, third = pane_widths(page)
    drag_split_handle(page, 0, 150)
    now = pane_widths(page)
    assert abs(now[2] - third) <= 1, "the third pane did not move"
    assert abs(now[0] - (first + 150)) <= 2 and abs(now[1] - (second - 150)) <= 2, (now, first, second)
    drag_split_handle(page, 0, page.evaluate("() => innerWidth") - 3 - pane_widths(page)[0] - 8)    # to the window's right edge
    stopped = pane_widths(page)
    assert abs(stopped[1] - 120) <= 2, "the pane the drag shrinks stops at 120 px"
    assert abs(stopped[2] - third) <= 1


# ------------------------------------------------------------------------------------------------------ old links, versions

def test_an_old_link_is_put_in_the_normal_form_without_a_history_entry(server, make_page):
    nested = split("horizontal", [tile(A), split("horizontal", [tile(B), tile(C)])])
    stacked = dict(split("vertical", [tile(D), tile(NEW)]), height=800)
    page = make_page("about:blank", ids=())
    errors = []
    page.on("console", lambda m: errors.append(m.text) if "did not land on the entry" in m.text else None)
    page.goto(link(server, view_of([dict(nested, height=500), stacked], [A, B, C, D, NEW])))
    drawn(page, (A, B, C, D, NEW))
    base = page.evaluate("() => history.length")
    assert arrangement(page) == [h(A, B, C), D, NEW, CHOOSER]
    wait_address(page, [h(A, B, C), D, NEW, CHOOSER])
    expect_stays(lambda: page.evaluate("() => history.length") == base,
                 "the address is rewritten in place: a push would come later than any event to wait for", page=page, seconds=2.5)
    assert not errors, errors
    page.go_back()
    page.wait_for_url("about:blank")


VERSION = """async (want) => { const m = await import('/static/js/utils/deeplink.js');
  const view = await m.decodeViewPayload(location.hash.replace(/^#view=/, '')); return view.v === want; }"""


def test_a_view_is_written_v2_only_with_a_split_of_three_or_more(server, make_page):
    page = open_link(server, make_page, [dict(split("horizontal", [tile(A), tile(B), tile(C)]), height=500)], [A, B, C], version=2)
    page.locator(f".tile[data-tile-id='{C}'] .tile-close").click()
    wait_address(page, [h(A, B), CHOOSER])
    until(page, VERSION, 1)
    page.locator(f".tile[data-tile-id='{A}'] .tile-split-h").click()
    wait_address(page, [h(A, CHOOSER, B), CHOOSER])
    until(page, VERSION, 2)


# ------------------------------------------------------------------------------------------------------ stacks beside a panel

def test_a_stack_beside_a_panel_keeps_its_proportions_and_a_split_adds_a_pane(server, make_page):
    stack = split("vertical", [tile(A), tile(B)], [60, 40])
    page = open_link(server, make_page, [dict(split("horizontal", [tile(D), stack]), height=1200)], [A, B, D])
    ratio = height_of(page, A) / height_of(page, B)
    row_before = page.evaluate("() => document.querySelector('.tile-container > .panel-wrapper').getBoundingClientRect().height")
    drag_row_handle(page, 0, 150)
    row_now = page.evaluate("() => document.querySelector('.tile-container > .panel-wrapper').getBoundingClientRect().height")
    assert abs(row_now - (row_before + 150)) <= 2
    assert abs(height_of(page, A) / height_of(page, B) - ratio) <= 0.03, "the stack keeps its proportions"
    page.locator(f".tile[data-tile-id='{A}'] .tile-split-v").click()
    wait_address(page, [h(D, v(A, CHOOSER, B)), CHOOSER])
    assert arrangement(page) == [h(D, v(A, CHOOSER, B)), CHOOSER]


# ------------------------------------------------------------------------------------------------------ chooser rows

def test_a_stacked_split_of_a_full_width_panel_opens_a_chooser_row_that_makes_no_entry_until_a_panel_is_chosen(server, make_page):
    page = open_link(server, make_page, [dict(tile(i), height=400) for i in (A, B, C)], [A, B, C])
    wait_address(page, [A, B, C, CHOOSER])
    base = entry(page)
    page.locator(f".tile[data-tile-id='{B}'] .tile-split-v").click()
    wait_rows(page, 4)
    assert page.evaluate("() => !!document.querySelectorAll('.tile-container > .panel-wrapper')[2].querySelector(':scope > .tile-selector')")
    assert arrangement(page) == [A, B, C, CHOOSER], "a chooser row is not part of the saved layout"
    expect_stays(lambda: entry(page) == base,
                 "no entry and no new address for a chooser row; the address is written a quiet moment after a change", page=page, seconds=2.5)
    new = choose(page, ".tile-container > .panel-wrapper > .tile-selector")
    wait_rows(page, 4)
    assert arrangement(page) == [A, B, new, C, CHOOSER]
    wait_address(page, [A, B, new, C, CHOOSER])
    assert entry(page)[0] == base[0] + 1, "one entry: open the panel"
    page.wait_for_function("() => document.getElementById('view-undo').title.startsWith('Undo: open ')", timeout=15_000)
    page.click("#view-undo")
    wait_rows(page, 3)
    assert arrangement(page) == [A, B, C, CHOOSER]


def test_a_stacked_split_on_the_last_row_shows_the_bottom_chooser_and_changes_nothing(server, make_page):
    page = open_link(server, make_page, [dict(tile(i), height=400) for i in (A, B)], [A, B])
    wait_address(page, [A, B, CHOOSER])
    base = entry(page)
    page.locator(f".tile[data-tile-id='{B}'] .tile-split-v").click()
    page.wait_for_function("() => { const c = document.querySelector('.tile-container > .tile-selector');"
                           " return c && c.contains(document.activeElement); }")
    assert rows(page) == 2 and arrangement(page) == [A, B, CHOOSER]
    assert page.evaluate("() => { const r = document.querySelector('.tile-container > .tile-selector').getBoundingClientRect();"
                         " return r.top < innerHeight && r.bottom > 0; }"), "the chooser is in view"
    expect_stays(lambda: entry(page) == base,
                 "the view did not change, so nothing is written; the address follows a change a quiet moment later", page=page, seconds=2.5)


# ------------------------------------------------------------------------------------------------------ the stale pane

def test_a_chooser_that_moved_out_of_its_pane_still_makes_its_panel(server, make_page):
    """0.8.4: choosing in a chooser whose sibling had closed made the panel in the pane that was gone: nothing appeared."""
    inner = split("vertical", [{"type": "selector"}, tile(B)])
    page = open_link(server, make_page, [dict(split("horizontal", [tile(D), inner]), height=900)], [B, D])
    assert arrangement(page) == [h(D, v(CHOOSER, B)), CHOOSER]
    page.locator(f".tile[data-tile-id='{D}'] .tile-close").click()
    wait_rows(page, 2)
    assert page.evaluate("() => !!document.querySelector('.tile-container > .panel-wrapper > .tile-selector')"), "the chooser is a row of its own now"
    new = choose(page, ".tile-container > .panel-wrapper > .tile-selector")
    assert arrangement(page) == [new, B, CHOOSER]
