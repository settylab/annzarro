"""The Copy button of Export says "Copied" for two seconds. A press that is on as the word comes or goes copies, and afterwards the button has its own words again.

This comes about by itself: Copy pressed again about two seconds after a copy, or both Copy buttons pressed one after the other.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import pytest

from annzarro.tests.browser import test_plot_options as po
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.browser.test_plot_options import server  # noqa: F401  (a fixture)
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

POP = "[data-popover='plot-options']"
OWN, OTHER = "Copy at size on screen", "Copy at export size"
#: a copy ends when the row says so; the picture is asked for first, as a browser does
HOLD = """() => { window.__clips = []; window.__let = [];
  navigator.clipboard.write = async (items) => { window.__clips.push(await items[0].getType('image/png')); await new Promise((done) => window.__let.push(done)); }; }"""
LET = "() => window.__let.splice(0).forEach((done) => done())"


def _button(page, words):  # noqa: F811
    return page.locator(f"{POP} .az-pop-copy-btn", has_text=words)


def _made(page, n):  # noqa: F811
    _wait(page, lambda: page.evaluate("() => window.__clips.length") >= n, f"the case: {n} pictures made", 60)


def _says(page, words, why, timeout=10):  # noqa: F811
    _wait(page, lambda: page.locator(f"{POP} .az-pop-copy-btn").first.inner_text().strip() == words, why, timeout)


def _menu(page, server, lines=1):  # noqa: F811
    po._open(page, server, po._cfgs(extra_a={"exportWidth": 600, "exportHeight": 400}))
    wait_until_settled(page)
    page.evaluate(HOLD)
    if lines == 2:
        page.evaluate("() => { document.documentElement.style.fontSize = '32px'; }")      # text twice as large
    page.click(f"#aesthetics-menu-btn-{po.A}")
    _button(page, OWN).wait_for()


@pytest.fixture
def menu(page, server):  # noqa: F811
    _menu(page, server)
    return page


def test_after_two_copies_the_button_has_its_own_words(menu):
    """A second copy that ends while the word of the first still stands; on a slow machine the word may be gone by then, so it is tried again."""
    page = menu  # noqa: F811
    for n in range(0, 10, 2):
        _button(page, OWN).click()
        _made(page, n + 1)
        page.evaluate(LET)
        _says(page, "Copied", "the case: the word stands")
        _button(page, OTHER).click()
        _made(page, n + 2)
        stood = page.evaluate("(sel) => { const word = document.querySelector(sel).textContent.trim(); window.__let.splice(0).forEach((done) => done()); return word; }", f"{POP} .az-pop-copy-btn")
        if stood == "Copied":
            break
        _says(page, "Copied", "the second copy is confirmed")
        _says(page, OWN, "its word is over")
    assert stood == "Copied", "the case: the second copy ends while the word of the first stands"
    _says(page, OWN, "the button has its own words again")
    both = page.locator(f"{POP} .az-pop-copy-btn")
    expect_stays(lambda: [one.strip() for one in both.all_inner_texts()] == [OWN, OTHER], "AT THE QUESTION: and keeps them, past the end of either word", page=page, seconds=2.5)


def test_after_a_copy_that_took_longer_than_the_word_stands_the_button_has_its_own_words(menu):
    page = menu  # noqa: F811
    _button(page, OWN).click()
    _made(page, 1)
    page.evaluate(LET)
    _says(page, "Copied", "the case: the word of the first copy stands")
    page.locator(f"{POP} .az-pop-copy-btn").first.click()
    _made(page, 2)
    _says(page, OWN, "the case: the first word is gone, the second copy still runs")
    page.evaluate(LET)
    _says(page, "Copied", "the second copy is confirmed too")
    _says(page, OWN, "the button has its own words again")


@pytest.mark.parametrize("moment,lines", [("as the word comes", 1), ("as the word goes", 1), ("as the word comes", 2)])
def test_a_press_that_is_on_while_the_words_change_copies(page, server, moment, lines):  # noqa: F811
    _menu(page, server, lines)
    if lines == 2:
        _button(page, OWN).scroll_into_view_if_needed()
        assert _button(page, OWN).evaluate("(b) => { const r = document.createRange(); r.selectNodeContents(b); return new Set([...r.getClientRects()].map((one) => Math.round(one.top))).size; }") == 2, "the case: two lines"
    box = _button(page, OWN).bounding_box()
    _button(page, OWN).click()
    _made(page, 1)
    if moment == "as the word goes":
        page.evaluate(LET)
        _says(page, "Copied", "the case: the word stands")
        box = page.locator(f"{POP} .az-pop-copy-btn").first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + (box["height"] - 6 if lines == 2 else box["height"] / 2))
    page.mouse.down()
    if moment == "as the word comes":
        page.evaluate(LET)
    _says(page, "Copied" if moment == "as the word comes" else OWN, "the case: the words changed under the press")
    page.mouse.up()
    _wait(page, lambda: page.evaluate("() => window.__clips.length") == 2, "AT THE QUESTION: the press copies", 10)
    page.evaluate(LET)
    _says(page, "Copied", "and it is said")


def test_a_copy_that_was_not_made_is_not_confirmed(menu):
    page = menu  # noqa: F811
    page.evaluate("() => { navigator.clipboard.write = async () => { throw new Error('refused'); }; }")
    _button(page, OWN).click()
    _wait(page, lambda: "Not copied" in page.inner_text(f".tile[data-tile-id='{po.A}']"), "the case: the plot says that nothing was copied", 30)
    expect_stays(lambda: page.locator(f"{POP} .az-pop-copy-btn").first.inner_text().strip() == OWN, "the button keeps its own words", page=page, seconds=0.5)
