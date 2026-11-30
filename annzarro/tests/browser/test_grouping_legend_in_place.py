"""A Cell Plot coloured by a grouping follows the grouping's names, order and colours in its legend, in place (0.8.2, T4;
operator: "changing group orders does not update the legend of a Cell Plot that is colored by the same grouping").

Reorder: the legend lists the groups in the grouping's order, and follows an order change with no request. The legend order is
`legendrank`; the trace order (and so the drawing order of the points) does not change.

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
    C, GA, P, TYPES, _computes, _grouping, _open, _plot, _wait_legend, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def _legend_order(page):
    """The legend entries as Plotly lists them: the shown entries by `legendrank`, then trace order (Plotly's own rule)."""
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.map((d, i) => [d, i]).filter(([d]) => d.showlegend !== false && d.name !== 'Focused Cell')
            .sort((a, b) => ((a[0].legendrank ?? 1000) - (b[0].legendrank ?? 1000)) || (a[1] - b[1])).map(([d]) => d.name); }""", C)


def _trace_order(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.filter((d) => d.showlegend === false && d.legendgroup).map((d) => d.name); }""", C)


def _set_order(page, order):
    page.evaluate("""([id, order]) => { window.PanelManager.getPanel(id).updateConfig({ order }); }""", [GA, order])


def test_the_legend_follows_the_groupings_order(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(order={"by": "name"})}, open_ids=(P, GA))
    _wait_legend(page, TYPES)
    assert _legend_order(page) == sorted(TYPES), "the grouping's order (by name), not the order the server listed the groups in"
    points = _trace_order(page)
    asked = len(_computes(page))
    _set_order(page, {"by": "name", "reverse": True})
    until(page, "([t, first]) => { const gd = document.querySelector(t + ' .js-plotly-plot');"
                " const l = gd.data.map((d, i) => [d, i]).filter(([d]) => d.showlegend !== false && d.name !== 'Focused Cell')"
                ".sort((a, b) => ((a[0].legendrank ?? 1000) - (b[0].legendrank ?? 1000)) || (a[1] - b[1])).map(([d]) => d.name);"
                " return l[0] === first; }", [C, sorted(TYPES)[-1]])
    assert _legend_order(page) == sorted(TYPES, reverse=True)
    waits.expect_stays(lambda: len(_computes(page)) == asked, "an order change asks the server for nothing", page=page, seconds=0.8)
    assert sorted(_trace_order(page)) == sorted(points), "the same groups are drawn"
