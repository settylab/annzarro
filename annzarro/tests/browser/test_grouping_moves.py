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
    page.drag_and_drop(f"{_row('NK cell')} .cgg-grip", _row("Dendritic"), target_position={"x": 40, "y": 4})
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
    page.drag_and_drop(f"{_row('B cell')} .cgg-grip", _row("Platelet"), target_position={"x": 40, "y": 4})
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
    assert [i[0] for i in items] == ["Move upAlt+↑", "Move downAlt+↓", "Move to topAlt+Home", "Move to bottomAlt+End", "Move to position…", "RenameF2", "Set colorEnter", "Turn off", "Freeze"], items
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
