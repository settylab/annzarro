"""The colour Center is a slider with a step box (design 0.9.1, section 4a), in the Cell-Gene Plot's Values pop-over.

A drag hides the pop-over past four pixels and is one undo step; Escape cancels; the line and its box are out of use with a map that is
not diverging and gone for Box and Violin; an empty Center shows a hollow thumb.
"""
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_range_controls import P, POP, TP, _box, _cfg, _gene, page, served  # noqa: F401  (fixtures)

THUMB = f"{POP} .az-rs__input[data-thumb='center']"


def _thumb_at(page):
    return page.evaluate("""(s) => { const input = document.querySelector(s); const r = input.getBoundingClientRect();
        return { x: r.left + 10 + (r.width - 20) * Number(input.value) / 1000, y: r.top + r.height / 2 }; }""", THUMB)


def _undo(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", P)


def test_a_drag_hides_the_pop_over_and_is_one_undo_step_and_escape_cancels(page, served):
    _gene(page, served, colorScale="RdBu")
    steps = _undo(page)
    t = _thumb_at(page)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 20):
        page.mouse.move(t["x"] + 3 * k, t["y"])
    until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')", timeout=20)
    assert _undo(page) == steps, "a preview is no step"
    page.mouse.up()
    until(page, "([id, n]) => window.PanelManager.getPanel(id)._debugState().undo === n", [P, steps + 1], timeout=20)
    dragged = _cfg(page, "center")
    assert isinstance(dragged, (int, float)), dragged
    assert float(page.input_value(_box(page, "center"))) == dragged, "the box shows the committed value"
    # Escape in a second drag puts everything back
    t = _thumb_at(page)
    page.mouse.move(t["x"], t["y"])
    page.mouse.down()
    for k in range(1, 15):
        page.mouse.move(t["x"] - 5 * k, t["y"])
    until(page, "() => document.querySelector(\"[data-popover='color']\").classList.contains('az-popover--peek')", timeout=20)
    page.keyboard.press("Escape")
    page.mouse.up()
    assert page.is_visible(POP)
    assert _undo(page) == steps + 1 and _cfg(page, "center") == dragged


def test_an_empty_center_is_a_hollow_thumb_and_the_reset_returns_to_it(page, served):
    _gene(page, served, colorScale="RdBu", center=2)
    assert "az-rs__input--auto" not in page.get_attribute(THUMB, "class")
    page.click(f"{POP} [data-option='colorRange']")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().center === undefined", P, timeout=20)
    until(page, "([s]) => document.querySelector(s).classList.contains('az-rs__input--auto')", [THUMB], timeout=20)


def test_a_map_that_is_not_diverging_greys_the_slider_and_the_box(page, served):
    _gene(page, served, colorScale="Reds")
    assert page.is_disabled(THUMB) and page.is_disabled(_box(page, "center"))
    assert page.evaluate("(s) => document.querySelector(s).closest('.az-rs').classList.contains('az-rs--disabled')", THUMB)
    assert "diverging" in page.get_attribute(_box(page, "center"), "title")


def test_box_and_violin_have_no_center(page, served):
    from annzarro.tests.browser.test_cell_gene_box_options import _open_box
    _open_box(page, served)
    page.click(f"{TP} .cgene-color-btn")
    page.wait_for_selector(POP)
    assert not page.is_visible(THUMB)
