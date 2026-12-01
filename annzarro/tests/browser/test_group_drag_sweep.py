"""Dragging a group's grip in a Cell Grouping's list lands the row where the drop line showed, for every (entry, target) pair, in
orders with a group that is off, a group with 0 cells, a custom entry and the collected small group, and for two drags in a row
(operator, 2026-12-01: about 1 move in 5 did not land where the line was, depending on the entry and the order).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_grouping_panel import A, CELL_TYPE, GA, served, page  # noqa: E402,F401
from annzarro.tests.browser.test_grouping_moves import (  # noqa: E402
    PLASMA_FIRST, ROW, _drag, _focus_row, _names, _row, _settled, _start)

OFF_NK = [{"name": "NK cell", "key": ["c:NK cell"], "off": True}]
CUSTOM = [{"name": "T cell", "key": ["c:T cell"], "label": "T lymphocytes"}]
SETUPS = {
    "plain": {},
    "one off": {"groupOverrides": OFF_NK},
    "empty row": {"order": PLASMA_FIRST},
    "custom and off": {"groupOverrides": OFF_NK + CUSTOM, "order": PLASMA_FIRST},
    "small group": {"small": {"threshold": 10, "mode": "collect"}},
}


def _expect(names, src, dst, movable):
    want = [n for i, n in enumerate(names) if i != src]
    want.insert(dst, names[src])
    return want


@pytest.fixture(autouse=True)
def _remember_server(page, served):
    page._served = served


@pytest.mark.parametrize("setup", list(SETUPS))
def test_every_entry_lands_where_the_line_showed(page, setup):
    _start(page, **SETUPS[setup])
    names = _names(page)
    movable = len([n for n in names if not n.startswith("Small groups")])
    bad = []
    for src in range(movable):
        for dst in range(movable):
            if src == dst:
                continue
            names = _names(page)
            shown = {"hidden": False, "y": (dst if dst < src else dst + 1) * ROW}
            line = _drag(page, names[src], names[dst], 14, want=shown)
            want = _expect(names, src, dst, movable)
            try:
                _settled(page, want)
            except Exception:
                bad.append((src, dst, line, names, _names(page)))
                continue
            if line != shown:
                bad.append((src, dst, line, shown))
    assert not bad, bad[:6]


def test_two_drags_without_waiting_both_land(page):
    _start(page)
    names = _names(page)
    l1 = _drag(page, names[0], names[3], 14, want={"hidden": False, "y": 4 * ROW})
    mid = _names(page)
    l2 = _drag(page, names[5], mid[0], 14, want={"hidden": False, "y": 0})
    want = [names[5], names[1], names[2], names[3], names[0], names[4]]
    try:
        _settled(page, want)
    except AssertionError:
        raise AssertionError((l1, mid, l2, _names(page), want))


def _line_to_list(names, src, line):
    """The list a drop line at `line['y']` (a gap number) asks for, from the list `names` and the dragged index `src`."""
    gap = line["y"] // ROW
    to = gap if gap <= src else gap - 1
    out = [n for i, n in enumerate(names) if i != src]
    out.insert(to, names[src])
    return out


@pytest.mark.parametrize("setup", ["plain", "custom and off"])
@pytest.mark.parametrize("seed", [1, 2])
def test_random_drags_land_where_the_line_was_when_released(page, setup, seed):
    """Random sources, targets, heights in the target, speeds and releases (some at once, some after the line settled): whatever the
    last drop line said at the release is the list afterwards, drag after drag with no wait between them."""
    import random
    rnd = random.Random(seed)
    _start(page, **SETUPS[setup])
    movable = len(_names(page))
    bad = []
    for n in range(24):
        names = _names(page)
        src, dst = rnd.sample(range(movable), 2)
        line = _drag(page, names[src], names[dst], rnd.choice([1, 5, 14, 22, 27]), steps=rnd.choice([1, 2, 5, 15]))
        if not line or line["hidden"]:
            continue
        want = _line_to_list(names, src, line)
        if want == names:
            continue
        try:
            _settled(page, want)
        except AssertionError:
            bad.append((n, src, dst, line, names, _names(page)))
            break
    assert not bad, bad


@pytest.mark.parametrize("src,dst", [(1, 0), (0, 1), (2, 0), (0, 2), (3, 1), (1, 3)], ids=lambda v: str(v))
def test_a_release_the_moment_the_pointer_enters_a_row_lands_there(page, src, dst):
    """A browser sends a dragenter when the pointer enters another element, and a drop that follows it before the next dragover is
    accepted only when the dragenter was cancelled too (operator: the row often snapped back, or landed one place off, and a few
    tries worked). No settling nudge here: the button goes up right after the move onto the target row."""
    _start(page)
    names = _names(page)
    g = page.locator(f"{_row(names[src])} .cgg-grip").bounding_box()
    page.mouse.move(g["x"] + g["width"] / 2, g["y"] + g["height"] / 2)
    page.mouse.down()
    t = page.locator(_row(names[dst])).bounding_box()
    page.mouse.move(t["x"] + 40, t["y"] + 14, steps=1)
    page.mouse.up()
    _settled(page, _expect(names, src, dst, len(names)))


PREAMBLE = """([s, from, a]) => {
    const row = (n) => [...document.querySelectorAll(s + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === n);
    const dt = new DataTransfer();
    const at = (el, dy) => { const r = el.getBoundingClientRect(); return { clientX: r.left + 40, clientY: r.top + dy, bubbles: true, cancelable: true, dataTransfer: dt }; };
    const grip = row(from).querySelector('.cgg-grip');
    const g = grip.getBoundingClientRect();
    grip.dispatchEvent(new DragEvent('dragstart', { clientX: g.left + 5, clientY: g.top + 5, bubbles: true, cancelable: true, dataTransfer: dt }));
    window.__drag = { row, dt, at };
"""


def test_a_dragenter_over_the_list_is_cancelled_too_so_the_drop_is_never_refused(page):
    """A browser takes a drop only where the dragenter was cancelled as well as the dragover; a release just after the pointer enters a
    row is then a drop, where it snapped back to its place."""
    _start(page)
    names = _names(page)
    got = page.evaluate(PREAMBLE + """
    const e = new DragEvent('dragenter', at(row(a), 14));
    row(a).dispatchEvent(e);
    return e.defaultPrevented; }""", [A, names[3], names[1]])
    assert got is True


def test_a_drop_takes_the_place_the_row_under_the_line_has_when_the_drop_comes(page):
    """The line was drawn over row B; before the release the list changed (a move from the keyboard). The drop puts the dragged row where
    B is now, not at the index B had."""
    _start(page)
    names = _names(page)
    page.evaluate(PREAMBLE + """
    row(a).dispatchEvent(new DragEvent('dragover', at(row(a), 14)));
    return true; }""", [A, names[4], names[1]])
    _focus_row(page, names[0])
    page.keyboard.press("Alt+ArrowDown")                       # B cell goes below T cell: T cell, B cell, ...
    _settled(page, [names[1], names[0]] + names[2:])
    page.evaluate("""(s) => { const { row, at } = window.__drag; const el = row(%s);
        el.dispatchEvent(new DragEvent('drop', at(el, 14))); }""" % repr(names[1]), A)
    # T cell is first now; the dragged row takes its place
    _settled(page, [names[4], names[1], names[0]] + names[2:4] + names[5:])


MESSY = {"mode": "manual", "anchors": [{"key": [f"c:{n}"], "last": True} for n in ("B cell", "NK cell", "Dendritic")]}


RECIPE_ORDER = "(id) => window.PanelManager.getPanel(id).getRecipe().order"


def _anchors_are_settled(page, where, width=1):
    """The anchors of the groups on screen (keys `width` levels long): the held ones of groups the data lacks are not a row's place."""
    anchors = [a for a in ((page.evaluate(RECIPE_ORDER, GA) or {}).get("anchors") or []) if len(a["key"]) == width]
    assert len([a for a in anchors if a.get("last")]) <= 1, (where, anchors)
    assert len([a for a in anchors if "after" in a and a["after"] is None]) <= 1, (where, anchors)
    afters = [tuple(a["after"]) for a in anchors if a.get("after")]
    assert len(afters) == len(set(afters)), (where, anchors)


def test_a_stored_order_with_several_last_anchors_is_settled_on_load_and_looks_the_same(page):
    _start(page, order=MESSY)
    assert _names(page) == ["T cell", "Monocyte", "Platelet", "B cell", "NK cell", "Dendritic"]
    _anchors_are_settled(page, "load")


def test_after_adding_a_factor_the_anchors_stay_settled_and_a_drag_lands_where_the_line_shows(page):
    _start(page, order=MESSY)
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({source: {type: 'obs', key: 'condition'}})", GA)
    page.wait_for_function("(s) => document.querySelectorAll(s + ' .cgg-row').length === 12", arg=A)
    _anchors_are_settled(page, "after adding a factor", 2)
    bad = []
    for src, dst in [(0, 11), (11, 0), (5, 2), (2, 5), (7, 7 + 3), (9, 1), (4, 10), (10, 4), (3, 0), (0, 1)]:
        names = _names(page)
        shown = {"hidden": False, "y": (dst if dst < src else dst + 1) * ROW}
        line = _drag(page, names[src], names[dst], 14, want=shown)
        try:
            _settled(page, _expect(names, src, dst, len(names)))
        except AssertionError:
            bad.append((src, dst, line, names, _names(page)))
            break
        _anchors_are_settled(page, f"drag {src} -> {dst}", 2)
    assert not bad, bad


def test_three_groups_dragged_to_first_leave_one_first_and_each_lands_where_the_line_was(page):
    """The operator's repro: drag a group to the first place, then a second, then a third. Each drop is the line, and only one anchor is
    first (the others chained after it), also once a factor is added and the old ones are only records."""
    _start(page)
    for name in ("Platelet", "Monocyte", "NK cell"):
        names = _names(page)
        line = _drag(page, name, names[0], 3, want={"hidden": False, "y": 0})
        assert line == {"hidden": False, "y": 0}, line
        _settled(page, [name] + [n for n in names if n != name])
        _anchors_are_settled(page, f"{name} to first")
    firsts = [a for a in page.evaluate(RECIPE_ORDER, GA)["anchors"] if a.get("after", 0) is None]
    assert len(firsts) == 1
    page.evaluate("(id) => window.PanelManager.getPanel(id).addFactor({source: {type: 'obs', key: 'condition'}})", GA)
    page.wait_for_function("(s) => document.querySelectorAll(s + ' .cgg-row').length === 12", arg=A)
    _anchors_are_settled(page, "after the factor", 1)


def test_an_empty_row_is_a_row_in_drags_to_first_and_last_and_in_the_settling(page):
    """A group with 0 cells (Plasmablast, held by its anchor alone) is a row: it is dragged to the end and back to the top, and the other
    rows are dragged to first and last across it; each drop is the line and the anchors of the rows stay one first, one last."""
    _start(page, order={"mode": "manual", "anchors": [{"key": ["c:Plasmablast"], "after": None}, {"key": ["c:NK cell"], "after": None}]})
    assert "Plasmablast" in _names(page)
    _anchors_are_settled(page, "load")
    steps = [("Plasmablast", -1), ("Plasmablast", 0), ("Platelet", 0), ("T cell", -1), ("Plasmablast", -1), ("B cell", 0)]
    for name, to in steps:
        names = _names(page)
        src = names.index(name)
        dst = len(names) - 1 if to < 0 else to
        line = _drag(page, name, names[dst], 14, want={"hidden": False, "y": (dst if dst < src else dst + 1) * ROW})
        assert line["hidden"] is False
        _settled(page, _expect(names, src, dst, len(names)))
        _anchors_are_settled(page, f"{name} -> {dst}")
