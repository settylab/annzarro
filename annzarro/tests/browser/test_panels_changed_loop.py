"""A notice of changed panels never loops (found by the operator: "Edit names and order…" in a Count Plot's Color by hung the page).

A source tells the page its panels changed (`annzarro:panels-changed`) when the names of a grouping it holds for the plots' menus change.
Pressing Edit names and order… makes a grouping, which is such a notice; the sources check their groupings again, and one whose
answer is a new object at every ask called for the notice again from inside the notice, for ever (a stack overflow, then a page that
does not answer). The check compares the names by value now and a notice sent from inside a notice goes out after it, a few rounds at
most.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
POP = "[data-popover='levels']"
GROUPING = {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE]}
PLOT = "cell-plot-P"
# a Cell Plot coloured by the grouping: the page's source for groupings has a plot to tell (cell-group-source.js panelsChanged)
CELL_PLOT = {"id": PLOT, "title": "Cell Plot 1", "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
             "z": None, "color": {"type": "cell-group", "key": GA, "column": ""}, "pointSize": 6, "pointOpacity": 1, "categoryPalette": "uns"}

HOLD = """async () => {
    const { groupSources } = await import('/static/js/utils/group-host.js');
    const { getSource } = await import('/static/js/utils/source-registry.js');
    // a plot's axis menu lists the groupings: it holds each one's names for the menus (group-stat-source.js menuReply)
    getSource('group-stat').aggregate.sections();
    // a grouping whose names are a new array at every ask: nothing in the names changes, but no answer is the one before
    const sources = groupSources().sources;
    const was = sources.namesOf;
    sources.namesOf = (id, reply) => { const out = was(id, reply); return out ? [...out] : out; };
    return true;
}"""


def test_a_notice_that_every_check_answers_with_new_names_does_not_hang_the_page(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION), GA: GROUPING, PLOT: CELL_PLOT}, open_ids=(CC, GA, PLOT))
    cc._drawn(page, "bar")
    page.wait_for_selector(f"{S} [data-input='split'] .ccnt-choose")
    assert page.evaluate(HOLD) is True
    page.click(f"{S} [data-input='split'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-make-grouping")
    page.click(f"{POP} .ccnt-make-grouping", timeout=5000, no_wait_after=True)
    # the click is done within a condition wait, and the page still answers
    page.wait_for_function("(id) => window.PanelManager.getPanel(id).getConfig().split.source.type === 'cell-group'", arg=CC, timeout=10000)
    assert page.evaluate("() => 1 + 1", ) == 2
