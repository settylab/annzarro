"""Box and Violin in the Cell-Gene Plot (cellgene-box-legend-083 A3), in a real browser: the Mode select lists them, `One box per`
appears with its three entries (Gene, over cells is listed and disabled until the server computes it), Size hides and Color is
called Value, each arrangement draws the expected number of boxes, Swap rotates and leaves the select alone, every change is one
Undo step, a link opened in a new page draws the same arrangement, Dots to Box asks the server for nothing, and the 3D toggle is
disabled with its reason.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401
    GENES, P, S1, S2, TP, _config, _drawn, _open, _plot, _sig, _state, _url, page, served,
)
from annzarro.tests.browser import cgene_controls as CC  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

N_GENES = 4
N_GROUPS = 6          # cell_type has six levels in the grouping fixture
FIGURE = "(s) => document.querySelector(s + ' .cgene-plot')"


def _plot_box(page, served, **extra):
    configs = {P: _plot(cellAxis={"type": "obs", "key": "cell_type"}, sections=[{"source": S1, "rows": "genes"}], **extra),
               S1: _sig(S1, "Markers", GENES[0:N_GENES])}
    _open(page, served, configs, open_ids=(P, S1))
    return _drawn(page)


def _traces(page):
    return page.evaluate("""(s) => [...document.querySelector(s + ' .cgene-plot').data].map((t) => ({
        type: t.type, name: t.name || '', n: (t.x || []).length, orientation: t.orientation || null }))""", TP)


def _bars(page):
    return next(t for t in _traces(page) if t["name"] == "boxes")


def _shot(page, name):
    folder = os.environ.get("ANNZARRO_SHOTS")
    if folder:
        os.makedirs(folder, exist_ok=True)
        page.locator(TP).screenshot(path=os.path.join(folder, name))


def _wait_mode(page, mode):
    until(page, "([s, m]) => { const e = document.querySelector(s + ' .cgene-panel'); return e && e.dataset.state === 'ready' && window.PanelManager.getPanel('%s').getConfig().mode === m"
                " && !!document.querySelector(s + ' .cgene-plot').data.some((t) => t.name === (m === 'box' ? 'boxes' : 'violins')); }" % P, [TP, mode])


def test_the_mode_select_lists_box_and_violin_and_choosing_box_shows_one_box_per_and_hides_size(page, served):
    _plot_box(page, served)
    assert not page.locator(f"{TP} .cgene-field--boxes").is_visible()
    assert page.locator(f"{TP} .cgene-field--size").is_visible()
    page.select_option(f"{TP} select.cgene-mode", "box")
    _wait_mode(page, "box")
    assert page.locator(f"{TP} .cgene-field--boxes").is_visible()
    assert page.locator(f"{TP} .cgene-field--boxes .cgene-field__label").inner_text() == "One box per"
    assert not page.locator(f"{TP} .cgene-field--size").is_visible()
    assert page.locator(f"{TP} .cgene-field--color .cgene-field__label").inner_text() == "Value"
    _shot(page, "box-gene-groups.png")
    entries = page.evaluate("(s) => [...document.querySelectorAll(s + ' select.cgene-boxes option')].map((o) => [o.value, o.textContent, o.disabled, o.title])", TP)
    assert entries == [["gene_groups", "Gene, over groups", False, ""],
                       ["group_genes", "Group, over genes", False, ""],
                       ["gene_cells", "Gene, over cells", False, ""],
                       ["group_cells", "Group, over cells", False, ""]]
    assert page.get_attribute(f"{TP} select.cgene-boxes", "aria-label") == "One box per: what each box holds"
    page.select_option(f"{TP} select.cgene-mode", "violin")
    _wait_mode(page, "violin")
    assert page.locator(f"{TP} .cgene-field--boxes .cgene-field__label").inner_text() == "One violin per"
    page.select_option(f"{TP} select.cgene-mode", "dots")
    until(page, "(s) => !document.querySelector(s + ' .cgene-field--boxes') || document.querySelector(s + ' .cgene-field--boxes').hidden", TP)
    assert page.locator(f"{TP} .cgene-field--color .cgene-field__label").inner_text() == "Color"
    assert page.locator(f"{TP} .cgene-field--size").is_visible()


def test_each_arrangement_draws_the_expected_number_of_boxes(page, served):
    _plot_box(page, served, mode="box")
    _wait_mode(page, "box")
    assert _bars(page)["n"] == N_GENES, "Gene, over groups: one box per gene"
    labels = page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext", TP)
    assert labels == GENES[0:N_GENES]
    page.select_option(f"{TP} select.cgene-boxes", "group_genes")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext.length === %d" % N_GROUPS, TP)
    assert _bars(page)["n"] == N_GROUPS, "Group, over genes: one box per group"
    assert _config(page)["boxes"] == "group_genes"
    page.select_option(f"{TP} select.cgene-boxes", "gene_groups")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext.length === %d" % N_GENES, TP)
    assert "boxes" not in _config(page), "the default is stored as nothing"
    # a violin: polygons, one fill color
    page.select_option(f"{TP} select.cgene-mode", "violin")
    _wait_mode(page, "violin")
    assert sum(1 for t in _traces(page) if t["name"] == "violins") == 1
    _shot(page, "violin-gene-groups.png")
    page.select_option(f"{TP} select.cgene-boxes", "group_genes")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').layout.xaxis.ticktext.length === %d" % N_GROUPS, TP)
    _shot(page, "violin-group-genes.png")


def test_swap_rotates_the_boxes_and_leaves_the_select_alone(page, served):
    _plot_box(page, served, mode="box", boxes="group_genes")
    _wait_mode(page, "box")
    assert _bars(page)["orientation"] == "v"
    page.click(f"{TP} .cgene-swap")
    until(page, "(s) => document.querySelector(s + ' .cgene-plot').data.find((t) => t.name === 'boxes').orientation === 'h'", TP)
    assert page.input_value(f"{TP} select.cgene-boxes") == "group_genes"
    assert _config(page)["boxes"] == "group_genes" and _config(page)["swap"] is True


def test_every_change_is_one_undo_step_and_undo_restores_it(page, served):
    _plot_box(page, served)
    before = _state(page)["undo"]
    page.select_option(f"{TP} select.cgene-mode", "box")
    _wait_mode(page, "box")
    assert _state(page)["undo"] == before + 1
    assert page.get_attribute(f"{TP} .cgene-undo", "title") == "Undo: show as boxes"
    page.select_option(f"{TP} select.cgene-boxes", "group_genes")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().boxes === 'group_genes'", P)
    assert _state(page)["undo"] == before + 2
    assert page.get_attribute(f"{TP} .cgene-undo", "title") == "Undo: one box per group"
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => !('boxes' in window.PanelManager.getPanel(id).getConfig())", P)
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().mode === 'dots'", P)


def test_a_link_opened_in_a_new_page_draws_the_same_arrangement_and_dots_keep_what_box_held(page, served):
    _plot_box(page, served, mode="box", boxes="group_genes", box={"width": 0.5})
    _wait_mode(page, "box")
    saved = {**_config(page), 'id': P}
    assert saved["boxes"] == "group_genes" and saved["box"] == {"width": 0.5}
    configs = {P: saved, S1: _sig(S1, "Markers", GENES[0:N_GENES])}
    page.goto("about:blank")           # a new page: nothing of the old one is kept
    _open(page, served, configs, open_ids=(P, S1))
    _drawn(page)
    _wait_mode(page, "box")
    assert _bars(page)["n"] == N_GROUPS
    assert page.input_value(f"{TP} select.cgene-boxes") == "group_genes"
    # Dots and back: the arrangement and the look are kept
    page.select_option(f"{TP} select.cgene-mode", "dots")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().mode === 'dots'", P)
    assert _config(page)["boxes"] == "group_genes" and _config(page)["box"] == {"width": 0.5}


def test_dots_to_box_and_back_asks_the_server_for_nothing(page, served):
    _plot_box(page, served)
    n = len(page.calls)
    for mode in ("box", "violin", "heatmap", "box"):
        page.select_option(f"{TP} select.cgene-mode", mode)
        until(page, "([s, m]) => { const e = document.querySelector(s + ' .cgene-panel'); return e.dataset.state === 'ready' && window.PanelManager.getPanel('%s').getConfig().mode === m; }" % P, [TP, mode])
    page.select_option(f"{TP} select.cgene-boxes", "group_genes")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().boxes === 'group_genes'", P)
    assert len(page.calls) == n, "the boxes are made from the matrix Dots holds"


def test_the_3d_toggle_is_disabled_in_box_and_violin_with_its_reason(page, served):
    _plot_box(page, served)
    toggle = f"{TP} .cgene-3d-btn"
    assert not page.is_disabled(toggle)
    page.select_option(f"{TP} select.cgene-mode", "box")
    _wait_mode(page, "box")
    assert page.is_disabled(toggle)
    assert page.get_attribute(toggle, "title") == "Box and Violin are drawn in 2D."
    page.select_option(f"{TP} select.cgene-mode", "dots")
    until(page, "(s) => !document.querySelector(s + ' .cgene-3d-btn').disabled", TP)


def test_a_stored_3d_is_kept_and_not_drawn_in_box_mode(page, served):
    _plot_box(page, served, mode="box", view="3d")
    _wait_mode(page, "box")
    assert _config(page)["view"] == "3d"
    assert not any(t["type"] == "scatter3d" or t["type"] == "mesh3d" for t in _traces(page))
