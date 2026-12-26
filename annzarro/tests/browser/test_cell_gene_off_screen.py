"""A plot that is not on screen asks for nothing, and says so (0.8.3).

The page computes a plot when it is on screen (utils/derived-store.js: a job none of whose dependants is visible waits).
Until then the plot's notice must say that, "Computes when this plot is on screen.", not "Waiting for the server.", and it
has no Cancel, since nothing is running. Scrolled into view, the plot proceeds as before.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.agent.render import findings_of  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GA, GENES, P, S1, TP, _drawn, _open, _plot, _settle, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

LINE = "Computes when this plot is on screen."


def _plot_top(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').getBoundingClientRect().top", TP)


def test_an_off_screen_plot_says_when_it_computes_and_asks_for_nothing_until_it_is_seen(page, served):
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}
    page.set_viewport_size({"width": 1500, "height": 140})          # the controls fill it: the plot starts below the fold
    _open(page, served, {P: _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:5]), GA: grouping}, open_ids=(P, S1))
    assert _plot_top(page) > page.evaluate("() => innerHeight"), "the plot is meant to start below the viewport"
    # nothing is drawn, so the plot says it in the loading display's line, which shows a quarter of a second after the wait starts (css)
    page.locator(f"{TP} .az-wait .az-wait__text").wait_for(state="visible", timeout=30_000)
    text = page.locator(f"{TP}").inner_text()
    assert LINE in text and "Waiting for the server" not in text
    assert page.locator(f"{TP} [data-action='score-cancel'], {TP} button:has-text('Cancel')").count() == 0, "nothing runs: nothing to cancel"
    _settle(page, "an off-screen plot asks for nothing; the absence of a request cannot be waited on")
    # the grouping the plot reads may be made (its own tile is on screen); the matrix of genes is not asked for
    assert [f for c in page.asked for f in (c.get("features") or [])] == []

    page.locator(f"{TP} .cgene-plot").scroll_into_view_if_needed()
    _drawn(page)
    assert LINE not in page.locator(f"{TP}").inner_text()
    asked = [f["name"] for c in page.calls for f in (c.get("features") or [])]
    assert sorted(asked) == sorted(GENES[:5]), "the genes are asked for once the plot is seen"


def test_a_plot_that_only_waits_for_its_place_on_the_screen_is_pending_for_a_reader_and_no_question(page, served):
    """Its loading display has no button: nobody is asked (static/js/app/headless.js askedBy). Scrolled into view it is ready."""
    read = "async (id) => window.annzarroHeadless.inspect([id])[id]"
    wait = "async ([id, ms]) => (await window.annzarroHeadless.settled([id], {timeoutMs: ms})).ok"
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}
    page.set_viewport_size({"width": 1500, "height": 140})
    _open(page, served, {P: _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}]),
                         S1: _sig(S1, "Markers", GENES[:5]), GA: grouping}, open_ids=(P, S1))
    page.wait_for_selector(f"[data-tile-id='{P}'] .az-wait[data-state='ask']", state="attached")
    record = page.evaluate(read, P)
    assert record["state"] == "pending" and "asks_first" not in findings_of(record, (1500, 140)), record
    assert page.evaluate(wait, [P, 1000]) is False, "it is waited for"
    page.locator(f"[data-tile-id='{P}'] .cgene-plot").scroll_into_view_if_needed()
    assert page.evaluate(wait, [P, 30000]) is True
    assert page.evaluate(read, P)["state"] == "ready"
