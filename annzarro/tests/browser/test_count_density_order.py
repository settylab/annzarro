"""A 2D density coloured by a grouping follows the grouping's order as it is edited, with no reload: its layers, the legend, and the Cell
points drawn over them (each level's points in that level's colour, in that level's place in the draw order).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

served = cc.served
page = cc.page
CC, GA, S = cc.CC, cc.GA, cc.S
G = f'.tile[data-tile-id="{GA}"]'
GROUPING = {"type": "cell-group", "key": GA}
SIZES = {"B cell": 500, "T cell": 300, "NK cell": 200, "Monocyte": 150, "Dendritic": 45, "Platelet": 5}
DEPTH = {"source": {"type": "obs", "key": "depth"}}
SCORE = {"source": {"type": "obs", "key": "score"}}


def _open(page, served, **extra):
    grouping = {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE]}
    cc._open(page, served, {CC: cc._count(mode="density2d", x=DEPTH, y=SCORE, split={"source": GROUPING}, **extra), GA: grouping}, open_ids=(CC, GA))
    cc._drawn(page, "density2d")
    page.wait_for_selector(f"{G} .cgg-row", timeout=30000)


def _list(page):
    return page.evaluate("(g) => [...document.querySelectorAll(g + ' .cgg-row .cgg-name')].map((e) => e.textContent)", G)


def _layers(page):
    """The names of the layers (contours, heatmaps) in draw order, and of the legend's markers."""
    return page.evaluate("""(s) => { const d = [...document.querySelector(s + ' .ccnt-plot').data];
        return { layers: d.filter((t) => t.type === 'contour' || t.type === 'heatmap').map((t) => t.name),
                 legend: d.filter((t) => t.type === 'scatter' && t.name).map((t) => t.name) }; }""", S)


def _follows(page):
    want = _list(page)
    until(page, """([s, want]) => { const d = [...document.querySelector(s + ' .ccnt-plot').data];
        const names = (f) => d.filter(f).map((t) => t.name).join();
        // the layers are drawn last group first (the first group lies on top); the legend lists them in the group list's order
        const layers = d.filter((t) => t.type === 'contour' || t.type === 'heatmap').map((t) => t.name).reverse().join();
        return layers === want.join() && names((t) => t.type === 'scatter' && t.name) === want.join(); }""", [S, want])
    return want


def _focus_row(page, name):
    page.evaluate("""([g, name]) => { [...document.querySelectorAll(g + ' .cgg-row')].find((r) => r.querySelector('.cgg-name').textContent === name).focus(); }""", [G, name])
    until(page, "([g, name]) => { const e = document.activeElement; return !!e && e.classList.contains('cgg-row') && e.querySelector('.cgg-name').textContent === name; }", [G, name])


def _choose(page, key):
    page.click(f"{G} .cgg__order")
    page.wait_for_selector("[data-popover='order']")
    page.click(f"[data-popover='order'] [data-order='{key}']")
    page.wait_for_selector("[data-popover='order']", state="detached")


@pytest.mark.parametrize("layers", [None, {"fill": True, "lines": True}, {"image": True}], ids=["contours", "fill-lines", "image"])
def test_the_layers_and_the_legend_follow_a_move_the_order_menu_and_reverse(page, served, layers):
    _open(page, served, **({"layers": layers} if layers else {}))
    assert _follows(page) == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    _focus_row(page, "B cell")
    page.keyboard.press("Alt+ArrowDown")
    page.keyboard.press("Alt+ArrowDown")
    assert _follows(page)[:3] == ["T cell", "NK cell", "B cell"]
    _choose(page, "name")
    assert _follows(page) == sorted(SIZES, key=str.lower)
    _choose(page, "size")
    assert _follows(page) == ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
    _choose(page, "reverse")
    assert _follows(page)[0] == "Platelet"


def _points_by_colour(page):
    """Each point colour (rgb, alpha dropped) to how many points it draws, and each legend marker's colour to its name."""
    return page.evaluate("""(s) => { const d = [...document.querySelector(s + ' .ccnt-plot').data];
        const rgb = (c) => { c = String(c); const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(c);
            return m ? `rgb(${parseInt(m[1], 16)}, ${parseInt(m[2], 16)}, ${parseInt(m[3], 16)})` : c.replace(/, [\\d.]+\\)$/, ')').replace(/^rgba/, 'rgb'); };
        const counts = {};
        for (const t of d.filter((x) => x.type === 'scattergl')) counts[rgb(t.marker.color)] = (counts[rgb(t.marker.color)] || 0) + t.x.length;
        const names = {};
        for (const t of d.filter((x) => x.type === 'scatter' && x.name)) names[rgb(t.marker.color)] = t.name;
        return { counts, names }; }""", S)


def test_the_points_follow_the_order_each_level_in_its_own_colour(page, served):
    _open(page, served, layers={"points": True})
    until(page, "(s) => /Cells drawn as points/.test(document.querySelector(s + ' .ccnt-density-notes').textContent)", S, timeout=60)
    _focus_row(page, "B cell")
    page.keyboard.press("Alt+End")
    want = _follows(page)
    assert want[-1] == "B cell"
    until(page, "(s) => /Cells drawn as points/.test(document.querySelector(s + ' .ccnt-density-notes').textContent)", S, timeout=60)
    # a level's points are drawn in its colour: no level has more points than it has cells (the points of a bigger level, in a smaller one's colour,
    # are what a reorder that did not carry the points showed)
    got = _points_by_colour(page)
    assert got["counts"], "points are drawn"
    for colour, n in got["counts"].items():
        name = got["names"].get(colour)
        assert name, f"a point colour with no legend entry: {colour}, {got['names']}"
        assert n <= SIZES[name], f"{name} has {n} points for {SIZES[name]} cells"
