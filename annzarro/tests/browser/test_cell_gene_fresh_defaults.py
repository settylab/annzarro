"""A new Cell-Gene plot draws once, on the layers its defaults pick (0.8.3).

Color and Size of a new plot follow what the dataset's layers hold (the mean on the log-normalised layer, decision 24), known
only when every layer's kind has been asked. The genes are not asked for before: a plot that drew on the layer it started
with, and again on the one the defaults pick, reported ``ready`` for the first draw, so a reader of its configuration and of
what it drew in between got two different layers (a test_cell_gene_end_to_end failure under load, rare).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GA, GENES, P, S1, TP, _config, _drawn, _open, _sig, page, served)
from annzarro.tests.browser import waits  # noqa: E402

KIND = "**/api/v1/data/matrix_kind*"


def test_a_new_plot_asks_for_its_genes_once_the_layers_are_known_and_on_the_layer_the_defaults_pick(page, served):
    held = []
    page.route(KIND, lambda route: held.append(route))           # the kinds are asked, and not answered yet
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}
    fresh = {"id": P, "title": "Cell-Gene Plot 1", "version": 1, "mode": "dots", "cellAxis": {"type": "cell-group", "key": GA},
             "sections": [{"source": S1, "rows": "genes"}]}             # no color, no size: a new plot's
    _open(page, served, {P: fresh, S1: _sig(S1, "Markers", GENES[:3]), GA: grouping}, open_ids=(P, S1))
    assert page.evaluate("(s) => document.querySelector(s + ' .cgene-panel').dataset.state", TP) != "ready"
    waits.expect_stays(lambda: not [f for c in page.asked for f in (c.get("features") or [])],
                       "the genes are not asked for while the layers' kinds are: the absence of a request cannot be waited on",
                       page=page, seconds=1.0)
    assert held, "the kinds were asked for"

    for route in held:
        route.continue_()
    st = _drawn(page)
    assert st["rows"] == 3
    assert _config(page)["color"] == {"stat": "mean", "layer": "logged"}
    layers = {f["layer"] for c in page.calls for f in (c.get("features") or [])}
    assert layers == {"logged", "counts"}, "the genes were asked for on the layers the defaults picked (Color logged, Size counts), never on X"
