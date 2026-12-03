"""A refused "Use this order in the grouping" on the plots (0.8.3, panels-groups-083.md 4, slice C1): when the order a plot shows would
need more places than a grouping keeps (`limits.groups`, here 6), nothing is written. The plot says why, in its own words and place:
the Cell Count Plot in its controls message, the Cell-Gene Plot in the note under the push button. No Undo is offered and the grouping's
order, places and undo count stay as they were.

Two empty groups (G1, G2, known by their pinned places) and four pinned places of real groups fill the six places.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_cell_gene_panel as cg  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_gene_options import _open_cluster  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402

GA = "cell-grouping-A"
SENTENCE = ("The order was not taken over: it needs more than the 6 places a grouping keeps. "
            "Reset a group that no longer needs its place first.")


def _pin(name, after):
    return {"key": [f"c:{name}"], "after": None if after is None else [f"c:{after}"], "pin": True}


FULL = {"mode": "manual", "anchors": [_pin("G1", None), _pin("G2", "G1"), _pin("B cell", "G2"), _pin("T cell", "B cell"),
                                         _pin("NK cell", "T cell"), _pin("Monocyte", "NK cell")]}


def _grouping():
    return {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE], "order": FULL}


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = cc._make_store
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  groups: 6\n")
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


page = cc.page


def _anchors(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().order.anchors", GA)


def _undo_count(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA)


def test_the_cell_count_plot_says_the_sentence_in_its_controls_message_and_the_grouping_is_unchanged(page, served):
    S = cc.S
    cc._open(page, served, {GA: _grouping(), cc.CC: cc._count(mode="bar", x={"source": {"type": "cell-group", "key": GA}}, reverse=True)}, open_ids=(GA, cc.CC))
    page.wait_for_selector(f'.tile[data-tile-id="{GA}"] .cgg-row', timeout=30000)
    cc._drawn(page, "bar")
    anchors, undo = _anchors(page), _undo_count(page)
    assert len(anchors) == 6, "every place is in use"
    page.click(f"{S} [data-input='x'] .ccnt-choose")
    page.wait_for_selector("[data-popover='levels'] .az-pop-order__push")
    assert not page.is_disabled("[data-popover='levels'] .az-pop-order__push"), "the plot shows an order the grouping does not"
    page.click("[data-popover='levels'] .az-pop-order__push")
    note = f"{S} .ccnt-switch-note"
    until(page, "(s) => !document.querySelector(s).hidden", note)
    assert page.inner_text(f"{note} .ccnt-switch-note__text") == SENTENCE
    assert page.is_hidden(f"{note} .ccnt-switch-note__undo"), "nothing was written: no Undo"
    assert _anchors(page) == anchors and _undo_count(page) == undo, "the grouping is as it was"
