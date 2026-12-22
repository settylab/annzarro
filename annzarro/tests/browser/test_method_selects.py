"""The selects that became the method menu (H2, aggregation-hover-082.md 3.4): Scale, the Cell Count Plot's Height and Color,
its 3D Height, and the Add factor Method. Each keeps its class name, says its choice in `data-value`, keeps the size of the select
it replaced, opens from the keyboard as a select does, and shows what an entry means on hover.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.method_menu import MENU, method_entries, method_value, pick_method  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}


def _box(page, selector):
    return page.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.width, r.height]; }", selector)


def _cell_gene(page, served):
    cfg = {P: _plot(cellAxis=OBS, mode="dots", color={"stat": "mean", "layer": "logged"}, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", GENES[:3])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)


def test_scale_is_a_menu_that_keeps_the_width_and_height_of_the_select_it_replaced(page, served):
    _cell_gene(page, served)
    scale = page.locator(f"{TP} .cgene-scale")
    assert scale.evaluate("e => e.tagName") == "BUTTON" and method_value(scale) == "none"
    width, height = _box(page, f"{TP} .cgene-scale")
    assert abs(width - 120) <= 2, "7.5rem, as the select was"
    mode_height = _box(page, f"{TP} .cgene-mode")[1]
    assert abs(height - mode_height) <= 1, (height, mode_height)
    pick_method(scale, "var")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().scale === 'var'", P)
    assert method_value(scale) == "var"
    assert _box(page, f"{TP} .cgene-scale") == [width, height], "choosing moves nothing"


def test_scale_lists_the_family_with_the_z_scores_off_under_a_z_score_color(page, served):
    cfg = {P: _plot(cellAxis=OBS, mode="dots", color={"stat": "zscore_mean", "layer": "logged"}, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", GENES[:3])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)
    entries = {e["v"]: e for e in method_entries(page.locator(f"{TP} .cgene-scale"))}
    assert list(entries) == ["none", "var", "group", "z_groups", "z_pooled"]
    assert entries["z_groups"]["off"] and entries["z_groups"]["title"] == "Color is already a z-score."
    assert not entries["var"]["off"]


def test_a_scale_entry_shows_its_definition_on_hover_and_the_keyboard_opens_the_menu_as_a_select_does(page, served):
    _cell_gene(page, served)
    scale = page.locator(f"{TP} .cgene-scale")
    scale.click()
    page.locator(MENU).wait_for(state="visible")
    page.hover(f"{MENU} [data-agg='z_groups']")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    assert "Population SD of the group values" in page.inner_text(".az-method-tip")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.locator(MENU).wait_for(state="hidden")
    scale.focus()
    for key in ("Enter", "Space", "ArrowDown"):
        page.keyboard.press(key)
        page.locator(MENU).wait_for(state="visible")
        page.keyboard.press("Escape")
        page.locator(MENU).wait_for(state="hidden")
    # typing a letter moves to the next entry that starts with it
    page.keyboard.press("Enter")
    page.locator(MENU).wait_for(state="visible")
    page.keyboard.press("z")
    until(page, "() => document.activeElement && document.activeElement.dataset.agg === 'z_groups'")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")


def _count_open(page, served, **extra):
    from annzarro.tests.browser import test_cell_count_panel as cc
    cc._open(page, served, {cc.CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION, **{k: v for k, v in extra.items() if v is not None})})
    cc._drawn(page, "bar")
    return cc


def test_the_count_plots_height_is_a_menu_in_two_groups_that_keeps_its_width_when_the_choice_changes(page, served):
    cc = _count_open(page, served, split=None)
    value = page.locator(f"{cc.S} .ccnt-value")
    assert value.evaluate("e => e.tagName") == "BUTTON" and method_value(value) == "count"
    entries = method_entries(value)
    assert [e["v"] for e in entries][:1] == ["count"] and "share:x" in [e["v"] for e in entries] and "stat" in [e["v"] for e in entries]
    value.click()
    page.locator(MENU).wait_for(state="visible")
    assert page.eval_on_selector_all(f"{MENU} .axis-agg-heading", "hs => hs.filter(h => getComputedStyle(h).paddingLeft === '0px').length") == 0
    headings = page.eval_on_selector_all(f"{MENU} .axis-agg-heading", "hs => hs.map(h => h.textContent)")
    page.keyboard.press("Escape")
    assert headings == ["Fraction", "Statistic"], headings
    before = _box(page, f"{cc.S} .ccnt-value")
    pick_method(value, "share:x")
    until(page, "() => (window.PanelManager.getPanel('%s').getConfig().value || {}).of === 'x'" % cc.CC)
    assert abs(_box(page, f"{cc.S} .ccnt-value")[0] - before[0]) <= 1, "the width is that of the widest entry, as the select's was"
    assert abs(before[1] - _box(page, f"{cc.S} .ctl-row .form-select")[1]) <= 1 if page.locator(f"{cc.S} .ctl-row .form-select").count() else True


def test_the_count_plots_3d_height_is_a_menu_with_same_as_color_first(page, served):
    from annzarro.tests.browser import test_cell_count_3d as c3
    c3._open(page, served, {c3.CC: c3._count(view="3d", **c3.HIST2D)})
    c3._drawn(page, "hist2d", "c.view === '3d'")
    height = page.locator(f"{c3.S} .ccnt-height3d")
    assert height.evaluate("e => e.tagName") == "BUTTON" and method_value(height) == "__same__"
    entries = [e["v"] for e in method_entries(height)]
    assert entries[0] == "__same__" and "share:total" in entries and "stat:mean" in entries
    pick_method(height, "share:total")
    c3._drawn(page, "hist2d", "c.height === 'share:total'")
    assert method_value(height) == "share:total"


def test_the_add_factor_method_is_a_menu_of_the_score_family(page, served):
    from annzarro.tests.browser import test_score_consumers as sc
    grouping = {"id": sc.GROUPING, "title": "Grouping 1", "version": 1, "partitionings": []}
    page.goto(sc._url(served, [sc.GROUPING], {sc.GROUPING: grouping, sc.SIG: sc._sig()}))
    tile = f'.tile[data-tile-id="{sc.GROUPING}"]'
    page.wait_for_selector(f"{tile} .cgrp-add", timeout=30000)
    page.click(f"{tile} .cgrp-add")
    page.click(f".cgrp-add-menu [data-entry='score']")
    method = page.locator(f"{tile} .cgrp-addrow button.cgrp-addrow__method")
    method.wait_for(state="visible")
    assert method_value(method) == "zscore_mean"
    entries = method_entries(method)
    assert [e["v"] for e in entries] == ["zscore_mean", "mean", "sum", "control_adjusted", "fraction_of_genes", "fraction_of_total"]
    method.click()
    page.locator(MENU).wait_for(state="visible")
    page.hover(f"{MENU} [data-agg='control_adjusted']")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    assert "score_genes" in page.inner_text(".az-method-tip")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")


# ------------------------------------------------------------------ the binning Method, a menu inside a pop-over


def test_the_grouping_bins_popover_stays_open_while_its_method_menu_opens_and_the_choice_applies(page, served):
    from annzarro.tests.browser import test_binning_control as bc
    bc._open_binned(page, served, [bc._binned("depth", bins=5)])
    bc._ready(page)
    bc._ctrl_ready(page)
    method = page.locator(f"{bc.CTRL} .pbc-method")
    assert method.evaluate("e => e.tagName") == "BUTTON" and method_value(method) == "equal_count"
    method.click()
    page.locator(MENU).wait_for(state="visible")
    assert page.locator(bc.BIN).count() == 1, "the pop-over the control is in stays open"
    page.hover(f"{MENU} [data-agg='log']")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    assert "Only positive values are binned" in page.inner_text(".az-method-tip")
    # Escape closes the menu, then the pop-over
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    until(page, "() => !document.querySelector('.az-method-tip')")
    assert page.locator(MENU).count() == 0 and page.locator(bc.BIN).count() == 1
    pick_method(page.locator(f"{bc.CTRL} .pbc-method"), "equal_width")
    bc._wait_binning(page, {"method": "equal_width", "bins": 5})
    assert page.locator(bc.BIN).count() == 1, "choosing leaves the pop-over open"
    until(page, "() => document.activeElement && document.activeElement.classList.contains('pbc-method')")
    page.keyboard.press("Escape")
    page.locator(bc.BIN).wait_for(state="hidden")


def test_a_click_in_the_pop_over_closes_the_menu_and_a_click_outside_closes_both(page, served):
    from annzarro.tests.browser import test_binning_control as bc
    bc._open_binned(page, served, [bc._binned("depth", bins=5)])
    bc._ready(page)
    bc._ctrl_ready(page)
    page.locator(f"{bc.CTRL} .pbc-method").click()
    page.locator(MENU).wait_for(state="visible")
    page.click(f"{bc.BIN} .az-popover-title")             # in the pop-over, not on the menu
    page.locator(MENU).wait_for(state="hidden")
    assert page.locator(bc.BIN).count() == 1
    page.locator(f"{bc.CTRL} .pbc-method").click()
    page.locator(MENU).wait_for(state="visible")
    page.mouse.click(5, 5)
    page.locator(MENU).wait_for(state="hidden")
    page.locator(bc.BIN).wait_for(state="hidden")


def test_the_count_plots_binning_popover_stays_open_while_its_method_menu_picks(page, served):
    from annzarro.tests.browser import test_cell_count_panel as cc
    depth = {"source": {"type": "obs", "key": "depth"}}
    cc._open(page, served, {cc.CC: cc._count(mode="histogram", x=depth)})
    cc._drawn(page, "histogram")
    page.click(f"{cc.S} [data-row='x'] .ccnt-bins")
    pop = "[data-popover='binning']"
    method = page.locator(f"{pop} .ccnt-binning .pbc-method")
    method.wait_for(state="visible")
    method.click()
    page.locator(MENU).wait_for(state="visible")
    assert page.locator(pop).count() == 1
    page.hover(f"{MENU} [data-agg='equal_count']")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    pick_method(page.locator(f"{pop} .ccnt-binning .pbc-method"), "equal_count")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().x.binning.method === 'equal_count'", cc.CC)
    assert page.locator(pop).count() == 1
