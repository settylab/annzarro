"""Cell-Gene Plot: "Mean difference vs. rest" (A5 P1) in a real browser against the real cell_groups route.

The statistic is derived in the browser from the moments the plot already holds, so switching to it asks the server for
nothing. The expected values are computed here from the fixture's arrays with NumPy, never from the app:

    value[g] = x[cells of g].mean() - x[every other grouped cell].mean()

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import cgene_controls as CC  # noqa: E402
from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401 (the fixtures)
    DATA, GA, GENES, P, S1, TP, _config, _drawn, _open, _plot, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}
VS = {"stat": "mean_vs_rest", "layer": "logged"}
GENE_A, GENE_B = GENES[5], GENES[6]
LEVELS = list(DATA.obs["cell_type"].cat.categories)


def _heat(page):
    """{(row label, group name): value or None} of the heatmap's cells, from its hover text ("group<br>row<br>..." )."""
    cells = page.evaluate("""(s) => {
        const gd = document.querySelector(s + ' .cgene-plot');
        const out = [];
        for (const t of gd.data.filter(d => d.type === 'heatmap')) {
            (t.z || []).forEach((row, g) => Array.from(row).forEach((v, r) => {
                const text = t.text && t.text[g] && t.text[g][r];
                if (text) out.push({ text, v: Number.isFinite(v) ? v : null });
            }));
        }
        return out; }""", TP)
    out = {}
    for c in cells:
        group, row = c["text"].split("<br>")[:2]
        group = group.split(" · Cells:")[0]
        out[(row, group)] = None if "no value" in c["text"] else c["v"]
    return out


def _expected(gene, keep=None):
    """NumPy: each group's mean of the gene minus the mean over every other grouped cell, over the cells in `keep` (all by default)."""
    x = DATA.logged[:, GENES.index(gene)].astype(np.float64)
    cell_type = DATA.obs["cell_type"].astype(str).to_numpy()
    grouped = np.ones(len(x), dtype=bool) if keep is None else np.isin(cell_type, keep)
    out = {}
    for level in LEVELS:
        inside = grouped & (cell_type == level)
        rest = grouped & (cell_type != level)
        out[level] = float(x[inside].mean() - x[rest].mean()) if inside.any() and rest.any() else None
    return out


def _requests(page):
    return len(page.asked)


def _tag(page, key):
    return page.evaluate("([s, k]) => { const t = document.querySelector(`${s} .ps-tag[data-tag=\"${k}\"]`);"
                         " return t ? {text: t.textContent.trim(), title: t.getAttribute('title') || ''} : null; }", [TP, key])


def _open_vs(page, served, **fields):
    cfg = {P: _plot(cellAxis=OBS, mode="heatmap", color=VS, sections=[{"source": S1, "rows": "genes"}], **fields),
           S1: _sig(S1, "Markers", [GENE_A, GENE_B])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)


def test_the_drawn_values_equal_numpy(page, served):
    _open_vs(page, served)
    heat = _heat(page)
    assert heat, 'no cells'
    for gene in (GENE_A, GENE_B):
        want = _expected(gene)
        for level in LEVELS:
            assert (gene, level) in heat, sorted(heat)[:4]
            got = heat[(gene, level)]
            assert got is not None and abs(got - want[level]) <= 1e-5 * (1 + abs(want[level])), (gene, level, got, want[level])
    assert len(heat) == 2 * len(LEVELS)


def test_switching_to_it_and_back_sends_no_request(page, served):
    cfg = {P: _plot(cellAxis=OBS, mode="heatmap", color={"stat": "mean", "layer": "logged"}, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", [GENE_A, GENE_B])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)
    asked = _requests(page)
    CC.pick_stat(page, TP, "color", "mean_vs_rest")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.stat === 'mean_vs_rest'", P)
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.some(d => d.type === 'heatmap' && d.colorscale === 'RdBu')", TP)
    waits.expect_stays(lambda: _requests(page) == asked, "the statistic comes from the moments held: past the live delay a request would have gone", page=page, seconds=1.0)
    want = _expected(GENE_A)
    heat = _heat(page)
    assert all(abs(heat[(GENE_A, lv)] - want[lv]) <= 1e-5 * (1 + abs(want[lv])) for lv in LEVELS)
    CC.pick_stat(page, TP, "color", "mean")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.stat === 'mean'", P)
    waits.expect_stays(lambda: _requests(page) == asked, "and back: nothing is asked either", page=page, seconds=1.0)


def test_the_color_bar_is_rdbu_around_zero(page, served):
    _open_vs(page, served)
    assert "colorScale" not in _config(page)
    trace = page.evaluate("""(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find(d => d.type === 'heatmap');
        return { scale: t.colorscale, zmin: t.zmin, zmax: t.zmax }; }""", TP)
    assert trace["scale"] == "RdBu" and abs(trace["zmin"] + trace["zmax"]) < 1e-9 and trace["zmax"] > 0, trace


def test_the_menus_list_it_after_mean_enabled_for_color_and_height_disabled_for_size(page, served):
    cfg = {P: _plot(cellAxis=OBS, mode="dots", color=VS, sections=[{"source": S1, "rows": "genes"}]), S1: _sig(S1, "Markers", [GENE_A, GENE_B])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)
    names = CC.stat_names(page, TP, "color")
    assert names[:4] == ["Z-score mean", "Mean", "Mean difference vs. rest", "Fraction of cells"], names
    for which, disabled in (("color", False), ("size", True)):
        entry = next(e for e in CC.stat_entries(page, TP, which) if e["v"] == "mean_vs_rest")
        assert entry["off"] is disabled, (which, entry)
    size = next(e for e in CC.stat_entries(page, TP, "size") if e["v"] == "mean_vs_rest")
    assert size["title"] == "Mean difference vs. rest is signed; dot size cannot show a sign. Use it for Color."
    # the symbol: Δ outside the bar, the bar over the x only
    CC.open_menu(page, TP, "color")
    symbol = page.evaluate("""() => { const s = document.querySelector("[data-popover='aggregation'] [data-agg='mean_vs_rest'] .axis-agg-sym");
        return { text: s.textContent, over: s.querySelector('.agg-over') && s.querySelector('.agg-over').textContent }; }""")
    CC.close_menu(page)
    assert symbol == {"text": "Δx", "over": "x"}, symbol


def test_height_lists_it_in_3d(page, served):
    _open_vs(page, served, view="3d")
    entries = {e["v"]: e for e in CC.stat_entries(page, TP, "height")}
    assert entries["mean_vs_rest"]["off"] is False, entries.keys()


def test_a_small_group_shows_the_few_cells_tag_and_its_sentence(page, served):
    _open_vs(page, served)
    tag = _tag(page, "cgene-fewcells")
    assert tag is not None, "the fixture's Platelet group has 5 cells, under the threshold of 10"
    assert tag["text"] == "Few cells"
    assert tag["title"] == "'Platelet' has 5 cells. A difference against so few cells mostly shows those cells.", tag
    # under another statistic nothing is said
    CC.pick_stat(page, TP, "color", "mean")
    until(page, "([s]) => !document.querySelector(s + ' .ps-tag[data-tag=\"cgene-fewcells\"]')", [TP])


def test_a_link_keeps_the_statistic(page, served):
    _open_vs(page, served)
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.stat === 'mean_vs_rest'", P)
    assert _config(page)["color"] == VS
    url = page.evaluate("() => window.location.href")
    page.goto("about:blank")
    page.goto(url)
    page.wait_for_selector(f"{TP} .cgene-panel[data-state]", timeout=30000)
    _drawn(page)
    assert _config(page)["color"] == VS
    assert _heat(page)[(GENE_A, LEVELS[0])] is not None


def test_levels_excluded_in_the_grouping_leave_the_rest_to_the_grouped_cells(page, served):
    keep = ["B cell", "T cell", "NK cell"]
    grouping = {"id": GA, "title": "Grouping 1", "version": 1,
                "partitionings": [{"source": {"type": "obs", "key": "cell_type"}, "levels": [f"c:{k}" for k in keep], "rest": "exclude"}]}
    cfg = {P: _plot(cellAxis={"type": "cell-group", "key": GA}, mode="heatmap", color=VS, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", [GENE_A]), GA: grouping}
    _open(page, served, cfg, open_ids=(P, S1, GA))
    _drawn(page)
    heat = _heat(page)
    want = _expected(GENE_A, keep=keep)
    for level in keep:
        got = heat[(GENE_A, level)]
        assert got is not None and abs(got - want[level]) <= 1e-5 * (1 + abs(want[level])), (level, got, want[level])
    # the cells of the levels left out are in no group: the values are not those over every cell
    assert abs(want["B cell"] - _expected(GENE_A)["B cell"]) > 1e-4


# ------------------------------------------------------------------ groups turned off (group-off-rev3-082.md S2c-v)

def _off(*names):
    return [{"name": n, "key": [f"c:{n}"], "off": True} for n in names]


def _open_grouped(page, served, entries):
    grouping = {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": OBS}],
                **({"groupOverrides": entries} if entries else {})}
    cfg = {P: _plot(cellAxis={"type": "cell-group", "key": GA}, mode="heatmap", color=VS, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", [GENE_A]), GA: grouping}
    _open(page, served, cfg, open_ids=(P, S1, GA))
    _drawn(page)


def test_with_a_group_off_the_value_of_another_is_numpy_over_the_groups_that_are_on(page, served):
    on = [lv for lv in LEVELS if lv != "NK cell"]
    _open_grouped(page, served, _off("NK cell"))
    heat = _heat(page)
    want = _expected(GENE_A, keep=on)
    assert (GENE_A, "NK cell") not in heat
    for level in on:
        got = heat[(GENE_A, level)]
        assert got is not None and abs(got - want[level]) <= 1e-5 * (1 + abs(want[level])), (level, got, want[level])
    assert abs(want["B cell"] - _expected(GENE_A)["B cell"]) > 1e-4, "the value changed: NK cell's cells left the rest"
    tag = _tag(page, "cgene-fewcells")
    assert tag and "'Platelet' has 5 cells" in tag["title"]


def test_few_cells_counts_the_rest_without_the_cells_that_are_off(page, served):
    # B cell 500 and Platelet 5 are on; the rest of B cell is the 5 Platelet cells, and the 695 others are off
    _open_grouped(page, served, _off("T cell", "NK cell", "Monocyte", "Dendritic"))
    tag = _tag(page, "cgene-fewcells")
    assert tag and tag["title"].startswith("2 groups have fewer than 10 cells"), tag


def test_with_one_group_left_on_there_is_no_rest(page, served):
    _open_grouped(page, served, _off(*[lv for lv in LEVELS if lv != "B cell"]))
    until(page, "([s]) => !!document.querySelector(s + ' .ps-tag[data-tag=\"cgene-norest\"]')", [TP])
    tag = _tag(page, "cgene-norest")
    assert tag["text"] == "No rest" and "'B cell' holds every grouped cell" in tag["title"], tag
    assert _heat(page)[(GENE_A, "B cell")] is None
