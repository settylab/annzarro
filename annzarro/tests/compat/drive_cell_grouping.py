"""Driver of the compat corpus entry 'cell-grouping-order': two Cell Grouping panels whose group order and overrides are set
by clicking through the release's own controls (make_corpus.py writes the link and the panel set the release makes of them).

Nothing here writes a panel config or an order object; the page's state is read only to wait for readiness.

v0.9.0 (the order model: `recipe.order`, a factor's `partitioning.order`, `groupOverrides`):
  panel 1, one factor (leiden): the Order menu (By cells, Reverse), then in the list: the row menu's Move to top / bottom /
  position, the grip dragged, Freeze, the eye (off), Rename and the group's colour.
  panel 2, two factors (cell_type, leiden): the order is a rule per factor, set in each card's Edit pop-over (Order field and
  Reverse), which is the other way the release has.
v0.8.0 (no group order: a factor's level list is the order):
  panel 1, one factor (leiden): the Edit pop-over's level list (Alt+Arrow moves a level, untick one, unticked levels left
  out), a level renamed and coloured there, and a group renamed and coloured in the list (`groupOverrides`).
  panel 2, two factors (cell_type, leiden): Sort by cells in one factor's level list, a level moved in the other's.
"""
from annzarro.tests.compat.make_corpus import Skip  # noqa: F401  (a release that lacks a control raises it)

PANEL_TYPE = "cell-grouping"


def _tile_ids(page):
    return page.evaluate("() => [...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId)")


def _tile(tid):
    return f'.tile[data-tile-id="{tid}"]'


def _add_panel(page):
    """Add a Cell Grouping through the panel chooser, as a user does; returns the new tile's selector."""
    before = _tile_ids(page)
    page.locator(f".tile-selector .panel-type-option[data-type='{PANEL_TYPE}']:visible").first.click()
    page.wait_for_function("n => document.querySelectorAll('.tile[data-tile-id]').length > n", arg=len(before), timeout=30000)
    new = [t for t in _tile_ids(page) if t not in before][0]
    page.wait_for_selector(f"{_tile(new)} .cgrp-add", timeout=30000)
    return _tile(new)


def _wait_ready(page, tile, rows=True):
    page.wait_for_function("""([s, rows]) => { const e = document.querySelector(s + ' .cgrp-status');
        return e && e.dataset.state === 'ready' && (!rows || document.querySelectorAll(s + ' .cgg-row .cgg-name').length > 0); }""",
                           arg=[tile, rows], timeout=60000)
    page.wait_for_timeout(500)


def _add_obs_factor(page, tile, column):
    page.click(f"{tile} .cgrp-add")
    page.locator(".cgrp-add-menu [data-entry='column']:visible").first.click()
    row = f"{tile} .cgrp-addrow"
    page.wait_for_selector(row)
    page.select_option(f"{row} .cgrp-addrow__type", "obs")
    page.select_option(f"{row} .cgrp-addrow__key", column)
    page.click(f"{row} .cgrp-addrow__ok")
    page.wait_for_selector(f"{tile} .az-card", timeout=30000)
    page.wait_for_timeout(500)


def _names(page, tile):
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)""", tile)


def _row(page, tile, name):
    """The list row of a group by its shown name."""
    return page.locator(f"{tile} .cgg-row").filter(has=page.locator(".cgg-name", has_text=name)).first


def _row_menu(page, tile, name, item):
    row = _row(page, tile, name)
    row.scroll_into_view_if_needed()
    row.hover()
    row.locator(".cgg-more").click()
    page.click(f"[data-popover='group-row'] [data-item='{item}']")
    page.wait_for_timeout(500)


def _set_colour(page, tile, name, css):
    """The group's colour through its swatch's colour input, as the browser's picker would set it."""
    inp = _row(page, tile, name).locator(".cgg-swatch-input")
    inp.evaluate("(el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }", css)
    page.wait_for_timeout(500)


def _rename(page, tile, name, new):
    row = _row(page, tile, name)
    row.hover()
    row.locator(".cgg-name").dblclick()
    box = page.locator(f"{tile} .cgg-edit__name")
    box.wait_for(timeout=10000)
    box.fill(new)
    box.press("Enter")
    page.wait_for_timeout(500)


# ---------------------------------------------------------------------------------------------------------- v0.9.0

def _order_menu(page, tile, key):
    page.click(f"{tile} .cgg__order")
    page.click(f"[data-popover='order'] [data-order='{key}']")
    page.wait_for_selector("[data-popover='order']", state="detached", timeout=10000)
    page.wait_for_timeout(400)


def _drag_to_top(page, tile, name):
    """Drag a group's grip to the top edge of the list, as the pointer does."""
    first = page.locator(f"{tile} .cgg-row").first.bounding_box()
    row = _row(page, tile, name)
    row.scroll_into_view_if_needed()
    row.hover()
    g = row.locator(".cgg-grip").bounding_box()
    page.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    page.mouse.down()
    page.mouse.move(first["x"] + 60, first["y"] + 4, steps=8)
    page.mouse.move(first["x"] + 60, first["y"] + 3, steps=2)
    page.mouse.up()
    page.wait_for_timeout(600)


def _open_editor(page, tile, index):
    page.click(f"{tile} .az-card[data-index='{index}'] .az-card__edit")
    page.wait_for_selector("[data-popover='levels']", timeout=10000)


def _close_editor(page):
    page.keyboard.press("Escape")
    page.wait_for_selector("[data-popover='levels']", state="detached", timeout=10000)


def _drive_090(page):
    # panel 1: one factor, the order of its groups made in the list
    t1 = _add_panel(page)
    _add_obs_factor(page, t1, "leiden")
    _wait_ready(page, t1)
    n = _names(page, t1)
    if len(n) < 5:
        raise AssertionError(f"leiden gave {len(n)} groups, the entry needs 5: {n}")
    _order_menu(page, t1, "size")                  # the rule: by cells
    _order_menu(page, t1, "reverse")               # the same rule, reversed
    n = _names(page, t1)
    _row_menu(page, t1, n[0], "bottom")            # an anchor 'last'
    _row_menu(page, t1, n[4], "top")               # an anchor 'after: null'
    _row_menu(page, t1, n[1], "position")          # an anchor after another group
    pos = page.locator(f"{t1} .cgg-edit__position")
    pos.wait_for(timeout=10000)
    pos.fill("3")
    pos.press("Enter")
    page.wait_for_timeout(600)
    _row_menu(page, t1, n[3], "up")                # one step
    _drag_to_top(page, t1, n[2])                   # the grip
    _row_menu(page, t1, n[1], "freeze")            # name, colour and place saved for the group
    row = _row(page, t1, n[3])
    row.hover()
    row.locator(".cgg-eye").click()                # off
    page.wait_for_timeout(500)
    _set_colour(page, t1, n[2], "#d62728")
    _rename(page, t1, n[4], "Renamed group")
    # panel 2: two factors, each with its own order rule, in the card's Edit pop-over
    t2 = _add_panel(page)
    _add_obs_factor(page, t2, "cell_type")
    _wait_ready(page, t2)
    _add_obs_factor(page, t2, "leiden")
    _wait_ready(page, t2)
    for index, rule, reverse in ((0, "size", True), (1, "name", False)):
        _open_editor(page, t2, index)
        page.select_option("[data-popover='levels'] select.cgrp-order", rule)
        page.wait_for_timeout(500)
        if reverse:
            page.check("[data-popover='levels'] input.cgrp-order-reverse")
            page.wait_for_timeout(500)
        _close_editor(page)
    _wait_ready(page, t2)


# ---------------------------------------------------------------------------------------------------------- v0.8.0

def _level(page, i):
    return page.locator("[data-popover='levels'] .cgrp-level").nth(i)


def _move_level(page, i, key):
    _level(page, i).locator("input[type=checkbox]").focus()
    page.keyboard.press(f"Alt+{key}")
    page.wait_for_timeout(500)


def _rename_level(page, i, new):
    _level(page, i).locator(".cgrp-level__rename").click()
    box = page.locator("[data-popover='levels'] .cgrp-level__name")
    box.wait_for(timeout=10000)
    box.fill(new)
    box.press("Enter")
    page.wait_for_timeout(500)


def _drive_080(page):
    t1 = _add_panel(page)
    _add_obs_factor(page, t1, "leiden")
    _wait_ready(page, t1)
    # the levels of the factor are its order: move them with Alt+Arrow, leave one out, rename and colour
    _open_editor(page, t1, 0)
    _move_level(page, 3, "ArrowUp")
    _move_level(page, 0, "ArrowDown")
    _move_level(page, 4, "ArrowUp")
    _level(page, 4).locator("input[type=checkbox]").uncheck()        # a level left out, its place kept in the list
    page.wait_for_timeout(500)
    page.check("[data-popover='levels'] input.cgrp-rest[value='exclude']")
    page.wait_for_timeout(500)
    _rename_level(page, 1, "Renamed level")
    sw = _level(page, 2).locator("input[type=color]")
    if sw.count():
        sw.first.evaluate("(el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }", "#2ca02c")
        page.wait_for_timeout(500)
    _close_editor(page)
    _wait_ready(page, t1)
    # the groups' own settings in the list: a rename and a colour (groupOverrides)
    n = _names(page, t1)
    _set_colour(page, t1, n[0], "#d62728")
    _rename(page, t1, n[1], "Renamed group")
    # panel 2: two factors, ordered by cells in one and moved in the other
    t2 = _add_panel(page)
    _add_obs_factor(page, t2, "cell_type")
    _wait_ready(page, t2)
    _add_obs_factor(page, t2, "leiden")
    _wait_ready(page, t2)
    _open_editor(page, t2, 0)
    page.click("[data-popover='levels'] .az-pop-buttons button:has-text('Sort by cells')")
    page.wait_for_timeout(500)
    _close_editor(page)
    _open_editor(page, t2, 1)
    _move_level(page, 2, "ArrowUp")
    _close_editor(page)
    _wait_ready(page, t2)


def drive(page, version):
    if version == "v0.8.0":
        _drive_080(page)
    elif version == "v0.9.0":
        _drive_090(page)
    else:
        raise Skip(f"no driver for {version}")


ENTRIES = {"cell-grouping-order": drive}
