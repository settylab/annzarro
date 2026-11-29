"""What a method means, on hover and on focus (aggregation-hover-082.md 3.3), in a real browser (H1).

A menu row keeps exactly its present markup (symbol and name); the definition is a flyout beside it, opened by the pointer
at rest, by the keyboard focus and by Escape closing it before the menu. The Methods pop-overs show the formula line.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import cgene_controls as CC  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import (  # noqa: E402,F401  (fixtures: served, page)
    GA, GENES, P, S1, TP, _drawn, _open, _plot, _sig, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

OBS = {"type": "obs", "key": "cell_type"}
AXIS = {"type": "cell-group", "key": GA}
TIP = ".az-method-tip"
TG = f'.tile[data-tile-id="{GA}"]'


def _grouping():
    return {"id": GA, "title": "Grouping 1", "version": 1, "partitionings": [{"source": OBS}]}


def _open_plot(page, served, **color):
    cfg = {P: _plot(cellAxis=OBS, mode="dots", color={"stat": "mean", "layer": "logged", **color}, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", GENES[:3])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)


def _tip_text(page):
    return page.evaluate("() => { const t = document.querySelector('.az-method-tip'); return t ? t.textContent : null; }")


def test_an_enabled_row_keeps_its_markup_symbol_and_name_only(page, served):
    _open_plot(page, served)
    CC.open_menu(page, TP, "color")
    html = page.inner_html(f"{CC.MENU} [data-agg='mean']")
    assert html == ('<span class="axis-agg-sym agg-sym--over"><span class="agg-over">x</span></span>'
                    '<span class="axis-agg-name">Mean</span>'), html
    assert page.locator(f"{CC.MENU} [data-agg='mean'] .axis-agg-why").count() == 0


def test_hovering_an_entry_opens_the_flyout_beside_the_menu_and_leaving_closes_it(page, served):
    _open_plot(page, served)
    CC.open_menu(page, TP, "color")
    page.hover(f"{CC.MENU} [data-agg='zscore_mean']")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    text = _tip_text(page)
    assert "all cells of the dataset" in text and "clip((x" in text, text
    menu, tip = (page.locator(s).bounding_box() for s in (CC.MENU, TIP))
    assert tip["x"] >= menu["x"] + menu["width"] - 1 or tip["x"] + tip["width"] <= menu["x"] + 1, "beside the menu, never over its entries"
    assert page.locator(TIP).get_attribute("role") == "tooltip"
    page.mouse.move(2, 2)
    until(page, "() => !document.querySelector('.az-method-tip')")


def test_the_keyboard_opens_it_at_once_arrow_keys_move_it_and_escape_closes_it_before_the_menu(page, served):
    _open_plot(page, served)
    CC.open_menu(page, TP, "color")
    page.focus(f"{CC.MENU} [data-agg='zscore_mean']")
    assert _tip_text(page) is None, "a focus the menu gave itself says nothing: only the arrow keys open the flyout"
    page.keyboard.press("ArrowDown")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    assert "sum(x) / n" in _tip_text(page)
    page.keyboard.press("ArrowDown")
    until(page, "() => (document.querySelector('.az-method-tip') || {textContent: ''}).textContent.includes('sum_G(x) / n_G')")
    page.keyboard.press("Escape")
    until(page, "() => !document.querySelector('.az-method-tip')")
    assert page.locator(CC.MENU).count() == 1, "the first Escape closes the flyout only"
    page.keyboard.press("Escape")
    page.locator(CC.MENU).wait_for(state="hidden")


def test_each_entry_is_described_by_its_full_text(page, served):
    _open_plot(page, served)
    CC.open_menu(page, TP, "color")
    got = page.evaluate("""() => { const r = document.querySelector("[data-popover='aggregation'] [data-agg='sd']");
        const d = document.getElementById(r.getAttribute('aria-describedby')); return d ? d.textContent : null; }""")
    assert got and "Population SD" in got, got


def test_the_closed_button_shows_the_chosen_definition_on_focus(page, served):
    _open_plot(page, served)
    page.focus(f"{TP} button.cgene-color")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    assert "sum(x) / n" in _tip_text(page)
    page.keyboard.press("Escape")
    until(page, "() => !document.querySelector('.az-method-tip')")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_flyout_is_on_the_pop_over_surface_in_both_themes(page, served, scheme):
    page.emulate_media(color_scheme=scheme)
    _open_plot(page, served)
    CC.open_menu(page, TP, "color")
    page.focus(f"{CC.MENU} [data-agg='mean']")
    page.keyboard.press("ArrowUp")
    until(page, "() => !!document.querySelector('.az-method-tip')")
    got = page.evaluate("""() => ({ tip: getComputedStyle(document.querySelector('.az-method-tip')).backgroundColor,
        menu: getComputedStyle(document.querySelector('.az-popover')).backgroundColor })""")
    assert got["tip"] == got["menu"], got


def test_the_methods_popover_of_a_grouping_shows_the_formula_and_the_notes(page, served):
    cfg = {P: _plot(cellAxis=AXIS, sections=[{"source": S1, "rows": "genes"}]), GA: _grouping(), S1: _sig(S1, "Markers", GENES[:3])}
    _open(page, served, cfg, open_ids=(P, GA))
    _drawn(page)
    page.wait_for_selector(f"{TG} .cgrp-controls .cmeth__toggle", timeout=30000)
    page.click(f"{TG} .cmeth__toggle")
    pop = "[data-popover='methods']"
    page.locator(pop).wait_for(state="visible")
    formulas = page.eval_on_selector_all(f"{pop} .cmeth__definition-formula", "es => es.map(e => e.textContent)")
    assert "sum(x) / n" in formulas and len(formulas) == 7, formulas
    assert "Population SD" in page.inner_text(f"{pop} .cmeth__definition-notes >> nth=-1")


# ------------------------------------------------------------------ Expressed above (aggregation-hover-082.md 7)

from annzarro.tests.browser.test_cell_methods import _grouping as _cm_grouping  # noqa: E402
from annzarro.tests.browser.test_cell_methods import POP as METHODS_POP  # noqa: E402

SIZE = {"stat": "fraction_of_cells", "layer": "counts"}


def _over_grouping(page, served, size=None, level=0.5):
    cfg = {P: _plot(cellAxis=AXIS, mode="dots", color={"stat": "mean", "layer": "logged"}, size=size or SIZE, sections=[{"source": S1, "rows": "genes"}]),
           GA: _cm_grouping(detect_above=level), S1: _sig(S1, "Markers", GENES[:3])}
    _open(page, served, cfg, open_ids=(P, GA))
    _drawn(page)
    page.wait_for_selector(f"{TG} .cgrp-controls .cmeth__toggle", timeout=30000)


def _size_config(page):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().size", P)


def test_over_a_grouping_the_menu_has_no_box_but_a_line_with_the_groupings_level_and_a_link(page, served):
    _over_grouping(page, served)
    CC.open_menu(page, TP, "size")
    assert page.locator(f"{CC.MENU} input[data-field='above']").count() == 0
    line = page.locator(f"{CC.MENU} .axis-agg-line").first.inner_text().replace("\n", " ")
    assert line.startswith("Expressed above 0.5, set in Grouping 1's Methods."), line
    assert page.locator(f"{CC.MENU} [data-action='other']").inner_text() == "Use a different level here…"
    page.locator(f"{CC.MENU} .axis-agg-link").click()
    page.locator(METHODS_POP).wait_for(state="visible")
    until(page, "() => document.activeElement && document.activeElement.dataset && document.activeElement.dataset.param === 'detect_above'")
    page.fill(f"{METHODS_POP} [data-param='detect_above']", "0.25")
    page.press(f"{METHODS_POP} [data-param='detect_above']", "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().detect_above === 0.25", GA)
    page.keyboard.press("Escape")
    assert CC.threshold_line(page, TP, "size").startswith("Expressed above 0.25, set in Grouping 1's Methods.")


def test_a_stored_override_is_honored_and_said_and_remove_follows_the_grouping_in_one_undo_step(page, served):
    _over_grouping(page, served, size={**SIZE, "detect_above": 1})
    assert CC.threshold_line(page, TP, "size").startswith("Expressed above 1 here (Grouping 1 uses 0.5)."), CC.threshold_line(page, TP, "size")
    assert page.inner_text(f"{TP} button.cgene-size").strip().endswith(">1")
    CC.open_menu(page, TP, "size")
    page.locator(f"{CC.MENU} [data-action='remove']").click()
    until(page, "(id) => !('detect_above' in window.PanelManager.getPanel(id).getConfig().size)", P)
    assert "detect_above" not in _size_config(page)
    page.keyboard.press("Escape")
    page.locator(CC.MENU).wait_for(state="hidden")
    assert CC.threshold_line(page, TP, "size").startswith("Expressed above 0.5, set in Grouping 1's Methods.")
    page.click(f"{TP} .cgene-undo")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().size.detect_above === 1", P)


def test_making_an_override_opens_a_box_in_the_menu_and_escape_in_an_empty_box_sends_nothing(page, served):
    _over_grouping(page, served)
    CC.open_menu(page, TP, "size")
    page.locator(f"{CC.MENU} [data-action='other']").click()
    box = page.locator(f"{CC.MENU} input[data-field='above']")
    box.wait_for(state="visible")
    assert box.get_attribute("placeholder") == "0.5 (Grouping 1)"
    until(page, "() => document.activeElement && document.activeElement.dataset.field === 'above'")
    sent = len(page.calls)
    page.keyboard.press("Escape")
    until(page, "() => !document.querySelector(\"[data-popover='aggregation'] input[data-field='above']\")")
    assert page.locator(CC.MENU).count() == 1, "the menu stays open"
    assert page.locator(f"{CC.MENU} [data-action='other']").count() == 1, "back to the line"
    assert len(page.calls) == sent
    page.locator(f"{CC.MENU} [data-action='other']").click()
    page.fill(f"{CC.MENU} input[data-field='above']", "2")
    page.press(f"{CC.MENU} input[data-field='above']", "Enter")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().size.detect_above === 2", P)
    page.keyboard.press("Escape")
    assert CC.threshold_line(page, TP, "size").startswith("Expressed above 2 here (Grouping 1 uses 0.5).")


def test_over_a_plain_column_the_box_stays(page, served):
    cfg = {P: _plot(cellAxis=OBS, mode="dots", color={"stat": "mean", "layer": "logged"}, size=SIZE, sections=[{"source": S1, "rows": "genes"}]),
           S1: _sig(S1, "Markers", GENES[:3])}
    _open(page, served, cfg, open_ids=(P, S1))
    _drawn(page)
    box = CC.above(page, TP, "size")
    assert box is not None and box["value"] == "0", box
    CC.open_menu(page, TP, "size")
    assert page.locator(f"{CC.MENU} .axis-agg-line").count() == 0


def test_a_gene_plots_group_statistic_names_the_groupings_level_with_a_link_and_no_box_or_action(page, served):
    from annzarro.tests.browser import test_gene_plot_group_stat as gp
    gp._open(page, served, {gp.G: gp._plot(color=gp._stat(stat="fraction_of_cells")), gp.GA: {**gp._grouping(), "detect_above": 0.5}})
    button = f'{gp.C} button.axis-agg-btn[data-axis="color"]'
    page.wait_for_selector(button)
    page.click(button)
    menu = "[data-popover='aggregation']"
    page.locator(menu).wait_for(state="visible")
    assert page.locator(f"{menu} input[data-field='above']").count() == 0
    line = page.locator(f"{menu} .axis-agg-line").first
    assert line.inner_text().strip() == "Expressed above 0.5, set in Grouping 1's Methods."
    assert page.locator(f"{menu} .axis-agg-action").count() == 0, "no action to override a statistic the plot cannot override"
    page.keyboard.press("Escape")


def test_a_statistic_that_reads_no_threshold_has_no_line(page, served):
    from annzarro.tests.browser import test_gene_plot_group_stat as gp
    gp._open(page, served, {gp.G: gp._plot(color=gp._stat(stat="mean")), gp.GA: {**gp._grouping(), "detect_above": 0.5}})
    button = f'{gp.C} button.axis-agg-btn[data-axis="color"]'
    page.wait_for_selector(button)
    page.click(button)
    page.locator("[data-popover='aggregation']").wait_for(state="visible")
    assert page.locator("[data-popover='aggregation'] .axis-agg-line").count() == 0
    page.keyboard.press("Escape")


def test_a_scores_fraction_of_genes_names_the_signatures_level_and_its_link_opens_its_methods_at_expressed_above(page, served):
    from annzarro.tests.browser import test_gene_score_plots as gs
    cell = gs._cell(color={**gs.SCORE, "column": "fraction_of_genes", "layer": "X"})
    gs._open(page, served, plots=(("cell-plot-C", cell),), sig={**gs._sig(), "detect_above": 0.5}, sig_open=True)
    button = f'{gs.C} button.axis-agg-btn[data-axis="color"]'
    page.wait_for_selector(button)
    page.click(button)
    menu = "[data-popover='aggregation']"
    page.locator(menu).wait_for(state="visible")
    assert page.locator(f"{menu} .axis-agg-line").first.inner_text().strip() == "Expressed above 0.5, set in T cell score's Methods."
    page.locator(f"{menu} .axis-agg-link").click()
    page.locator("[data-popover='methods']").wait_for(state="visible")
    until(page, "() => document.activeElement && document.activeElement.id && document.activeElement.id.includes('detect')")
