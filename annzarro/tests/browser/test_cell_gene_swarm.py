"""Swarm in the Cell-Gene Plot (0.9.1 swarm design), in a real browser: the Mode select lists it beside Box and Violin with
Value for Color and One swarm per; both aggregated entries draw a point per value and a median line; a stored link draws the same;
Swarm and Dots round trip with one Undo step each; Gene, over cells is not offered while the swarm has no cells to draw.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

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
    assert disabled == [["gene_groups", False], ["gene_cells", True], ["group_genes", False]]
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
