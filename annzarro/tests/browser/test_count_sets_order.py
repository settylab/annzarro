"""The order of the sets of a Venn and an UpSet in a real browser (design-sets-order-ux.md 3).

A set moves by its grip (a drag with a drop line), by Alt+Up, Alt+Down, Alt+Home and Alt+End on its row, and from its ⋯ menu; each is
one undo step that undoes exactly. The Order menu has By cells, By name, Manual and Reverse; a hand move under a rule ends in Manual with
the order shown kept. The colours stay with their sets in the list, the figure and a link. Nothing here asks the server anything.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: F401,E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_cell_count_panel import (  # noqa: E402,F401  (fixtures: served, page)
    CC, S, served, page, _count, _open, _config,
)
from annzarro.tests.browser.test_count_sets import (  # noqa: E402
    LEVELS_SET, COND_SET, BOOL_SET, _drawn, _rows, _undo_steps,
)
from annzarro.tests.browser.test_count_sets_rows import _grid_requests  # noqa: E402

DEPTH_SET = {"source": {"type": "obs", "key": "depth"}, "member": {"op": ">", "value": 0}}
FOUR = [LEVELS_SET, COND_SET, BOOL_SET, DEPTH_SET]
LIST = f"{S} .ccnt-sets__list"


def _open_upset(page, served, sets=None, **extra):
    _open(page, served, {CC: _count(mode="upset", sets=sets or FOUR, **extra)})
    _drawn(page, "upset")


def _keys(page):
    """The stored sets, by the obs column each reads."""
    return [s["source"]["key"] for s in _config(page)["sets"]]


def _shown(page):
    """The rows of the list top to bottom: letter and the column the set reads."""
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .ccnt-set:not(.ccnt-set--draft)')].map(r => [
        r.querySelector('.ccnt-set__letter').textContent, r.querySelector('.ccnt-set__source').textContent.replace(/^obs /, ''), r.dataset.setIndex])""", S)


def _swatches(page):
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .ccnt-set:not(.ccnt-set--draft) .ccnt-set__swatch')].map(i => i.value.toLowerCase())""", S)


def _plot_rows(page):
    """What the figure draws: the colour of each set's size bar and the names of the matrix rows, top to bottom."""
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .ccnt-plot');
        const bar = p.data.find(d => d.name === 'set sizes');
        return { colours: Array.from(bar.marker.color).map(c => c.toLowerCase()), ticks: p.layout.yaxis2.ticktext }; }""", S)


def _focus_row_control(page, place, ctl):
    page.focus(f"{LIST} .ccnt-set:nth-child({place + 1}) [data-ctl='{ctl}']")


def _active(page):
    return page.evaluate("""() => { const a = document.activeElement; const r = a && a.closest('.ccnt-set');
        return { ctl: a && a.dataset ? a.dataset.ctl || '' : '', index: r ? r.dataset.setIndex : null, place: r ? r.dataset.place : null }; }""")


def _live(page):
    return page.evaluate("(s) => document.querySelector(s + ' [data-sets-live]').textContent", S)


def _wait_keys(page, keys):
    until(page, "(keys) => JSON.stringify(window.PanelManager.getPanel('%s').getConfig().sets.map(x => x.source.key)) === JSON.stringify(keys)" % CC, keys)


def _stored_colours(page):
    return [s.get("color") for s in _config(page)["sets"]]


def _undo(page):
    page.evaluate("() => window.PanelManager.getPanel('%s').undo()" % CC)


# ------------------------------------------------------------------ keys, grip and menu

def test_alt_arrows_move_a_set_one_undo_step_with_the_focus_on_the_moved_row(page, served):
    _open_upset(page, served)
    first = _config(page)["sets"]
    assert [r[0] for r in _shown(page)] == ["A", "B", "C", "D"]
    requests, steps = _grid_requests(page), _undo_steps(page)

    _focus_row_control(page, 0, "letter")
    page.keyboard.press("Alt+ArrowDown")
    _wait_keys(page, ["pseudotime", "cell_type", "is_doublet", "depth"])
    assert _undo_steps(page) == steps + 1
    # the focus stays on the same control of the moved row, which is now second
    until(page, "() => { const a = document.activeElement; return a && a.dataset.ctl === 'letter' && a.closest('.ccnt-set').dataset.place === '1'; }")
    assert _live(page) == "cell_type is T cell, NK cell moved to position 2 of 4."
    assert _shown(page)[1][0] == "B", "letters follow the order shown"

    page.keyboard.press("Alt+End")
    _wait_keys(page, ["pseudotime", "is_doublet", "depth", "cell_type"])
    page.keyboard.press("Alt+Home")
    _wait_keys(page, ["cell_type", "pseudotime", "is_doublet", "depth"])
    assert _active(page)["place"] == "0" and _active(page)["ctl"] == "letter"
    page.keyboard.press("Alt+ArrowUp")           # at the top: nothing happens, no step
    assert _undo_steps(page) == steps + 3
    assert _grid_requests(page) == requests, "a move asks the server nothing: the request is in a canonical order"

    for _ in range(3):
        _undo(page)
    _wait_keys(page, ["cell_type", "pseudotime", "is_doublet", "depth"])
    assert _config(page)["sets"] == first, "undo restores exactly"
    assert _grid_requests(page) == requests


def test_the_grip_drags_a_set_to_a_place_between_rows(page, served):
    _open_upset(page, served)
    steps, requests = _undo_steps(page), _grid_requests(page)
    row3 = f"{LIST} .ccnt-set:nth-child(3)"
    height = page.evaluate("(sel) => document.querySelector(sel).getBoundingClientRect().height", row3)
    page.drag_and_drop(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__grip", row3, target_position={"x": 60, "y": height - 3})
    _wait_keys(page, ["pseudotime", "is_doublet", "cell_type", "depth"])
    assert _undo_steps(page) == steps + 1
    # dropped on the upper half of the first row: above it
    page.drag_and_drop(f"{LIST} .ccnt-set:nth-child(4) .ccnt-set__grip", f"{LIST} .ccnt-set:nth-child(1)", target_position={"x": 60, "y": 3})
    _wait_keys(page, ["depth", "pseudotime", "is_doublet", "cell_type"])
    assert page.evaluate("() => document.querySelectorAll('.az-move-before, .az-move-after').length") == 0, "the drop line goes away"
    assert _grid_requests(page) == requests


def test_the_more_menu_lists_the_moves_with_their_keys_and_moves_to_top_and_bottom(page, served):
    _open_upset(page, served)
    steps = _undo_steps(page)
    page.click(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__more")
    items = page.eval_on_selector_all("[data-popover='set-row'] [role=menuitem]", "els => els.map(e => [e.dataset.op, e.textContent, e.getAttribute('aria-disabled')])")
    assert [i[0] for i in items] == ["rename", "edit", "up", "down", "top", "bottom", "remove"]
    assert items[2] == ["up", "Move upAlt+\u2191", "true"] and items[4][2] == "true", "the first set cannot go up or to the top"
    assert items[3][1].endswith("Alt+\u2193") and items[5][1] == "Move to bottomAlt+End"
    page.click("[data-popover='set-row'] [data-op='bottom']")
    _wait_keys(page, ["cell_type", "is_doublet", "depth", "pseudotime"][:0] or ["pseudotime", "is_doublet", "depth", "cell_type"])
    assert _undo_steps(page) == steps + 1
    until(page, "() => document.activeElement && document.activeElement.dataset.ctl === 'more' && document.activeElement.closest('.ccnt-set').dataset.place === '3'")
    page.click(f"{LIST} .ccnt-set:nth-child(4) .ccnt-set__more")
    page.click("[data-popover='set-row'] [data-op='top']")
    _wait_keys(page, ["cell_type", "pseudotime", "is_doublet", "depth"])
    # Edit definition opens the set's pop-over
    page.click(f"{LIST} .ccnt-set:nth-child(2) .ccnt-set__more")
    page.click("[data-popover='set-row'] [data-op='edit']")
    page.wait_for_selector("[data-popover='set-definition']")


def test_an_open_definition_follows_its_set_when_the_set_moves(page, served):
    _open_upset(page, served)
    page.click(f"{LIST} .ccnt-set:nth-child(2) .ccnt-set__letter")
    page.wait_for_selector("[data-popover='set-definition']")
    page.evaluate("""(s) => document.querySelector(s + ' .ccnt-set:nth-child(2) .ccnt-set__rename').dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Home', altKey: true, bubbles: true, cancelable: true }))""", S)
    _wait_keys(page, ["pseudotime", "cell_type", "is_doublet", "depth"])
    until(page, "(s) => { const open = document.querySelector(s + ' .ccnt-set__letter.az-popover-anchor-open'); return !!open && open.closest('.ccnt-set').dataset.place === '0'; }", S)
    assert page.is_visible("[data-popover='set-definition']")


# ------------------------------------------------------------------ the rules

def _order_button(page):
    return page.inner_text(f"{S} .ccnt-sets__order").replace("\n", " ")


def test_the_order_button_is_not_there_below_two_sets(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, COND_SET])
    assert page.is_visible(f"{S} .ccnt-sets__order")
    page.click(f"{LIST} .ccnt-set:nth-child(2) .ccnt-set__remove")
    until(page, "(s) => document.querySelector(s + ' .ccnt-sets__order').hidden === true", S)


def test_by_cells_reorders_the_list_the_letters_and_the_plot_and_asks_the_server_nothing(page, served):
    _open_upset(page, served)
    keys, requests, steps = _keys(page), _grid_requests(page), _undo_steps(page)
    assert _order_button(page) == "Order \u25be"
    page.click(f"{S} .ccnt-sets__order")
    radios = page.eval_on_selector_all("[data-popover='set-order'] [role=menuitemradio]", "els => els.map(e => [e.dataset.order, e.getAttribute('aria-checked')])")
    assert radios == [["manual", "true"], ["size", "false"], ["name", "false"]]
    page.click("[data-popover='set-order'] [data-order='size']")
    until(page, "(s) => !!window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    assert _config(page)["setOrder"] == {"by": "size"}
    assert _keys(page) == keys, "the array is not touched: the rule is a display field"
    assert _undo_steps(page) == steps + 1
    assert _order_button(page) == "Order: by cells \u25be"
    sizes = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-set__count')].map(c => Number(c.textContent.replace(/,/g, '')))", S)
    assert sizes == sorted(sizes, reverse=True), sizes
    assert [r[0] for r in _shown(page)] == ["A", "B", "C", "D"]
    # the plot reads the same order: the rows of the matrix are the rows of the list
    names = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-set:not(.ccnt-set--draft) .ccnt-set__name')].map(n => n.textContent)", S)
    until(page, "([s, names]) => { const t = document.querySelector(s + ' .ccnt-plot').layout.yaxis2.ticktext; return t.every((x, i) => x.includes(names[i])); }", [S, names])
    assert _grid_requests(page) == requests, "choosing a rule asks the server nothing"

    # Reverse: fewest first, still the same request
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='reverse']")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().setOrder.reverse === true" % CC)
    assert _order_button(page) == "Order: by cells, fewest first \u25be"
    sizes = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-set__count')].map(c => Number(c.textContent.replace(/,/g, '')))", S)
    assert sizes == sorted(sizes)
    assert _grid_requests(page) == requests

    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='name']")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().setOrder.by === 'name'" % CC)
    assert "reverse" not in _config(page)["setOrder"], "a rule starts unreversed"
    names = page.evaluate("(s) => [...document.querySelectorAll(s + ' .ccnt-set__name')].map(n => n.textContent.toLowerCase())", S)
    assert names == sorted(names)


def test_a_hand_move_under_a_rule_ends_in_manual_with_the_order_shown_kept_and_one_undo_returns_to_the_rule(page, served):
    _open_upset(page, served)
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='size']")
    until(page, "() => !!window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    rule_config = _config(page)
    shown = [r[1] for r in _shown(page)]
    steps = _undo_steps(page)

    _focus_row_control(page, 0, "letter")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "() => !window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    assert _undo_steps(page) == steps + 1, "one step"
    now = [r[1] for r in _shown(page)]
    assert now == [shown[1], shown[0], shown[2], shown[3]], "the order shown, then the move"
    assert _keys(page) == now, "the order shown is written into the sets"
    assert _live(page).endswith("Order is now manual.")
    assert _order_button(page) == "Order \u25be"
    _undo(page)
    until(page, "() => !!window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    assert _config(page)["sets"] == rule_config["sets"] or [s["source"]["key"] for s in _config(page)["sets"]] == [s["source"]["key"] for s in rule_config["sets"]]
    assert _config(page)["setOrder"] == {"by": "size"}


def test_manual_from_a_rule_keeps_the_rows_where_they_are_and_reverse_turns_a_manual_list_round(page, served):
    _open_upset(page, served)
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='name']")
    until(page, "() => !!window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    shown = [r[1] for r in _shown(page)]
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='manual']")
    until(page, "() => !window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    assert [r[1] for r in _shown(page)] == shown and _keys(page) == shown
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='reverse']")
    _wait_keys(page, list(reversed(shown)))
    assert "setOrder" not in _config(page)


# ------------------------------------------------------------------ colours and links

def test_colours_stay_with_their_sets_in_the_list_the_plot_and_a_link(page, served):
    _open_upset(page, served)
    by_set = dict(zip(_keys(page), _swatches(page)))
    assert len(set(by_set.values())) == 4

    def check():
        assert dict(zip([r[1] for r in _shown(page)], _swatches(page))) == by_set, "the list"
        plot = _plot_rows(page)
        assert dict(zip([r[1] for r in _shown(page)], plot["colours"])) == by_set, "the figure"

    _focus_row_control(page, 0, "letter")
    page.keyboard.press("Alt+End")
    _wait_keys(page, ["pseudotime", "is_doublet", "depth", "cell_type"])
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data && document.querySelector(s + ' .ccnt-set').dataset.setIndex === '0'", S)
    check()
    assert all(isinstance(c, str) for c in _stored_colours(page)), "every shown colour is stored by the first move"
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='size']")
    until(page, "() => !!window.PanelManager.getPanel('%s').getConfig().setOrder" % CC)
    check()

    # a link: the same config opened again draws the same rows in the same colours
    config = _config(page)
    _open(page, served, {CC: _count(mode="upset", sets=config["sets"], setOrder=config["setOrder"])})
    _drawn(page, "upset")
    assert _config(page)["setOrder"] == {"by": "size"}
    check()


def test_a_set_gets_its_colour_when_it_is_added_and_keeps_it_when_another_goes(page, served):
    _open_upset(page, served, sets=[LEVELS_SET, COND_SET, BOOL_SET])
    before = dict(zip(_keys(page), _swatches(page)))
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    draft = "[data-popover='set-definition']"
    page.select_option(f"{draft} .axis-type-select", "obs")
    page.select_option(f"{draft} .axis-key-select", "depth")
    page.fill(f"{draft} input[data-field='value']", "0")
    page.press(f"{draft} input[data-field='value']", "Enter")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets.length === 4" % CC)
    added = _stored_colours(page)[3].lower()
    assert added not in before.values(), "the new set shows a colour no other set shows"
    page.keyboard.press("Escape")
    page.click(f"{LIST} .ccnt-set:nth-child(1) .ccnt-set__remove")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sets.length === 3" % CC)
    after = dict(zip(_keys(page), _swatches(page)))
    for key, colour in after.items():
        assert before.get(key, added) == colour, f"{key} keeps its colour when the first set goes"


# ------------------------------------------------------------------ Intersections: the order of the bars

def _bars(page):
    """The bars of the UpSet left to right: the letters of the sets each holds (from its hover), and its count."""
    rows = page.evaluate("""(s) => { const t = document.querySelector(s + ' .ccnt-plot').data.find(d => d.name === 'intersections');
        return t.hovertext.map((h, i) => [h.split('<br>')[0], t.y[i]]); }""", S)
    return [(frozenset(re.findall(r"\b[A-D]\b", name)), int(count)) for name, count in rows]


def _pick_sort(page, value):
    page.select_option(f"{S} [data-upset='sort']", value)
    until(page, "([v]) => { const c = window.PanelManager.getPanel('%s').getConfig(); return (c.sort || 'size') === v; }" % CC, [value])
    _drawn(page, "upset")


def test_intersections_is_ordered_by_cells_degree_or_sets_and_reverse_turns_it_round(page, served):
    _open_upset(page, served)
    assert page.inner_text(f"{S} .ccnt-sets__upset > label.ctl-label >> nth=0") == "Intersections"
    assert page.eval_on_selector_all(f"{S} [data-upset='sort'] option", "els => els.map(e => e.textContent)") == ["By cells", "By degree", "By sets"]
    assert not page.is_checked(f"{S} [data-upset='reverse']")
    requests = _grid_requests(page)
    letters = "ABCD"

    # By cells (the default): count, most first
    counts = [c for _, c in _bars(page)]
    assert counts == sorted(counts, reverse=True)

    # By sets: the bars that hold A, then those that hold B without A, and so on
    steps = _undo_steps(page)
    _pick_sort(page, "sets")
    assert _config(page)["sort"] == "sets" and _undo_steps(page) == steps + 1
    keys = [tuple(int(x in held) for x in letters) for held, _ in _bars(page)]
    assert keys == sorted(keys, reverse=True), keys
    assert page.get_attribute(f"{S} .ccnt-undo", "aria-label") == "Undo: order intersections by sets"

    # Reverse: last set first; stored as sortReverse, one step
    page.check(f"{S} [data-upset='reverse']")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().sortReverse === true" % CC)
    _drawn(page, "upset")
    keys = [tuple(int(x in held) for x in letters) for held, _ in _bars(page)]
    assert keys == sorted(keys), keys
    assert page.get_attribute(f"{S} .ccnt-undo", "aria-label") == "Undo: reverse intersections"

    # By degree, reversed: highest degree first
    _pick_sort(page, "degree")
    degrees = [len(held) for held, _ in _bars(page)]
    assert degrees == sorted(degrees, reverse=True)
    page.uncheck(f"{S} [data-upset='reverse']")
    until(page, "() => !window.PanelManager.getPanel('%s').getConfig().sortReverse" % CC)
    _drawn(page, "upset")
    degrees = [len(held) for held, _ in _bars(page)]
    assert degrees == sorted(degrees)
    assert _grid_requests(page) == requests, "the order of the bars asks the server nothing"


def test_by_sets_follows_the_set_order_and_a_link_keeps_both(page, served):
    _open_upset(page, served, sort="sets")
    # the sets by name, Z to A: the bars read by the order shown, so the first set shown leads
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='name']")
    page.click(f"{S} .ccnt-sets__order")
    page.click("[data-popover='set-order'] [data-order='reverse']")
    until(page, "() => window.PanelManager.getPanel('%s').getConfig().setOrder.reverse === true" % CC)
    _drawn(page, "upset")
    keys = [tuple(int(x in held) for x in "ABCD") for held, _ in _bars(page)]
    assert keys == sorted(keys, reverse=True), "by place: A is the first set shown"
    config = _config(page)
    _open(page, served, {CC: _count(mode="upset", sets=config["sets"], setOrder=config["setOrder"], sort="sets", sortReverse=True)})
    _drawn(page, "upset")
    assert page.input_value(f"{S} [data-upset='sort']") == "sets" and page.is_checked(f"{S} [data-upset='reverse']")
