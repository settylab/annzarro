"""Where a card stands in a plot's place, neither Export nor Copy gives a picture: they say what the card says. `annzarro export` does so too.

How a user comes there: another program writes the dataset anew, Refresh fails, and then another color is chosen, so that nothing can be drawn.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture: every engine)
from annzarro.tests.browser.test_gene_score_plots import C as TILE, _choose_score
from annzarro.tests.browser.test_groups_and_scores_while_a_dataset_opens import GENE, STRUCTURE, _opened
from annzarro.tests.browser.test_image_and_its_recipe import _press
from annzarro.tests.browser.test_refresh_reads_the_file_again import _cells_turned, scored  # noqa: F401  (a fixture: a store of its own, served)
from annzarro.tests.browser.waits import _wait
from annzarro.tests.ui_helpers import wait_until_settled

CARD = f"{TILE} .js-plotly-plot > .coverage-placeholder, {TILE} .plot-container > .coverage-placeholder, {TILE} .coverage-placeholder"
COPY = "() => { window.__copies = 0; Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { write: async () => { window.__copies += 1; } } }); }"


@pytest.mark.parametrize("way", ["svg", "png", "copy"])
def test_a_plot_that_is_not_drawn_gives_no_picture_and_says_why(page, scored, way):  # noqa: F811
    _root, store = scored
    _opened(page, scored, GENE)
    fail = [1]
    _cells_turned(store)
    page.route(STRUCTURE, lambda route: route.fulfill(status=500, body="{}") if fail else route.continue_())
    page.click("#refresh-dataset")
    _wait(page, lambda: "Dataset not opened" in page.inner_text("body"), "the case: Refresh failed")
    wait_until_settled(page)
    fail.clear()
    _choose_score(page, "color")
    page.wait_for_selector(CARD, timeout=30000)
    wait_until_settled(page)
    headline = page.locator(f"{TILE} .coverage-placeholder__headline").first.inner_text()
    files = []
    page.on("download", lambda one: files.append(one.suggested_filename))
    page.evaluate(COPY)
    if way == "copy":
        page.locator(f"{TILE} button:has-text('Plot options')").first.click()
        page.locator("[data-popover='plot-options'] .az-pop-copy-btn").first.click()
    else:
        _press(page, "cell-plot-C", way, "full")
    said = page.locator(".notification", has_text="Not copied" if way == "copy" else "Not exported")
    _wait(page, lambda: files or page.evaluate("() => window.__copies") or said.count(), "a file, a copy, or a word")
    assert not files and page.evaluate("() => window.__copies") == 0, f"no picture of a card: {files}"
    assert headline in said.first.inner_text(), "the card's own words"
