"""What a data source is called is the page's to say: a name an agent's set gives a column or a grouping is in no line, axis or legend.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") != "1":
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_agent_drawing_alone import owner_server, world  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_agents_levels import P1, _set_level, plot, view_of  # noqa: E402
from annzarro.tests.browser.test_agents_proposals import _wait  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)

SAID = "ZETA"
GROUPS, GENES, CG = "cell-grouping-G", "gene-signature-S", "cell-gene-P"
SAYS = {"label": SAID, "labelFull": SAID}
TEXTS = "(s) => { const e = document.querySelector(s); return e ? e.textContent : ''; }"


def _panels():
    group = {"type": "cell-group", "key": GROUPS, "column": ""}
    return {P1: plot(P1, color={"type": "obs", "key": "C", "column": "", **SAYS}, autoPointSize=False, pointSize=3),
            GROUPS: {"id": GROUPS, "title": "My groups", "partitionings": [{"source": {"type": "obs", "key": "A", **SAYS}}]},
            GENES: {"id": GENES, "title": "Genes", "signatureType": "list", "genes": ["g0", "g1", "g2"]},
            CG: {"id": CG, "title": "Boxes", "cellAxis": {**group, **SAYS}, "sections": [{"source": GENES, "rows": "genes"}], "mode": "box", "boxes": "group_genes",
                 "legend": {"groups": True}, "color": {"stat": "mean", "layer": "X"}}}


@pytest.mark.parametrize("level", ["ask", "change"])
def test_the_name_a_set_gives_a_source_is_shown_nowhere(world, level):  # noqa: F811
    page = world.page()
    page.set_viewport_size({"width": 1500, "height": 2600})      # a plot below the window is not computed
    if level == "change":
        _set_level(world, page, "change")
    made = world.tool("propose_view", dataset=world.a, set={"view": view_of(_panels())}, mode="replace", description="colored by a column", reason="to look")
    assert made.get("proposal"), made
    if level == "ask":
        card = page.locator(".agents-card", has_text="colored by a column")
        if not card.count():
            page.click("#btn-agents")
        card.wait_for(timeout=45000)
        assert SAID not in page.inner_text("body"), "the card"
        card.locator("button:text-is('Accept')").click()
    figure = f".tile[data-tile-id='{CG}'] .cgene-plot"
    _wait(page, lambda: "My groups" in page.evaluate(TEXTS, figure), "the legend of the boxes has the grouping's title", 60)
    page.wait_for_function("(s) => { const g = document.querySelector(s + ' .js-plotly-plot'); return g && g.data && g.data.length && g.querySelector('.infolayer'); }",
                           arg=f".tile[data-tile-id='{P1}']", timeout=60000)
    assert GROUPS not in page.evaluate(TEXTS, figure), "no panel's id in a figure"
    shown = page.evaluate("() => document.body.textContent + JSON.stringify([...document.querySelectorAll('.js-plotly-plot')].map((g) => [g.layout, (g.data || []).map((t) => [t.name, t.marker && t.marker.colorbar])]))")
    assert SAID not in shown, [shown[max(0, i - 80):i + 40] for i in range(len(shown)) if shown.startswith(SAID, i)][:5]
