"""A Cell Plot linked to a cell table, coloured by a number, keeps each point's own colour under Strong on top (0.8.3).

Strong on top (the default) draws the largest |colour| last by reordering every per-point array of the trace. The traces of a
plot linked to a cell table hold typed x and y (J6); the reorder once skipped typed arrays, so the colours moved and the
coordinates did not: every point was drawn in another cell's colour, and a click named another cell. For each drawn point the
colour (and the coordinates) must be the ones of the cell named in its customdata, sorted, unsorted (the button off) and sorted
again.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import numpy as np

from annzarro.tests.browser.test_legend_hidden_table_filter import (  # noqa: F401  (fixtures and helpers of the table-filter harness)
    GD, GREY, P, T, _search, page, server)
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.zarr_compat import open_group

SORT_BUTTON = f"#sort-by-color-{P}"


def _link(root, store, table=T):
    ax = lambda c: {"type": "obsm", "key": "X_umap", "column": c}  # noqa: E731
    cfgs = {P: {"id": P, "x": ax("0"), "y": ax("1"), "z": None, "tableFilter": table, "removeNonTableEntries": False,
                "color": {"type": "obs", "key": "total_counts", "column": ""}},
            T: {"id": T, "title": "Table", "columns": [{"type": "obs", "key": "cell_type", "column": ""}]}}
    hierarchy = [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 60}, {"percentage": 40}],
                  "children": [{"type": "tile", "id": P, "controlsVisible": True}, {"type": "tile", "id": T, "controlsVisible": True}]}]
    view = {"v": 1, "subset": None, "layout": {"v": 1, "hierarchy": hierarchy,
            "controlState": {i: True for i in cfgs}, "panelConfigs": cfgs}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


# the drawn points of the coloured traces: [cell, colour, x, y] each, and whether the trace is in the colour-sorted order
POINTS = """(sel) => { const gd = document.querySelector(sel);
    const out = []; let sorted = false;
    for (const t of gd.data) {
        if (t.meta === 'az-legend' || !t.x || /^focused/i.test(t.name || '') || !t.marker || !t.marker.colorscale || !t.marker.color) continue;
        if (t._azOrder) sorted = true;
        const names = Array.isArray(t.customdata) ? t.customdata : t.text;
        for (let i = 0; i < t.x.length; i++) out.push([String(names[i]), t.marker.color[i], t.x[i], t.y[i]]);
    }
    return { out, sorted }; }"""


def _truth(store):
    obs = open_group(store + "/obs", mode="r")
    names = [str(n) for n in obs["_index"][:]]
    counts = np.asarray(obs["total_counts"][:], dtype=float)
    umap = np.asarray(open_group(store + "/obsm", mode="r")["X_umap"][:], dtype=float)
    return {n: (counts[i], umap[i, 0], umap[i, 1]) for i, n in enumerate(names)}


def _check(page, truth, sorted_expected):
    page.wait_for_function(f"""(sel) => {{ const gd = document.querySelector(sel);
        return !!gd && !!gd.data && gd.data.some((t) => t.marker && t.marker.colorscale && t.x && t.x.length
            && !!t._azOrder === {'true' if sorted_expected else 'false'}); }}""", arg=GD, timeout=60000)
    got = page.evaluate(POINTS, GD)
    assert got["sorted"] == sorted_expected, got["sorted"]
    assert got["out"], "no coloured points drawn"
    wrong = [p for p in got["out"] if p[0] not in truth or not np.allclose(p[1:], truth[p[0]], rtol=1e-5, atol=1e-5)]
    assert not wrong, f"{len(wrong)} of {len(got['out'])} points carry another cell's colour or position, e.g. {wrong[:3]}"


def test_each_point_keeps_its_cells_colour_sorted_unsorted_and_sorted_again(page, server):
    root, store = server
    truth = _truth(store)
    page.goto(_link(root, store))
    page.wait_for_selector('.tile[data-tile-id="cell-table-L"] .dataTables_scrollBody tbody tr', timeout=30000)
    # the first draw of a plot linked to a table holds typed x and y (a search later redraws them as plain arrays)
    _check(page, truth, sorted_expected=True)
    page.click(SORT_BUTTON)
    _check(page, truth, sorted_expected=False)
    page.click(SORT_BUTTON)
    _check(page, truth, sorted_expected=True)
    # and after the table is searched
    _search(page, "cell_01")
    page.wait_for_function("""([sel, grey]) => { const gd = document.querySelector(sel);
        return !!gd && !!gd.data && gd.data.some((t) => t.name === grey && t.x && t.x.length); }""", arg=[GD, GREY], timeout=60000)
    _check(page, truth, sorted_expected=True)


# the next reorder by colour is drawn, and its promise is kept back until __goOn()
HOLD_THE_SORT = """() => { const real = Plotly.restyle; window.__held = false;
    Plotly.restyle = function (gd, update, ...rest) {
        const drawn = real.call(this, gd, update, ...rest);
        if (window.__held || !update || !('x' in update) || !('marker.color' in update)) return drawn;
        window.__held = true;
        return Promise.resolve(drawn).then((v) => new Promise((go) => { window.__goOn = () => { Plotly.restyle = real; go(v); }; })); }; }"""


def test_a_change_while_the_points_are_being_sorted_keeps_each_cells_colour(page, server):
    """The order is noted with the points it was given to, not after the wait for their drawing: a change made in that wait undoes it."""
    root, store = server
    truth = _truth(store)
    page.goto(_link(root, store, table="none"))
    _check(page, truth, sorted_expected=True)
    page.evaluate(HOLD_THE_SORT)
    page.evaluate("(id) => { window.PanelManager.getPanel(id).refreshPlot(); }", P)
    page.wait_for_function("() => window.__held && window.__goOn")
    page.evaluate("(id) => document.getElementById(`reverse-colormap-${id}`).click()", P)
    page.wait_for_function("(sel) => document.querySelector(sel)._fullData.some((t) => t.marker && t.marker.reversescale === true)", arg=GD)
    _check(page, truth, sorted_expected=True)
    page.evaluate("() => window.__goOn()")
    expect_stays(lambda: _check(page, truth, sorted_expected=True), reason="the first draw goes on after its wait and must not touch the points again", page=page)
