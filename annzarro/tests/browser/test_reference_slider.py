"""The Box and Violin reference line is a slider with a step box (design 0.9.1, section 4b), in the Values pop-over.

With no line the thumb is hollow and says "No line"; a drag draws the line live, hides the pop-over past four pixels and is one undo step;
double-click on the thumb removes the line; the box steps one notch of the slider and an empty one steps from where the thumb stands.
"""
from annzarro.tests.browser.test_cell_gene_box_options import (  # noqa: F401  (fixtures too)
    P, REF, VALUES, _open_box, _open_values, _redrawn, _stored, page, served)
from annzarro.tests.browser.test_memory_guard import until

THUMB = f"{VALUES} .az-rs__input[data-thumb='ref']"
POP_PEEK = "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')"


def _thumb_at(page):
    return page.evaluate("""(s) => { const input = document.querySelector(s); const r = input.getBoundingClientRect();
        return { x: r.left + 10 + (r.width - 20) * Number(input.value) / 1000, y: r.top + r.height / 2 }; }""", THUMB)


def _undo(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P)


def test_no_line_is_a_hollow_thumb_that_says_so_and_a_drag_draws_it_in_one_step(page, served):
    _open_box(page, served)
    _open_values(page)
    assert page.get_attribute(THUMB, "aria-valuetext") == "No line"
    assert "az-rs__input--auto" in page.get_attribute(THUMB, "class")
    steps = _undo(page)
    t = _thumb_at(page)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 20):
        page.mouse.move(t["x"] + 4 * k, t["y"])
    until(page, POP_PEEK, timeout=20)
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1")                  # the line follows the thumb
    assert _undo(page) == steps, "a preview is no step"
    page.mouse.up()
    until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [P, steps + 1], timeout=20)
    value = _stored(page, "valueRef")
    assert isinstance(value, (int, float))
    assert float(page.input_value(REF)) == value
    # double-click on the thumb takes the line away again: one step, nothing stored
    page.dispatch_event(THUMB, "dblclick")            # the native thumb sits under the track in a real pointer test; the app listens on the input
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().valueRef === undefined", P, timeout=20)
    _redrawn(page, "(p) => !(p.layout.shapes || []).length")
    assert page.get_attribute(THUMB, "aria-valuetext") == "No line"


def test_the_box_steps_a_notch_from_where_the_hollow_thumb_stands_and_never_by_one(page, served):
    _open_box(page, served)
    _open_values(page)
    assert page.locator(f"{REF} ~ .az-notch-up").count() == 1
    page.focus(REF)
    page.keyboard.press("ArrowUp")
    until(page, "(id) => Number.isFinite(window.PanelManager.getPanel(id).getConfig().valueRef)", P, timeout=20)
    one = _stored(page, "valueRef")
    assert page.get_attribute(THUMB, "aria-valuetext") != "No line"
    page.keyboard.press("ArrowDown")
    until(page, "([id, v]) => window.PanelManager.getPanel(id).getConfig().valueRef < v", [P, one], timeout=20)
    assert abs(one - _stored(page, "valueRef")) < 1.0, "one notch of the axis, not a step of 1"


# ------------------------------------------------------------------ the tick box (0.9.1 amendment 2026-12-10)

TICK = f"{VALUES} [data-option='valueRefOn']"
SHAPES = "(p) => (p.layout.shapes || []).length"


def _keys(page):
    return page.evaluate("(id) => { const c = window.PanelManager.getPanel(id).getConfig(); return { ref: c.valueRef, off: c.valueRefOff }; }", P)


def test_unticking_hides_the_line_and_keeps_its_value_through_a_link_and_removing_the_value_forgets_it(page, served):
    _open_box(page, served, valueRef=0.5)
    _open_values(page)
    assert page.is_checked(TICK) and float(page.input_value(REF)) == 0.5
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1")
    steps = _undo(page)
    page.uncheck(TICK)
    _redrawn(page, "(p) => !(p.layout.shapes || []).length")
    assert _keys(page) == {"ref": 0.5, "off": True}, "off, the value kept"
    assert _undo(page) == steps + 1, "one undo step"
    assert float(page.input_value(REF)) == 0.5 and page.get_attribute(THUMB, "aria-valuetext") == "Off, at 0.5"
    # a link that carries it opens off, with the value in the box; ticking brings the line back at that value
    _open_box(page, served, valueRef=0.5, valueRefOff=True)
    _open_values(page)
    assert not page.is_checked(TICK) and float(page.input_value(REF)) == 0.5
    _redrawn(page, "(p) => !(p.layout.shapes || []).length")
    page.check(TICK)
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1")
    assert _keys(page) == {"ref": 0.5, "off": None}
    # dragging or typing while it is off sets the value and ticks the box in the same step
    page.uncheck(TICK)
    steps = _undo(page)
    page.fill(REF, "0.25")
    page.press(REF, "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().valueRef === 0.25", P, timeout=20)
    assert page.is_checked(TICK) and _keys(page) == {"ref": 0.25, "off": None} and _undo(page) == steps + 1
    # emptying the box removes the value: off with no value, forgotten by a link; the next tick starts from the resting place
    page.fill(REF, "")
    page.press(REF, "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().valueRef === undefined", P, timeout=20)
    assert not page.is_checked(TICK) and _keys(page) == {"ref": None, "off": None}
    _open_box(page, served)
    _open_values(page)
    assert not page.is_checked(TICK) and page.input_value(REF) == ""
    page.check(TICK)
    until(page, "(id) => Number.isFinite(window.PanelManager.getPanel(id).getConfig().valueRef)", P, timeout=20)
    assert _stored(page, "valueRef") != 0.25


def test_the_tick_box_and_its_slider_work_in_a_swarm_of_single_cells_and_the_row_fits_a_narrow_pop_over(page, served):
    from annzarro.tests.browser.test_cell_gene_swarm_log import _open_swarm
    _open_swarm(page, served, genes=4, boxes="gene_cells", cells="groups")
    _open_values(page)
    assert page.is_visible(TICK) and not page.is_checked(TICK)
    page.check(TICK)
    _redrawn(page, "(p) => (p.layout.shapes || []).length === 1")
    assert page.is_checked(TICK)
    page.uncheck(TICK)
    _redrawn(page, "(p) => !(p.layout.shapes || []).length")
    assert _keys(page)["off"] is True
    # the slider sits on its own line below the title, and the pop-over scrolls neither way
    box = page.evaluate("""(v) => { const t = document.querySelector(v + " [data-option='valueRefOn']").getBoundingClientRect();
        const s = document.querySelector(v + " .cgene-refline .az-rs").getBoundingClientRect(); const pop = document.querySelector(v);
        return { titleBottom: t.bottom, sliderTop: s.top, over: pop.scrollWidth - pop.clientWidth }; }""", VALUES)
    assert box["sliderTop"] >= box["titleBottom"] - 1 and box["over"] <= 1, box
    page.set_viewport_size({"width": 360, "height": 800})
    narrow = page.evaluate("(v) => { const pop = document.querySelector(v); return pop.scrollWidth - pop.clientWidth; }", VALUES)
    assert narrow <= 1, "no sideways scroll"
