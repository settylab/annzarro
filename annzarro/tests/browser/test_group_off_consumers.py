"""A group turned off, as the plots and lists that read the grouping see it (group-states-082.md 2): the group is not shown as a
group, its cells stay in it for every count. Turning a group off is a display fact (`off: true` in the group's entry): nothing is
asked of the server.

1.  A Cell Plot coloured by the grouping: no legend entry for the group, its cells drawn as cells in no group.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import (  # noqa: E402,F401  (fixtures: served, page)
    C, GA, P, TYPES, _computes, _grouping, _open, _plot, _traces, _wait_legend, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

G = f'.tile[data-tile-id="{GA}"]'
OFF = {"name": "NK cell", "key": ["c:NK cell"], "off": True}


def _set_overrides(page, entries):
    """What the grouping's menu does: the entries of `groupOverrides` set on the panel (an edit of display fields)."""
    page.evaluate("""([id, entries]) => { const p = window.PanelManager.getPanel(id);
        p.updateConfig({ groupOverrides: entries.length ? entries : undefined }); }""", [GA, entries])


def _names(page):
    return [t[0] for t in _traces(page)]


def test_a_cell_plot_draws_a_group_that_is_off_as_cells_in_no_group_and_follows_the_switch(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(groupOverrides=[OFF])}, open_ids=(P, GA))
    _wait_legend(page, ["B cell"])
    names = _traces(page)
    assert "NK cell" not in [n[0] for n in names], names
    grey = [n for n in names if n[0] == "Not in any group"]
    assert grey and grey[0][2] == 200, names                     # the 200 NK cells are drawn, as cells in no group
    assert [n[0] for n in names if n[0] in TYPES] == [t for t in TYPES if t != "NK cell"], "the other groups keep their order"
    asked = len(_computes(page))
    # turned on again: the group is back in the legend, with its colour, and nothing was asked
    _set_overrides(page, [])
    _wait_legend(page, ["NK cell"])
    assert "Not in any group" not in _names(page)
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a switch asks the server for nothing", page=page, seconds=0.8)
    _set_overrides(page, [OFF])
    until(page, "([t]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !gd.data.some(d => d.name === 'NK cell'); }", [C])
