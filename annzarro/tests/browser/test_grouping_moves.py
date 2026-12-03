"""Moving a group, groups with 0 cells and what is saved for a group, in a Cell Grouping's list (0.8.2, category-order-ux-082.md
2.3, 2.4): Alt+arrows, the row menu, Move to position, the grip, the search rule, the collected small group, rows with 0 cells,
the origin marks and the foot line. Every move is a display edit: the server is asked for nothing.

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

MENU = "[data-popover='group-row']"
MANY = {"source": {"type": "obs", "key": "many"}}
TYPES = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
# a group the data lacks, put first: the grouping knows it through its anchor, and it is a row with 0 cells
PLASMA_FIRST = {"mode": "manual", "anchors": [{"key": ["c:Plasmablast"], "after": None}]}


@pytest.fixture(autouse=True)
def _remember_server(page, served):
    page._served = served


def _start(page, partitionings=(CELL_TYPE,), **extra):
    _open(page, page._served, {GA: _grouping(partitionings=list(partitionings), **extra)})
    _ready(page)
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


def _names(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)", A)


def _row(name):
    return f"{A} .cgg-row:has(.cgg-name:text-is('{name}'))"


FIND = """(s, name) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === name)"""


def _focus_row(page, name):
    page.evaluate("([s, n]) => (" + FIND + ")(s, n).focus()", [A, name])


def _before(page, name, sub):
    """The text of the ::before of `sub` inside the row called `name`."""
    return page.evaluate("([s, n, sub]) => getComputedStyle((" + FIND + ")(s, n).querySelector(sub), '::before').content", [A, name, sub])


def _focused_name(page):
    return page.evaluate("""() => { const r = document.activeElement && document.activeElement.closest && document.activeElement.closest('.cgg-row');
        return r ? r.querySelector('.cgg-name').textContent : null; }""")


def _message(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgrp-message').textContent.replace(/\\s+/g, ' ').trim()", A)


def _no_request(page, asked):
    waits.expect_stays(lambda: len(page.calls) == asked, "a move asks the server for nothing", page=page, seconds=0.8)


def test_alt_down_moves_the_group_one_place_and_keeps_the_focus_on_it(page):
    _start(page)
    asked = len(page.calls)
    _focus_row(page, "B cell")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'T cell'", A)
    assert _names(page)[:3] == ["T cell", "B cell", "NK cell"]
    assert _focused_name(page) == "B cell"
    assert _recipe(page)["order"] == {"mode": "manual", "anchors": [{"key": ["c:B cell"], "after": ["c:T cell"]}]}
    assert _message(page).startswith("B cell moved to position 2 of 6. The order is now manual (it was the default order).")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][2].textContent === 'B cell'", A)
    assert _message(page).startswith("B cell moved to position 3 of 6.") and "now manual" not in _message(page)
    page.keyboard.press("Alt+End")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].slice(-1)[0].textContent === 'B cell'", A)
    page.keyboard.press("Alt+Home")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'B cell'", A)
    page.keyboard.press("Alt+ArrowUp")          # already first: nothing to do
    assert _names(page)[0] == "B cell"
    _no_request(page, asked)


def _order_button(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgg__order').textContent.trim()", A)


def _custom_marks(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].filter((r) => r.querySelector('.cgg-origin') && !r.querySelector('.cgg-origin').hidden).map((r) => r.querySelector('.cgg-name').textContent)", A)


@pytest.mark.parametrize("how", ["hover button", "row menu"])
def test_a_reset_group_goes_back_to_its_natural_place_and_the_keyboard_and_a_drag_move_it_again(page, how):
    """The operator's report: a reset group sat at the bottom behind a separator, and moving it up did nothing. One move makes
    one group custom; Reset puts it where the order puts it, with no separator, and the focus follows it."""
    _start(page)
    asked = len(page.calls)
    _focus_row(page, "NK cell")
    page.keyboard.press("Alt+Home")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'NK cell'", A)
    assert _names(page)[:4] == ["NK cell", "B cell", "T cell", "Monocyte"]
    assert _custom_marks(page) == ["NK cell"], "one move makes one group custom"
    assert page.inner_text(f"{A} .cgg__foot").replace("●", "").strip() == "1 custom"
    assert _order_button(page) == "Order: manual · 1 moved ▾"
    page.hover(_row("NK cell"))
    if how == "hover button":
        page.click(f"{_row('NK cell')} .cgg-reset")
    else:
        page.click(f"{_row('NK cell')} .cgg-more")
        page.click(f"{MENU} [role=menuitem]:has-text('Reset')")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][2].textContent === 'NK cell'", A)
    assert _names(page)[:4] == ["B cell", "T cell", "NK cell", "Monocyte"], "its natural place, not the bottom"
    assert page.query_selector(f"{A} .cgg-row--unlisted-first") is None, "no separator"
    assert "order" not in _recipe(page)
    assert _order_button(page) == "Order ▾"
    assert _custom_marks(page) == []
    until(page, "(n) => { const r = document.activeElement && document.activeElement.closest && document.activeElement.closest('.cgg-row'); return !!r && r.querySelector('.cgg-name').textContent === n; }", "NK cell")
    page.keyboard.press("Alt+ArrowUp")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][1].textContent === 'NK cell'", A)
    assert _names(page)[:4] == ["B cell", "NK cell", "T cell", "Monocyte"]
    assert _recipe(page)["order"] == {"mode": "manual", "anchors": [{"key": ["c:NK cell"], "after": ["c:B cell"]}]}
    # and a drag
    # a drop takes the position of the row it is on (operator, 2026-11-30: "i still struggle moving the middle group of Direction to the top
    # position ... by drag and drop"): NK cell ends at index 3, the place of Monocyte, where "before Dendritic" was the gap above Dendritic
    page.drag_and_drop(f"{_row('NK cell')} .cgg-grip", _row("Monocyte"), target_position={"x": 40, "y": 4})
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][3].textContent === 'NK cell'", A)
    assert _names(page)[:5] == ["B cell", "T cell", "Monocyte", "NK cell", "Dendritic"]
    _no_request(page, asked)


def test_a_group_moved_past_a_custom_group_that_sat_after_it_is_custom_too(page):
    """The operator, after a Reset: moving the group moved the other one, and the group stayed automatic. Mono was put right after NK;
    NK is automatic. Moving NK down one place used to be carried by Mono's anchor alone; NK is the group the user moved: it is custom."""
    _start(page, order={"mode": "manual", "anchors": [{"key": ["c:Monocyte"], "after": ["c:NK cell"]}]})
    assert _names(page)[:4] == ["B cell", "T cell", "NK cell", "Monocyte"]
    assert _custom_marks(page) == ["Monocyte"]
    _focus_row(page, "NK cell")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][3].textContent === 'NK cell'", A)
    assert _names(page)[:4] == ["B cell", "T cell", "Monocyte", "NK cell"]
    assert _custom_marks(page) == ["NK cell"], "the moved group is custom; Monocyte is where the order puts it again"
    assert _order_button(page) == "Order: manual · 1 moved ▾"


def test_dragging_a_group_between_sticky_last_groups_puts_it_there(page):
    """Three groups at the end, each put there with Alt+End (each is `last`): a real drag between the first two lands there, and the group
    that was last keeps the end. The operator could not drag a group between two others in a list like this."""
    last3 = {"mode": "manual", "anchors": [{"key": ["c:Monocyte"], "last": True}, {"key": ["c:Dendritic"], "last": True}, {"key": ["c:Platelet"], "last": True}]}
    _start(page, order=last3)
    page.drag_and_drop(f"{_row('Platelet')} .cgg-grip", _row("Dendritic"), target_position={"x": 40, "y": 4})
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][4].textContent === 'Platelet'", A)
    assert _names(page) == ["B cell", "T cell", "NK cell", "Monocyte", "Platelet", "Dendritic"]
    # B cell ends at index 3, the position of Monocyte (a drop takes the position of the row it is on)
    page.drag_and_drop(f"{_row('B cell')} .cgg-grip", _row("Monocyte"), target_position={"x": 40, "y": 4})
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][3].textContent === 'B cell'", A)
    assert _names(page) == ["T cell", "NK cell", "Monocyte", "B cell", "Platelet", "Dendritic"]


def test_a_move_under_a_rule_says_what_the_order_was_and_undo_restores_the_rule(page):
    _start(page, order={"by": "size"})
    _focus_row(page, "T cell")
    page.keyboard.press("Alt+ArrowUp")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'T cell'", A)
    assert "(it was by cells)" in _message(page)
    assert _recipe(page)["order"] == {"by": "size", "mode": "manual", "anchors": [{"key": ["c:T cell"], "after": None}]}, "the rule stays under the move"
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().order.by === 'size'", GA)


def test_the_row_menu_moves_a_group_and_the_position_editor_takes_a_number(page):
    _start(page)
    page.hover(_row("Monocyte"))
    page.click(f"{_row('Monocyte')} .cgg-more")
    page.wait_for_selector(MENU)
    items = page.evaluate("(m) => [...document.querySelectorAll(m + ' [role=menuitem]')].map((e) => [e.textContent.replace(/\\s+/g, ' ').trim(), e.getAttribute('aria-disabled')])", MENU)
    assert [i[0] for i in items] == ["Move upAlt+↑", "Move downAlt+↓", "Move to topAlt+Home", "Move to bottomAlt+End", "Move to position…", "RenameF2", "Set colorEnter", "Turn offE", "Show only this groupShift+E", "Freeze"], items
    page.click(f"{MENU} [role=menuitem]:has-text('Move to top')")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'Monocyte'", A)
    page.hover(_row("Monocyte"))
    page.click(f"{_row('Monocyte')} .cgg-more")
    page.click(f"{MENU} [role=menuitem]:has-text('Move to position')")
    field = f"{A} .cgg-edit__position"
    page.wait_for_selector(field)
    until(page, "(sel) => document.activeElement === document.querySelector(sel)", field)
    assert page.get_attribute(field, "aria-label") == "Position of Monocyte, 1 to 6"
    assert page.inner_text(f"{A} .cgg-edit").strip().endswith("of 6") or "of 6" in page.inner_text(f"{A} .cgg-edit")
    page.fill(field, "4")
    page.keyboard.press("Enter")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][3].textContent === 'Monocyte'", A)
    assert _message(page).startswith("Monocyte moved to position 4 of 6.")
    # a number past the end snaps to the end; Escape cancels
    page.hover(_row("Monocyte"))
    page.click(f"{_row('Monocyte')} .cgg-more")
    page.click(f"{MENU} [role=menuitem]:has-text('Move to position')")
    page.fill(field, "99")
    page.keyboard.press("Enter")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')].slice(-1)[0].textContent === 'Monocyte'", A)
    page.hover(_row("Monocyte"))
    page.click(f"{_row('Monocyte')} .cgg-more")
    page.click(f"{MENU} [role=menuitem]:has-text('Move to position')")
    page.fill(field, "1")
    page.keyboard.press("Escape")
    page.wait_for_selector(field, state="detached")
    assert _names(page)[-1] == "Monocyte"


def test_the_row_menu_opens_from_the_keyboard_and_rename_from_it_takes_the_focus(page):
    _start(page)
    _focus_row(page, "T cell")
    page.keyboard.press("Shift+F10")
    page.wait_for_selector(MENU)
    page.click(f"{MENU} [role=menuitem]:has-text('Rename')")
    page.wait_for_selector(f"{A} .cgg-edit__name")
    until(page, "() => document.activeElement && document.activeElement.classList.contains('cgg-edit__name')")


def test_dragging_the_grip_reorders_and_the_name_is_not_draggable(page):
    _start(page)
    asked = len(page.calls)
    assert page.evaluate("([s, n]) => !!(" + FIND + ")(s, n).querySelector('.cgg-name').closest('[draggable=true]')", [A, "B cell"]) is False
    assert page.get_attribute(f"{_row('B cell')} .cgg-grip", "draggable") == "true"
    page.drag_and_drop(f"{_row('B cell')} .cgg-grip", _row("NK cell"), target_position={"x": 40, "y": 24})
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-name')][2].textContent === 'B cell'", A)
    assert _names(page)[:3] == ["T cell", "NK cell", "B cell"]
    assert _message(page).startswith("B cell moved to position 3 of 6.")
    _no_request(page, asked)
    assert page.query_selector(f"{A} .cgg-dropline:not([hidden])") is None, "the drop line goes with the drag"


def test_with_search_text_alt_down_announces_and_does_not_move_but_move_to_top_does(page):
    _start(page)
    page.fill(f"{A} .cgg__search", "cell")
    until(page, "(s) => document.querySelectorAll(s + ' .cgg-row').length === 3", A)
    assert page.get_attribute(f"{_row('T cell')} .cgg-grip", "aria-disabled") == "true"
    assert page.get_attribute(f"{_row('T cell')} .cgg-grip", "title") == "Clear the search to drag"
    _focus_row(page, "T cell")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('Clear the search to move one place.')", A)
    assert "order" not in _recipe(page)
    page.hover(_row("T cell"))
    page.click(f"{_row('T cell')} .cgg-more")
    off = page.evaluate("(m) => [...document.querySelectorAll(m + ' [aria-disabled=true]')].map((e) => e.textContent.slice(0, 9))", MENU)
    assert [o[:7] for o in off] == ["Move up", "Move do"], off
    page.click(f"{MENU} [role=menuitem]:has-text('Move to top')")
    until(page, "(id) => !!window.PanelManager.getPanel(id).getRecipe().order", GA)
    assert _recipe(page)["order"]["anchors"] == [{"key": ["c:T cell"], "after": None}]


def test_the_collected_small_group_has_no_grip_and_no_moves(page):
    _start(page, small={"threshold": 10, "mode": "collect"})
    names = _names(page)
    assert names[-1].startswith("Small groups"), names
    row = f"{A} .cgg-row:last-child"
    last = page.evaluate("(s) => { const rows = [...document.querySelectorAll(s + ' .cgg-row')]; return rows.map((r) => [r.querySelector('.cgg-name').textContent, r.querySelector('.cgg-grip').hidden]); }", A)
    assert last[-1][1] is True and all(not hidden for _, hidden in last[:-1]), last
    page.evaluate("(s) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].pop(); r.focus(); }", A)
    page.keyboard.press("Alt+ArrowUp")
    assert "order" not in _recipe(page)
    page.evaluate("(s) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].pop(); r.dispatchEvent(new MouseEvent('mouseover', {bubbles: true})); r.querySelector('.cgg-more').click(); }", A)
    page.wait_for_selector(MENU)
    items = page.evaluate("(m) => [...document.querySelectorAll(m + ' [role=menuitem]')].map((e) => e.textContent.replace(/[^A-Za-z ]/g, '').trim())", MENU)
    assert items == ["Rename", "Set color"] or [i.split("F")[0].strip() for i in items][0] == "Rename", items
    assert "Small groups are always last" in page.get_attribute(row, "title")


def test_a_move_that_takes_the_manual_order_past_500_places_says_once_how_much_it_adds_to_a_link(page):
    # 500 moved groups are saved already: the next one passes the limit of the notice
    anchors = [{"key": [f"c:m{i:04d}"], "last": True} for i in range(1, 501)]
    _start(page, partitionings=[MANY], order={"mode": "manual", "anchors": anchors})
    _focus_row(page, "m0000")
    page.keyboard.press("Alt+End")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.includes('share link')", A)
    msg = _message(page)
    assert "A manual order of 501 groups adds about" in msg and msg.count("share link") == 1, msg
    saved = _recipe(page)["order"]["anchors"]
    assert len(saved) == 501 and saved[-1] == {"key": ["c:m0000"], "last": True}
    until(page, "() => document.activeElement && document.activeElement.classList.contains('cgg-row')")
    assert _focused_name(page) == "m0000"
    page.keyboard.press("Alt+ArrowUp")
    until(page, "(s) => document.querySelector(s + ' .cgrp-message').textContent.startsWith('m0000 moved to position 1,199')", A)
    assert "share link" not in _message(page), "said once, when the order first passed 500 places"


def test_a_group_with_0_cells_is_a_row_that_renames_recolours_and_moves(page):
    _start(page, order=PLASMA_FIRST)
    row = _row("Plasmablast")
    assert "cgg-row--empty" in page.get_attribute(row, "class")
    assert page.inner_text(f"{row} .cgg-cells") == "0"
    assert page.inner_text(f"{row} .cgg-share") == "—"
    assert page.query_selector(f"{row} .cgg-small") is None, "no pill: the 0 is the statement"
    assert "Plasmablast: 0 cells; position 1 of 7" in page.get_attribute(row, "title")
    assert page.inner_text(f"{A} .cgg__title") == "Groups 6", "the bar counts the groups with cells"
    # rename: the entry records the key of its group
    page.dblclick(f"{row} .cgg-name")
    page.fill(f"{A} .cgg-edit__name", "Plasma")
    page.keyboard.press("Enter")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    assert _recipe(page)["groupOverrides"] == [{"name": "Plasmablast", "label": "Plasma", "key": ["c:Plasmablast"]}]
    page.fill(f"{_row('Plasma')} .cgg-swatch input[type=color]", "#fedcba")
    until(page, "(id) => window.PanelManager.getPanel(id).getRecipe().groupOverrides[0].color === '#fedcba'", GA)
    _focus_row(page, "Plasma")
    page.keyboard.press("Alt+ArrowDown")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent === 'B cell'", A)
    assert _names(page)[1] == "Plasma"
    assert _focused_name(page) == "Plasma"
    # Drop: the hover button says Drop and removes what is saved
    assert _before(page, "Plasma", ".cgg-reset") == '"Drop"'
    page.hover(_row("Plasma"))
    page.click(f"{_row('Plasma')} .cgg-reset")
    page.wait_for_selector(f"{A} .cgg-row:has(.cgg-name:text-is('Plasma'))", state="detached")
    assert "groupOverrides" not in _recipe(page) and "order" not in _recipe(page) or "Plasmablast" not in str(_recipe(page))


def test_custom_rows_carry_their_mark_and_the_foot_line_counts_them(page):
    overrides = [{"name": "T cell", "key": ["c:T cell"], "label": "T lymphocytes"},
                 {"name": "NK cell", "key": ["c:NK cell"], "keep": True, "label": "NK cell", "color": "#112233"}]
    _start(page, order=PLASMA_FIRST, groupOverrides=overrides)
    marks = page.evaluate("""(s) => Object.fromEntries([...document.querySelectorAll(s + ' .cgg-row')].map((r) => [r.querySelector('.cgg-name').textContent,
        r.querySelector('.cgg-origin') && !r.querySelector('.cgg-origin').hidden ? r.querySelector('.cgg-origin').getAttribute('aria-label') : null]))""", A)
    assert marks["B cell"] is None and marks["Monocyte"] is None, marks
    assert marks["T lymphocytes"] == "custom" and marks["NK cell"] == "custom" and marks["Plasmablast"] == "custom", marks
    assert page.query_selector(f"{A} .cgg-origin .fa-thumbtack") is None, "one mark, no pin"
    assert "Custom: name." in page.get_attribute(_row("T lymphocytes"), "title")
    assert "Custom: name, color." in page.get_attribute(_row("NK cell"), "title")
    foot = page.inner_text(f"{A} .cgg__foot").replace("\n", " ")
    assert foot.replace("●", "").replace("  ", " ").strip() == "3 custom · 1 with 0 cells", foot
    assert "Reset" in _before(page, "T lymphocytes", ".cgg-reset")


def test_the_foot_line_is_hidden_with_nothing_to_say_and_the_cross_table_says_it_follows_each_factors_order(page):
    _start(page)
    assert page.evaluate("(s) => document.querySelector(s + ' .cgg__foot').hidden", A)
    _start(page, partitionings=[CELL_TYPE, {"source": {"type": "obs", "key": "condition"}}])
    page.click(f"{A} .cgg__viewbtn[data-view='cross']")
    until(page, "(s) => document.querySelector(s + ' .cgg-grid').dataset.view === 'cross'", A)
    assert page.inner_text(f"{A} .cgg__footnote") == "The cross-table follows each factor's order."


def test_a_factor_rule_orders_the_cross_table(page):
    cond = {"source": {"type": "obs", "key": "condition"}}
    _start(page, partitionings=[{**CELL_TYPE, "order": {"by": "name"}}, cond])
    page.click(f"{A} .cgg__viewbtn[data-view='cross']")
    until(page, "(s) => document.querySelector(s + ' .cgg-grid').dataset.view === 'cross'", A)
    labels = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-label')].map((e) => e.textContent)", A)
    assert labels == sorted(TYPES, key=str.lower), labels


CONTRAST = """([s, name, sub, theme]) => {
    document.documentElement.setAttribute('data-theme', theme);
    const el = (""" + FIND + """)(s, name).querySelector(sub);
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
def test_the_muted_name_of_an_empty_row_and_the_origin_marks_meet_4_5_to_1(page, theme):
    overrides = [{"name": "T cell", "key": ["c:T cell"], "label": "T lymphocytes"}]
    _start(page, order=PLASMA_FIRST, groupOverrides=overrides)
    got = page.evaluate(CONTRAST, [A, "Plasmablast", ".cgg-name", theme])
    assert _ratio(got["color"], got["bg"]) >= 4.5, (theme, "name of an empty row", got)
    got = page.evaluate(CONTRAST, [A, "T lymphocytes", ".cgg-origin", theme])
    assert _ratio(got["color"], got["bg"]) >= 4.5, (theme, "origin mark", got)


# ------------------------------------------------------------------ where a drag puts a row (drag-placement-fix-082.md 5.2)
# Operator, 2026-11-30: "i still struggle moving the middle group of "Direction" to the top position (no matter the current order) by drag
# and drop, and moving the top group to the middle sometimes does not work, and somtimes even places it in the last of the 3 positions."
# A drop puts the dragged row at the position of the row under the pointer, at any y of that row; the line shows the result.

ROW = 28
OPERATOR_ORDER = {"mode": "manual", "anchors": [{"key": ["c:B cell"], "after": None, "pin": True}, {"key": ["c:Platelet"], "last": True}]}
LINE = "(s) => { const l = document.querySelector(s + ' .cgg-dropline'); return l ? { hidden: l.hidden, y: l.hidden ? null : parseFloat(/translateY\\(([-\\d.]+)px\\)/.exec(l.style.transform)[1]) } : null; }"


def _settle_over(page, x, y):
    """Headless Chromium sends a dragover only for a move that stays on the element the last one was on (a move onto another is a
    dragenter), where a browser sends one for every move and every few hundred ms: nudge the pointer on the spot so the last one comes."""
    for dx in (1, 2, 1):
        page.mouse.move(x + dx, y)


def _line_is(page, want):
    """Wait until the drop line shows `want` (dragover events reach the page a little after the mouse move); returns what it shows then,
    or, when it never does, what it shows last."""
    try:
        page.wait_for_function("([s, want, f]) => { const l = (" + LINE + ")(s); return l.hidden === want.hidden && (want.hidden || l.y === want.y); }", arg=[A, want, None], timeout=3000)
    except playwright.TimeoutError:
        pass
    return page.evaluate(LINE, A)


def _drag(page, name, target, dy, dx=40, release=True, steps=8, want=None):
    """A real mouse drag of the grip of `name` onto `target` (a row name, or an (x, y) page point), `dy` px below the top of the target
    row. The drop line is read before the release (once it shows `want`, when given); returns it."""
    g = page.locator(f"{_row(name)} .cgg-grip").bounding_box()
    page.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    page.mouse.down()
    if isinstance(target, tuple):
        x, y = target
    else:
        t = page.locator(_row(target)).bounding_box()
        x, y = t["x"] + dx, t["y"] + dy
    page.mouse.move(x, y, steps=steps)
    _settle_over(page, x, y)
    line = _line_is(page, want) if want else page.evaluate(LINE, A)
    if release:
        page.mouse.up()
    return line


def _settled(page, want):
    until(page, "([s, want]) => JSON.stringify([...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)) === JSON.stringify(want)", [A, want])


PAIRS = [(1, 0), (0, 1), (0, 2), (2, 0), (1, 2), (2, 1)]


@pytest.mark.parametrize("dy", [2, 9, 14, 19, 26])
@pytest.mark.parametrize("src,dst", PAIRS, ids=lambda v: str(v))
def test_a_drop_on_a_row_takes_its_position_wherever_in_the_row(page, src, dst, dy):
    """The operator's state (the first row pinned first, the last row last, the rest free): every from/to pair of the first three rows,
    a drop at 2, 9, 14, 19 and 26 px into the target row. The line is at the edge the row ends against, and the list is the result."""
    _start(page, order=OPERATOR_ORDER)
    names = _names(page)
    assert names == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    asked = len(page.calls)
    shown = {"hidden": False, "y": (dst if dst < src else dst + 1) * ROW}
    line = _drag(page, names[src], names[dst], dy, want=shown)
    want = [n for i, n in enumerate(names) if i != src]
    want.insert(dst, names[src])
    assert line == shown, line
    _settled(page, want)
    assert page.evaluate("(s) => document.querySelector(s + ' .cgg-dropline').hidden", A)
    _no_request(page, asked)


@pytest.mark.parametrize("order", [None, {"by": "size"}, {"mode": "manual", "anchors": [{"key": [f"c:{n}"], "after": None if i == 0 else [f"c:{p}"], "pin": True}
                                                                                   for i, (n, p) in enumerate(zip(TYPES, [None] + TYPES))]}],
                         ids=["no anchors", "by cells", "all frozen"])
@pytest.mark.parametrize("src,dst", [(1, 0), (0, 2), (2, 1), (2, 0)], ids=lambda v: str(v))
def test_a_drop_takes_the_position_under_every_order_state(page, order, src, dst):
    _start(page, **({"order": order} if order else {}))
    names = _names(page)
    shown = {"hidden": False, "y": (dst if dst < src else dst + 1) * ROW}
    line = _drag(page, names[src], names[dst], 14, want=shown)
    want = [n for i, n in enumerate(names) if i != src]
    want.insert(dst, names[src])
    assert line == shown, line
    _settled(page, want)


@pytest.mark.parametrize("dy", [2, 14, 26])
def test_the_dragged_rows_own_height_does_nothing(page, dy):
    _start(page, order=OPERATOR_ORDER)
    names = _names(page)
    asked = len(page.calls)
    line = _drag(page, names[1], names[1], dy)
    assert line["hidden"] is True, line
    waits.expect_stays(lambda: _names(page) == names, "a release on the dragged row's own height moves nothing, so there is no event to wait for", page=page)
    assert "order" in _recipe(page) and _recipe(page)["order"] == OPERATOR_ORDER
    _no_request(page, asked)


def test_the_header_and_the_space_above_count_as_the_first_row_and_the_blank_below_as_the_last(page):
    _start(page)
    names = _names(page)
    grid = page.locator(f"{A} .cgg-grid").bounding_box()
    line = _drag(page, names[3], (grid["x"] + 40, grid["y"] - 20), 0, want={"hidden": False, "y": 0})
    assert line == {"hidden": False, "y": 0}, line
    _settled(page, [names[3]] + names[:3] + names[4:])
    names = _names(page)
    grid = page.locator(f"{A} .cgg-grid").bounding_box()
    last = page.locator(_row(names[-1])).bounding_box()
    line = _drag(page, names[1], (grid["x"] + 40, min(last["y"] + last["height"] + 6, grid["y"] + grid["height"] - 2)), 0, want={"hidden": False, "y": len(names) * ROW})
    assert line == {"hidden": False, "y": len(names) * ROW}, line
    _settled(page, [names[0]] + names[2:] + [names[1]])


def test_out_of_reach_hides_the_line_and_a_release_does_nothing_and_back_in_reach_it_lands(page):
    _start(page)
    names = _names(page)
    grid = page.locator(f"{A} .cgg-grid").bounding_box()
    target = page.locator(_row(names[1])).bounding_box()
    g = page.locator(f"{_row(names[4])} .cgg-grip").bounding_box()
    page.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    page.mouse.down()
    page.mouse.move(target["x"] + 40, target["y"] + 14, steps=8)
    _settle_over(page, target["x"] + 40, target["y"] + 14)
    assert _line_is(page, {"hidden": False, "y": ROW})["hidden"] is False
    for y in (grid["y"] - 100, grid["y"] - 3 * ROW):                 # above the two rows of margin
        page.mouse.move(grid["x"] + 40, y, steps=6)
        _settle_over(page, grid["x"] + 40, y)
        assert _line_is(page, {"hidden": True})["hidden"] is True, y
    page.mouse.move(target["x"] + 40, target["y"] + 14, steps=6)
    _settle_over(page, target["x"] + 40, target["y"] + 14)
    assert _line_is(page, {"hidden": False, "y": ROW})["hidden"] is False, "back in reach, the line returns"
    page.mouse.up()
    _settled(page, [names[0], names[4]] + names[1:4] + names[5:])
    # and a release out of reach does nothing
    names = _names(page)
    g = page.locator(f"{_row(names[2])} .cgg-grip").bounding_box()
    page.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    page.mouse.down()
    page.mouse.move(grid["x"] + 40, grid["y"] - 100, steps=8)
    _settle_over(page, grid["x"] + 40, grid["y"] - 100)
    assert _line_is(page, {"hidden": True})["hidden"] is True
    page.mouse.up()
    waits.expect_stays(lambda: _names(page) == names, "a release out of reach moves nothing, so there is no event to wait for", page=page)


def test_the_drop_uses_the_target_the_last_dragover_drew(page):
    """Synthetic events with one DataTransfer: dragover over row A, then a drop with the coordinates of row B lands at A: the drop never
    works out a target of its own."""
    _start(page)
    names = _names(page)
    done = page.evaluate("""([s, from, a, b]) => {
        const row = (n) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n);
        const dt = new DataTransfer();
        const at = (el, dy) => { const r = el.getBoundingClientRect(); return { clientX: r.left + 40, clientY: r.top + dy, bubbles: true, cancelable: true, dataTransfer: dt }; };
        const grip = row(from).querySelector('.cgg-grip');
        const g = grip.getBoundingClientRect();
        grip.dispatchEvent(new DragEvent('dragstart', { clientX: g.left + 5, clientY: g.top + 5, bubbles: true, cancelable: true, dataTransfer: dt }));
        row(a).dispatchEvent(new DragEvent('dragover', at(row(a), 14)));
        const drop = new DragEvent('drop', at(row(b), 14));
        row(b).dispatchEvent(drop);
        return true; }""", [A, names[4], names[1], names[3]])
    assert done
    _settled(page, [names[0], names[4]] + names[1:4] + names[5:])


def test_the_ghost_starts_on_its_row_and_the_pointer_keeps_its_place_in_it(page):
    _start(page)
    names = _names(page)
    page.evaluate("""() => { window.__ghost = []; window.__start = [];
        document.addEventListener('dragstart', (e) => window.__start.push([e.clientX, e.clientY]), true);
        const o = DataTransfer.prototype.setDragImage; DataTransfer.prototype.setDragImage = function (el, x, y) { window.__ghost.push([x, y]); return o.call(this, el, x, y); }; }""")
    rows = []
    for k in (2, 8):                                    # the top and the bottom of the grip
        row = page.locator(_row(names[2])).bounding_box()
        grip = page.locator(f"{_row(names[2])} .cgg-grip").bounding_box()
        rows.append(row)
        gy = grip["y"] + k if k < 5 else grip["y"] + grip["height"] - 2
        page.mouse.move(grip["x"] + 4, gy)
        page.mouse.down()
        page.mouse.move(grip["x"] + 40, gy + 5, steps=4)      # a drag that ends where it started: nothing moves
        page.mouse.move(grip["x"] + 4, gy, steps=4)
        page.mouse.up()
        waits.expect_stays(lambda: _names(page) == names, "a drag that ends where it started moves nothing, so there is no event to wait for", page=page, seconds=0.3)
    got, start = page.evaluate("() => [window.__ghost, window.__start]")
    assert len(got) == 2 and len(start) == 2, (got, start)
    for (x, y), (cx, cy), row in zip(got, start, rows):
        assert abs(x - (cx - row["x"])) <= 1.5 and abs(y - (cy - row["y"])) <= 1.5, (got, start, row)
    assert got[0][1] < got[1][1], "the grab point moves with the pointer, not a fixed (8, 8)"
