"""Legend length when the legend changes in place and in 3D (utils/legend-shorten.js; design-legend-length.md step 3): a Cell Plot
coloured by a grouping, regular and large, 2D and 3D, with "Entries, at most" below the number of groups. A reorder of the grouping
re-lists the first entries without a draw; a rename shows in the line's hover; the Gene Plot takes the same option.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import C, GA, P, TYPES, _grouping, _open, _plot, _wait_legend, by  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import page as regular_page  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_cell_group_plots import served  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_large_group_colour import large_served  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_large_group_look_in_place import COUNT_DRAWS, _draws, _update  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

GD = f"{C} .js-plotly-plot"
Z = {"type": "obsm", "key": "X_wide", "column": "2"}
STATE = """(g) => { const gd = document.querySelector(g);
    const entries = gd.data.filter(t => t.meta === 'az-legend' && !t.azMore);
    const line = gd.data.find(t => t.azMore);
    return { listed: entries.filter(t => t.showlegend !== false).sort((a, b) => a.legendrank - b.legendrank).map(t => t.name),
             unlisted: entries.filter(t => t.showlegend === false).length, line: line && line.showlegend !== false ? line.name : null,
             hover: line ? line.azHover : null, large: !!gd.__isLarge, three: !!gd._fullLayout.scene,
             points: gd.data.filter(t => t.meta === 'az-points').length }; }"""


@pytest.fixture
def large_page(large_served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.add_init_script(COUNT_DRAWS)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.calls = []
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _open_with(page, served, large=False, **extra):
    _open(page, served, {P: _plot(color=by(GA), legendMax=2, **extra), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(page, TYPES[:2])
    until(page, "(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && gd.data.some(t => t.azMore); }", GD, timeout=60)
    if large:
        until(page, "(g) => !!document.querySelector(g).__isLarge", GD, timeout=60)
        until(page, "() => window.__largeDraws >= 1", None)


def _check_reorder(page, large):
    first = page.evaluate(STATE, GD)
    assert first["listed"] == TYPES[:2] or len(first["listed"]) == 2, first
    assert first["line"] == "+ %d more" % (len(TYPES) - 2) and first["unlisted"] == len(TYPES) - 2, first
    assert first["points"] == len(TYPES), "every group is drawn"
    draws = _draws(page) if large else None
    _update(page, {"order": {"by": "name", "reverse": True}})
    until(page, "([g, b]) => JSON.stringify(document.querySelector(g).data.filter(t => t.meta === 'az-legend' && !t.azMore && t.showlegend !== false)"
                ".sort((a, b) => a.legendrank - b.legendrank).map(t => t.name)) !== b", [GD, json.dumps(first["listed"])])
    after = page.evaluate(STATE, GD)
    assert after["listed"] == sorted(TYPES, reverse=True)[:2], after
    assert after["line"] == first["line"] and after["unlisted"] == len(TYPES) - 2
    assert sorted(after["hover"].split("\n")[:-1]) == sorted(sorted(TYPES, reverse=True)[2:]), after["hover"]
    assert after["points"] == len(TYPES)
    # the drawn legend says the same
    until(page, "([g, n]) => [...document.querySelector(g).querySelectorAll('.legend g.traces text')].map(x => x.textContent).join('|') === n.join('|')",
          [GD, after["listed"] + [after["line"]]])
    if large:
        waits.expect_stays(lambda: _draws(page) == draws, "a reorder draws nothing again", page=page, seconds=1.0)


def test_a_reorder_relists_a_regular_cell_plot_in_place(regular_page, served):
    _open_with(regular_page, served)
    _check_reorder(regular_page, large=False)


def test_a_reorder_relists_a_large_cell_plot_in_place(large_page, large_served):
    _open_with(large_page, large_served, large=True)
    assert large_page.evaluate(STATE, GD)["large"]
    _check_reorder(large_page, large=True)


def test_a_large_3d_cell_plot_lists_its_cap_and_relists_after_a_reorder(large_page, large_served):
    _open_with(large_page, large_served, large=True, z=Z)
    assert large_page.evaluate(STATE, GD)["three"]
    _check_reorder(large_page, large=True)


def test_a_regular_3d_cell_plot_lists_its_cap_and_relists_after_a_reorder(regular_page, served):
    _open_with(regular_page, served, z=Z)
    assert regular_page.evaluate(STATE, GD)["three"]
    _check_reorder(regular_page, large=False)
    # the line is a 3D trace too: no 2D subplot appears
    assert regular_page.evaluate("(g) => document.querySelector(g).data.find(t => t.azMore).type", GD) == "scatter3d"


def test_a_rename_shows_in_the_hover_of_the_line(regular_page, served):
    _open_with(regular_page, served)
    first = regular_page.evaluate(STATE, GD)
    hidden = first["hover"].split("\n")[0]
    _update(regular_page, {"groupOverrides": [{"name": hidden, "key": ["c:" + hidden], "label": "Renamed one"}]})
    until(regular_page, "(g) => document.querySelector(g).data.find(t => t.azMore).azHover.startsWith('Renamed one')", GD)


# ------------------------------------------------------------------------------------------------ the Gene Plot, export, old links

from annzarro.tests.browser import test_palette_gene_plot as G  # noqa: E402
from annzarro.tests.browser.test_palette_gene_plot import server as gene_server  # noqa: E402,F401  (the fixture, regular and large)

GENE_CFG = {"x": {"type": "varm", "key": "X_pca", "column": "0"}, "y": {"type": "varm", "key": "X_pca", "column": "1"},
            "color": {"type": "var", "key": "module", "column": ""}}
GENE_STATE = """(pid) => { const g = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
    const e = g.data.filter(t => t.meta === 'az-legend' && !t.azMore);
    return { listed: e.filter(t => t.showlegend !== false).map(t => t.name), more: g.data.filter(t => t.azMore).map(t => t.name),
             drawn: [...g.querySelectorAll('.legend g.traces text')].map(n => n.textContent) }; }"""


def test_a_gene_plot_lists_every_module_by_default_and_takes_a_cap(gene_server):
    root, store, _mode = gene_server
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.goto(G._link(root, store, G.GENE, GENE_CFG))
            G._state(page, G.GENE, large=False)
            got = page.evaluate(GENE_STATE, G.GENE)
            assert got["listed"] == G.MODULES and got["more"] == [] and got["drawn"] == G.MODULES, got
            page.goto("about:blank")
            page.goto(G._link(root, store, G.GENE, {**GENE_CFG, "legendMax": 2}))
            G._state(page, G.GENE, large=False)
            until(page, "(pid) => document.querySelector(`.tile[data-tile-id=\"${pid}\"] .js-plotly-plot`).data.some(t => t.azMore)", G.GENE)
            got = page.evaluate(GENE_STATE, G.GENE)
            assert got["listed"] == G.MODULES[:2] and got["more"] == ["+ 2 more"], got
        finally:
            browser.close()


def test_old_links_draw_the_legend_they_drew(regular_page, served):
    # no key: every group is listed, no line, whatever the number of groups
    _open(regular_page, served, {P: _plot(color=by(GA)), GA: _grouping()}, open_ids=(P, GA))
    _wait_legend(regular_page, TYPES)
    got = regular_page.evaluate(STATE, GD)
    assert got["listed"] == TYPES and got["line"] is None and got["unlisted"] == 0
    assert regular_page.evaluate("(g) => document.querySelector(g).data.filter(t => t.azMore).length", GD) == 0
    assert "legendMax" not in regular_page.evaluate("() => window.PanelManager.getPanel('%s').getConfig()" % P)


EXPORT_SVG = """async (g) => {
  const { exportImageData } = await import('/static/js/utils/plot-export.js');
  const gd = document.querySelector(g);
  const svg = await exportImageData(gd, 'shown', { format: 'svg', width: 700, height: 400, scale: 1 });
  const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
  return [...doc.querySelectorAll('g.legend .legendtext')].map(n => n.textContent);
}"""


def test_an_exported_figure_holds_the_legend_plot_options_ask_for(regular_page, served):
    _open_with(regular_page, served)
    until(regular_page, "(g) => document.querySelectorAll(g + ' .legend g.traces').length === 3", GD)
    listed = regular_page.evaluate(STATE, GD)["listed"]
    assert regular_page.evaluate(EXPORT_SVG, GD) == listed + ["+ %d more" % (len(TYPES) - 2)]
