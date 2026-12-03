"""A group turned off, as the plots and lists that read the grouping see it (group-states-082.md 2): the group is not shown as a
group, its cells stay in it for every count. Turning a group off is a display fact (`off: true` in the group's entry): nothing is
asked of the server.

1.  A Cell Plot coloured by the grouping: the cells of a group that is off are not drawn (no point, no legend entry, no gray trace),
    the cells truly in no group keep their gray trace, and the plot says what it left out.
2.  A Gene Plot coloured by a statistic of one group: the group is not listed, a plot that holds it says "Group off" and asks for
    nothing, and draws again by itself when the group is turned on.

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
    C, CELL_TYPE, GA, P, TYPES, _computes, _grouping, _open, _plot, _traces, _wait_legend, by, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

G = f'.tile[data-tile-id="{GA}"]'
OFF = {"name": "NK cell", "key": ["c:NK cell"], "off": True}


def _set_overrides(page, entries):
    """What the grouping's menu does: the groups turned off, as `visible` (an except list) set on the panel (an edit of display fields).
    `entries` are the groups that are off, in the form the 0.8.2 seeds have."""
    keys = [e["key"] for e in entries if e.get("off")]
    page.evaluate("""([id, keys]) => { const p = window.PanelManager.getPanel(id);
        p.updateConfig({ visible: keys.length ? { mode: 'except', keys } : undefined }); }""", [GA, keys])


def _names(page):
    return [t[0] for t in _traces(page)]


def _points(page):
    """The cells drawn: every trace's points, but not the one-point proxies of the legend and not the focus marker."""
    return page.evaluate("""(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
        return gd.data.filter((d) => d.name !== 'Focused Cell' && !(d.showlegend !== false && (d.x || []).length === 1 && d.legendgroup))
            .reduce((n, d) => n + (d.x ? d.x.filter((v) => v !== null).length : 0), 0); }""", C)


def _strip(page):
    return page.evaluate("(t) => [...document.querySelectorAll(t + ' .plot-status *')].map((e) => (e.getAttribute('title') || '') + ' ' + (e.dataset.pop || '')).join(' ') + document.querySelector(t + ' .plot-status').textContent", C)


def test_a_cell_plot_does_not_draw_the_cells_of_a_group_that_is_off_and_follows_the_switch(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(groupOverrides=[OFF])}, open_ids=(P, GA))
    _wait_legend(page, ["B cell"])
    names = _traces(page)
    assert "NK cell" not in [n[0] for n in names], names
    assert "Not in any group" not in [n[0] for n in names], "the cells of a group that is off are not drawn at all, not even gray"
    assert [n[0] for n in names if n[0] in TYPES] == [t for t in TYPES if t != "NK cell"], "the other groups keep their order"
    assert _points(page) == 1000, "1,200 cells, 200 of them in the group that is off"
    asked = len(_computes(page))
    # turned on again: the group is back in the legend, with its colour, every cell is drawn, and nothing was asked
    _set_overrides(page, [])
    _wait_legend(page, ["NK cell"])
    assert _points(page) == 1200
    waits.expect_stays(lambda: len(_computes(page)) == asked, "a switch asks the server for nothing", page=page, seconds=0.8)
    _set_overrides(page, [OFF])
    until(page, "([t]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!gd && !gd.data.some(d => d.name === 'NK cell'); }", [C])
    assert _points(page) == 1000


def test_cells_truly_in_no_group_keep_their_gray_trace_when_a_group_is_off(page, served):
    # Dendritic (45) and Platelet (5) are left out of the grouping: 50 cells in no group
    part = {"source": CELL_TYPE["source"], "levels": ["c:B cell", "c:T cell", "c:NK cell", "c:Monocyte"], "rest": "exclude"}
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[part], groupOverrides=[OFF])}, open_ids=(P, GA))
    _wait_legend(page, ["B cell", "Not in any group"])
    names = _traces(page)
    assert "NK cell" not in [n[0] for n in names]
    assert [n for n in names if n[0] == "Not in any group"][0][2] == 50, names
    assert _points(page) == 1200 - 200


def test_the_plot_says_how_many_cells_of_which_groups_it_leaves_out(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(groupOverrides=[OFF])}, open_ids=(P, GA))
    _wait_legend(page, ["B cell"])
    text = _strip(page)
    assert "200" in text and "turned off in 'Grouping 1'" in text, text


# ------------------------------------------------------------------ 2. a Gene Plot holding the group

def test_a_gene_plot_holding_a_group_that_is_off_says_so_asks_for_nothing_and_draws_when_it_is_turned_on(page, served):
    import json as _json
    from annzarro.tests.browser import test_gene_plot_group_stat as gs
    stat = gs._stat(column=_json.dumps(["c:NK cell"], separators=(",", ":")), groupWas=["NK cell"])
    _open_gene(page, served, {gs.G: gs._plot(color=stat), gs.GA: gs._grouping(groupOverrides=[OFF])}, (gs.G, gs.GA))
    until(page, "(t) => { const n = document.querySelector(t + ' .score-notice'); return !!n && n.dataset.state === 'groupOff'; }", gs.C, timeout=60)
    note = gs._notice(page)
    assert note["text"].startswith("'NK cell' is turned off in 'Grouping 1'."), note
    assert page.evaluate("(t) => [...new Set([...document.querySelectorAll(t + ' [data-ps-action]')].map((b) => b.dataset.psAction))].sort()", gs.C) == ["score-choose", "score-open"]
    waits.expect_stays(lambda: not gs._genes(page), "a group that is off asks for nothing", page=page, seconds=1.0)
    # it is not in the list of groups to choose, and the held one is marked
    members = [m[1] for m in gs._members(page)]
    assert "NK cell" not in members and "NK cell (turned off)" in members, members
    assert [m for m in gs._members(page) if m[1] == "NK cell (turned off)"][0][2] is True, "marked, and not a choice"
    page.evaluate("([id]) => window.PanelManager.getPanel(id).updateConfig({ visible: undefined })", [gs.GA])
    until(page, "(t) => !document.querySelector(t + ' .score-notice')", gs.C, timeout=60)
    gs._wait_colours(page, 40)
    assert gs._genes(page), "turned on: drawn, with one request for the group"


def _open_gene(page, served, configs, open_ids):
    from annzarro.tests.browser import test_gene_plot_group_stat as gs
    gs._open(page, served, configs, open_ids)


# ------------------------------------------------------------------ 3. a Cell Table's column and Export cells

def test_a_cell_table_column_and_export_cells_leave_the_cells_of_a_group_that_is_off_without_a_group_and_keep_their_rows(page, served):
    from annzarro.tests.browser import test_grouping_group_names as gn
    table = {"id": gn.TA, "title": "Table 1", "columns": [{"type": "obs", "key": "cell_type", "column": ""}, by(GA)]}
    gn._open(page, served, {GA: _grouping(groupOverrides=[OFF]), gn.TA: table}, (GA, gn.TA))
    until(page, "(box) => [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].some(th => th.textContent.trim() === 'Grouping 1')", gn.TBOX)
    column = page.evaluate("""(box) => { const dt = $(box + ' .dataTables_scrollBody table').DataTable();
        const i = [...document.querySelectorAll(box + ' .dataTables_scrollHead th')].findIndex(th => th.textContent.trim() === 'Grouping 1');
        return [...new Set(dt.rows().indexes().toArray().map(r => String(dt.cell(r, i).render('display')).replace(/<[^>]+>/g, '').trim()))]; }""", gn.TBOX)
    assert "NK cell" not in column and "Not in any group" in column and "B cell" in column, column
    cells = gn._download_rows(page, f"{G} .cgg__export-cells")
    assert len(cells) - 1 == 1200, "every cell keeps its row"
    assert "NK cell" not in {row[1] for row in cells[1:]} and "B cell" in {row[1] for row in cells[1:]}
    assert sum(1 for row in cells[1:] if row[1] == "Not in any group") == 200 or sum(1 for row in cells[1:] if row[1] in ("", "Not in any group")) == 200


def test_a_3d_cell_plot_does_not_draw_the_cells_of_a_group_that_is_off(page, served):
    from annzarro.tests.browser.test_cell_group_plots import UMAP_X
    z = {"type": "obsm", "key": "X_wide", "column": "0"}
    _open(page, served, {P: _plot(color=by(GA), z=z), GA: _grouping(groupOverrides=[OFF])}, open_ids=(P, GA))
    _wait_legend(page, ["B cell"])
    names = _traces(page)
    assert "NK cell" not in [n[0] for n in names], names
    assert page.evaluate("(t) => document.querySelector(t + ' .js-plotly-plot').data.some((d) => d.type === 'scatter3d')", C)
    assert _points(page) == 1000
    del UMAP_X


def test_a_grouping_used_only_as_a_hover_line_keeps_the_cells_of_a_group_that_is_off_and_names_the_group(page, served):
    cfg = _plot(hoverInfo=[by(GA)])
    _open(page, served, {P: cfg, GA: _grouping(groupOverrides=[OFF])}, open_ids=(P, GA))
    until(page, "(t) => { const g = document.querySelector(t + ' .js-plotly-plot'); return !!(g && g.data && g.data.some(d => (d.hovertext || []).some(h => String(h).includes('Grouping 1:')))); }", C)
    assert _points(page) == 1200, "the plot's colour is something else: no cell is dropped (rev 3, Q2)"
    lines = page.evaluate("""(t) => document.querySelector(t + ' .js-plotly-plot').data.flatMap(d => Array.from(d.hovertext || []))
        .map(h => String(h).split('<br>').find(l => l.startsWith('Grouping 1:'))).filter(Boolean)""", C)
    assert lines.count("Grouping 1: NK cell (turned off)") == 200 and "Grouping 1: B cell" in lines, set(lines)
