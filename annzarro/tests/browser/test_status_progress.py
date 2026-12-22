"""What the status strip's summary says of a gene score that is not ready, not available or not in the dataset, in a real browser.

(The strip's own slim progress bar is gone: a wait is the loading display, utils/wait.js, tested in test_progress_bars.py.)

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import test_gene_score_plots as gs  # noqa: E402


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    proc, root, store = gs._served(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = gs._new_page(browser)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _summary(page, tile=gs.C):
    return page.evaluate("(t) => { const s = document.querySelector(t + ' .plot-status'); return s ? s.getAttribute('data-summary') : null; }", tile)


def test_the_strip_says_a_score_is_not_ready_not_available_or_not_in_this_dataset(page, served):
    wait = "([t, w]) => ((document.querySelector(t + ' .plot-status') || {getAttribute: () => ''}).getAttribute('data-summary') || '').includes(w)"
    # none of its genes in the dataset (the real route): truly not in this dataset
    gs._open(page, served, sig=gs._sig(genes=("NOT_A_GENE", "NOR_THIS")))
    page.wait_for_selector(f"{gs.C} .score-notice[data-state='noscore']", timeout=30000)
    gs.until(page, wait, [gs.C, "gene score"])
    assert "gene score T cell score: not in this dataset" in _summary(page)
    # computing: not ready yet (it said "not in this dataset", which was false)
    page.goto("about:blank")
    gs._slow(page, "auto", 3)
    gs._open(page, served, wait=False)
    page.wait_for_selector(f"{gs.C} .az-wait[data-state=working], {gs.C} .ps-tag[data-tag='wait']", timeout=30000)
    gs.until(page, wait, [gs.C, "gene score"])
    assert "gene score T cell score: not ready yet" in _summary(page)
    assert "not in this dataset" not in _summary(page)
    # refused: not available
    page.goto("about:blank")
    gs._slow(page, "refused", 1500, refuse="Too large. Use fewer genes.")
    gs._open(page, served, wait=False)
    page.wait_for_selector(f"{gs.C} .score-notice[data-state='refused']", timeout=30000)
    gs.until(page, wait, [gs.C, "not available"])
    assert "gene score T cell score: not available" in _summary(page)
