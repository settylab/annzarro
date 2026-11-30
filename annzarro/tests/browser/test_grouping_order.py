"""The order of the groups in a Cell Grouping's group list (0.8.2, category-order-ux-082.md 2.1, 2.2, 2.5, and
group-order-anchors-082.md 3, 7): the Order button is the indicator, its menu holds the rules, Manual (the moved groups) and
Put moved groups back, and a sorted column's header carries `aria-sort`. An edit of the order is a display edit: it asks the
server for nothing.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import (  # noqa: E402,F401  (fixtures: served, page)
    A, CELL_TYPE, GA, _grouping, _open, _ready, _recipe, served, page)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

BUTTON = f"{A} .cgg__order"
MENU = "[data-popover='order']"
ALL = ["c:B cell", "c:T cell", "c:NK cell", "c:Monocyte", "c:Dendritic", "c:Platelet"]
CELLS_ORDER = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]


def _grid_ready(page):
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


def _open_order(page, **order):
    _open(page, served_of(page), {GA: _grouping(partitionings=[CELL_TYPE], **order)})
    _ready(page)
    _grid_ready(page)


def served_of(page):
    return page._served


@pytest.fixture(autouse=True)
def _remember_server(page, served):
    page._served = served


def _button(page):
    return page.evaluate("""(sel) => { const b = document.querySelector(sel); return { text: b.textContent.trim(), state: b.dataset.state,
        name: b.getAttribute('aria-label'), hidden: b.hidden }; }""", BUTTON)


def _names(page):
    return page.evaluate("""(sel) => [...document.querySelectorAll(sel + ' .cgg-row .cgg-name')].map((e) => e.textContent)""", A)


def _open_menu(page):
    page.click(BUTTON)
    page.wait_for_selector(MENU)


def _choose(page, key):
    _open_menu(page)
    page.click(f"{MENU} [data-order='{key}']")
    page.wait_for_selector(MENU, state="detached")


def _message(page):
    return page.evaluate("(sel) => document.querySelector(sel + ' .cgrp-message').textContent.replace(/\\s+/g, ' ').trim()", A)


def _focused_is_button(page):
    return page.evaluate("(sel) => document.activeElement === document.querySelector(sel)", BUTTON)


STATES = [
    ("default", {}, "Order ▾", "default"),
    ("reverse", {"order": {"reverse": True}}, "Order: reversed ▾", "reverse"),
    ("size", {"order": {"by": "size"}}, "Order: by cells ▾", "size"),
    ("size-reverse", {"order": {"by": "size", "reverse": True}}, "Order: by cells, fewest first ▾", "size"),
    ("name", {"order": {"by": "name"}}, "Order: by name ▾", "name"),
    ("name-reverse", {"order": {"by": "name", "reverse": True}}, "Order: by name, Z to A ▾", "name"),
    ("manual", {"order": {"mode": "manual", "anchors": [{"key": ["c:T cell"], "after": None}, {"key": ["c:B cell"], "after": ["c:T cell"]}]}},
     "Order: manual · 2 moved ▾", "manual"),
    ("manual-over-a-rule", {"order": {"by": "name", "mode": "manual", "anchors": [{"key": ["c:T cell"], "after": None}]}}, "Order: manual · 1 moved ▾", "manual"),
    ("rule-with-kept-places", {"order": {"by": "name", "anchors": [{"key": ["c:T cell"], "after": None}]}}, "Order: by name ▾", "name"),
    ("legacy-list", {"order": {"keys": [["c:T cell"], ["c:B cell"]]}}, "Order: manual · 1 moved ▾", "manual"),
]


@pytest.mark.parametrize("name,order,text,state", STATES, ids=[s[0] for s in STATES])
def test_the_button_reads_the_state(page, name, order, text, state):
    _open_order(page, **order)
    got = _button(page)
    assert got["text"] == text, got
    assert got["state"] == state, got
    assert got["name"].startswith("Order of the groups"), got


def test_the_group_list_follows_the_order_and_no_request_is_made(page):
    _open_order(page)
    assert _names(page)[:6] == CELLS_ORDER
    asked = len(page.calls)
    _choose(page, "reverse")
    until(page, "(sel) => document.querySelector(sel).dataset.state === 'reverse'", BUTTON)
    until(page, "(sel) => document.querySelector(sel + ' .cgg-row .cgg-name').textContent === 'Platelet'", A)
    assert _names(page)[:6] == list(reversed(CELLS_ORDER))
    assert _recipe(page)["order"] == {"reverse": True}
    _choose(page, "name")
    assert _recipe(page)["order"] == {"by": "name"}
    until(page, "(sel) => document.querySelector(sel + ' .cgg-row .cgg-name').textContent === 'B cell'", A)
    _choose(page, "size")
    assert _recipe(page)["order"] == {"by": "size"}
    _choose(page, "default")
    assert "order" not in _recipe(page)
    waits.expect_stays(lambda: len(page.calls) == asked, "an order edit asks the server for nothing", page=page, seconds=0.8)


def test_the_menu_ticks_exactly_one_row_and_the_focus_returns_to_the_button(page):
    _open_order(page, order={"by": "size", "reverse": True})
    _open_menu(page)
    rows = page.evaluate("""(m) => [...document.querySelectorAll(m + ' [role^=menuitem]')].map((e) => [e.dataset.order, e.getAttribute('role'), e.getAttribute('aria-checked'), e.textContent])""", MENU)
    checked = [r[0] for r in rows if r[2] == "true"]
    assert checked == ["size"], rows
    assert [r[0] for r in rows] == ["default", "size", "name", "manual", "reverse", "put-back"], rows
    off = page.evaluate("(m) => [...document.querySelectorAll(m + ' [aria-disabled=true]')].map((e) => e.dataset.order)", MENU)
    assert off == ["manual", "put-back"], ("with no moved group Manual and Put back are disabled", off)
    assert "Move or freeze a group to start a manual order." in [r for r in rows if r[0] == "manual"][0][3]
    assert "fewest first" in [r for r in rows if r[0] == "size"][0][3]
    assert page.evaluate("(m) => document.querySelector(m).getAttribute('aria-label')", MENU) == "Order of the groups"
    page.keyboard.press("Escape")
    until(page, "(sel) => document.activeElement === document.querySelector(sel)", BUTTON)
    _choose(page, "name")
    until(page, "(sel) => document.activeElement === document.querySelector(sel)", BUTTON)


def test_choosing_the_checked_row_does_nothing_and_a_new_rule_starts_unreversed(page):
    _open_order(page, order={"by": "size", "reverse": True})
    steps = page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA)
    _choose(page, "size")
    assert page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA) == steps
    assert _recipe(page)["order"] == {"by": "size", "reverse": True}
    _choose(page, "name")
    assert _recipe(page)["order"] == {"by": "name"}


def test_a_rule_keeps_the_manual_order_inactive_and_manual_brings_it_back(page):
    _open_order(page, order={"by": "size"})
    asked = len(page.calls)
    page.evaluate("(s) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === 'Platelet'); r.focus(); }", A)
    page.keyboard.press("Alt+Home")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'Platelet'", A)
    assert _recipe(page)["order"] == {"by": "size", "mode": "manual", "anchors": [{"key": ["c:Platelet"], "after": None}]}
    assert _button(page)["text"] == "Order: manual · 1 moved ▾" and _button(page)["state"] == "manual"
    _open_menu(page)
    rows = page.evaluate("(m) => [...document.querySelectorAll(m + ' [role^=menuitem]')].map((e) => [e.dataset.order, e.getAttribute('aria-checked'), e.textContent.replace(/\\s+/g, ' ').trim()])", MENU)
    assert [r[0] for r in rows if r[1] == "true"] == ["manual"], rows
    assert "1 moved group, the others by cells" in dict((r[0], r[2]) for r in rows)["manual"], rows
    page.keyboard.press("Escape")
    assert [n for n in _names(page) if n != "Platelet"] == [n for n in CELLS_ORDER if n != "Platelet"], "the others stay by cells"
    # a rule: the group is not custom by position, and the manual order is kept
    _choose(page, "name")
    assert _recipe(page)["order"] == {"by": "name", "anchors": [{"key": ["c:Platelet"], "after": None}]}
    assert _names(page)[:6] == sorted(CELLS_ORDER, key=str.lower)
    msg = _message(page)
    assert msg.startswith("Order: by name.") and "The manual order of 1 group is kept; choose Manual to use it again." in msg, msg
    assert _button(page)["text"] == "Order: by name ▾"
    _open_menu(page)
    rows = page.evaluate("(m) => [...document.querySelectorAll(m + ' [role^=menuitem]')].map((e) => [e.dataset.order, e.getAttribute('aria-disabled'), e.textContent.replace(/\\s+/g, ' ').trim()])", MENU)
    by = dict((r[0], r) for r in rows)
    assert by["manual"][1] is None and "1 moved group, kept" in by["manual"][2], rows
    assert page.get_attribute(f"{MENU} [data-order='put-back']", "title") == "Remove the 1 saved place of the manual order."
    page.keyboard.press("Escape")
    # Manual in the menu: the place applies again over the rule that is active now
    _choose(page, "manual")
    assert _message(page).startswith("Order is manual again: 1 moved group.")
    assert _names(page)[:6] == ["Platelet"] + [n for n in sorted(CELLS_ORDER, key=str.lower) if n != "Platelet"]
    assert _recipe(page)["order"]["mode"] == "manual"
    # a second move under a rule starts a new manual order, says what was dropped, and Undo brings the old one back
    _choose(page, "size")
    assert _recipe(page)["order"] == {"by": "size", "anchors": [{"key": ["c:Platelet"], "after": None}]}
    page.evaluate("(s) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === 'NK cell'); r.focus(); }", A)
    page.keyboard.press("Alt+Home")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'NK cell'", A)
    msg = _message(page)
    assert "The order is now manual (it was by cells)." in msg and "1 place of the earlier manual order was dropped." in msg, msg
    assert _recipe(page)["order"] == {"by": "size", "mode": "manual", "anchors": [{"key": ["c:NK cell"], "after": None}]}
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().order.anchors[0].key[0] === 'c:Platelet'", GA)
    assert _recipe(page)["order"] == {"by": "size", "anchors": [{"key": ["c:Platelet"], "after": None}]}
    # Put moved groups back: the saved places go, active or not
    _choose(page, "put-back")
    assert _recipe(page)["order"] == {"by": "size"}
    assert _message(page).startswith("1 moved group put back.")
    waits.expect_stays(lambda: len(page.calls) == asked, "an order edit asks the server for nothing", page=page, seconds=0.8)


def test_reverse_flips_the_flag_and_mirrors_a_manual_order(page):
    _open_order(page, order={"mode": "manual", "anchors": [{"key": ["c:Platelet"], "after": None}]})
    assert _names(page)[:6] == ["Platelet", "B cell", "T cell", "NK cell", "Monocyte", "Dendritic"]
    _choose(page, "reverse")
    assert _names(page)[:6] == ["Dendritic", "Monocyte", "NK cell", "T cell", "B cell", "Platelet"]
    assert _recipe(page)["order"] == {"reverse": True, "mode": "manual", "anchors": [{"key": ["c:Platelet"], "last": True}]}
    assert _button(page)["state"] == "manual"
    assert _message(page).startswith("Order reversed.")
    _choose(page, "default")
    _choose(page, "reverse")
    assert _recipe(page)["order"]["reverse"] is True


def test_the_menu_of_a_manual_order_offers_put_moved_groups_back_with_its_count(page):
    _open_order(page, order={"mode": "manual", "anchors": [{"key": ["c:Platelet"], "after": None}, {"key": ["c:Gone"], "after": ["c:Platelet"]}]})
    _open_menu(page)
    rows = page.evaluate("(m) => [...document.querySelectorAll(m + ' [role^=menuitem]')].map((e) => [e.dataset.order, e.textContent.replace(/\\s+/g, ' ').trim()])", MENU)
    assert [r[0] for r in rows] == ["default", "size", "name", "manual", "reverse", "put-back"], rows
    by = dict(rows)
    assert "Put moved groups back (2)" in by["put-back"], rows
    assert "2 moved groups, the others by the factors" in by["manual"], rows
    page.click(f"{MENU} [data-order='put-back']")
    assert "order" not in _recipe(page)
    assert _button(page)["state"] == "default"
    until(page, "(sel) => document.activeElement === document.querySelector(sel)", BUTTON)


def test_an_order_from_a_test_build_with_a_list_of_keys_converts_on_its_first_reply_with_no_request_and_no_step(page):
    keys = [["c:T cell"], ["c:B cell"], ["c:NK cell"], ["c:Monocyte"], ["c:Dendritic"], ["c:Platelet"]]
    _open_order(page, order={"keys": keys})
    until(page, "(id) => !('keys' in (window.PanelManager.getPanel(id).getRecipe().order || {})) && !!window.PanelManager.getPanel(id).getRecipe().order", GA)
    # T B NK ... over B T NK ...: of the two runs of five, the one that starts earliest in the list stays, so B is the one that moved
    assert _recipe(page)["order"] == {"mode": "manual", "anchors": [{"key": ["c:B cell"], "after": ["c:T cell"]}]}
    assert _names(page)[:6] == ["T cell", "B cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    assert page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA) == 0, "no undo step"
    assert _button(page)["text"] == "Order: manual · 1 moved ▾"
    asked = len(page.calls)
    waits.expect_stays(lambda: len(page.calls) == asked, "the conversion asks the server for nothing", page=page, seconds=0.8)


def test_a_sorted_header_carries_aria_sort(page):
    _open_order(page, order={"by": "size"})
    sort = lambda: page.evaluate("""(sel) => Object.fromEntries([...document.querySelectorAll(sel + ' .cgg-head [role=columnheader]')]
        .map((h) => [h.textContent.replace(/[▲▼]/g, '').trim(), h.getAttribute('aria-sort')]))""", A)
    assert sort() == {"Name": None, "Cells": "descending", "Share": None}
    _choose(page, "reverse")
    until(page, "(sel) => document.querySelector(sel + ' .cgg-head [aria-sort]').getAttribute('aria-sort') === 'ascending'", A)
    assert sort()["Cells"] == "ascending"
    _choose(page, "name")
    until(page, "(sel) => document.querySelector(sel + ' .cgg-head [aria-sort]').textContent.includes('Name')", A)
    assert sort() == {"Name": "ascending", "Cells": None, "Share": None}
    _choose(page, "default")
    until(page, "(sel) => !document.querySelector(sel + ' .cgg-head [aria-sort]')", A)


def test_a_saved_manual_order_with_no_reply_is_said_in_the_status_zone_and_can_be_dropped(page, served):
    missing = {"source": {"type": "obs", "key": "no_such_column"}}
    _open(page, served, {GA: _grouping(partitionings=[missing], order={"mode": "manual", "anchors": [{"key": ["c:a"], "after": None}, {"key": ["c:b"], "after": ["c:a"]}]})})
    page.wait_for_selector(f"{A} .cgrp-savedorder:not([hidden])", timeout=30000)
    assert page.inner_text(f"{A} .cgrp-savedorder").startswith("A manual order of 2 groups is saved. It is not used here.")
    page.click(f"{A} .cgrp-savedorder button")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().order", GA)
    assert page.evaluate("(sel) => document.querySelector(sel).hidden", f"{A} .cgrp-savedorder")


def test_the_order_button_shows_in_the_cross_table_and_not_in_the_cells_in_no_group_view(page, served):
    _open(page, served, {GA: _grouping(partitionings=[CELL_TYPE, {"source": {"type": "obs", "key": "condition"}}], order={"reverse": True})})
    _ready(page)
    _grid_ready(page)
    assert not _button(page)["hidden"]
    page.click(f"{A} .cgg__viewbtn[data-view='cross']")
    until(page, "(sel) => document.querySelector(sel + ' .cgg-grid').dataset.view === 'cross'", A)
    assert not _button(page)["hidden"]


# ------------------------------------------------------------------ the dark-theme pairs of 5.3 that this package adds

CONTRAST = """([sel, theme]) => {
    document.documentElement.setAttribute('data-theme', theme);
    const el = document.querySelector(sel);
    const alpha = (c) => { const m = c.match(/rgba?\\(([^)]*)\\)/); if (!m) return 1; const p = m[1].split(',').map(Number); return p.length > 3 ? p[3] : 1; };
    let bg = 'rgb(255, 255, 255)', n = el;
    while (n && n.nodeType === 1) { const c = getComputedStyle(n).backgroundColor; if (alpha(c) > 0.5) { bg = c; break; } n = n.parentElement; }
    return { color: getComputedStyle(el).color, bg };
}"""


def _lum(css):
    r, g, b = [int(float(x)) for x in css[css.index("(") + 1:css.index(")")].split(",")[:3]]
    lin = [(v / 255 / 12.92) if v / 255 <= 0.03928 else (((v / 255) + 0.055) / 1.055) ** 2.4 for v in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_order_button_state_and_the_menus_muted_text_meet_4_5_to_1(page, theme):
    _open_order(page, order={"mode": "manual", "anchors": [{"key": ["c:B cell"], "after": None}, {"key": ["c:Gone"], "after": ["c:B cell"]}]})
    got = page.evaluate(CONTRAST, [f"{BUTTON} .cgg__order-state", theme])
    assert _ratio(got["color"], got["bg"]) >= 4.5, (theme, "state text of the Order button", got)
    _open_menu(page)
    got = page.evaluate(CONTRAST, [f"{MENU} .az-menu-sub", theme])
    assert _ratio(got["color"], got["bg"]) >= 4.5, (theme, "muted text of the menu", got)
