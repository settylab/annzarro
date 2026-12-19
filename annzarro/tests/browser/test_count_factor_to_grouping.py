"""Edit names and order… of a Count Plot column input (category-order 5, UX 4.1): a Cell Grouping of that one input is made beside
the plot and the input switches to it, in one undo step. The plot looks the same: equal bars, labels and colours.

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
CC, S = cc.CC, cc.S
POP = "[data-popover='levels']"


def _picture(page):
    """What the plot draws: ticks, each trace's name, heights and colours."""
    return page.evaluate("""(s) => { const p = document.querySelector(s + ' .ccnt-plot');
        return { ticks: p.layout.xaxis.ticktext && Array.from(p.layout.xaxis.ticktext),
                 traces: p.data.filter(t => t.meta !== 'az-legend' && t.type === 'bar').map(t => ({ name: t.name, y: Array.from(t.y), color: t.marker && t.marker.color && (Array.isArray(t.marker.color) ? Array.from(t.marker.color) : t.marker.color) })) }; }""", S)


def _switch(page, field="x"):
    page.click(f"{S} [data-input='{field}'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-make-grouping")
    page.click(f"{POP} .ccnt-make-grouping")
    until(page, "([id, f]) => window.PanelManager.getPanel(id).getConfig()[f].source.type === 'cell-group'", [CC, field])


def _grouping_ids(page):
    return page.evaluate("() => window.PanelManager.getAllPanels().filter(p => p.getType() === 'cell-grouping').map(p => p.getId())")


CT = cc.CELL_TYPE["source"]
CASES = [
    ("x", dict(x=cc.CELL_TYPE)),
    ("x", dict(x=cc.CELL_TYPE, split=cc.CONDITION)),
    ("x", dict(x={"source": CT, "levels": ["c:T cell", "c:B cell", "c:Gone"]})),
    # a kept list that leaves the rest out: the grouping's axis leaves those cells out too, so no "no value" bar appears
    ("x", dict(x={"source": CT, "levels": ["c:T cell", "c:B cell"], "rest": "exclude"})),
    ("x", dict(x=cc.CELL_TYPE, color={"palette": "tab10"})),
    ("x", dict(x=cc.CELL_TYPE, split=cc.CONDITION, color={"palette": "tab10"})),
    ("x", dict(x={"source": CT, "colors": {"overrides": {"c:T cell": "#ff0000"}}})),
    # Color by (the operator's case: a bar plot's Color by category turned into a grouping to reorder it)
    ("split", dict(x=cc.CONDITION, split=cc.CELL_TYPE)),
    ("split", dict(x=cc.CONDITION, split=cc.CELL_TYPE, color={"palette": "tab10"})),
    ("split", dict(x=cc.CONDITION, split={"source": CT, "colors": {"overrides": {"c:T cell": "#ff0000"}}})),
    ("split", dict(x=cc.CONDITION, split={"source": CT, "levels": ["c:T cell", "c:B cell"]})),
    ("y", dict(mode="heatmap", x=cc.CONDITION, y=cc.CELL_TYPE)),
]
IDS = ["x-plain", "x-split", "x-kept-absent", "x-kept-exclude", "x-palette", "x-palette-split", "x-overrides",
       "color-by", "color-by-palette", "color-by-overrides", "color-by-kept", "y-heatmap"]


@pytest.mark.parametrize("field,config", CASES, ids=IDS)
def test_the_plot_looks_the_same_after_the_switch_and_the_stand_in_carries_what_the_input_had(page, served, field, config):
    mode = config.pop("mode", "bar")
    cc._open(page, served, {CC: cc._count(mode=mode, **config)})
    cc._drawn(page, mode)
    before = _picture(page)
    _switch(page, field)
    cc._drawn(page, mode, f"c.{field}.source.type === 'cell-group'")
    after = _picture(page)
    assert after == before


@pytest.mark.parametrize("field,config", [
    ("x", dict(x={"source": CT, "unticked": ["c:B cell"]})),
    ("split", dict(x=cc.CONDITION, split={"source": CT, "unticked": ["c:B cell", "c:Gone"]})),
], ids=["x-unticked", "color-by-unticked"])
def test_unticked_levels_are_unticked_in_the_new_groupings_factor_and_undo_restores(page, served, field, config):
    cc._open(page, served, {CC: cc._count(mode="bar", **config)})
    cc._drawn(page, "bar")
    before = _picture(page)
    _switch(page, field)
    cc._drawn(page, "bar", f"c.{field}.source.type === 'cell-group'")
    (gid,) = _grouping_ids(page)
    factor = page.evaluate("(id) => window.PanelManager.getPanel(id).getRecipe().partitionings[0]", gid)
    assert factor["unticked"] == config[field]["unticked"], factor
    assert _picture(page) == before
    page.evaluate("(id) => window.PanelManager.getPanel(id).undo()", CC)
    until(page, "([id, f]) => window.PanelManager.getPanel(id).getConfig()[f].source.type === 'obs'", [CC, field])


def test_color_by_is_switched_with_its_message_and_one_undo_step(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CONDITION, split=cc.CELL_TYPE)})
    cc._drawn(page, "bar")
    _switch(page, "split")
    cc._drawn(page, "bar", "c.split.source.type === 'cell-group'")
    assert page.input_value(f"{S} [data-row='split'] select.axis-type-select") == "grouping"
    assert page.inner_text(f"{S} .ccnt-switch-note__text") == 'Color by now uses the grouping "cell_type".'
    assert "use grouping cell_type for Color by" in cc._undo_label(page)
    page.click(f"{S} .ccnt-switch-note__undo")
    cc._drawn(page, "bar", "c.split.source.type === 'obs'")
    assert cc._config(page)["split"] == cc.CELL_TYPE


def test_other_and_no_value_stay_the_themes_grey(page, served):
    cfg = dict(x={"source": cc.CELL_TYPE["source"], "levels": ["c:T cell", "c:B cell"]})
    cc._open(page, served, {CC: cc._count(mode="bar", **cfg)})
    cc._drawn(page, "bar")
    assert any("other" in (t or "") for t in _picture(page)["ticks"])
    before = _picture(page)
    _switch(page)
    cc._drawn(page, "bar", "c.x.source.type === 'cell-group'")
    assert _picture(page) == before


def test_one_undo_step_with_a_message_the_input_reads_the_grouping_and_the_new_lists_first_row_has_the_focus(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE)})
    cc._drawn(page, "bar")
    assert _grouping_ids(page) == []
    steps = cc._undo_label(page)
    _switch(page)
    cc._drawn(page, "bar", "c.x.source.type === 'cell-group'")
    made = _grouping_ids(page)
    assert len(made) == 1
    assert page.input_value(f"{S} [data-row='x'] select.axis-type-select") == "grouping"
    assert page.inner_text(f"{S} [data-row='x'] select.axis-column-select option:checked") == "cell_type"
    assert cc._undo_label(page) != steps and "use grouping cell_type for X" in cc._undo_label(page)
    assert page.inner_text(f"{S} .ccnt-switch-note__text") == 'X now uses the grouping "cell_type".'
    until(page, "() => { const e = document.activeElement; const r = e && e.closest && e.closest('.cgg-row'); return !!r && r.dataset.index === '0'; }")
    # Undo in the plot restores the column and leaves the panel
    page.click(f"{S} .ccnt-switch-note__undo")
    cc._drawn(page, "bar", "c.x.source.type === 'obs'")
    assert cc._config(page)["x"] == cc.CELL_TYPE
    assert _grouping_ids(page) == made, "the panel stays"


def test_the_section_names_the_input_and_a_binned_or_numeric_input_has_none(page, served):
    cc._open(page, served, {CC: cc._count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    cc._drawn(page, "bar")
    page.click(f"{S} [data-input='split'] .ccnt-choose")
    page.wait_for_selector(f"{POP} .ccnt-make-grouping")
    assert page.inner_text(f"{POP} .az-pop-order .az-pop-help >> nth=0") == "A column's levels keep the dataset's names and order. To rename or reorder them, use a Cell Grouping."
    assert page.inner_text(f"{POP} .az-pop-order .az-pop-help >> nth=1") == 'Makes the grouping "condition" beside this plot and uses it for Color by. The plot looks the same.'
    page.keyboard.press("Escape")
    cc._open(page, served, {CC: cc._count(mode="histogram", x={"source": {"type": "obs", "key": "depth"}})}, open_ids=(CC,))
    cc._drawn(page, "histogram")
    page.click(f"{S} [data-input='x'] .ccnt-bins")
    page.wait_for_selector("[data-popover='binning']")
    assert page.locator("[data-popover='binning'] .ccnt-make-grouping").count() == 0
