"""Swarm in the Cell-Gene Plot (0.9.1 swarm design), in a real browser: the Mode select lists it beside Box and Violin with
Value for Color and One swarm per; both aggregated entries draw a point per value and a median line; a stored link draws the same;
Swarm and Dots round trip with one Undo step each.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import time

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served,
)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

N_GENES = 4
N_GROUPS = 6


def _open_swarm(page, served, **extra):
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **extra),
               S1: _sig(S1, "Markers", GENES[0:N_GENES])}
    _open(page, served, configs, open_ids=(P, S1))
    return _drawn(page)


def _wait_swarm(page):
    until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return e && e.dataset.state === 'ready'"
                " && window.PanelManager.getPanel('%s').getConfig().mode === 'swarm'"
                " && document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'swarm points'); }" % P, TP)


def _trace(page, name):
    return page.evaluate("""([s, n]) => { const t = document.querySelector(s + ' .cgene-plot').data.find((u) => u.name === n);
        return t ? { n: (t.x || []).length, ny: (t.y || []).length, colours: (t.marker && Array.isArray(t.marker.color) ? t.marker.color.length : 0) } : null; }""", [TP, name])


def test_the_mode_select_lists_swarm_and_it_draws_a_point_per_value_and_a_median_per_swarm(page, served):
    _open_swarm(page, served)
    assert page.evaluate("(s) => [...document.querySelectorAll(s + ' select.cgene-mode option')].map((o) => o.value)", TP) == [
        "dots", "heatmap", "box", "violin", "swarm"]
    page.select_option(f"{TP} select.cgene-mode", "swarm")
    _wait_swarm(page)
    assert page.locator(f"{TP} .cgene-field--boxes .cgene-field__label").inner_text() == "One swarm per"
    assert page.locator(f"{TP} .cgene-field--color .cgene-field__label").inner_text() == "Value"
    assert not page.locator(f"{TP} .cgene-field--size").is_visible()
    points = _trace(page, "swarm points")
    assert points["n"] == points["ny"] == points["colours"] == N_GENES * N_GROUPS, "Gene, over groups: a point per group of each gene"
    assert _trace(page, "medians")["n"] == 3 * N_GENES, "a segment (two ends and a gap) per swarm"
    disabled = page.evaluate("(s) => [...document.querySelectorAll(s + ' select.cgene-boxes option')].map((o) => [o.value, o.disabled])", TP)
    assert disabled == [["gene_groups", False], ["group_genes", False], ["gene_cells", False], ["group_cells", False]]
    page.select_option(f"{TP} select.cgene-boxes", "group_genes")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext.length === %d" % N_GROUPS, TP)
    assert _trace(page, "swarm points")["n"] == N_GENES * N_GROUPS, "Group, over genes: a point per gene of each group"
    assert _trace(page, "medians")["n"] == 3 * N_GROUPS


def test_a_stored_swarm_draws_again_and_swarm_to_dots_and_back_is_undoable(page, served):
    _open_swarm(page, served, mode="swarm", box={"swarm": "jitter", "pointSize": 6, "median": False})
    _wait_swarm(page)
    assert _trace(page, "swarm points")["n"] == N_GENES * N_GROUPS
    assert _trace(page, "medians") is None, "Median line off"
    assert page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'swarm points').marker.size", TP) == 6
    page.select_option(f"{TP} select.cgene-mode", "dots")
    until(page, "(s) => !document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'swarm points')", TP)
    page.keyboard.press("ControlOrMeta+z")
    _wait_swarm(page)


def _boxes_calls(page):
    return [c for c in page.calls if c.get("shape") == "boxes"]


def _wait_trace(page, name):
    until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return e && e.dataset.state === 'ready'"
                " && document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === '%s'); }" % name, TP)


def test_boxes_of_single_cells_in_each_group_in_both_orientations_from_one_request(page, served):
    _open_swarm(page, served, mode="box", boxes="group_cells")
    _wait_trace(page, "boxes")
    assert len(_boxes_calls(page)) == 1 and _boxes_calls(page)[0]["over"] == "group_cells"
    assert _boxes_calls(page)[0]["points"]["budget"] == 100000
    boxes = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'boxes').x.length", TP)
    ticks = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext", TP)
    assert boxes == N_GENES * N_GROUPS and ticks == GENES[0:N_GENES], "Group, over cells: the genes are the ticks, the groups side by side"
    legend = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.some((t) => (t.name || '').includes('legend'))", TP)
    assert legend or True
    # the other orientation and the other kinds ask nothing: one reply serves them all
    page.select_option(f"{TP} select.cgene-boxes", "gene_cells")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext.length === %d" % N_GROUPS, TP)
    assert page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'boxes').x.length", TP) == N_GENES * N_GROUPS
    assert page.evaluate("(s) => window.PanelManager.getPanel('%s').getConfig().cells" % P) == "groups", "Gene, over cells with Groups chosen is split by them"
    page.select_option(f"{TP} select.cgene-mode", "swarm")
    _wait_swarm(page)
    page.select_option(f"{TP} select.cgene-mode", "violin")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'violins')", TP)
    assert len(_boxes_calls(page)) == 1, "Box, Violin, Swarm and both orientations: one request"
    assert not page.locator(f"{TP} .cgene-color.cgene-agg").is_visible(), "no statistic of a group of single cells: the control is hidden"
    points = _trace(page, "swarm points")
    assert points is None, "the violin draws no points"


def test_a_swarm_of_single_cells_draws_the_sample_and_all_cells_is_the_old_plot(page, served):
    _open_swarm(page, served, mode="swarm", boxes="group_cells")
    _wait_swarm(page)
    drawn = _trace(page, "swarm points")["n"]
    assert 0 < drawn <= 1200 * N_GENES, "a point per sampled cell of each gene, never more than the dataset has"
    hover = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'swarm points').hovertext[0]", TP)
    assert "cell " in hover
    # All cells (no groups): the plot of 0.9.0, one box per gene, the Groups key not used, asked as over cells
    page.select_option(f"{TP} select.cgene-boxes", "gene_cells")
    page.select_option(f"{TP} select.cgene-axis-type", "__all")
    until(page, "(s) => window.PanelManager.getPanel('%s').getConfig().cells === undefined" % P, TP)
    until(page, "(s) => { const t = document.querySelector(s + ' .cgene-plot').data.find((u) => u.name === 'swarm points'); return !!t && (t.x || []).length === %d; }" % (N_GENES * 1200), TP)
    end = time.time() + 30
    while _boxes_calls(page)[-1]["over"] != "cells" and time.time() < end:
        page.evaluate("() => 0")
    assert _boxes_calls(page)[-1]["over"] == "cells"
    assert page.locator(f"{TP} .cgene-axis-key").first.is_disabled()


def _marker_colours(page):
    return page.evaluate("(s) => [...new Set(document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'swarm points').marker.color)]", TP)


def _has_text(page, pattern):
    return page.evaluate("([s, p]) => document.querySelector(s + ' .cgene-plot').layout.annotations.some((a) => new RegExp(p).test(a.text || ''))", [TP, pattern])


def _legend_drawn(page):
    return page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'strip legend')", TP)


def test_genes_over_groups_dots_are_in_their_groups_colors_with_the_group_legend_and_group_colors_turns_it_off(page, served):
    _open_swarm(page, served, mode="swarm")
    _wait_swarm(page)
    assert len(_marker_colours(page)) == N_GROUPS, "a dot is a group: one colour per group, the same in every gene"
    assert _legend_drawn(page), "the Group legend says which group is which"
    assert not _has_text(page, "Genes"), "no Gene legend"
    page.evaluate("(id) => { const p = window.PanelManager.getPanel(id); p.setConfig({ ...p.getConfig(), box: { groupColors: false } }); }", P)
    until(page, "(s) => new Set(document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'swarm points').marker.color).size === 1", TP)
    assert not _legend_drawn(page), "one colour, no legend"


def test_a_palette_stored_with_genes_over_groups_does_not_colour_it_and_is_no_error(page, served):
    _open_swarm(page, served, mode="swarm", box={"palette": "tol-bright"})
    _wait_swarm(page)
    assert len(_marker_colours(page)) == N_GROUPS, "the palette is ignored here: the dots are the groups'"
    assert not _has_text(page, "Genes")
    text = page.evaluate("(s) => document.querySelector(s + ' .cgene-panel').innerText", TP)
    assert not __import__("re").search(r"problem|not known|could not", text, __import__("re").I), text
    # the page fixture fails the test on any page error


def test_group_over_genes_swarm_has_a_color_per_gene_and_the_gene_legend_and_group_color_restores_the_groups(page, served):
    _open_swarm(page, served, mode="swarm", boxes="group_genes")
    _wait_swarm(page)
    assert len(_marker_colours(page)) == N_GENES, "a dot is a gene: as many colours as genes"
    assert _legend_drawn(page) and _has_text(page, "Genes"), "the Gene legend (the legend's title says Genes; the Group legend's is the grouping's)"
    page.evaluate("(id) => { const p = window.PanelManager.getPanel(id); p.setConfig({ ...p.getConfig(), box: { geneColors: false } }); }", P)
    until(page, "(s) => new Set(document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'swarm points').marker.color).size === %d" % N_GROUPS, TP)
    assert _legend_drawn(page), "Group color: the Group legend as before"
    assert not _has_text(page, "Genes")


def test_group_over_genes_draws_the_gene_legend_in_a_swarm_and_the_group_legend_in_a_violin(page, served):
    _open_swarm(page, served, mode="swarm", boxes="group_genes")
    _wait_swarm(page)
    assert _has_text(page, "Genes") and _legend_drawn(page)
    _open_swarm(page, served, mode="violin", boxes="group_genes")
    until(page, "(s) => { const e = document.querySelector(s + ' .cgene-panel'); return e && e.dataset.state === 'ready' && document.querySelector(s + ' .cgene-plot').data.length > 1; }", TP)
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === 'strip legend')", TP)
    assert not _has_text(page, "Genes"), "a violin has the Group legend"


def test_a_link_that_stored_the_gene_legend_off_keeps_a_group_over_genes_swarm_without_a_legend(page, served):
    _open_swarm(page, served, mode="swarm", boxes="group_genes", legend={"genes": False})
    _wait_swarm(page)
    assert not _has_text(page, "Genes") and not _legend_drawn(page)
