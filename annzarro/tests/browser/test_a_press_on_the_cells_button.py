"""The button beside the number of cells opens its dialog also when its words are written anew between the press and its end.

This comes about by itself: the header is written anew as the cells of a choice arrive and once more as every plot is drawn, just when a user goes on to
the next choice. WebKit and Firefox make no click of a press whose element went meanwhile.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import re

import pytest

from annzarro.tests.browser.loading_helpers import hold
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import CELLS, _dialog, page  # noqa: F401  (page: a fixture, one for each engine)
from annzarro.tests.browser.test_typing_while_a_dialog_opens import _start, served  # noqa: F401  (served: a fixture)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

MARK = "() => document.querySelectorAll('#subset-button .sb-part').forEach((one) => { one.dataset.before = '1'; })"
#: what a choice of cells asks for before they are there
READ = ("/data/subset", "/data/cells", "/data/names", "/data/obs")
ANEW = "() => !document.querySelector('#subset-button .sb-part[data-before]') && !!document.querySelector('#subset-button .sb-part')"


@pytest.mark.parametrize("words", ["the same words", "other words"])
def test_the_dialog_opens_though_the_words_were_written_anew_under_the_press(page, served, words):  # noqa: F811
    """A second press on the button while the cells chosen before are on their way: they arrive (the same words), or they cannot be had (the words from before)."""
    _start(page, served, "subset-modal", "subset-n", False)
    waiting, refused = [], []

    def answer(route):
        route.fulfill(status=500, content_type="application/json", body='{"error": "The cells could not be read"}')

    def refuse(route):
        if refused:
            answer(route)
        else:
            waiting.append(route)

    release = None
    _dialog(page, 50)      # ready to be applied: the count of cells it waits for is there
    if words == "the same words":
        release = hold(page, READ)
    else:
        page.fill("#subset-seed", "7")      # the button names the seed
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
        page.route(re.compile("|".join(READ)), refuse)
    page.click("#subset-apply")
    page.wait_for_selector("#subset-modal", state="hidden")
    page.wait_for_function("() => !document.querySelector('.modal.show, .modal-backdrop')")
    _wait(page, lambda: page.get_attribute("#subset-button", "aria-busy") == "true", "the case: the cells are on their way", 20)
    before = page.inner_text("#subset-button")
    page.evaluate(MARK)
    box = page.locator("#subset-button .sb-part").first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    if release:
        release()
    else:
        refused.append(True)
        for route in waiting:
            answer(route)
    page.wait_for_function(ANEW, timeout=30000)
    if release:
        _wait(page, lambda: page.evaluate(CELLS, 50), "the case: the cells came under the press", 30)
    else:
        assert page.inner_text("#subset-button") != before, "the case: other words"
    page.mouse.up()
    _wait(page, lambda: page.locator("#subset-modal.show").count() == 1, "AT THE QUESTION: the press opens the dialog", 10)
    wait_until_settled(page)
