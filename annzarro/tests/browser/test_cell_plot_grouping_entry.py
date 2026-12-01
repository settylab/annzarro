"""The `grouping` entry at the top level of a Cell Plot's source menu (0.8.2, grouping-top-level T1), in a real browser.

1.  Color lists none, obs, obsm, obsp, layer, grouping; x, y and z the same without none. `layer` no longer lists "Cell groupings".
2.  Choosing a grouping stores the provider's type `cell-group`; the menu word `grouping` is never stored, in any panel's config.
3.  A setting recorded by the build before this entry (grouping picked under layer, with `history.layer`) opens to the same plot,
    its row reads `grouping`, and saving it gives the same setting.
4.  The row on the entry has no layer box; moving to layer and back keeps the grouping it held; a Gene Plot still lists
    groupings under layer; there is no chooser for groups.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import os

import pytest

from annzarro.tests.browser import test_cell_group_plots as base
from annzarro.tests.browser.test_cell_group_plots import page, served  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until

P, GA, GB, C = base.P, base.GA, base.GB, base.C
FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "cell_plot_grouping_under_layer.json")


def _types(page, axis):
    return [v for v, _ in base._options(page, "type", axis)]


def test_every_row_lists_the_grouping_entry_last_and_layer_lists_no_groupings(page, served):
    base._open(page, served, {P: base._plot(z={"type": "obsm", "key": "X_umap", "column": "0"}), GA: base._grouping()}, open_ids=(P, GA))
    for axis in ("color", "x", "y", "z"):
        base._menus(page, axis)
        assert _types(page, axis) == (["none"] if axis == "color" else []) + ["obs", "obsm", "obsp", "layer", "grouping"], axis
    for axis in ("color", "x", "y"):
        page.select_option(f'{C} select.axis-type-select[data-axis="{axis}"]', "layer")
        until(page, "([t, a]) => !!document.querySelector(t + ` select.axis-column-select[data-axis=\"${a}\"] optgroup`)", [C, axis])
        headings = [h for h, _ in base._items(page, axis) if h]
        assert "Cell groupings" not in headings, (axis, headings)


def test_choosing_a_grouping_stores_the_providers_type_never_the_menu_word(page, served):
    base._open(page, served, {P: base._plot(), GA: base._grouping()}, open_ids=(P, GA))
    base._menus(page, "x")
    base._pick(page, "x", GA)
    base._pick(page, "color", GA)
    base._wait_legend(page, base.TYPES)
    cfg = page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", P)
    assert cfg["x"]["type"] == "cell-group" and cfg["color"]["type"] == "cell-group"
    assert cfg["x"]["key"] == GA and cfg["color"]["key"] == GA
    saved = page.evaluate("() => JSON.stringify(window.PanelManager.getAllPanels().map(p => p.getConfig()))")
    assert '"type":"grouping"' not in saved.replace(" ", ""), "`grouping` is a menu word, never a stored type"
    assert page.input_value(f'{C} select.axis-type-select[data-axis="color"]') == "grouping"
    # no layer box and no chooser: the row reads [grouping] [name]
    assert page.is_hidden(f'{C} select.axis-key-select[data-axis="color"]')
    assert page.locator(f'{C} button.axis-agg-btn[data-axis="color"]').count() == 0
    assert page.locator(f'{C} .axis-selector button', has_text="Choose groups").count() == 0


def test_a_setting_recorded_before_the_entry_opens_to_the_same_plot_and_saves_the_same(page, served):
    with open(FIXTURE) as fh:
        recorded = json.load(fh)["color"]
    base._open(page, served, {P: base._plot(color=json.loads(json.dumps(recorded))), GA: base._grouping()}, open_ids=(P, GA))
    base._wait_legend(page, base.TYPES)
    assert [t[0] for t in base._traces(page)] == base.TYPES
    assert [t[1] for t in base._traces(page)] == base._palette(page, 6)
    assert page.input_value(f'{C} select.axis-type-select[data-axis="color"]') == "grouping"
    held = base._colour_cfg(page)
    for field in ("type", "key", "column", "label"):
        assert held[field] == recorded[field], field
    assert held["history"]["layer"] == recorded["history"]["layer"], "the layer the row had is kept"


def test_leaving_to_layer_and_back_keeps_the_grouping_and_the_gene_plot_keeps_groupings_under_layer(page, served):
    base._open(page, served, {P: base._plot(color=base.by(GA)), GA: base._grouping(), GB: base._grouping(GB, "Grouping 2")}, open_ids=(P, GA, GB))
    base._wait_legend(page, base.TYPES)
    base._pick(page, "color", GB)
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "obs")
    until(page, "(id) => window.PanelManager.getPanel(id).getConfig().color.type === 'obs'", P)
    page.select_option(f'{C} select.axis-type-select[data-axis="color"]', "grouping")
    until(page, "([id, g]) => window.PanelManager.getPanel(id).getConfig().color.key === g", [P, GB])
    assert base._colour_cfg(page)["type"] == "cell-group"
    # a Gene Plot's rows are unchanged: groupings stay under layer
    shown = page.evaluate("""async () => { const { typeChoices } = await import('/static/js/panels/plot-utilities/panel-ui-update.js');
        const { setSections } = await import('/static/js/utils/axis-aggregate.js');
        return { types: typeChoices('genes', ['x'], false).map(c => c.value), sections: setSections('gene-plot', ['x']).map(s => s.heading) }; }""")
    assert "grouping" not in shown["types"] and "Cell groupings" in shown["sections"], shown
