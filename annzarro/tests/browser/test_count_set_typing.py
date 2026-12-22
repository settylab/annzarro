"""The pop-over of a Venn or UpSet set is built again at every change and at the end of every drawing (panels/cell-count/sets.js
`paint`, set-typing.js). The focus, and a text being typed, go over to the new one; leaving the field stores the text, as it does
without a rebuild. In Chromium and in WebKit: they differ in what they report of a field that is removed.

Needs Playwright with Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import sys

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_count_set_conditions as sc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

MAC = sys.platform == "darwin"
served = cc.served
CC, GA, S, DRAFT, LEVELS = cc.CC, cc.GA, cc.S, sc.DRAFT, sc.LEVELS
PANEL = f"window.PanelManager.getPanel('{CC}')"
COND = {"source": {"type": "obs", "key": "pseudotime"}, "member": {"op": ">", "value": 0.5}}
OTHER = {"source": {"type": "obs", "key": "score"}, "member": {"op": ">", "value": 0.25}}
NUMBER, GENE = f"{DRAFT} input[data-field='value']", f"{DRAFT} input[data-field='item-search']"
# another set gets a new name: the rows are drawn again, the pop-over with them, `n` times in one task
REBUILD = """(n) => { const p = %s; for (let i = 0; i < n; i++) { const s = p.getConfig().sets;
    window.__names = (window.__names || 0) + 1; p.updateConfig({ sets: [{ ...s[0], name: 'N' + window.__names }, ...s.slice(1)] }); } }""" % PANEL


@pytest.fixture(scope="module", params=["chromium", "webkit"])
def engine(request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        yield browser
        browser.close()


@pytest.fixture
def page(engine):
    context = engine.new_context(viewport={"width": 1500, "height": 1100})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    yield page
    context.close()
    assert not errors, errors


def _sets(page):
    return cc._config(page)["sets"]


def _undo_steps(page):
    return page.evaluate(f"() => {PANEL}._debugState().undo")


def _open_drawn(page, served, sets, grouping=sc.GROUPING):
    cc._open(page, served, {CC: cc._count(mode="venn", sets=sets), GA: grouping}, open_ids=(CC, GA))
    until(page, "([s, n]) => [...document.querySelectorAll(s + ' .ccnt-set__count')].filter(e => e.title).length === n", [S, len(sets)])


def _open_set(page, served, sets, at):
    _open_drawn(page, served, sets)
    page.click(f"{S} .ccnt-set[data-set-index='{at}'] .ccnt-set__letter")
    page.wait_for_selector(DRAFT)


def _type_number(page, text="0.7"):
    page.locator(NUMBER).select_text()
    page.locator(NUMBER).press_sequentially(text)


def _rebuild(page, times=1):
    page.evaluate("(d) => { window.__was = document.querySelector(d); }", DRAFT)
    page.evaluate(REBUILD, times)
    until(page, "(d) => !window.__was.isConnected && !!document.querySelector(d)", DRAFT)


def _focused(page, selector):
    until(page, "(q) => document.activeElement === document.querySelector(q)", selector)


def _outside(page):
    page.mouse.click(1490, 1090)


def test_space_twice_ticks_a_level_and_unticks_it(page, served):
    _open_set(page, served, [LEVELS, COND], 0)
    level = page.locator(f"{DRAFT} .ccnt-set__levels input:not(:checked)").first.get_attribute("value")
    box = f"{DRAFT} .ccnt-set__levels input[value='{level}']"
    page.locator(box).focus()
    page.keyboard.press("Space")
    until(page, f"(l) => {PANEL}.getConfig().sets[0].member.levels.includes(l)", level)
    _focused(page, box)
    page.keyboard.press("Space")
    until(page, f"(l) => !{PANEL}.getConfig().sets[0].member.levels.includes(l)", level)
    _focused(page, box)


def test_the_arrow_keys_go_on_through_the_operators(page, served):
    _open_set(page, served, [LEVELS, COND], 1)
    op = f"{DRAFT} select[data-field='op']"
    page.locator(op).focus()
    for want in (">=", "<"):
        if MAC:             # the key opens the list there: the choice is made without it, and the focus has to stay all the same
            page.select_option(op, want)
        else:
            page.keyboard.press("ArrowDown")
        until(page, f"(o) => {PANEL}.getConfig().sets[1].member.op === o", want)
        _focused(page, op)


def test_a_number_stored_with_enter_can_be_typed_on(page, served):
    _open_set(page, served, [LEVELS, COND], 1)
    _type_number(page)
    page.keyboard.press("Enter")
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.7")
    _focused(page, NUMBER)
    page.keyboard.press("End")
    page.keyboard.type("5")
    page.keyboard.press("Enter")
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.75")


@pytest.mark.parametrize("leave", ["tab", "outside"])
def test_a_number_kept_over_the_end_of_a_drawing_is_stored_on_leaving_and_undone_alone(page, served, leave):
    sc._draw_held_while(page, served, lambda: _type_number(page))
    assert _sets(page)[1]["member"]["value"] == 0.5, "an unfinished number is not stored"
    steps = _undo_steps(page)
    page.keyboard.press("Tab") if leave == "tab" else _outside(page)
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.7")
    assert _undo_steps(page) == steps + 1
    page.click(f"{S} .ccnt-undo")
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.5")
    assert _sets(page)[1]["source"]["key"] == "score", "Undo takes back the number, not the column chosen before it"


def test_the_number_of_a_new_condition_set_adds_it_on_leaving(page, served):
    _open_drawn(page, served, [LEVELS, COND])
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    page.wait_for_selector(f"{DRAFT} .axis-type-select option[value='obs']", state="attached")
    page.select_option(f"{DRAFT} .axis-type-select", "obs")
    page.select_option(f"{DRAFT} .axis-key-select", "score")
    _type_number(page, "0.3")
    _rebuild(page)
    _focused(page, NUMBER)
    assert len(_sets(page)) == 2
    page.keyboard.press("Tab")
    until(page, f"() => {PANEL}.getConfig().sets.length === 3")
    made = _sets(page)[2]
    assert made["source"]["key"] == "score" and made["member"] == {"op": ">", "value": 0.3}, made


def test_what_is_typed_outlives_two_rebuilds_in_one_task(page, served):
    _open_set(page, served, [LEVELS, COND], 1)
    _type_number(page)
    page.keyboard.press("Shift+ArrowLeft")
    _rebuild(page, 2)
    _focused(page, NUMBER)
    assert page.evaluate("(q) => { const e = document.querySelector(q); return [e.value, e.selectionStart, e.selectionEnd, e.selectionDirection]; }",
                         NUMBER) == ["0.7", 2, 3, "backward"]
    page.keyboard.press("Enter")
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.7")
    _focused(page, NUMBER)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    page.locator(GENE).press_sequentially("GENE01")
    _rebuild(page, 2)
    _focused(page, GENE)
    assert page.input_value(GENE) == "GENE01"
    until(page, "(d) => document.querySelectorAll(d + ' .name-picker-option').length === 10", DRAFT)


def test_the_number_typed_for_a_set_that_goes_is_not_given_to_the_next_one(page, served):
    _open_set(page, served, [LEVELS, COND, OTHER], 1)
    _type_number(page)
    page.evaluate(f"() => {{ const p = {PANEL}; const s = p.getConfig().sets; p.updateConfig({{ sets: [s[0], s[2]] }}); }}")
    until(page, "(q) => (document.querySelector(q) || {}).value === '0.25'", NUMBER)
    _focused(page, NUMBER)
    page.keyboard.press("Tab")
    until(page, "(s) => [...document.querySelectorAll(s + ' .ccnt-set__count')].filter(e => e.title).length === 2", S)
    assert [s["source"]["key"] for s in _sets(page)] == ["cell_type", "score"] and _sets(page)[1]["member"]["value"] == 0.25


def test_the_filter_of_a_long_list_of_groups_is_kept(page, served):
    many = {**sc.GROUPING, "partitionings": [{"source": {"type": "obs", "key": "many"}}]}
    _open_drawn(page, served, [LEVELS, COND], many)
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='group']")
    page.select_option(f"{DRAFT} select[data-field='grouping']", GA)
    field = f"{DRAFT} input.group-filter"
    page.locator(field).press_sequentially("1")
    shown = "(d) => [...document.querySelectorAll(d + ' select[data-field=\"group\"] option')].filter(o => !o.hidden).length"
    before, every = page.evaluate(shown, DRAFT), page.locator(f"{DRAFT} select[data-field='group'] option").count()
    assert 1 < before < every
    _rebuild(page)
    _focused(page, field)
    assert page.input_value(field) == "1" and page.evaluate(shown, DRAFT) == before


# what takes the pop-over away without the number being confirmed
GONE = {
    "escape": lambda page: page.keyboard.press("Escape"),
    "mode": lambda page: page.evaluate(f"() => {PANEL}.updateConfig({{ mode: 'bar' }})"),
    "panel": lambda page: page.evaluate(f"() => {PANEL}.cleanup()"),
}
# what confirms it: the field is left for something else, or Enter
CONFIRM = {
    "enter": lambda page: page.keyboard.press("Enter"),
    "tab": lambda page: page.keyboard.press("Tab"),
    "outside": _outside,
    "button": lambda page: page.click(f"{DRAFT} .az-popover-close"),
    "letter": lambda page: page.click(f"{S} .ccnt-set[data-set-index='0'] .ccnt-set__letter"),
}


@pytest.mark.parametrize("rebuilt", [0, 1], ids=["as typed", "kept over a rebuild"])
@pytest.mark.parametrize("gone", GONE)
def test_a_number_not_confirmed_is_not_stored_when_the_pop_over_goes(page, served, gone, rebuilt):
    """Chromium stored the half typed number: it reports a change of a field that is removed. WebKit does not."""
    _open_set(page, served, [LEVELS, COND], 1)
    _type_number(page)
    if rebuilt:
        _rebuild(page)
        _focused(page, NUMBER)
    page.evaluate(f"() => {{ window.__panel = {PANEL}; }}")
    GONE[gone](page)
    until(page, "(d) => !document.querySelector(d)", DRAFT)
    assert page.evaluate("() => window.__panel.getConfig().sets[1].member") == COND["member"]
    if gone != "escape":
        return
    page.click(f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__letter")
    until(page, "(q) => (document.querySelector(q) || {}).value === '0.5'", NUMBER)
    _type_number(page)                                                  # the pop-over opened again takes a number as before
    page.keyboard.press("Enter")
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.7")


@pytest.mark.parametrize("rebuilt", [0, 1], ids=["as typed", "kept over a rebuild"])
@pytest.mark.parametrize("confirm", CONFIRM)
def test_a_number_confirmed_is_stored_as_one_step(page, served, confirm, rebuilt):
    _open_set(page, served, [LEVELS, COND], 1)
    _type_number(page)
    if rebuilt:
        _rebuild(page)
        _focused(page, NUMBER)
    steps = _undo_steps(page)
    CONFIRM[confirm](page)
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.7")
    assert _undo_steps(page) == steps + 1


def test_escape_adds_no_condition_set_from_a_number_not_confirmed(page, served):
    _open_drawn(page, served, [LEVELS, COND])
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    page.wait_for_selector(f"{DRAFT} .axis-type-select option[value='obs']", state="attached")
    page.select_option(f"{DRAFT} .axis-type-select", "obs")
    page.select_option(f"{DRAFT} .axis-key-select", "score")
    _type_number(page, "0.3")
    page.keyboard.press("Escape")
    until(page, "(d) => !document.querySelector(d)", DRAFT)
    assert len(_sets(page)) == 2


@pytest.mark.parametrize("times", [1, 2])
def test_the_regular_expression_button_stays_on_over_a_rebuild(page, served, times):
    _open_set(page, served, [LEVELS, COND], 1)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    button, options = f"{DRAFT} .name-picker-regex", "([d, n]) => document.querySelectorAll(d + ' .name-picker-option').length === n"
    page.locator(GENE).press_sequentially("GENE01[78]")
    page.click(button)
    until(page, options, [DRAFT, 2])
    _rebuild(page, times)
    _focused(page, GENE)
    assert page.input_value(GENE) == "GENE01[78]" and page.get_attribute(button, "aria-pressed") == "true"
    until(page, options, [DRAFT, 2])
    page.click(button)                                                  # and it still goes off when pressed
    assert page.get_attribute(button, "aria-pressed") == "false"
    _rebuild(page, times)
    _focused(page, GENE)
    assert page.get_attribute(button, "aria-pressed") == "false"


def _press(page, selector, inset=0):
    """Click a free place of `selector` with the mouse, where the page cancels the browser's default: the field keeps the focus."""
    at = page.evaluate("""([q, inset]) => { const e = document.querySelector(q), r = e.getBoundingClientRect();
        for (let y = r.bottom - 12 - inset * r.height; y > r.top; y -= 4) for (let x = r.right - 12 - inset * r.width; x > r.left; x -= 6) {
            const hit = document.elementFromPoint(x, y);
            if (hit && e.contains(hit) && !hit.closest('input, button, select, a, .modebar')) return [x, y]; }
        return null; }""", [selector, inset])
    assert at, f"a free place in {selector}"
    page.mouse.move(*at)
    page.mouse.down()
    assert page.evaluate("() => document.activeElement.matches(\"[data-popover='set-definition'] input\")"), "the field keeps the focus"
    page.mouse.up()


def _by_script(selector):
    """A click with no pointer, as an assistive device may send it: the focus stays where it is."""
    return lambda page: page.evaluate("(q) => document.querySelector(q).click()", selector)


# the pop-over is left for something else, and the field has the focus until it is removed
KEEPS_FOCUS = {
    "plot": lambda page: _press(page, f"{S} .ccnt-plot .nsewdrag", inset=0.5),    # in its middle: it may still be drawn anew, and its edge moves
    "header": lambda page: _press(page, f"{S} :has(> .tile-title)"),
    "button": _by_script(f"{DRAFT} .az-popover-close"),
    "its letter": _by_script(f"{S} .ccnt-set[data-set-index='1'] .ccnt-set__letter"),
    "another letter": _by_script(f"{S} .ccnt-set[data-set-index='0'] .ccnt-set__letter"),
}
NEW_SET = ["plot", "header", "button"]


@pytest.mark.parametrize("rebuilt", [0, 1], ids=["as typed", "kept over a rebuild"])
@pytest.mark.parametrize("leave", KEEPS_FOCUS)
def test_a_number_is_stored_when_the_pop_over_is_left_with_the_focus_in_the_field(page, served, leave, rebuilt):
    """No change is reported before the field is removed: the pop-over closed and the number was gone without a word."""
    _open_set(page, served, [LEVELS, COND], 1)
    _type_number(page)
    if rebuilt:
        _rebuild(page)
        _focused(page, NUMBER)
    steps = _undo_steps(page)
    KEEPS_FOCUS[leave](page)
    until(page, f"() => {PANEL}.getConfig().sets[1].member.value === 0.7")
    assert _undo_steps(page) == steps + 1


@pytest.mark.parametrize("leave", NEW_SET)
def test_a_new_condition_set_is_added_when_it_is_left_with_the_focus_in_the_field(page, served, leave):
    _open_drawn(page, served, [LEVELS, COND])
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='condition']")
    page.wait_for_selector(f"{DRAFT} .axis-type-select option[value='obs']", state="attached")
    page.select_option(f"{DRAFT} .axis-type-select", "obs")
    page.select_option(f"{DRAFT} .axis-key-select", "score")
    _type_number(page, "0.3")
    KEEPS_FOCUS[leave](page)
    until(page, f"() => {PANEL}.getConfig().sets.length === 3")
    assert _sets(page)[2]["source"]["key"] == "score" and _sets(page)[2]["member"] == {"op": ">", "value": 0.3}


@pytest.mark.parametrize("leave", [*NEW_SET, "escape"])
def test_a_new_neighbors_set_is_added_when_it_is_left_and_not_by_escape(page, served, leave):
    """The cell is all such a draft has: it is taken before an empty draft is dropped."""
    _open_drawn(page, served, [LEVELS, COND])
    page.click(f"{S} .ccnt-sets__add")
    page.click(".cgrp-add-menu [data-entry='neighbors']")
    page.locator(f"{DRAFT} input[data-field='cell']").press_sequentially("CELL0005")
    if leave == "escape":
        page.keyboard.press("Escape")
        until(page, "(d) => !document.querySelector(d)", DRAFT)
        assert len(_sets(page)) == 2
        return
    KEEPS_FOCUS[leave](page)
    until(page, f"() => {PANEL}.getConfig().sets.length === 3")
    assert _sets(page)[2]["source"]["type"] == "obsp" and _sets(page)[2]["source"]["column"] == "CELL0005"


def test_the_regular_expression_button_pressed_by_keyboard_keeps_the_text_over_a_rebuild(page, served):
    _open_set(page, served, [LEVELS, COND], 1)
    page.select_option(f"{DRAFT} .axis-type-select", "layer")
    button, options = f"{DRAFT} .name-picker-regex", "([d, n]) => document.querySelectorAll(d + ' .name-picker-option').length === n"
    page.locator(GENE).press_sequentially("GENE01[78]")
    # Safari on a Mac goes past buttons with Tab, and to them with Option and Tab
    page.keyboard.press("Alt+Tab" if MAC and page.context.browser.browser_type.name == "webkit" else "Tab")
    _focused(page, button)
    page.keyboard.press("Space")
    until(page, options, [DRAFT, 2])
    _focused(page, GENE)
    _rebuild(page)
    _focused(page, GENE)
    assert page.input_value(GENE) == "GENE01[78]" and page.get_attribute(button, "aria-pressed") == "true"
    until(page, options, [DRAFT, 2])
