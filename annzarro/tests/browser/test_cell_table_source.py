"""A Cell Table as a Cell Plot's colour (grouping-top-level-082.md 6, T5a): two levels, "in Table 1" and "not in Table 1", read from the table's
rows in the browser. The store is the grouping fixture (1,200 cells, cell_type with 6 levels).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_group_plots import (  # noqa: E402,F401  (fixtures: served, page)
    C, P, TA, _open, _plot, _traces, _wait_legend, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

BY_TABLE = {"type": "table", "key": TA, "column": "", "label": "Table 1"}
TABLE = {"id": TA, "title": "Table 1", "columns": [{"type": "obs", "key": "cell_type", "column": ""}], "searchText": "NK cell"}


def _plot_over_table(**extra):
    return _plot(color=BY_TABLE, **extra)


def test_a_cell_plot_coloured_by_a_table_has_two_legend_entries_and_stores_the_count_plots_form(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    legend = _traces(page)
    assert [t[0] for t in legend] == ["in Table 1", "not in Table 1"], legend
    assert sum(t[2] for t in legend) == 1200 and legend[0][2] < legend[1][2], "the table's rows are the 'in' entry"
    stored = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color", P)
    assert stored["type"] == "table" and stored["key"] == TA


def test_the_grouping_entry_lists_the_cell_tables_and_picking_one_stores_it(page, served):
    _open(page, served, {P: _plot(), TA: TABLE}, open_ids=(P, TA))
    item = f"{C} select.axis-column-select[data-axis='color']"
    until(page, "(t) => !!document.querySelector(t + ' select.axis-type-select[data-axis=\"color\"]')", C)
    page.select_option(f"{C} select.axis-type-select[data-axis='color']", "grouping")
    until(page, "(s) => [...document.querySelectorAll(s + ' optgroup')].some((g) => g.label === 'Cell tables')", item)
    options = page.evaluate("(s) => [...document.querySelectorAll(s + ' option')].map((o) => [o.value, o.textContent])", item)
    assert [o for o in options if o[0] == f"table:{TA}"], options
    page.select_option(item, f"table:{TA}")
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.type", P) == "table"


def _notice(page):
    return page.evaluate("""(t) => { const el = document.querySelector(t + ' .score-notice');
        return el ? { state: el.dataset.state, text: el.textContent.replace(/\\s+/g, ' ').trim(),
            actions: [...el.querySelectorAll('[data-ps-action]')].map((b) => b.dataset.psAction + '|' + b.textContent.trim()) } : null; }""", C)


def test_a_closed_table_is_read_once_built_and_the_plot_is_coloured_by_it(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P,))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    assert page.evaluate("(id) => window.PanelManager.getActivePanels().some((p) => p.getId() === id)", TA) is False


def test_a_table_that_asks_before_it_builds_leaves_the_points_uncoloured_with_the_notice_and_build_colours_them(served, browser_for_limits):
    page = browser_for_limits
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P,))
    until(page, "(t) => !!document.querySelector(t + ' .score-notice')", C)
    notice = _notice(page)
    assert notice["state"] == "ask" and "Building 'Table 1'" in notice["text"], notice
    assert "score-compute|Build filter" in notice["actions"], notice
    assert page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data.filter((d) => d.name && d.name.startsWith('in ')).length", C) == 0
    page.click(f"{C} .score-notice [data-ps-action='score-compute']")
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    assert _notice(page) is None


def test_a_table_that_is_deleted_says_so_and_the_plot_stays_uncoloured(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    page.evaluate("(id) => { window.__snap = window.PanelManager.deletePanel(id); }", TA)
    until(page, "(t) => !!document.querySelector(t + ' .score-notice')", C)
    assert _notice(page)["state"] == "deleted"
    # Undo brings the table back under its own id: the plot is coloured again with no reload
    page.evaluate("async () => { await window.PanelManager.restorePanel(window.__snap); }")
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    assert _notice(page) is None


@pytest.fixture
def browser_for_limits(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.add_init_script("window.__azTableLimits = { AUTO_ROWS: 0, ASK_ROWS: 1000000000 };")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


A = f'.tile[data-tile-id="{TA}"]'


def _count(page, name):
    return page.evaluate("""([t, n]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); if (!gd || !gd.data) return -1;
        const d = gd.data.find((e) => e.name === n); if (!d) return 0;
        const proxy = gd.data.filter((e) => e !== d && e.showlegend === false && e.legendgroup === d.legendgroup).reduce((k, e) => k + (e.x || []).length, 0);
        return proxy || (d.x || []).filter((v) => v !== null).length; }""", [C, name])


def _search(page, text):
    box = page.locator(f"{A} input[type=search]").first
    box.fill(text)
    box.press("Enter")


def test_the_two_traces_follow_the_tables_filter_with_no_request(page, served):
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "/api/v1/data/" in r.url else None)
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    n_in = _count(page, "in Table 1")
    assert 0 < n_in < 1200 and n_in + _count(page, "not in Table 1") == 1200
    until(page, "(a) => !!document.querySelector(a + ' input[type=search]')", A)
    asked = len(requests)
    _search(page, "B cell")
    until(page, "([t, n]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const d = gd && gd.data.find((e) => e.name === 'in Table 1'); return !!d && (d.x || []).length !== n; }", [C, n_in])
    now_in = _count(page, "in Table 1")
    assert now_in != n_in and now_in + _count(page, "not in Table 1") == 1200
    assert len(requests) == asked, requests[asked:]


def test_the_draw_order_puts_members_on_top_and_the_legend_lists_in_first(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    drawn = page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.filter((d) => d.showlegend !== false || d.legendgroup).map((d) => [d.name, d.legendrank, d.azKey]); }""", C)
    points = [d for d in drawn if d[0]]
    assert points[0][0] == "not in Table 1" and points[-1][0] == "in Table 1", points
    assert list(dict.fromkeys(d[2] for d in points)) == ["out", "in"], "each level is known by its id, 'out' drawn first"
    legend = [t[0] for t in _traces(page)]
    assert legend == ["in Table 1", "not in Table 1"], legend


def test_a_renamed_table_renames_the_legend_entries_and_the_title(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    page.evaluate("(id) => { const p = window.PanelManager.getPanel(id); p.setTitle('Markers'); window.PanelManager.updateSourcePanelSelection(); }", TA)
    _wait_legend(page, ["in Markers", "not in Markers"])
    assert not any(t[0].endswith("Table 1") for t in _traces(page))


def test_the_same_table_as_the_filter_and_as_the_colour_with_remove_on_leaves_only_the_in_entry(page, served):
    plot = _plot_over_table(tableFilter=TA, removeNonTableEntries=True)
    _open(page, served, {P: plot, TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1"])
    names = [t[0] for t in _traces(page)]
    assert names == ["in Table 1"], names


def _axis(page, which):
    return page.evaluate("""([t, w]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const a = gd.layout[w];
        return a ? { type: a.type, ticktext: a.ticktext || null, tickvals: a.tickvals || null, title: a.title && (a.title.text || a.title), array: a.categoryarray || null } : null; }""", [C, which])


def test_a_table_on_x_is_a_category_axis_of_in_then_not_in(page, served):
    _open(page, served, {P: _plot(x=BY_TABLE), TA: TABLE}, open_ids=(P, TA))
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.layout && !!gd.layout.xaxis && gd.layout.xaxis.type === 'category'; }", C)
    axis = _axis(page, "xaxis")
    assert axis["type"] == "category"
    shown = axis["ticktext"] or axis["array"]
    assert shown == ["in Table 1", "not in Table 1"], axis
    assert "Table 1" in str(axis["title"])


def test_a_table_on_y_and_both_axes_at_once_are_category_axes(page, served):
    _open(page, served, {P: _plot(y=BY_TABLE), TA: TABLE}, open_ids=(P, TA))
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.layout && !!gd.layout.yaxis && gd.layout.yaxis.type === 'category'; }", C)
    shown = _axis(page, "yaxis")
    assert (shown["ticktext"] or shown["array"]) == ["in Table 1", "not in Table 1"], shown
    _open(page, served, {P: _plot(x=BY_TABLE, y=BY_TABLE), TA: TABLE}, open_ids=(P, TA))
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !!gd.layout && gd.layout.xaxis.type === 'category' && gd.layout.yaxis.type === 'category'; }", C)


def _hidden(page):
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.filter((d) => d.azKey && d.visible === 'legendonly').map((d) => d.azKey); }""", C)


def _legend_click(page, name):
    """What Plotly does on a click on a legend entry: the event with the entry's trace, through the graph div's own emitter."""
    page.evaluate("""([t, name]) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const i = gd.data.findIndex((d) => d.meta === 'az-legend' && d.name === name);
        gd.emit('plotly_legendclick', { curveNumber: i, data: gd.data, fullData: gd._fullData }); }""", [C, name])


def test_a_hidden_legend_entry_stays_hidden_when_the_table_is_renamed(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    _legend_click(page, "in Table 1")
    until(page, "(id) => (window.PanelManager.getPanel(id).getConfig().color.hiddenLevels || []).length === 1", P)
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.hiddenLevels", P) == ["in"], "stored by id"
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => d.azKey === 'in' && d.visible === 'legendonly'); }", C)
    page.evaluate("(id) => { const p = window.PanelManager.getPanel(id); p.setTitle('Markers'); window.PanelManager.updateSourcePanelSelection(); }", TA)
    _wait_legend(page, ["in Markers", "not in Markers"])
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return gd.data.some((d) => d.azKey === 'in' && d.visible === 'legendonly'); }", C)
    assert set(_hidden(page)) == {"in"}, "the entry is known by its id, not its name"
    assert page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().color.hiddenLevels", P) == ["in"]


def test_the_not_in_grey_follows_the_app_theme(page, served):
    _open(page, served, {P: _plot_over_table(), TA: TABLE}, open_ids=(P, TA))
    _wait_legend(page, ["in Table 1", "not in Table 1"])
    colour = lambda: page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        const d = gd.data.find((e) => e.name === 'not in Table 1'); return d.marker && d.marker.color; }""", C)
    light = colour()
    page.evaluate("() => { document.documentElement.setAttribute('data-theme', 'dark'); window.dispatchEvent(new CustomEvent('annzarro:themechange', { detail: { mode: 'dark', theme: 'dark' } })); }")
    until(page, "([t, was]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); const d = gd && gd.data.find((e) => e.name === 'not in Table 1'); return !!d && d.marker.color !== was; }", [C, light])
    assert colour() == "#6b7178" and light == "#b4b4b4", (light, colour())
