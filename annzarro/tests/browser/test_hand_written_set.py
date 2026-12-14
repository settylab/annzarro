"""A view written by hand may leave a panel's own ``id`` out of its configuration: the panel takes the id of its tile.

Without it a Cell Count Plot had no source of its own and said "The count was deleted.", a Cell-Gene Plot likewise, and
neither drew anything. Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page

GENE_PLOT = "cell-gene-B"
BY_TYPE = {"source": {"type": "obs", "key": "cell_type"}}


@pytest.mark.parametrize("panel, config, root", [
    (cc.CC, {"mode": "bar", "x": BY_TYPE}, ".ccnt-panel"),
    (GENE_PLOT, {"mode": "dots", "sections": [{"gene": "GENE003"}], "cellAxis": BY_TYPE["source"],
                 "color": {"stat": "mean", "layer": "logged"}, "size": {"stat": "fraction_of_cells", "layer": "logged"}},
     ".cgene-panel"),
], ids=["cell-count", "cell-gene"])
def test_a_panel_whose_config_has_no_id_of_its_own_is_drawn(page, served, panel, config, root):
    assert "id" not in config
    cc._goto_fresh(page, cc._url(served, [panel], {panel: config}))
    tile = f'.tile[data-tile-id="{panel}"]'
    page.wait_for_selector(f"{tile} {root}[data-state]", timeout=60000)
    try:
        until(page, """([t, r]) => document.querySelector(`${t} ${r}`).dataset.state === 'ready'
            || /was deleted/.test(document.querySelector(t).innerText)""", [tile, root], timeout=60)
    except AssertionError:
        pass        # said below, with what the tile showed
    shown = page.inner_text(tile)
    assert "was deleted" not in shown, shown
    assert page.get_attribute(f"{tile} {root}", "data-state") == "ready", shown
