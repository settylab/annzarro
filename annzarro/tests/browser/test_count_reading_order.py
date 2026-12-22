"""The group list's top-to-bottom order is the reading order everywhere in the Count Plot (operator, 2026-11-30): first group on top
of a stack, at the top of a vertical axis and of a legend, on the left of X; "Other" and "no value" at the bottom, the end of the legend.
Each test compares the RENDERED positions (what the eye reads) with the group list.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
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
CC, GA, S = cc.CC, cc.GA, cc.S
G = f'.tile[data-tile-id="{GA}"]'
GROUPING = {"type": "cell-group", "key": GA}
LEVELS = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
NAMES = {"c:" + n: n for n in LEVELS}


def _grouping(**extra):
    return {"id": GA, "title": "Cell types", "version": 1, "partitionings": [cc.CELL_TYPE], **extra}


def _open(page, served, mode="bar", with_grouping=True, **count):
    configs = {CC: cc._count(mode=mode, **count)}
    if with_grouping:
        configs[GA] = _grouping()
    cc._open(page, served, configs, open_ids=(CC, GA) if with_grouping else (CC,))
    cc._drawn(page, mode)
    if with_grouping:
        page.wait_for_selector(f"{G} .cgg-row", timeout=30000)


def _list(page):
    return page.evaluate("(g) => [...document.querySelectorAll(g + ' .cgg-row .cgg-name')].map((e) => e.textContent)", G)


def _legend_top_to_bottom(page):
    """The legend's entries by their rendered y (the entries Plotly draws, or the proxies of a capped legend)."""
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .ccnt-plot .legend .traces')]
        .map((e) => [e.getBoundingClientRect().top, e.textContent.trim()]).sort((a, b) => a[0] - b[0]).map((x) => x[1])""", S)


def _stack_top_to_bottom(page, column=0):
    """The names of the bars' segments in the `column`-th stack, by their rendered y, top first."""
    return page.evaluate("""([s, column]) => { const gd = document.querySelector(s + ' .ccnt-plot');
        const traces = [...gd.querySelectorAll('.barlayer > .trace')];
        const out = [];
        traces.forEach((g, i) => { const p = g.querySelectorAll('.points .point path')[column]; if (p) out.push([p.getBoundingClientRect().top, gd._fullData[i].name]); });
        return out.sort((a, b) => a[0] - b[0]).map((x) => x[1]); }""", [S, column])


def _yticks_top_to_bottom(page):
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .ccnt-plot .yaxislayer-above .ytick text')]
        .map((e) => [e.getBoundingClientRect().top, e.textContent.trim()]).sort((a, b) => a[0] - b[0]).map((x) => x[1])""", S)


def _xticks_left_to_right(page):
    return page.evaluate("""(s) => [...document.querySelectorAll(s + ' .ccnt-plot .xaxislayer-above .xtick text')]
        .map((e) => [e.getBoundingClientRect().left, e.textContent.trim()]).sort((a, b) => a[0] - b[0]).map((x) => x[1])""", S)


def _wait_legend(page, n):
    until(page, "([s, n]) => document.querySelectorAll(s + ' .ccnt-plot .legend .traces').length >= n", [S, n])


@pytest.mark.parametrize("arrangement", ["stack", "fill"])
def test_a_stack_has_the_first_group_on_top_and_its_legend_lists_them_top_to_bottom(page, served, arrangement):
    _open(page, served, x=cc.CONDITION, split={"source": GROUPING}, arrangement=arrangement)
    _wait_legend(page, 6)
    want = _list(page)
    assert want == LEVELS
    assert _stack_top_to_bottom(page) == want
    assert _legend_top_to_bottom(page) == want


def test_the_stack_and_the_legend_follow_a_reorder(page, served):
    _open(page, served, x=cc.CONDITION, split={"source": GROUPING})
    _wait_legend(page, 6)
    page.evaluate("(id) => window.PanelManager.getPanel(id).updateConfig({ order: { mode: 'manual', anchors: [{ key: ['c:Platelet'], after: null }, { key: ['c:Dendritic'], after: ['c:Platelet'] }] } })", GA)
    until(page, "(g) => [...document.querySelectorAll(g + ' .cgg-row .cgg-name')][0].textContent === 'Platelet'", G)
    want = _list(page)
    until(page, "([s, want]) => [...document.querySelectorAll(s + ' .ccnt-plot .legend .traces')].map((e) => [e.getBoundingClientRect().top, e.textContent.trim()]).sort((a, b) => a[0] - b[0]).map((x) => x[1]).join() === want.join()", [S, want])
    assert _stack_top_to_bottom(page) == want


def test_dodged_bars_run_left_to_right_and_the_legend_top_to_bottom_in_list_order(page, served):
    _open(page, served, x=cc.CONDITION, split={"source": GROUPING}, arrangement="dodge")
    _wait_legend(page, 6)
    want = _list(page)
    left_to_right = page.evaluate("""(s) => { const gd = document.querySelector(s + ' .ccnt-plot');
        const out = []; [...gd.querySelectorAll('.barlayer > .trace')].forEach((g, i) => { const p = g.querySelectorAll('.points .point path')[0];
            if (p) out.push([p.getBoundingClientRect().left, gd._fullData[i].name]); }); return out.sort((a, b) => a[0] - b[0]).map((x) => x[1]); }""", S)
    assert left_to_right == want
    assert _legend_top_to_bottom(page) == want


def test_horizontal_bars_list_the_first_group_at_the_top(page, served):
    _open(page, served, x={"source": GROUPING}, horizontal=True)
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .yaxislayer-above .ytick text').length >= 6", S)
    assert _yticks_top_to_bottom(page) == _list(page)


def test_x_runs_left_to_right_in_list_order(page, served):
    _open(page, served, x={"source": GROUPING})
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .xaxislayer-above .xtick text').length >= 6", S)
    assert _xticks_left_to_right(page) == _list(page)


def test_a_heatmaps_rows_run_top_to_bottom_in_list_order(page, served):
    _open(page, served, mode="heatmap", x=cc.CONDITION, y={"source": GROUPING})
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .yaxislayer-above .ytick text').length >= 6", S)
    assert _yticks_top_to_bottom(page) == _list(page)


def test_a_2d_density_draws_the_first_group_on_top_and_lists_them_in_list_order(page, served):
    _open(page, served, mode="density2d", x={"source": {"type": "obs", "key": "depth"}}, y={"source": {"type": "obs", "key": "score"}}, split={"source": GROUPING})
    want = _list(page)
    layers = page.evaluate("""(s) => [...document.querySelector(s + ' .ccnt-plot')._fullData].filter((t) => t.type === 'contour' || t.type === 'heatmap').map((t) => t.name)""", S)
    legend = page.evaluate("""(s) => [...document.querySelector(s + ' .ccnt-plot')._fullData].filter((t) => t.type === 'scatter' && t.name).map((t) => t.name)""", S)
    assert legend == want
    # the SVG paints in data order: the last layer lies on top, so the first group is the last drawn
    assert layers[::-1] == want


def test_other_and_no_value_sit_at_the_bottom_of_the_stack_and_the_end_of_the_legend(page, served):
    # unticked levels are collected as "cell_type other": the last level, so the bottom of the stack and the last legend entry
    kept = {"source": cc.CELL_TYPE["source"], "levels": ["c:T cell", "c:B cell", "c:NK cell"]}
    _open(page, served, with_grouping=False, x=cc.CONDITION, split=kept)
    _wait_legend(page, 4)
    stack = _stack_top_to_bottom(page)
    legend = _legend_top_to_bottom(page)
    assert stack[-1].endswith("other") and legend[-1].endswith("other"), (stack, legend)
    assert stack[:3] == ["T cell", "B cell", "NK cell"] and legend[:3] == stack[:3]
    # and on a grouping input: the group of unticked levels follows the groups, at the bottom of a vertical axis
    keptg = {"source": GROUPING, "levels": ['g:["c:T cell"]', 'g:["c:B cell"]']}
    _open(page, served, mode="heatmap", x=cc.CONDITION, y=keptg)
    until(page, "(s) => document.querySelectorAll(s + ' .ccnt-plot .yaxislayer-above .ytick text').length >= 3", S)
    rows = _yticks_top_to_bottom(page)
    assert rows[-1].endswith("other"), rows
