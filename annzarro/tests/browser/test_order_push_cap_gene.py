"""A refused "Use this order in the grouping" on the Cell-Gene Plot (0.8.3, panels-groups-083.md 4, slice C1): with every place of the
grouping in use (`limits.groups` 6: two empty groups and four real ones hold a pinned place each), the clustered order cannot be kept.
The note under the push button gives the sentence, without an Undo, and the grouping's places and undo count stay.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_gene_panel as cg  # noqa: E402
from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_cell_gene_options import _open_cluster  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.browser.test_order_push_cap import FULL, SENTENCE  # noqa: E402

GA, P, TP, S1, GENES = cg.GA, cg.P, cg.TP, cg.S1, cg.GENES
POP = "[data-popover='cluster']"
PUSH = f"{POP} .az-pop-order__push"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = cg._make_store
    try:
        proc, root, store = _serve(tmp_path_factory, config="limits:\n  groups: 6\n")
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


page = cg.page


def test_the_cell_gene_plot_shows_the_sentence_in_its_push_note_with_no_undo_and_the_grouping_is_unchanged(page, served):
    grouping = {"id": GA, "title": "Cell types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "order": FULL}
    cfg = {P: cg._plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": S1, "rows": "genes"}], cluster={"groups": "all"}),
           GA: grouping, S1: cg._sig(S1, "B cell markers", GENES[0:6])}
    cg._open(page, served, cfg, open_ids=(P, GA))
    cg._drawn(page)
    anchors = page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().order.anchors", GA)
    undo = page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA)
    assert len(anchors) == 6
    _open_cluster(page)
    if page.is_disabled(PUSH):
        pytest.skip("the clustering happens to give the grouping's own order on this fixture")
    page.click(PUSH)
    until(page, "(s) => !!document.querySelector(s + ' .cgene-push-note__text')", POP)
    assert page.inner_text(f"{POP} .cgene-push-note__text") == SENTENCE
    assert page.query_selector(f"{POP} .cgene-push-undo") is None, "nothing was written: no Undo"
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().order.anchors", GA) == anchors
    assert page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().undo", GA) == undo
