"""Legend length, "Entries, at most", in a real browser (utils/legend-length.js, legend-shorten.js; design-legend-length.md).

A Count Plot pie and a ring pie, the Cell Plot (the 64-entry clone column of the many-categories fixture) and a large Cell Plot:
a cap lists the first entries and a last line "+ N more" whose hover names the hidden ones and whose click does nothing; the
plot draws every cell, a hidden level stays hidden and a double click isolates against all levels; All lists every entry.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
Set ANNZARRO_SHOTS to a folder to keep the screenshots (headless).
"""
import base64
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser import test_many_categories as M  # noqa: E402
from annzarro.tests.browser import test_large_one_trace_per_group as LG  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import page as cell_page  # noqa: E402,F401  (the fixture)
from annzarro.tests.browser.test_many_categories import server  # noqa: E402,F401  (the fixture)

served = cc.served
page = cc.page
large_server = LG.server
large_page = LG.page

CELL = '.tile[data-tile-id="cell-plot-M"] .js-plotly-plot'
BY = {"source": {"type": "cell-group", "key": cc.GA}}
TWO = {"id": cc.GA, "title": "Cell types by condition", "version": 1, "partitionings": [cc.CELL_TYPE, cc.CONDITION]}


def _shot(page, locator, name):
    folder = os.environ.get("ANNZARRO_SHOTS")
    if folder:
        os.makedirs(folder, exist_ok=True)
        page.locator(locator).screenshot(path=os.path.join(folder, name))


# ------------------------------------------------------------------------------------------------ the Count Plot

LEGEND = """(s) => { const p = document.querySelector(s + ' .ccnt-plot');
    return { proxies: p.data.filter(t => t.meta === 'az-legend').map(t => ({ name: t.name, more: !!t.azMore, hover: t.azHover || null, visible: t.visible })),
             pies: p.data.filter(t => t.type === 'pie').map(t => ({ labels: t.labels, values: Array.from(t.values) })),
             texts: [...p.querySelectorAll('.legend .legendtext')].map(n => n.textContent) }; }"""


def _count_open(page, served, look=None, **config):
    count = cc._count(mode="pie", x=BY, **config)
    if look is not None:
        count["look"] = look
    cc._open(page, served, {cc.CC: count, cc.GA: TWO}, open_ids=(cc.CC, cc.GA))
    cc._drawn(page, "pie")
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .legend .legendtext').length > 0", cc.S)


def test_a_pie_cut_to_two_slices_lists_two_and_says_how_many_more_and_which(page, served):
    _count_open(page, served, look={"legendMax": 2})
    got = page.evaluate(LEGEND, cc.S)
    names = [p["name"] for p in got["proxies"]]
    assert len(names) == 3 and names[2] == "+ %d more" % (len(got["pies"][0]["labels"]) - 2), got
    line = got["proxies"][2]
    assert line["more"] and line["hover"].split("\n")[-1] == "Plot Options › Legend lists all."
    assert line["hover"].split("\n")[0] == got["pies"][0]["labels"][2], "the first hidden slice"
    # display only: the pie draws every slice
    assert len(got["pies"][0]["labels"]) > 2 and sum(got["pies"][0]["values"]) > 0
    # hover it (an SVG title on the entry), and keep the picture
    page.evaluate("""(s) => { const t = [...document.querySelectorAll(s + ' .ccnt-plot .legend g.traces')].find(n => /more/.test(n.textContent));
        const title = t.querySelector(':scope > title'); window.__moreTitle = title && title.textContent; }""", cc.S)
    assert page.evaluate("() => window.__moreTitle") == line["hover"]
    box = page.locator(f"{cc.S} .ccnt-plot .legend g.traces").nth(2)
    box.hover()
    # a headless capture has no native tooltip: for the picture the entry's title text is drawn as a box beside the line
    # (an illustration of the title the assertion above reads, not a second feature)
    page.evaluate("""([s, text]) => { const at = [...document.querySelectorAll(s + ' .ccnt-plot .legend g.traces')].find(n => /more/.test(n.textContent)).getBoundingClientRect();
        const tip = document.createElement('div'); tip.textContent = text; tip.style.cssText = 'position:fixed;white-space:pre;z-index:99999;font:12px system-ui;background:#ffffe1;'
            + 'border:1px solid #888;padding:3px 6px;left:' + (at.left + 14) + 'px;top:' + (at.bottom + 4) + 'px'; document.body.appendChild(tip); }""", [cc.S, line["hover"]])
    _shot(page, cc.S, "pie-more-hover.png")


def test_a_click_on_the_more_line_changes_neither_the_figure_nor_the_settings(page, served):
    _count_open(page, served, look={"legendMax": 2})
    before = page.evaluate(LEGEND, cc.S)
    config = cc._config(page)
    page.locator(f"{cc.S} .ccnt-plot .legend g.traces").nth(2).click()
    page.locator(f"{cc.S} .ccnt-plot .legend g.traces").nth(2).dblclick()
    waits.expect_stays(lambda: page.evaluate(LEGEND, cc.S) == before, "a click on the line leaves the figure as it was", page=page, seconds=0.8)
    assert cc._config(page) == config
    assert page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').data.filter(t => t.meta === 'az-legend').every(t => t.visible !== 'legendonly')", cc.S)


def test_all_lists_every_slice_in_the_figures_own_legend(page, served):
    _count_open(page, served, look={"legendMax": "all"})
    got = page.evaluate(LEGEND, cc.S)
    assert got["proxies"] == []
    assert len(got["texts"]) == len(got["pies"][0]["labels"]), got
    # the same pie as with a cap: display only
    _count_open(page, served, look={"legendMax": 1})
    capped = page.evaluate(LEGEND, cc.S)
    assert capped["pies"] == got["pies"]


def test_a_ring_pie_caps_each_ring_section_on_its_own(page, served):
    _count_open(page, served, look={"legendMax": 2}, rings={"by": "factors"})
    got = page.evaluate(LEGEND, cc.S)
    names = [p["name"] for p in got["proxies"]]
    heads = [n for n in names if n.startswith("<b>")]
    assert len(heads) == 2, names
    first, second = names.index(heads[0]), names.index(heads[1])
    # the first ring has more levels than the cap: two entries and its line; the second has two levels: both, no line
    assert second - first - 1 == 3 and names[first + 3].startswith("+ "), names
    assert len(names) - second - 1 == 2 and not any(n.startswith("+ ") for n in names[second + 1:]), names
    _shot(page, cc.S, "ring-pie-per-section.png")


# ------------------------------------------------------------------------------------------------ the Cell Plot


def _go(page, root, store, **extra):
    link = M._link(root, store, colour="clone")
    head, enc = link.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"]["cell-plot-M"].update(extra)
    page.goto(head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    page.wait_for_function("() => document.querySelectorAll('%s .legend g.traces').length >= 3" % CELL, timeout=60000)
    until(page, "(sel) => { const g = document.querySelector(sel); return !!g._fullLayout.legend && g._fullLayout.legend._width > 0; }", CELL)


CELL_STATE = """() => { const gd = document.querySelector('%s');
    const entries = gd.data.filter(t => t.meta === 'az-legend' && !t.azMore);
    return { listed: entries.filter(t => t.showlegend !== false).map(t => t.name), unlisted: entries.filter(t => t.showlegend === false).map(t => t.name),
             more: gd.data.filter(t => t.azMore).map(t => ({ name: t.name, hover: t.azHover, showlegend: t.showlegend })),
             points: gd.data.filter(t => t.meta === 'az-points').reduce((n, t) => n + (t.x ? t.x.length : 0), 0),
             drawn: [...gd.querySelectorAll('.legend .legendtext')].map(n => n.textContent),
             hidden: gd.data.filter(t => t.visible === 'legendonly').map(t => t.name) }; }""" % CELL


def test_the_cell_plots_default_lists_every_entry(cell_page, server):
    root, store = server
    _go(cell_page, root, store)
    got = cell_page.evaluate(CELL_STATE)
    assert len(got["listed"]) == 64 and got["unlisted"] == [] and got["more"] == []


def test_a_cell_plot_cut_to_ten_lists_ten_and_a_line_and_draws_every_cell(cell_page, server):
    root, store = server
    _go(cell_page, root, store)
    full = cell_page.evaluate(CELL_STATE)
    _go(cell_page, root, store, legendMax=10)
    got = cell_page.evaluate(CELL_STATE)
    assert got["listed"] == full["listed"][:10]
    assert len(got["unlisted"]) == 54 and [m["name"] for m in got["more"]] == ["+ 54 more"]
    assert got["drawn"] == full["listed"][:10] + ["+ 54 more"]
    assert got["points"] == full["points"], "display only: every cell is drawn"
    hover = got["more"][0]["hover"].split("\n")
    assert hover[:30] == got["unlisted"][:30] and hover[30] == "and 24 more" and hover[31] == "Plot Options › Legend lists all."
    _shot(cell_page, '.tile[data-tile-id="cell-plot-M"]', "cell-plot-ten-entries.png")


def test_the_line_is_the_last_entry_of_the_last_column(cell_page, server):
    root, store = server
    _go(cell_page, root, store, legendMax=10, legendColumns=3)
    until(cell_page, "(sel) => !!document.querySelector(sel).querySelector('g.legend3 g.traces')", CELL, timeout=30)
    got = cell_page.evaluate("""() => { const gd = document.querySelector('%s');
        const cols = (id) => [...gd.querySelectorAll('g.' + id + ' g.traces text')].map(n => n.textContent);
        return { one: cols('legend'), two: cols('legend2'), three: cols('legend3') }; }""" % CELL)
    assert got["three"][-1] == "+ 54 more" and len(got["one"]) + len(got["two"]) + len(got["three"]) == 11, got


def test_a_click_on_the_cell_plots_line_changes_nothing(cell_page, server):
    root, store = server
    _go(cell_page, root, store, legendMax=10)
    before = cell_page.evaluate(CELL_STATE)
    config = cell_page.evaluate("() => window.PanelManager.getPanel('cell-plot-M').getConfig()")
    line = cell_page.locator(f"{CELL} .legend g.traces").nth(10)
    line.click()
    line.dblclick()
    waits.expect_stays(lambda: cell_page.evaluate(CELL_STATE) == before and cell_page.evaluate(
        "() => window.PanelManager.getPanel('cell-plot-M').getConfig()") == config, "a click on the line changes neither figure nor settings", page=cell_page, seconds=0.8)


def _listed_is(page, n):
    until(page, "(n) => { const g = document.querySelector('%s'); return g.data.filter(t => t.meta === 'az-legend' && !t.azMore && t.showlegend !== false).length === n; }" % CELL, n)


def _set_max(page, value):
    """Type a number into Entries, at most, or tick/untick All, in Plot Options; waits until the legend lists as many."""
    if not page.is_visible("#legend-max-cell-plot-M"):
        page.click("#aesthetics-menu-btn-cell-plot-M")
        if not page.is_visible("#legend-max-cell-plot-M"):
            page.click("details[data-panel='cell-plot-M'][data-section='legend'] summary")
    if value == "all":
        page.check("#legend-max-cell-plot-M-all")
    else:
        if page.is_checked("#legend-max-cell-plot-M-all"):
            page.uncheck("#legend-max-cell-plot-M-all")
        page.fill("#legend-max-cell-plot-M", str(value))
        page.press("#legend-max-cell-plot-M", "Tab")
    _listed_is(page, 64 if value == "all" else min(int(value), 64))


def test_the_all_tick_and_the_box_in_plot_options(cell_page, server):
    root, store = server
    _go(cell_page, root, store)
    cell_page.click("#aesthetics-menu-btn-cell-plot-M")
    cell_page.click("details[data-panel='cell-plot-M'][data-section='legend'] summary")
    assert cell_page.is_checked("#legend-max-cell-plot-M-all")
    assert cell_page.is_disabled("#legend-max-cell-plot-M")
    assert cell_page.get_attribute("#legend-max-cell-plot-M", "title") == "All entries are listed."
    assert cell_page.get_attribute("#legend-max-cell-plot-M", "placeholder") == "20"
    cell_page.uncheck("#legend-max-cell-plot-M-all")
    _listed_is(cell_page, 20)
    assert cell_page.evaluate("() => window.PanelManager.getPanel('cell-plot-M').getConfig().legendMax") == 20
    got = cell_page.evaluate(CELL_STATE)
    assert len(got["listed"]) == 20 and got["more"][0]["name"] == "+ 44 more"
    _set_max(cell_page, 8)
    assert len(cell_page.evaluate(CELL_STATE)["listed"]) == 8
    _set_max(cell_page, "all")
    got = cell_page.evaluate(CELL_STATE)
    assert len(got["listed"]) == 64 and got["unlisted"] == [] and all(m["showlegend"] is False for m in got["more"])
    assert cell_page.evaluate("() => window.PanelManager.getPanel('cell-plot-M').getConfig().legendMax") in (None, "all")


def test_a_level_hidden_before_it_fell_past_the_cap_stays_hidden_and_is_counted(cell_page, server):
    root, store = server
    _go(cell_page, root, store)
    first = cell_page.evaluate(CELL_STATE)["listed"][5]
    cell_page.locator(f"{CELL} .legend g.traces").nth(5).click()
    until(cell_page, "(n) => document.querySelector('%s').data.some(t => t.name === n && t.visible === 'legendonly')" % CELL, first)
    status = "() => (document.querySelector('.tile[data-tile-id=\"cell-plot-M\"] .plot-status') || {}).textContent || ''"
    counted = cell_page.evaluate(status)
    _set_max(cell_page, 3)
    got = cell_page.evaluate(CELL_STATE)
    assert first in got["unlisted"] and first in got["hidden"], "hidden, though no longer listed"
    assert cell_page.evaluate(status) == counted, "the status strip still counts its cells"
    _set_max(cell_page, "all")
    assert first in cell_page.evaluate(CELL_STATE)["hidden"], "and greyed again when listed"
    assert cell_page.evaluate("(n) => [...document.querySelectorAll('%s .legend g.traces')].some(g => g.textContent === n && g.style.opacity !== '1' && g.style.opacity !== '')" % CELL, first)


def test_a_double_click_on_a_listed_entry_isolates_against_the_unlisted_ones_too(cell_page, server):
    root, store = server
    _go(cell_page, root, store, legendMax=5)
    cell_page.locator(f"{CELL} .legend g.traces").nth(1).dblclick()
    until(cell_page, "() => (window.PanelManager.getPanel('cell-plot-M').getConfig().color.hiddenLevels || []).length === 63", None)
    got = cell_page.evaluate(CELL_STATE)
    shown = cell_page.evaluate("() => window.PanelManager.getPanel('cell-plot-M').getConfig().color.hiddenLevels")
    assert shown and len(shown) == 63, "every other level is hidden, the unlisted ones with them"
    assert len(got["hidden"]) >= 63
    cell_page.locator(f"{CELL} .legend g.traces").nth(1).dblclick()
    until(cell_page, "() => !(window.PanelManager.getPanel('cell-plot-M').getConfig().color.hiddenLevels || []).length", None)
    until(cell_page, "(sel) => !document.querySelector(sel).data.some(t => t.visible === 'legendonly')", CELL)


# ------------------------------------------------------------------------------------------------ large plots


def test_a_large_plot_lists_its_cap_after_a_draw_and_after_the_cap_changes(large_page, large_server):
    LG._open(large_page, large_server, "kind")
    LG._settled(large_page)
    state = """(sel) => { const g = document.querySelector(sel);
        return { listed: g.data.filter(t => t.meta === 'az-legend' && !t.azMore && t.showlegend !== false).map(t => t.name),
                 more: g.data.filter(t => t.azMore && t.showlegend !== false).map(t => t.name),
                 points: g.data.filter(t => t.meta === 'az-points').length }; }"""
    assert large_page.evaluate(state, LG.GD) == {"listed": LG.KINDS, "more": [], "points": 4}
    large_page.evaluate("() => { window.__glBytes = 0; }")
    large_page.evaluate("""async () => { const p = window.PanelManager.getPanel('cell-plot-L'); const s = p.getConfig(); s.legendMax = 2;
        const { applyLegendOptions } = await import('/static/js/utils/legend-options.js');
        await applyLegendOptions(document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot'), s, 'v'); }""")
    LG._settled(large_page)
    got = large_page.evaluate(state, LG.GD)
    assert got == {"listed": LG.KINDS[:2], "more": ["+ 2 more"], "points": 4}, got
    assert large_page.evaluate("() => window.__glBytes") < LG.QUIET, "no positions uploaded"
