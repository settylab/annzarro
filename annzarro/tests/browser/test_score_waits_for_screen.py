"""The Gene Signature panel's score line while nothing that shows the score is on screen (static/js/panels/gene-signature.js).

A score is computed only while a plot or table that shows it is on screen. Pinned here: with the Cell Plot below the fold the
panel says so, with no Cancel and with nothing sent to the server, both before anything was asked and when the plot left the
screen while its estimate was out; scrolled into view, the plot gets the score.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_gene_score_plots import C, S, SIG, _calls, _cell, _sig, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

NOT_YET = "Not computed yet. It starts when a plot or table that shows it is on screen."
LINE = "(s) => document.querySelector(s + ' .gsig-score').innerText.trim()"


def _open_stacked(page, served):
    """The signature panel above its Cell Plot, each a window high: the plot starts below the fold."""
    root, store = served
    ids = [SIG, "cell-plot-C"]
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in ids],
                               "controlState": {i: True for i in ids}, "panelConfigs": {SIG: _sig(), "cell-plot-C": _cell()}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.set_viewport_size({"width": 1400, "height": 900})
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_selector(f"{S} .gsig-score", timeout=30000)


def _says(page, text):
    until(page, "([s, t]) => document.querySelector(s + ' .gsig-score').innerText.trim() === t", [S, text])


def _scroll_back_to_ready(page):
    page.locator(C).scroll_into_view_if_needed()
    until(page, "(s) => document.querySelector(s + ' .gsig-score').innerText.startsWith('Score ready')", S)


def test_a_score_nobody_has_seen_says_it_is_not_computed_yet(page, served):
    _open_stacked(page, served)
    _says(page, NOT_YET)
    assert page.locator(f"{S} .gsig-score button").count() == 0
    assert not _calls(page, "compute") and not _calls(page, "estimate")
    _scroll_back_to_ready(page)


def test_a_plot_scrolled_away_during_the_estimate_leaves_no_waiting_line(page, served):
    # the estimate is answered when the test says so
    page.add_init_script("window.__held = []; window.__scoreFake = (kind, body, real) => kind === 'estimate' "
                         "? new Promise((r) => window.__held.push(() => r(real()))) : undefined;")
    _open_stacked(page, served)
    page.locator(C).scroll_into_view_if_needed()
    until(page, "() => window.__held.length === 1")
    page.locator(S).scroll_into_view_if_needed()
    _says(page, NOT_YET)
    page.evaluate("() => window.__held.forEach((answer) => answer())")
    _says(page, NOT_YET)
    assert page.locator(f"{S} .gsig-score button").count() == 0 and not _calls(page, "compute")
    _scroll_back_to_ready(page)
