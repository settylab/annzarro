"""A legend lists only what the plot draws (0.9.1, operator 2026-12-10).

A group that is turned off, unticked in Choose levels or without a cell in the cells shown has no entry, in every legend that names groups
or levels: the Cell-Gene Plot's strip legend and Group band legend, its Group legend of boxes over cells, the Count Plot's split and Color by
legends, and (already so) the Cell Plot's and Gene Plot's, regular and large. Removing an entry never repaints or reorders the others: each
present entry keeps the colour and place it has when everything is listed. An entry the user turned off by a click on the legend stays
(it is drawn, only hidden by the user), and "Not in any group" is listed only when such cells are drawn.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_grouping_palettes import served, page  # noqa: E402,F401
from annzarro.tests.browser.test_cell_gene_panel import GENES, P as GP, S1, TP as GT, _plot as _gene_plot, _sig  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import by, _plot as _cell_plot, C as CT, P as CP  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import GA, CELL_TYPE, CONDITION, _grouping  # noqa: E402
from annzarro.tests.browser.test_large_plot_mode import server as large_server, _link as large_link  # noqa: E402,F401

CC = "cell-count-A"
SC = f'.tile[data-tile-id="{CC}"]'
SRC = {"type": "cell-group", "key": GA}
OFF_NK = {"name": "NK cell", "key": ["c:NK cell"], "off": True}
TYPES = ["B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"]
NO_PLATELET = {"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "not_in", "values": ["Platelet"]}]}
LEVELS_3 = [f"c:{t}" for t in TYPES[:3]]

# each: (name, grouping, the cell axis' own choice, the subset, the type that is not drawn)
ABSENT = [
    ("group-off", _grouping(partitionings=[CELL_TYPE], groupOverrides=[OFF_NK]), {}, None, "NK cell"),
    ("no-cell-in-the-subset", _grouping(partitionings=[CELL_TYPE]), {}, NO_PLATELET, "Platelet"),
    ("unticked-in-choose-levels", _grouping(partitionings=[CELL_TYPE]), {"unticked": ["c:T cell"]}, None, "T cell"),
]
BASE = _grouping(partitionings=[CELL_TYPE])

STRIP_LEGEND = """(s) => { const gd = document.querySelector(s + ' .cgene-plot'); if (!gd || !gd.data) return null;
    const l = gd.data.find((t) => t.name === 'strip legend'); if (!l) return null;
    const strip = gd.data.find((t) => t.name === 'group strip');
    return { labels: Array.from(l.text), colours: Array.from(l.marker.color), strip: strip ? [...new Set(Array.from(strip.marker.color))] : [] }; }"""
BOXES = """(s) => { const gd = document.querySelector(s + ' .cgene-plot'); const b = gd && gd.data.find((t) => t.name === 'boxes'); return b ? (b.x || b.y).length : null; }"""
COUNT_LEGEND = """(s) => { const gd = document.querySelector(s + ' .ccnt-plot'); if (!gd || !gd.data) return null;
    const entries = gd.data.filter((t) => t.showlegend !== false && t.name && t.type !== 'pie' && t.type !== 'heatmap');
    return entries.map((t) => [t.name, (t.marker && typeof t.marker.color === 'string' && t.marker.color) || (t.line && t.line.color) || null]); }"""
CELL_LEGEND = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); if (!gd || !gd.data) return null;
    const names = (d) => d.name;
    const proxies = gd.data.filter((d) => d.meta === 'az-legend');
    const drawn = gd.data.filter((d) => d.meta === 'az-points' && (d.x || []).length > 0).map(names);
    const rank = (d) => d.legendrank ?? 1000;
    const legend = proxies.map((d, i) => [d, i]).sort((a, b) => (rank(a[0]) - rank(b[0])) || (a[1] - b[1])).map(([d]) => [d.name, d.marker.color]);
    const dom = [...document.querySelectorAll(t + ' .js-plotly-plot .legend .traces text')].map((e) => e.textContent);
    return { legend, drawn, dom, visible: Object.fromEntries(gd.data.filter((d) => d.meta === 'az-points').map((d) => [d.name, d.visible === undefined ? true : d.visible])) }; }"""


def _url(served, open_ids, configs, subset=None):
    root, store = served
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids]

    def tree(nodes):
        if len(nodes) == 1:
            return nodes[0]
        return {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 // len(nodes)}, {"percentage": 100 - 100 // len(nodes)}],
                "children": [nodes[0], tree(nodes[1:])]}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [tree(tiles)] if tiles else [], "controlState": {i: True for i in open_ids}, "panelConfigs": configs}}
    if subset:
        view["subset"] = subset
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def _wait(page, expr, arg):
    page.wait_for_function(expr, arg=arg, timeout=90000)
    page.wait_for_function("() => !document.querySelector('.az-wait[data-state=working]') && !document.querySelector('.score-notice')", timeout=60000)


def _gene_ready(page, served, grouping, cell_axis=None, subset=None, **fields):
    cfg = _gene_plot(cellAxis={"type": "cell-group", "key": GA, **(cell_axis or {})}, sections=[{"source": S1, "rows": "genes"}], **fields)
    page.goto("about:blank")
    page.goto(_url(served, (GP, S1, GA), {GP: cfg, S1: _sig(S1, "Markers", GENES[:4]), GA: grouping}, subset))
    _wait(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); const g = document.querySelector(s + ' .cgene-plot');"
                " return !!e && e.dataset.state === 'ready' && !!g && !!g.data && g.data.length > 0; }", GT)


def _until(page, expr, arg):
    page.wait_for_function(expr, arg=arg, timeout=60000)


def _strip_legend(page):
    _until(page, f"(s) => !!({STRIP_LEGEND})(s)", GT)
    return page.evaluate(STRIP_LEGEND, GT)


# ------------------------------------------------------------------ the Cell-Gene Plot's strip legend

@pytest.mark.parametrize("name, grouping, axis, subset, gone", ABSENT, ids=[a[0] for a in ABSENT])
@pytest.mark.parametrize("mode", ["dots", "heatmap"])
def test_the_strip_legend_lists_the_groups_drawn_and_the_others_keep_their_colours(page, served, mode, name, grouping, axis, subset, gone):
    _gene_ready(page, served, BASE, mode=mode)
    full = _strip_legend(page)
    assert full["labels"] == TYPES
    _gene_ready(page, served, grouping, axis, subset, mode=mode)
    got = _strip_legend(page)
    want = [(t, c) for t, c in zip(full["labels"], full["colours"]) if t != gone]
    assert list(zip(got["labels"], got["colours"])) == want, "the entries left keep their colour and their place"
    assert set(got["colours"]) == set(got["strip"]), "every colour listed is drawn in the strip, and every drawn colour is listed"


def test_the_group_band_legend_lists_the_groups_drawn(page, served):
    _gene_ready(page, served, BASE, look={"colorStrips": "group"})
    full = _strip_legend(page)
    assert full["labels"] == TYPES
    _gene_ready(page, served, BASE, {"unticked": ["c:T cell"]}, NO_PLATELET, look={"colorStrips": "group"})
    got = _strip_legend(page)
    assert got["labels"] == [t for t in TYPES if t not in ("T cell", "Platelet")]
    assert got["colours"] == [c for t, c in zip(full["labels"], full["colours"]) if t not in ("T cell", "Platelet")]


# ------------------------------------------------------------------ the Cell-Gene Plot's boxes

@pytest.mark.parametrize("arrangement", ["group_genes", "group_cells"])
@pytest.mark.parametrize("mode", ["box", "violin"])
def test_the_group_legend_of_boxes_lists_the_groups_drawn_and_an_off_group_has_no_box(page, served, mode, arrangement):
    _gene_ready(page, served, BASE, mode=mode, boxes=arrangement)
    _until(page, f"(s) => !!({STRIP_LEGEND})(s)", GT)
    full = page.evaluate(STRIP_LEGEND, GT)
    assert full["labels"] == TYPES
    _gene_ready(page, served, _grouping(partitionings=[CELL_TYPE], groupOverrides=[OFF_NK]), mode=mode, boxes=arrangement)
    _until(page, f"(s) => !!({STRIP_LEGEND})(s)", GT)
    got = page.evaluate(STRIP_LEGEND, GT)
    assert got["labels"] == [t for t in TYPES if t != "NK cell"]
    assert got["colours"] == [c for t, c in zip(full["labels"], full["colours"]) if t != "NK cell"]
    if mode == "box":
        _until(page, f"(s) => ({BOXES})(s) !== null", GT)
        # one bar per group over genes, one per group and gene over cells
        assert page.evaluate(BOXES, GT) == (5 if arrangement == "group_genes" else 5 * 4), "the off group has no box"


# ------------------------------------------------------------------ the Count Plot

def _count_ready(page, served, grouping, shape, subset=None):
    cfg = {"id": CC, "title": "Count 1", "version": 1, **shape}
    page.goto("about:blank")
    page.goto(_url(served, (CC, GA), {CC: cfg, GA: grouping}, subset))
    _wait(page, "(s) => { const e = document.querySelector(s + ' .ccnt-panel'); const g = document.querySelector(s + ' .ccnt-plot');"
                " return !!e && e.dataset.state === 'ready' && !!g && !!g.data && g.data.length > 0; }", SC)


DEPTH = {"source": {"type": "obs", "key": "depth"}}
SCORE = {"source": {"type": "obs", "key": "score"}}
COUNT_SHAPES = {
    "bar-split-grouping": {"mode": "bar", "x": CONDITION, "split": {"source": SRC}},
    "bar-split-column": {"mode": "bar", "x": CONDITION, "split": CELL_TYPE},
    "heatmap-split-grouping": {"mode": "hist2d", "x": DEPTH, "y": SCORE, "split": {"source": SRC}},
}


@pytest.mark.parametrize("shape", list(COUNT_SHAPES))
def test_the_count_plot_split_legend_lists_the_levels_with_cells(page, served, shape):
    cfg = COUNT_SHAPES[shape]
    _count_ready(page, served, BASE, cfg)
    full = page.evaluate(COUNT_LEGEND, SC)
    assert [n for n, _ in full] == TYPES or sorted(n for n, _ in full) == sorted(TYPES), full
    _count_ready(page, served, BASE, cfg, NO_PLATELET)
    got = page.evaluate(COUNT_LEGEND, SC)
    assert sorted(n for n, _ in got) == sorted(t for t in TYPES if t != "Platelet"), "Platelet has no cell in the subset"
    colour = dict(full)
    assert all(colour[n] == c for n, c in got), "the others keep their colours"
    order = [n for n, _ in full if n != "Platelet"]
    assert [n for n, _ in got] == order, "and their order"


def test_a_group_that_is_off_has_no_entry_in_the_count_plot(page, served):
    _count_ready(page, served, _grouping(partitionings=[CELL_TYPE], groupOverrides=[OFF_NK]), COUNT_SHAPES["bar-split-grouping"])
    assert "NK cell" not in [n for n, _ in page.evaluate(COUNT_LEGEND, SC)]


def test_color_by_lists_the_levels_of_the_groups_drawn(page, served):
    top = {"mode": "hist2d", "x": DEPTH, "y": SCORE, "value": {"kind": "top_level", "factor": {"source": SRC}}}
    _count_ready(page, served, BASE, top)
    full = page.evaluate(COUNT_LEGEND, SC)
    _count_ready(page, served, BASE, top, NO_PLATELET)
    got = page.evaluate(COUNT_LEGEND, SC)
    assert "Platelet" in [n for n, _ in full] and "Platelet" not in [n for n, _ in got]
    colour = dict(full)
    assert all(colour[n] == c for n, c in got)
    _count_ready(page, served, _grouping(partitionings=[CELL_TYPE], groupOverrides=[OFF_NK]), top)
    off = page.evaluate(COUNT_LEGEND, SC)
    assert [n for n, _ in off] == [t for t in TYPES if t != "NK cell"], "a group that is off is not a level of the plot"
    assert all(colour[n] == c for n, c in off)


# ------------------------------------------------------------------ the Cell Plot (regular and large) and the legend click

def _cell_ready(page, served, grouping, colour, subset=None):
    page.goto("about:blank")
    page.goto(_url(served, (CP, GA), {CP: _cell_plot(color=colour), GA: grouping}, subset))
    _wait(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.some((d) => d.meta === 'az-legend')); }", CT)
    page.wait_for_function(f"(t) => {{ const r = ({CELL_LEGEND})(t); return !!r && r.dom.length === r.legend.length; }}", arg=CT, timeout=30000)


@pytest.mark.parametrize("name, grouping, axis, subset, gone", ABSENT[:2], ids=[a[0] for a in ABSENT[:2]])
def test_the_cell_plot_legend_is_the_groups_drawn(page, served, name, grouping, axis, subset, gone):
    _cell_ready(page, served, grouping, by(GA), subset)
    got = page.evaluate(CELL_LEGEND, CT)
    assert [n for n, _ in got["legend"]] == [t for t in TYPES if t != gone]
    assert sorted(got["drawn"]) == sorted(n for n, _ in got["legend"])


def test_cells_in_no_group_are_listed_only_when_they_are_drawn(page, served):
    cut = _grouping(partitionings=[{**CELL_TYPE, "levels": LEVELS_3, "rest": "exclude"}])
    _cell_ready(page, served, cut, by(GA))
    assert [n for n, _ in page.evaluate(CELL_LEGEND, CT)["legend"]] == ["B cell", "T cell", "NK cell", "Not in any group"]
    only_listed = {"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "in", "values": TYPES[:3]}]}
    _cell_ready(page, served, cut, by(GA), only_listed)
    assert [n for n, _ in page.evaluate(CELL_LEGEND, CT)["legend"]] == ["B cell", "T cell", "NK cell"]


def test_an_entry_the_user_hid_with_a_click_stays_in_the_legend(page, served):
    _cell_ready(page, served, BASE, by(GA))
    page.locator(f"{CT} .js-plotly-plot .legend .traces").nth(1).click()
    page.wait_for_function("(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); const d = g && g.data && g.data.find((e) => e.meta === 'az-points' && e.name === 'T cell'); return d && d.visible === 'legendonly'; }",
                           arg=CT, timeout=30000)
    got = page.evaluate(CELL_LEGEND, CT)
    assert [n for n, _ in got["legend"]] == TYPES, "hidden by the user, still drawn once clicked again: listed"
    assert got["visible"]["T cell"] == "legendonly"


def test_the_large_plot_legend_lists_the_groups_drawn(large_server, page):
    colour = {"type": "obs", "key": "cell_type", "column": ""}
    names = []
    for subset in (None, {"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "not_in", "values": ["Kupffer"]}]}):
        page.goto("about:blank")
        page.goto(large_link(large_server, colour, subset))
        page.wait_for_function("() => { const g = document.querySelector('.tile[data-tile-id=\"cell-plot-L\"] .js-plotly-plot');"
                               " return !!(g && g.data && g.data.some((d) => d.meta === 'az-points')); }", timeout=60000)
        page.wait_for_function("() => !document.querySelector('.az-wait[data-state=working]')", timeout=30000)
        names.append(page.evaluate("""() => { const g = document.querySelector('.tile[data-tile-id="cell-plot-L"] .js-plotly-plot');
            return { legend: g.data.filter((d) => d.meta === 'az-legend').map((d) => d.name), drawn: [...new Set(g.data.filter((d) => d.meta === 'az-points' && d.x.length).map((d) => d.name))] }; }"""))
    assert sorted(names[0]["legend"]) == ["Endothelial", "Hepatocyte", "Kupffer"]
    assert sorted(names[1]["legend"]) == ["Endothelial", "Hepatocyte"] == sorted(names[1]["drawn"])


# ------------------------------------------------------------------ narrowing by filters: one rule, the cells drawn

TABLE = "cell-table-T"
COLUMN = {"type": "obs", "key": "cell_type", "column": ""}


def _filtered_plot(page, served, search, **plot):
    """A Cell Plot filtered by the closed Cell Table T, whose search text names what it keeps."""
    cfg = _cell_plot(color=COLUMN, tableFilter=TABLE, removeNonTableEntries=True, **plot)
    table = {"id": TABLE, "title": "Table 1", "columns": [COLUMN], "searchText": search}
    page.goto("about:blank")
    page.goto(_url(served, (CP,), {CP: cfg, TABLE: table}))
    _wait(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.some((d) => d.meta === 'az-legend')); }", CT)


def _legend_is(page, want):
    page.wait_for_function(f"([t, want]) => {{ const r = ({CELL_LEGEND})(t); return !!r && JSON.stringify(r.legend.map((e) => e[0])) === JSON.stringify(want)"
                           " && r.dom.length === want.length; }", arg=[CT, want], timeout=60000)
    return page.evaluate(CELL_LEGEND, CT)


def test_a_table_filter_that_removes_every_cell_of_a_level_drops_it_and_clearing_the_filter_brings_it_back(page, served):
    _filtered_plot(page, served, "")
    full = _legend_is(page, TYPES)
    colour = dict(full["legend"])
    _filtered_plot(page, served, "B cell")
    kept = _legend_is(page, ["B cell"])
    assert all(colour[n] == c for n, c in kept["legend"]), "the others keep their colours"
    assert kept["drawn"] == ["B cell"]
    page.select_option(f"{CT} select.table-filter-select", "none")
    back = _legend_is(page, TYPES)
    assert dict(back["legend"]) == colour, "every entry is back, in its colour"


def test_hide_nan_removes_the_no_group_entry_with_its_cells(page, served):
    cut = _grouping(partitionings=[{**CELL_TYPE, "levels": LEVELS_3, "rest": "exclude"}])
    for hide, want in ((False, ["B cell", "T cell", "NK cell", "Not in any group"]), (True, ["B cell", "T cell", "NK cell"])):
        _cell_ready(page, served, cut, {**by(GA)}, None) if not hide else None
        if hide:
            page.goto("about:blank")
            page.goto(_url(served, (CP, GA), {CP: _cell_plot(color=by(GA), hideNaN=True), GA: cut}))
            _wait(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.some((d) => d.meta === 'az-legend')); }", CT)
        _legend_is(page, want)


def _table_split(page, served, search):
    """A Count Plot split by the closed Cell Table T (levels In table and Not in table), whose search text names what it keeps."""
    table = {"id": TABLE, "title": "Table 1", "columns": [COLUMN], "searchText": search}
    cfg = {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CONDITION, "split": {"source": {"type": "table", "key": TABLE}}}
    page.goto("about:blank")
    page.goto(_url(served, (CC,), {CC: cfg, TABLE: table}))
    _wait(page, "(s) => { const e = document.querySelector(s + ' .ccnt-panel'); const g = document.querySelector(s + ' .ccnt-plot');"
                " return !!e && e.dataset.state === 'ready' && !!g && !!g.data && g.data.length > 0; }", SC)
    return page.evaluate(COUNT_LEGEND, SC)


def test_a_cell_table_axis_lists_only_the_side_that_holds_cells(page, served):
    both = _table_split(page, served, "B cell")
    assert len(both) == 2, both
    colour = dict(both)
    none = _table_split(page, served, "no cell is called this")
    assert len(none) == 1 and none[0][0] in colour, "the side with no cell has no entry"
    assert none[0][1] == colour[none[0][0]], "the side left keeps its colour"
    assert none[0][0] == "not in Table 1", "and it is the side that holds cells"
