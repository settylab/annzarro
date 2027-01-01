"""A user who is quick types into a field of a dialog that is still fading in: every key arrives in that field, also those after the dialog stands.

At the end of the fade Bootstrap gives the focus to the dialog itself. This comes about by itself whenever a field is pressed within about 0.4 s of the button.
The rows with a long fade put keys on both sides of its end; one row has the usual motion and a hand's pace.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import pytest

from annzarro.tests.browser.loading_helpers import make_link, start_server
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import CELLS, _choose, page  # noqa: F401  (page: a fixture, one for each engine)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_for_open, wait_until_settled

#: what happens to the focus, with the field's text at each key
WATCH = """([dialog, field, slow]) => {
    window.__shown = false; window.__log = [];
    if (slow) { const style = document.createElement('style'); style.textContent = '.modal.fade .modal-dialog { transition-duration: 1.5s !important; }'; document.head.appendChild(style); }
    const note = (what) => window.__log.push([Math.round(performance.now()), what, document.activeElement && document.activeElement.id, document.getElementById(field).value]);
    document.addEventListener('shown.bs.modal', (e) => { if (e.target.id === dialog) { note('shown'); window.__shown = true; } });
    document.addEventListener('keydown', (e) => note(e.key), true);
}"""


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(20)


def _start(page, served, dialog, field, slow):
    page.goto(make_link(served[0], served[1], ("cell-plot-A",)))
    wait_for_open(page)
    wait_until_settled(page)
    if dialog == "subset-modal":
        _choose(page, 100)
        _wait(page, lambda: page.evaluate(CELLS, 100), "the case: 100 cells are shown", 60)
        page.wait_for_selector("#subset-modal", state="hidden")
        wait_until_settled(page)
        page.wait_for_function("() => !document.querySelector('.modal.show, .modal-backdrop')")
    page.evaluate(WATCH, [dialog, field, slow])


def _into(page, field, select=False):
    """Press into the field as soon as it is there: by the mouse, for page.click() waits until the dialog moves no more."""
    page.wait_for_selector(f"#{field}", state="visible")
    box = page.locator(f"#{field}").bounding_box()
    page.mouse.click(box["x"] + 12, box["y"] + box["height"] / 2)
    page.wait_for_function("(id) => document.activeElement && document.activeElement.id === id", arg=field, timeout=5000)
    if select:
        page.keyboard.press("ControlOrMeta+a")      # by the keyboard: a double press on a field that still moves selects now this, now that


def _type(page, before, after):
    for key in before:
        page.keyboard.press(key)
    assert page.evaluate("window.__shown") is False, "the case: these keys come while the dialog opens"
    page.wait_for_function("() => window.__shown", timeout=20000)
    for key in after:
        page.keyboard.press(key)


@pytest.mark.parametrize("before, after", [("", "150"), ("1", "50")], ids=["the old number selected", "half of the number typed"])
def test_a_number_of_cells_typed_while_the_dialog_opens_is_the_one_applied(page, served, before, after):  # noqa: F811
    _start(page, served, "subset-modal", "subset-n", True)
    page.click("#subset-button")
    _into(page, "subset-n", select=True)
    _type(page, before, after)
    print("LOG", page.evaluate("window.__log"))
    assert page.input_value("#subset-n") == "150", "AT THE QUESTION: the field holds what was typed"
    page.click("#subset-apply")
    _wait(page, lambda: page.evaluate(CELLS, 150), "the cells typed are shown", 60)


def test_at_a_hands_pace_and_with_the_usual_motion_the_number_is_kept(page, served):  # noqa: F811
    _start(page, served, "subset-modal", "subset-n", False)
    page.click("#subset-button")
    _into(page, "subset-n", select=True)
    page.keyboard.type("150", delay=250)
    print("LOG", page.evaluate("window.__log"))
    assert page.input_value("#subset-n") == "150", "AT THE QUESTION: the field holds what was typed"


@pytest.mark.parametrize("button, dialog, field, before, after", [
    ("#dataset-button", "dataset-browser", "dsb-search", "other", "_small"),
    ("#btn-save-session", "session-modal", "session-name", "Two", " plots"),
], ids=["the search of the datasets", "the name of a panel set"])
def test_a_word_begun_while_the_dialog_opens_is_whole(page, served, button, dialog, field, before, after):  # noqa: F811
    _start(page, served, dialog, field, True)
    page.click(button)
    _into(page, field)
    _type(page, before, after)
    print("LOG", page.evaluate("window.__log"))
    assert page.input_value(f"#{field}") == before + after, "AT THE QUESTION: the field holds what was typed"


def test_the_open_dialog_keeps_tab_inside_gives_up_the_field_at_a_press_beside_it_and_closes_at_escape(page, served):  # noqa: F811
    # past the last field the browser's own bar takes its turn, and the page has no focused element then
    outside = "() => { const at = document.activeElement; return !!at && at !== document.body && !document.getElementById('subset-modal').contains(at); }"
    _start(page, served, "subset-modal", "subset-n", True)
    page.click("#subset-button")
    _into(page, "subset-n")
    _type(page, "", "")
    assert page.evaluate("document.activeElement.id") == "subset-n"
    page.click("#subset-modal-title")
    assert page.evaluate("document.activeElement.id") != "subset-n", "a press beside the field takes the focus from it"
    for _ in range(40):
        page.keyboard.press("Tab")
        assert not page.evaluate(outside), "Tab reaches nothing of the page behind the dialog"
    page.keyboard.press("Escape")
    page.wait_for_selector("#subset-modal", state="hidden")
