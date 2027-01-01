"""A click into a field that searches names (the header's gene and cell, the species of a Gene Set Analysis, the search beside a Count Plot's input) takes
the name that stands there, so what is typed next takes its place. A click or a drag in a name that is being typed is the user's own, as in any field.

Every press here is a hand's: the mouse goes there, down, up. Real server and real browser. Needs Playwright; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import pytest

from annzarro.tests.browser import test_cell_count_panel as cc
from annzarro.tests.browser import test_gene_set_panel as gs
from annzarro.tests.browser import test_plot_options as po
from annzarro.tests.browser.test_cell_count_panel import served  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_gene_set_panel import server as species_server  # noqa: F401  (a fixture)
from annzarro.tests.browser.test_plot_options import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

GENE, CELL = "#focused-gene", "#focused-cell"
#: where on the screen the place after the first `n` letters of the field is
PLACE = """([f, n]) => { const el = document.querySelector(f), css = getComputedStyle(el), box = el.getBoundingClientRect();
  const pen = document.createElement('canvas').getContext('2d'); pen.font = `${css.fontStyle} ${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
  return [box.left + parseFloat(css.borderLeftWidth) + parseFloat(css.paddingLeft) + pen.measureText(el.value.slice(0, n)).width, box.top + box.height / 2]; }"""
MARKED = "(f) => { const el = document.querySelector(f); return [el.selectionStart, el.selectionEnd]; }"


def _click(page, field, after=2, times=1):  # noqa: F811
    x, y = page.evaluate(PLACE, [field, after])
    page.mouse.click(x, y, delay=60, click_count=times)
    page.mouse.move(x + 25, y + 2, steps=3)       # the hand goes on with no button down


def _drag(page, field, first, last):  # noqa: F811
    x, y = page.evaluate(PLACE, [field, first])
    to, _y = page.evaluate(PLACE, [field, last])
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(to, y, steps=6)
    page.mouse.up()


@pytest.fixture
def header(page, server):  # noqa: F811
    po._open(page, server, po._cfgs())
    wait_until_settled(page)
    return page


@pytest.mark.parametrize("times", [1, 2], ids=["click", "double-click"])
@pytest.mark.parametrize("field, typed", [(GENE, "GENE007"), (CELL, "CELL")])
def test_what_is_typed_after_a_click_takes_the_place_of_the_name(header, field, typed, times):
    assert header.input_value(field), "the case: a name stands there"
    _click(header, field, times=times)
    header.keyboard.type(typed)
    assert header.input_value(field) == typed


def test_the_same_after_a_name_was_chosen_and_the_field_still_has_the_focus(header):
    header.focus(GENE)
    header.keyboard.press("ControlOrMeta+a")
    header.keyboard.type("GENE005")
    header.keyboard.press("Enter")
    _wait(header, lambda: header.get_attribute(GENE, "aria-expanded") == "false", "the name is chosen", 20)
    assert header.evaluate("(f) => document.activeElement === document.querySelector(f)", GENE), "the case: the field has the focus"
    _click(header, GENE)
    header.keyboard.type("GENE007")
    assert header.input_value(GENE) == "GENE007"


def test_a_click_into_a_name_that_is_being_typed_puts_the_caret_there(header):
    header.focus(GENE)
    header.keyboard.press("ControlOrMeta+a")
    header.keyboard.type("GENE07")
    _click(header, GENE, after=4)
    header.keyboard.type("0")
    assert header.input_value(GENE) == "GENE007"


def test_a_drag_over_a_part_of_a_name_that_is_being_typed_marks_that_part(header):
    header.focus(GENE)
    header.keyboard.press("ControlOrMeta+a")
    header.keyboard.type("GENE005")
    _drag(header, GENE, 4, 7)
    assert header.evaluate(MARKED, GENE) == [4, 7]
    header.keyboard.type("007")
    assert header.input_value(GENE) == "GENE007"


def test_a_drag_as_the_first_press_takes_the_whole_name(header):
    """As a click does: the field takes its name as it gets the focus, and the drag leaves it so. Who wants a part presses once more."""
    assert len(header.input_value(GENE)) == 7, "the case: a name of seven letters"
    _drag(header, GENE, 4, 7)
    assert header.evaluate(MARKED, GENE) == [0, 7]
    header.keyboard.type("GENE007")
    assert header.input_value(GENE) == "GENE007"


def test_the_species_of_a_gene_set_analysis(page, species_server):  # noqa: F811
    page.route("**/*", gs.Services(species_server).handle)
    page.goto(gs._link(species_server))
    gs._ready(page)
    field = "#gs-species-gene-set-G"
    page.locator(field).scroll_into_view_if_needed()
    assert page.input_value(field), "the case: a species stands there"
    _click(page, field)
    page.keyboard.type("mouse")
    assert page.input_value(field) == "mouse"


def test_the_search_beside_an_input_of_a_count_plot(page, served):  # noqa: F811
    cc._open(page, served, {cc.CC: cc._count(mode="histogram", x={"source": {"type": "layer", "key": "X", "column": "GENE003"}})})
    cc._drawn(page, "histogram")
    field = f"{cc.S} [data-row='x'] input[data-field='item-search']"
    page.locator(field).scroll_into_view_if_needed()
    _click(page, field)
    page.keyboard.type("GENE01")
    assert page.input_value(field) == "GENE01"
    page.focus(cc.S + " [data-row='x'] select.axis-column-select")
    _wait(page, lambda: page.get_attribute(field, "aria-expanded") == "false", "the list is closed", 20)
    left = page.input_value(field)
    _click(page, field)
    page.keyboard.type("GENE02")
    assert page.input_value(field) == "GENE02", f"it held {left!r} before the click"
