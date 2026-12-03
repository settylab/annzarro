"""Add group, Freeze, Reset, Drop and the All groups ▾ menu of a Cell Grouping's list (0.8.2, category-order-ux-082.md 2.6, 2.7):
the dialog and every state of its status box, a typed level read as the engine reads it, the row menu's Freeze, Reset and Drop,
and the menu of bulk actions with its counts, its disabled items and its in-place questions. Each is one undo step and asks the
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
    A, CELL_TYPE, CONDITION, GA, _grouping, _open, _ready, _recipe, served, page)
from annzarro.tests.browser.test_cell_grouping_panel import DATA, _url  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

DIALOG = "[data-popover='add-group']"
ROWMENU = "[data-popover='group-row']"
ALL = "[data-popover='all-groups']"
MANY = {"source": {"type": "obs", "key": "many"}}
# a group the data lacks, put first: the grouping knows it through its anchor, and it is a row with 0 cells
PLASMA_FIRST = {"mode": "manual", "anchors": [{"key": ["c:Plasmablast"], "after": None}]}
GONE_FIRST = {"mode": "manual", "anchors": [{"key": ["c:Gone"], "after": None}]}
GONE_PAIR = {"mode": "manual", "anchors": [{"key": ["c:Gone"], "after": None}, {"key": ["c:Gone2"], "after": ["c:Gone"]}]}


@pytest.fixture(autouse=True)
def _remember_server(page, served):
    page._served = served


def _start(page, partitionings=(CELL_TYPE,), **extra):
    _open(page, page._served, {GA: _grouping(partitionings=list(partitionings), **extra)})
    _ready(page)
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


def _row(name):
    return f"{A} .cgg-row:has(.cgg-name:text-is('{name}'))"


HAS_FOCUS = """([s, name]) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === name);
    return !!r && r.contains(document.activeElement); }"""


def _names(page):
    return page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent)", A)


def _message(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgrp-message').textContent.replace(/\\s+/g, ' ').trim()", A)


def _undo(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA)


ORDER_BUTTON = f"{A} .cgg__order"
ORDER_MENU = "[data-popover='order']"


def _choose_order(page, key):
    page.click(ORDER_BUTTON)
    page.wait_for_selector(ORDER_MENU)
    page.click(f"{ORDER_MENU} [data-order='{key}']")
    page.wait_for_selector(ORDER_MENU, state="detached")


def _order_button(page):
    return page.inner_text(ORDER_BUTTON).strip()


def _open_dialog(page):
    page.click(f"{A} .cgg__add")
    page.wait_for_selector(DIALOG)


def _status(page):
    return page.inner_text(f"{DIALOG} .cgg-add__status").replace("\n", " ").strip()


def _add_title(page):
    return page.get_attribute(f"{DIALOG} .cgg-add__go", "title")


def _row_menu(page, name):
    page.hover(_row(name))
    page.click(f"{_row(name)} .cgg-more")
    page.wait_for_selector(ROWMENU)
    return page.evaluate("(m) => [...document.querySelectorAll(m + ' [role=menuitem]')].map((e) => e.textContent.replace(/\\s+/g, ' ').trim())", ROWMENU)


def _bulk_menu(page):
    page.click(f"{A} .cgg__all")
    page.wait_for_selector(ALL)
    return page.evaluate("""(m) => Object.fromEntries([...document.querySelectorAll(m + ' [role=menuitem]')].map((e) => [e.dataset.bulk,
        [e.textContent.replace(/\\s+/g, ' ').trim(), e.getAttribute('aria-disabled') === 'true', e.title]]))""", ALL)


# ------------------------------------------------------------------ Add group

def test_add_group_with_a_typed_level_makes_a_custom_group_with_0_cells(page):
    _start(page)
    asked = len(page.calls)
    undo = _undo(page)
    _open_dialog(page)
    assert _status(page) == "Choose a level for each factor."
    assert page.is_disabled(f"{DIALOG} .cgg-add__go") and _add_title(page) == "Choose a level for each factor."
    options = page.evaluate("(d) => [...document.querySelectorAll(d + ' .cgg-add__level option')].map((o) => o.textContent)", DIALOG)
    assert options[0] == "Choose a level" and options[-1] == "Other value…" and "B cell" in options, options
    page.select_option(f"{DIALOG} .cgg-add__level", "__typed__")
    page.fill(f"{DIALOG} .cgg-add__value", "Plasmablast")
    assert page.inner_text(f"{DIALOG} .cgg-add__read") == 'Read as the text "Plasmablast".'
    assert _status(page) == "New group, 0 cells. It shows as a zero bar until cells have these levels."
    assert page.is_enabled(f"{DIALOG} .cgg-add__go")
    page.fill(f"{DIALOG} .cgg-add__name", "Plasma cells")
    page.click(f"{DIALOG} .cgg-add__go")
    page.wait_for_selector(DIALOG, state="detached")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    assert _recipe(page)["groupOverrides"] == [{"name": "Plasmablast", "key": ["c:Plasmablast"], "label": "Plasma cells"}]
    row = _row("Plasma cells")
    assert page.inner_text(f"{row} .cgg-cells") == "0"
    assert page.query_selector(f"{row} .cgg-origin .fa-thumbtack") is None
    assert page.get_attribute(f"{row} .cgg-origin", "aria-label") == "custom" and page.is_visible(f"{row} .cgg-origin")
    until(page, HAS_FOCUS, [A, "Plasma cells"])
    assert "cgg-row--moved" in page.get_attribute(row, "class")
    assert _message(page).startswith("Added Plasma cells.")
    assert _undo(page) == undo + 1
    waits.expect_stays(lambda: len(page.calls) == asked, "Add group asks the server for nothing", page=page, seconds=0.8)
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)


def test_a_typed_space_is_pointed_out_and_can_be_removed_and_a_typed_level_of_the_data_is_that_level(page):
    _start(page)
    _open_dialog(page)
    page.select_option(f"{DIALOG} .cgg-add__level", "__typed__")
    page.fill(f"{DIALOG} .cgg-add__value", "Plasma ")
    assert page.inner_text(f"{DIALOG} .cgg-add__read") == 'Read as the text "Plasma ", with a space at the end.'
    page.click(f"{DIALOG} .cgg-add__fix")
    assert page.input_value(f"{DIALOG} .cgg-add__value") == "Plasma"
    assert page.inner_text(f"{DIALOG} .cgg-add__read") == 'Read as the text "Plasma".'
    page.fill(f"{DIALOG} .cgg-add__value", "T cell")
    until(page, "(d) => document.querySelector(d + ' .cgg-add__level').value === 'c:T cell'", DIALOG)
    assert "This group exists: T cell, 300 cells." in _status(page)


def test_a_group_that_exists_disables_add_with_the_reason_and_show_it_goes_to_its_row(page):
    _start(page, order=PLASMA_FIRST)
    _open_dialog(page)
    page.select_option(f"{DIALOG} .cgg-add__level", "c:B cell")
    assert _status(page).startswith("This group exists: B cell, 500 cells.")
    assert page.is_disabled(f"{DIALOG} .cgg-add__go")
    assert _add_title(page).startswith("This group exists: B cell, 500 cells.")
    page.select_option(f"{DIALOG} .cgg-add__level", "__typed__")
    page.fill(f"{DIALOG} .cgg-add__value", "Plasmablast")
    assert "This group exists: Plasmablast, 0 cells." in _status(page), "an empty group counts, 0 included"
    page.click(f"{DIALOG} .cgg-add__show")
    page.wait_for_selector(DIALOG, state="detached")
    until(page, HAS_FOCUS, [A, "Plasmablast"])


def test_a_factor_with_a_kept_list_offers_no_typed_value_and_says_why(page):
    kept = {**CELL_TYPE, "levels": ["c:B cell", "c:T cell"], "rest": "other"}
    _start(page, partitionings=[kept])
    _open_dialog(page)
    options = page.evaluate("(d) => [...document.querySelectorAll(d + ' .cgg-add__level option')].map((o) => o.textContent)", DIALOG)
    assert "Other value…" not in options, options
    assert page.inner_text(f"{DIALOG} .cgg-add__kept") == 'cell_type keeps a chosen list of levels, so a new value would fall into "cell_type other". Tick the level in the factor first.'


def test_two_factors_need_a_level_each_and_the_name_is_the_generated_one(page):
    _start(page, partitionings=[CELL_TYPE, CONDITION])
    _open_dialog(page)
    selects = page.query_selector_all(f"{DIALOG} .cgg-add__level")
    assert len(selects) == 2
    page.select_option(f"{DIALOG} .cgg-add__level[data-factor='0']", "__typed__")
    page.fill(f"{DIALOG} .cgg-add__value", "Plasmablast")
    assert _status(page) == "Choose a level for each factor."
    page.select_option(f"{DIALOG} .cgg-add__level[data-factor='1']", "c:treated")
    assert _status(page).startswith("New group, 0 cells.")
    assert page.get_attribute(f"{DIALOG} .cgg-add__name", "placeholder") == "Plasmablast | treated"
    page.click(f"{DIALOG} .cgg-add__go")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    assert _recipe(page)["groupOverrides"][0]["key"] == ["c:Plasmablast", "c:treated"]
    assert "Plasmablast | treated" in _names(page)


def test_escape_closes_the_dialog_with_nothing_saved(page):
    _start(page)
    undo = _undo(page)
    _open_dialog(page)
    page.select_option(f"{DIALOG} .cgg-add__level", "__typed__")
    page.fill(f"{DIALOG} .cgg-add__value", "Gone")
    page.keyboard.press("Escape")
    page.wait_for_selector(DIALOG, state="detached")
    assert _undo(page) == undo and "groupOverrides" not in _recipe(page)


# ------------------------------------------------------------------ Freeze, Reset, Drop in the row menu

def test_freeze_makes_a_group_custom_and_reset_takes_it_back(page):
    _start(page)
    asked = len(page.calls)
    items = _row_menu(page, "NK cell")
    assert items == ["Move upAlt+↑", "Move downAlt+↓", "Move to topAlt+Home", "Move to bottomAlt+End", "Move to position…", "RenameF2", "Set colorEnter", "Turn offE", "Show only this groupShift+E", "Freeze"], items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Freeze')")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    entry = _recipe(page)["groupOverrides"][0]
    assert "keep" not in entry and entry["key"] == ["c:NK cell"] and entry["label"] == "NK cell" and entry["color"].startswith("#"), entry
    assert page.query_selector(f"{_row('NK cell')} .cgg-origin .fa-thumbtack") is None, "no pin"
    assert page.is_visible(f"{_row('NK cell')} .cgg-origin") and page.get_attribute(f"{_row('NK cell')} .cgg-origin", "aria-label") == "custom"
    # 0.8.2: Freeze saves every part, the place too, and the row lists them all
    assert "Custom: name, color, position (after 'T cell')." in page.get_attribute(_row("NK cell"), "title")
    assert _message(page).startswith("Frozen: NK cell. It keeps its name, color, position and status.")
    items = _row_menu(page, "NK cell")
    assert "Freeze" in items and items[-1] == "Reset", items
    freeze = page.query_selector(f"{ROWMENU} [role=menuitem]:has-text('Freeze')")
    assert freeze.get_attribute("aria-disabled") == "true" or freeze.is_disabled(), "nothing is left to freeze"
    assert freeze.get_attribute("title") == "Its name, color and position are saved already."
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Reset')")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert page.query_selector(f"{_row('NK cell')} .cgg-origin:not([hidden])") is None
    assert _message(page).startswith("Reset NK cell.")
    waits.expect_stays(lambda: len(page.calls) == asked, "Freeze and Reset ask the server for nothing", page=page, seconds=0.8)


def test_a_derived_row_has_neither_reset_nor_drop_and_an_empty_saved_row_has_drop(page):
    _start(page, order=PLASMA_FIRST)
    derived = _row_menu(page, "B cell")
    assert "Reset" not in derived and "Drop" not in derived and derived[-1] == "Freeze", derived
    page.keyboard.press("Escape")
    empty = _row_menu(page, "Plasmablast")
    assert empty[-1] == "Drop" and "Freeze" in empty, empty      # 0.8.2: a place alone is a part saved, the name and color are not: Freeze fills them
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Drop')")
    page.wait_for_selector(_row("Plasmablast"), state="detached")
    assert "order" not in _recipe(page)
    assert _message(page).startswith("Dropped Plasmablast.")


# ------------------------------------------------------------------ Freeze keeps a group through a change of the data (5.1)

TWO = [CELL_TYPE, CONDITION]


def _subset_without_platelets(page):
    """A subset spec (the cells a link's subset shows) in which the 5 Platelet cells are absent and most other groups are not."""
    root, store = page._served
    cell_type = DATA.obs["cell_type"].astype(str).to_numpy()
    import json as _json
    import urllib.parse as _up
    import urllib.request as _ur
    for seed in range(1, 60):
        spec = {"n": 300, "seed": seed, "part": 0}
        with _ur.urlopen(f"{root}/api/v1/data/cells?{_up.urlencode({'dataset_path': store, 'subset': _json.dumps(spec)})}") as r:
            rows = [int(c[4:]) for c in _json.load(r)["cells"]]
        if not any(cell_type[i] == "Platelet" for i in rows):
            return spec
    raise AssertionError("no seed gave a subset without Platelet cells")


def _open_view(page, recipe_extra, subset=None):
    """The same grouping opened again in the link's view, with a subset when one is given: a change of the data."""
    url = _url(page._served, [GA], {GA: _grouping(partitionings=TWO, **recipe_extra)})
    if subset:
        import base64
        import json as _json
        head, enc = url.split("#view=")
        view = _json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
        view["subset"] = subset
        url = head + "#view=" + base64.urlsafe_b64encode(_json.dumps(view).encode()).decode().rstrip("=")
    page.goto("about:blank")                    # a whole new load: the link's view is not a hash change of the page that is open
    page.goto(url)
    _ready(page)
    page.wait_for_selector(f"{A} .cgg-row", timeout=30000)


def _swatch(page, name):
    return page.locator(_row(name)).locator(".cgg-swatch").evaluate("(e) => getComputedStyle(e).backgroundColor")


def _cells(page, name):
    return page.inner_text(f"{_row(name)} .cgg-cells").replace(",", "")


def test_freeze_keeps_a_group_when_the_data_changes_and_an_automatic_group_disappears(page):
    _start(page, partitionings=TWO)
    frozen = "Platelet | " + str(DATA.obs.loc[DATA.obs["cell_type"].astype(str) == "Platelet", "condition"].astype(str).iloc[0])
    full_names = _names(page)
    assert frozen in full_names
    asked = len(page.calls)
    before = _swatch(page, frozen)
    _row_menu(page, frozen)
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Freeze')")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)
    assert page.is_visible(f"{_row(frozen)} .cgg-origin") and page.query_selector(f"{_row(frozen)} .cgg-origin .fa-thumbtack") is None
    assert "Undo" in page.inner_text(f"{A} .cgrp-message")
    waits.expect_stays(lambda: len(page.calls) == asked, "Freeze asks the server for nothing", page=page, seconds=0.8)
    recipe = _recipe(page)
    extra = {"groupOverrides": recipe["groupOverrides"], "order": recipe["order"]}
    assert "keep" not in recipe["groupOverrides"][0] and recipe["groupOverrides"][0]["key"], recipe["groupOverrides"]
    # Freeze pins the group's place: one pinned anchor, and the order is manual now
    assert recipe["order"]["mode"] == "manual" and len(recipe["order"]["anchors"]) == 1 and recipe["order"]["anchors"][0]["pin"] is True, recipe["order"]
    assert _order_button(page) == "Order: manual · 1 moved ▾"
    assert _names(page) == full_names, "nothing moves"
    # the frozen row keeps its place when a rule is chosen and Manual brings the place back
    at = full_names.index(frozen)
    pinned = recipe["order"]["anchors"][0]
    _choose_order(page, "name")
    _choose_order(page, "manual")
    now = _names(page)
    if pinned.get("last"):
        assert now[-1] == frozen, now
    else:
        assert now[now.index(frozen) - 1] == full_names[at - 1], (now, full_names[at - 1])
    # a subset in which no cell has the group: the frozen row stays, "0", with its swatch, and no automatic group has a row
    subset = _subset_without_platelets(page)
    _open_view(page, extra, subset)
    names = _names(page)
    assert frozen in names and _cells(page, frozen) == "0", names
    assert _swatch(page, frozen) == before, "the same swatch color"
    assert [n for n in full_names if n in names] == names, "the same order, the frozen group in its place"
    empty = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].filter((r) => r.querySelector('.cgg-cells').textContent === '0').map((r) => r.querySelector('.cgg-name').textContent)", A)
    assert empty == [frozen], f"only the frozen group is listed with 0 cells, the others (not frozen) are gone: {empty}"
    # the full data again: the group has its cells, with the frozen color
    _open_view(page, extra)
    in_group = ((DATA.obs["cell_type"].astype(str) == "Platelet") & (DATA.obs["condition"].astype(str) == frozen.split(" | ")[1])).sum()
    assert int(_cells(page, frozen)) == in_group > 0 and _swatch(page, frozen) == before
    # Reset: automatic again, so in the subset it is gone
    _row_menu(page, frozen)
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Reset')")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert page.query_selector(f"{_row(frozen)} .cgg-origin:not([hidden])") is None
    _open_view(page, {}, subset)
    assert frozen not in _names(page)


def test_freeze_under_a_rule_starts_a_manual_order_and_says_what_the_order_was(page):
    _start(page, order={"by": "size"})
    names = _names(page)
    _row_menu(page, "NK cell")
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Freeze')")
    until(page, "(id) => !!(window.PanelManager.getPanel(id).getRecipe().order || {}).mode", GA)
    order = _recipe(page)["order"]
    assert order["by"] == "size" and order["mode"] == "manual" and order["anchors"][0]["key"] == ["c:NK cell"] and order["anchors"][0]["pin"] is True, order
    assert _order_button(page) == "Order: manual · 1 moved ▾"
    assert _names(page) == names
    assert "The order is manual now (it was by cells)." in _message(page), _message(page)


def test_a_moved_group_the_data_lacks_stays_listed_with_0_cells_and_drop_puts_it_back_in_its_natural_place(page):
    """A group whose only saved thing is its place is kept like any custom group: a row with 0 cells, Drop to let it go."""
    _start(page, partitionings=TWO)
    full = _names(page)
    moved = "Platelet | " + str(DATA.obs.loc[DATA.obs["cell_type"].astype(str) == "Platelet", "condition"].astype(str).iloc[0])
    assert moved in full and full[0] != moved
    page.evaluate("([s, n]) => { const r = [...document.querySelectorAll(s + ' .cgg-row')].find((x) => x.querySelector('.cgg-name').textContent === n); r.focus(); }", [A, moved])
    page.keyboard.press("Alt+Home")
    until(page, "(s) => document.querySelector(s + ' .cgg-row .cgg-name').textContent !== ''", A)
    order = _recipe(page)["order"]
    assert len(order["anchors"]) == 1 and order["anchors"][0].get("after", 0) is None
    subset = _subset_without_platelets(page)
    _open_view(page, {"order": order}, subset)
    names = _names(page)
    assert moved in names and _cells(page, moved) == "0", names
    assert names[0] == moved, "it keeps its place"
    assert page.query_selector(f"{_row(moved)} .cgg-origin:not([hidden])") is not None, "custom: a place is saved for it"
    _row_menu(page, moved)
    assert page.inner_text(f"{ROWMENU} [data-item='reset'], {ROWMENU} [data-item='drop']").startswith("Drop")
    page.click(f"{ROWMENU} [data-item='drop']")
    page.wait_for_selector(_row(moved), state="detached")
    assert "order" not in _recipe(page)
    _open_view(page, {})
    assert _names(page) == full, "the data is back and the group is at its natural place"


def test_drop_all_next_to_not_in_these_groups_drops_them_in_one_step_and_undo_restores_them(page):
    loose = [{"name": f"Loose {i}", "label": f"Gone {i}"} for i in range(3)]
    _start(page, groupOverrides=loose)
    box = f"{A} .cgg__inactive"
    page.wait_for_selector(f"{box}:not([hidden])")
    button = f"{box} .cgg-dropall"
    assert page.get_attribute(button, "aria-label") == "Drop all 3 groups not in these groups"
    assert page.inner_text(button) == "Drop all"
    assert page.locator(f"{box} .cgg-drop").count() == 3, "the per-row Drop buttons are the only .cgg-drop: Drop all is its own control"
    undo = _undo(page)
    page.click(button)
    page.wait_for_selector(f"{A} .cgg__confirm:not([hidden])")
    assert "Drop 3 settings" in page.inner_text(f"{A} .cgg__confirm-text") or "3 setting" in page.inner_text(f"{A} .cgg__confirm-text")
    page.click(f"{A} .cgg-confirm__go")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert _undo(page) == undo + 1, "one undo step"
    assert page.evaluate("(s) => document.querySelector(s).hidden", box), "nothing is left to drop: the button goes"
    assert _message(page).startswith("3 settings dropped.")
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 3", GA)
    # the menu item stays
    _bulk_menu(page)
    assert page.inner_text(f"{ALL} [data-bulk='empty']").startswith("Drop all empty groups (3)")
    page.keyboard.press("Escape")


def test_freeze_all_makes_every_automatic_group_custom_and_they_stay_through_a_subset(page):
    _start(page, partitionings=TWO)
    full_names = _names(page)
    _bulk_menu(page)
    label = page.inner_text(f"{ALL} [data-bulk='freeze']")
    n = int(label.split("(")[1].rstrip(")"))
    assert n == len(full_names)
    page.click(f"{ALL} [data-bulk='freeze']")
    until(page, f"(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === {n}", GA)
    foot = page.inner_text(f"{A} .cgg__foot").replace("\n", " ").replace("●", "").replace("  ", " ").strip()
    assert foot == f"{n} custom", foot
    extra = {"groupOverrides": _recipe(page)["groupOverrides"]}
    _open_view(page, extra, _subset_without_platelets(page))
    names = _names(page)
    assert sorted(names) == sorted(full_names), "every group is a row, with cells or 0"
    assert any(_cells(page, name) == "0" for name in names)


# ------------------------------------------------------------------ All groups ▾

def test_every_item_shows_its_count_and_is_disabled_at_zero_with_its_title(page):
    _start(page)
    items = _bulk_menu(page)
    assert items["freeze"][0] == "Freeze all (6)" and items["freeze"][1] is False
    assert "Save the name, color and position of every group" in items["freeze"][2], items["freeze"]
    assert items["names"][0] == "Reset group names (0)" and items["names"][1] and items["names"][2] == "No group has a saved name"
    assert items["colors"][0] == "Reset group colors (0)" and items["colors"][1] and items["colors"][2] == "No group has a saved color"
    assert items["order"][1] and items["order"][2] == "No order is saved"
    assert items["all"][1] and items["all"][2] == "Nothing is saved for the groups"
    assert items["empty"][0] == "Drop all empty groups (0)" and items["empty"][1] and items["empty"][2] == "No empty group has anything saved"
    page.keyboard.press("Escape")


def test_reset_names_and_colors_act_from_the_menu_and_are_gone_from_settings(page):
    overrides = [{"name": "B cell", "label": "Bs", "color": "#fedcba"}, {"name": "T cell", "color": "#123456"}]
    _start(page, groupOverrides=overrides)
    page.click(f"{A} .cgrp-settings-btn")
    page.wait_for_selector("[data-popover='settings']", state="visible")
    assert page.query_selector("[data-popover='settings'] .cgrp-group-reset") is None
    assert page.query_selector("[data-popover='settings'] .cgrp-group-names-reset") is None
    page.keyboard.press("Escape")
    undo = _undo(page)
    items = _bulk_menu(page)
    assert items["names"][0] == "Reset group names (1)" and items["colors"][0] == "Reset group colors (2)"
    page.click(f"{ALL} [data-bulk='colors']")
    until(page, "(id) => !(window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).some((o) => o.color)", GA)
    assert _recipe(page)["groupOverrides"] == [{"name": "B cell", "label": "Bs"}]
    assert _undo(page) == undo + 1
    assert _message(page).startswith("Colors of 2 groups reset.")
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='names']")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert _undo(page) == undo + 2
    page.click(f"{A} .cgrp-undo")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1", GA)


def test_reset_order_clears_a_factors_rule_too_and_says_so_beforehand(page):
    _start(page, partitionings=[{**CELL_TYPE, "order": {"by": "name"}}, CONDITION], order={"reverse": True})
    items = _bulk_menu(page)
    assert items["order"][0] == "Reset orderand 1 factor rule", items["order"]
    page.click(f"{ALL} [data-bulk='order']")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().order", GA)
    assert "order" not in _recipe(page)["partitionings"][0]
    assert _message(page).startswith("Order reset.")


def test_drop_all_empty_groups_asks_with_its_counts_escape_cancels_and_undo_restores_it(page):
    _start(page, order=GONE_PAIR,
           groupOverrides=[{"name": "Gone", "key": ["c:Gone"], "label": "Gone cells"}, {"name": "Loose", "label": "x"}])
    undo = _undo(page)
    items = _bulk_menu(page)
    assert items["empty"][0] == "Drop all empty groups (3)", items["empty"]
    page.click(f"{ALL} [data-bulk='empty']")
    page.wait_for_selector(f"{A} .cgg__confirm:not([hidden])")
    until(page, "() => document.activeElement && document.activeElement.classList.contains('cgg-confirm__go')")
    assert page.inner_text(f"{A} .cgg__confirm-text") == "Drop 2 empty groups and 1 setting that match no group? Their names, colors and places go too."
    assert page.get_attribute(f"{A} .cgg__confirm", "role") == "alertdialog"
    page.keyboard.press("Escape")
    page.wait_for_selector(f"{A} .cgg__confirm", state="hidden")
    until(page, "(sel) => document.activeElement === document.querySelector(sel)", f"{A} .cgg__all")
    assert _undo(page) == undo
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='empty']")
    page.click(f"{A} .cgg-confirm__go")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().groupOverrides", GA)
    assert "order" not in _recipe(page)
    assert _undo(page) == undo + 1
    assert _message(page).startswith("2 empty groups dropped.")
    page.click(f"{A} .cgrp-message__undo")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 2", GA)


def test_reset_all_asks_and_leaves_the_factors_and_their_palettes(page):
    kept = {**CELL_TYPE, "levels": ["c:B cell", "c:T cell"], "rest": "other", "colors": {"palette": "Set1"}, "order": {"by": "size"}}
    _start(page, partitionings=[kept], order=GONE_FIRST, groupOverrides=[{"name": "B cell", "key": ["c:B cell"], "label": "Bs"}])
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='all']")
    page.wait_for_selector(f"{A} .cgg__confirm:not([hidden])")
    assert page.inner_text(f"{A} .cgg__confirm-text") == "Reset all 2 saved groups and the order? Every group follows the data again; 1 empty group goes."
    page.click(f"{A} .cgg-confirm__go")
    until(page, "(id) => !window.PanelManager.getPanel(id).getRecipe().order", GA)
    recipe = _recipe(page)
    assert "groupOverrides" not in recipe
    assert recipe["partitionings"][0]["levels"] == ["c:B cell", "c:T cell"] and recipe["partitionings"][0]["colors"] == {"palette": "Set1"}
    assert "order" not in recipe["partitionings"][0]
    assert _message(page).startswith("All groups reset.")


def test_freeze_all_asks_only_above_300_groups(page):
    _start(page)
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='freeze']")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 6", GA)
    assert page.is_hidden(f"{A} .cgg__confirm")
    assert _message(page).startswith("6 groups frozen.")
    foot = page.inner_text(f"{A} .cgg__foot").replace("\n", " ")
    assert foot.count("6 custom") == 1 and "kept" not in foot, foot
    assert page.query_selector(f"{A} .cgg-row .cgg-origin .fa-thumbtack") is None
    assert page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].every((r) => r.querySelector('.cgg-origin') && !r.querySelector('.cgg-origin').hidden)", A)


def test_freeze_all_over_300_groups_says_what_it_adds_to_a_link_then_freezes(page):
    _start(page, partitionings=[MANY])
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='freeze']")
    page.wait_for_selector(f"{A} .cgg__confirm:not([hidden])")
    text = page.inner_text(f"{A} .cgg__confirm-text")
    assert text.startswith("Freeze 1,200 groups with their names and colors? This adds about ") and text.endswith("kB to a share link."), text
    assert page.get_attribute(f"{A} .cgg-confirm__go", "class").count("btn-outline-primary") == 1
    page.click(f"{A} .cgg-confirm__go")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length === 1200", GA)
    assert _message(page).startswith("1,200 groups frozen.")


def test_add_group_and_all_groups_are_not_in_the_cells_in_no_group_view(page):
    kept = {**CELL_TYPE, "levels": ["c:B cell"], "rest": "exclude"}
    _start(page, partitionings=[kept])
    assert not page.is_hidden(f"{A} .cgg__add") and not page.is_hidden(f"{A} .cgg__all")
    page.click(f"{A} .cgrp-nogroup")
    until(page, "(s) => document.querySelector(s + ' .cgg-grid').dataset.view === 'reasons'", A)
    assert page.is_hidden(f"{A} .cgg__add") and page.is_hidden(f"{A} .cgg__all")


# ------------------------------------------------------------------ the dark-theme pairs this package adds (UX 5.3)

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
def test_the_duplicate_warning_and_the_in_place_question_meet_4_5_to_1(page, theme):
    _start(page, order=GONE_FIRST)
    _open_dialog(page)
    page.select_option(f"{DIALOG} .cgg-add__level", "c:B cell")
    got = page.evaluate(CONTRAST, [f"{DIALOG} .cgg-add__status.is-warn", theme])
    assert _ratio(got["color"], got["bg"]) >= 4.5, (theme, "the status box", got)
    page.keyboard.press("Escape")
    _bulk_menu(page)
    page.click(f"{ALL} [data-bulk='empty']")
    page.wait_for_selector(f"{A} .cgg__confirm:not([hidden])")
    got = page.evaluate(CONTRAST, [f"{A} .cgg__confirm-text", theme])
    assert _ratio(got["color"], got["bg"]) >= 4.5, (theme, "the question", got)


# ------------------------------------------------------------------ Freeze saves every part (0.8.2, order-only-custom-082.md 9)

def test_freeze_all_also_freezes_groups_that_are_custom_by_their_place(page):
    _start(page)
    for name, key in (("B cell", "Alt+End"), ("NK cell", "Alt+Home")):
        page.evaluate("([s, n]) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n).focus()", [A, name])
        page.keyboard.press(key)
        until(page, "([s, n, at]) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].map((e) => e.textContent).at(at) === n", [A, name, 0 if key.endswith("Home") else -1])
    before = _names(page)
    rows = len(before)
    asked = len(page.calls)
    items = _bulk_menu(page)
    assert items["freeze"][0] == f"Freeze all ({rows})" and items["freeze"][1] is False, items["freeze"]
    page.click(f"{ALL} [data-bulk='freeze']")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length >= %d" % rows, GA)
    recipe = _recipe(page)
    assert len(recipe["groupOverrides"]) == rows and all(o.get("label") and o.get("color") and o.get("key") for o in recipe["groupOverrides"])
    assert len(recipe["order"]["anchors"]) == rows and all(a.get("pin") for a in recipe["order"]["anchors"])
    assert _names(page) == before, "the list is unchanged"
    titles = page.evaluate("(s) => [...document.querySelectorAll(s + ' .cgg-row')].map((r) => r.getAttribute('title'))", A)
    assert all("Custom: name, color, position" in t for t in titles), titles
    waits.expect_stays(lambda: len(page.calls) == asked, "Freeze all asks the server for nothing", page=page, seconds=0.8)
    again = _bulk_menu(page)
    assert again["freeze"][1] is True and again["freeze"][2] == "Every group is frozen already", again["freeze"]


def test_freeze_is_offered_on_a_partly_custom_row_and_fills_it(page):
    _start(page, groupOverrides=[{"name": "NK cell", "key": ["c:NK cell"], "color": "#123456"}])
    items = _row_menu(page, "NK cell")
    assert "Freeze" in items
    page.click(f"{ROWMENU} [role=menuitem]:has-text('Freeze')")
    until(page, "(id) => { const o = (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).find((e) => e.name === 'NK cell'); return !!o && !!o.label; }", GA)
    entry = _recipe(page)["groupOverrides"][0]
    assert entry["color"] == "#123456", "the color that was saved is kept"
    assert "Custom: name, color, position" in page.get_attribute(_row("NK cell"), "title")
    items = _row_menu(page, "NK cell")
    freeze = page.query_selector(f"{ROWMENU} [role=menuitem]:has-text('Freeze')")
    assert freeze.get_attribute("aria-disabled") == "true" or freeze.is_disabled()


def test_a_frozen_order_holds_and_new_groups_land_below_it(page):
    # T cell is unticked, Freeze all freezes the others, then T cell is ticked: a group new to the frozen order, below the frozen block
    _start(page)
    page.click(f"{A} .az-card[data-index='0'] .az-card__edit")
    page.uncheck("[data-popover='levels'] .cgrp-level[data-id='c:T cell'] input[type=checkbox]")
    page.check("[data-popover='levels'] input.cgrp-rest[value='exclude']")
    _ready(page)
    page.keyboard.press("Escape")
    until(page, "(s) => ![...document.querySelectorAll(s + ' .cgg-row .cgg-name')].some((e) => e.textContent === 'T cell')", A)
    page.click(f"{A} .cgg__all")
    page.wait_for_selector(ALL)
    page.click(f"{ALL} [data-bulk='freeze']")
    until(page, "(id) => (window.PanelManager.getPanel(id).getRecipe().groupOverrides || []).length > 0", GA)
    frozen = _names(page)
    assert "T cell" not in frozen
    page.click(f"{A} .az-card[data-index='0'] .az-card__edit")
    page.check("[data-popover='levels'] .cgrp-level[data-id='c:T cell'] input[type=checkbox]")
    _ready(page)
    page.keyboard.press("Escape")
    until(page, "(s) => [...document.querySelectorAll(s + ' .cgg-row .cgg-name')].some((e) => e.textContent === 'T cell')", A)
    now = _names(page)
    body = frozen
    assert now[:len(body)] == body, "the frozen rows are first, in the frozen order"
    assert now[len(body)] == "T cell", "the group new to the order lands below them"
    assert not page.is_visible(f"{_row('T cell')} .cgg-origin"), "and it is automatic: no mark"
    # a rule makes the frozen places inactive; Manual brings the frozen list back
    _choose_order(page, "size")
    _choose_order(page, "manual")
    assert _names(page)[:len(body)] == body
