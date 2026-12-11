"""The Cell Count Plot on the pop-over pattern (WP-6a): Levels, Binning and Color open in pop-overs that never change the
panel, Log axis, Ring and the density row are in the control grid, Save as grouping and Color are on the toolbar, and there
is no Show as table.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.popover_standard import values_menu  # noqa: E402
from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.ui_helpers import choose_palette  # noqa: E402
from annzarro.tests.ui_helpers import choose_map  # noqa: E402

served = cc.served
page = cc.page

CC, S, DATA = cc.CC, cc.S, cc.DATA
_count, _open, _drawn, _config = cc._count, cc._open, cc._drawn, cc._config


def obs(key, **extra):
    return {"source": {"type": "obs", "key": key}, **extra}

BOX = """(s) => { const q = (sel) => { const r = document.querySelector(s + ' ' + sel).getBoundingClientRect();
    return [r.left, r.top, r.width, r.height].map(Math.round); };
    return { plot: q('.ccnt-plot-area'), controls: q('.ccnt-controls'), tile: q('.ccnt-panel'),
             scroll: [document.querySelector(s + ' .tile-content').scrollTop, document.querySelector(s + ' .ccnt-controls').scrollTop] }; }"""

TOOLBAR = "(s) => [...document.querySelectorAll(s + ' .ccnt-toolbar > .btn')].filter(b => !b.hidden).map(b => b.textContent.trim())"


def _focus_is(page, selector):
    return page.evaluate("(sel) => document.activeElement === document.querySelector(sel)", selector)


@pytest.mark.parametrize("kind, config, button, popover", [
    ("levels", dict(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION), "[data-row='x'] .ccnt-choose", "levels"),
    ("binning", dict(mode="histogram", x=obs("depth")), "[data-row='x'] .ccnt-bins", "binning"),
])
def test_opening_levels_or_binning_leaves_the_panel_alone_and_escape_returns_focus(page, served, kind, config, button, popover):
    _open(page, served, {CC: _count(**config)})
    _drawn(page, config["mode"])
    before = page.evaluate(BOX, S)
    page.click(f"{S} {button}")
    page.wait_for_selector(f"[data-popover='{popover}']")
    assert page.evaluate(BOX, S) == before, "opening the editor moves nothing: not the plot box, not the scroll"
    assert page.is_visible(f"[data-popover='{popover}'] .az-popover-title")
    assert page.get_attribute(f"{S} {button}", "aria-expanded") == "true"
    # an edit applies live and the pop-over stays, over an unchanged panel
    if kind == "levels":
        page.click(f"[data-popover='levels'] .ccnt-level:first-child input[type=checkbox]")
        _drawn(page, "bar", "Array.isArray(c.x.unticked)")
    else:
        page.fill("[data-popover='binning'] .pbc-bins", "20")
        page.press("[data-popover='binning'] .pbc-bins", "Enter")
        _drawn(page, "histogram", "c.x.binning && c.x.binning.bins === 20")
    assert page.is_visible(f"[data-popover='{popover}']")
    assert page.evaluate(BOX, S) == before
    page.keyboard.press("Escape")
    page.wait_for_selector(f"[data-popover='{popover}']", state="detached")
    assert _focus_is(page, f"{S} {button}"), "Escape returns focus to the button"
    assert page.evaluate(BOX, S) == before


def test_log_axis_ring_and_the_density_row_are_in_the_control_grid_and_there_is_no_plot_options_box(page, served):
    _open(page, served, {CC: _count(mode="bar", x=cc.CELL_TYPE)})
    _drawn(page, "bar")
    assert page.is_visible(f"{S} .ccnt-row--labels .ccnt-log") and not page.is_visible(f"{S} .ccnt-ring")
    # no inline Plot Options box: its button (WP-5a) opens the shared pop-over in the body-level layer
    assert page.query_selector(f"{S} .ccnt-options") is None
    assert page.get_attribute(f"{S} .ccnt-toolbar .ccnt-options-btn", "aria-haspopup") == "dialog"
    page.click(f"{S} .ccnt-log")
    _drawn(page, "bar", "c.log === true")
    page.select_option(f"{S} .ccnt-mode", "pie")
    _drawn(page, "pie")
    assert page.is_visible(f"{S} .ccnt-row--labels .ccnt-ring") and not page.is_visible(f"{S} .ccnt-log")
    page.select_option(f"{S} .ccnt-mode", "density")
    page.evaluate(f"""() => window.PanelManager.getPanel('{CC}').updateConfig({{ x: {{ source: {{ type: 'obs', key: 'depth' }} }} }})""")
    _drawn(page, "density")
    assert page.is_visible(f"{S} .ccnt-row--density .ccnt-adjust")
    assert page.inner_text(f"{S} .ccnt-row--density .ctl-label") == "Smoothing"


def test_the_toolbar_is_save_as_grouping_color_then_undo_and_save_works_from_it(page, served):
    depth, score = obs("depth"), obs("score")
    _open(page, served, {CC: _count(mode="hist2d", x=depth, y=score)})
    _drawn(page, "hist2d")
    # design note section 4: [panel actions] [Values ▾] ... [Undo] [Plot Options]; Download CSV is in Plot Options ▸ Export (WP-5a);
    # 3D (WP-11) is a panel action beside Save as grouping
    assert page.evaluate(TOOLBAR, S) == ["Save as grouping", "3D", values_menu(page)[1], "Undo", "Plot Options"]
    assert page.query_selector(f"{S} .ccnt-table-btn") is None
    page.click(f"{S} .ccnt-toolbar .ccnt-save-btn")
    page.wait_for_selector(f"{S} .ccnt-save")
    assert page.inner_text(f"{S} .ccnt-save .ccnt-save__title") == "Save as grouping"


def test_color_shows_when_a_colour_scale_or_a_level_palette_applies_and_the_map_reaches_the_plot(page, served):
    _open(page, served, {CC: _count(mode="bar", x=cc.CELL_TYPE)})
    _drawn(page, "bar")
    assert values_menu(page)[1] not in page.evaluate(TOOLBAR, S), "a plain bar has nothing to colour"
    page.select_option(f"{S} .ccnt-mode", "hist2d")
    page.evaluate(f"""() => window.PanelManager.getPanel('{CC}').updateConfig({{ x: {{ source: {{ type: 'obs', key: 'depth' }} }}, y: {{ source: {{ type: 'obs', key: 'score' }} }} }})""")
    _drawn(page, "hist2d")
    assert values_menu(page)[1] in page.evaluate(TOOLBAR, S)
    before = page.evaluate(BOX, S)
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color']")
    assert page.evaluate(BOX, S) == before
    assert page.eval_on_selector("[data-popover='color'] .ccnt-color-map", "e => e.value") == "Viridis"
    choose_map(page, "[data-popover='color'] .ccnt-color-map", "Cividis")
    _drawn(page, "hist2d", "c.color && c.color.map === 'Cividis'")
    page.check("[data-popover='color'] .ccnt-color-reverse")
    page.fill("[data-popover='color'] .ccnt-color-min", "2")
    page.press("[data-popover='color'] .ccnt-color-min", "Enter")
    _drawn(page, "hist2d", "c.color.reverse === true && c.color.min === 2")
    trace = page.evaluate("(s) => { const t = document.querySelector(s + ' .ccnt-plot').data[0]; return { cs: t.colorscale, rev: t.reversescale, zmin: t.zmin }; }", S)
    assert trace["rev"] is True and trace["zmin"] == 2 and trace["cs"] != "Viridis", trace
    page.fill("[data-popover='color'] .ccnt-color-max", "x")
    page.press("[data-popover='color'] .ccnt-color-max", "Enter")
    assert page.inner_text("[data-popover='color'] .ccnt-color__problem") == "Enter a number, or leave it empty for automatic."
    assert "max" not in _config(page)["color"]
    page.click("[data-popover='color'] .ccnt-color-reset")
    _drawn(page, "hist2d", "c.color === undefined")
    page.keyboard.press("Escape")
    page.wait_for_selector("[data-popover='color']", state="detached")
    assert _focus_is(page, f"{S} .ccnt-color-btn")
    # a Color by makes it a level palette
    page.evaluate(f"""() => window.PanelManager.getPanel('{CC}').updateConfig({{ split: {{ source: {{ type: 'obs', key: 'condition' }} }} }})""")
    _drawn(page, "hist2d")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color'] .az-palette-menu:has(.ccnt-color-palette) .az-map-picker__button")
    assert not page.is_visible("[data-popover='color'] .az-map-picker-host:has(select.ccnt-color-map) .az-strip-picker__button"), "the map's section is hidden (kept in place), not removed"
    choose_palette(page, "[data-popover='color'] .ccnt-color-palette", "tab10")
    _drawn(page, "hist2d", "c.color && c.color.palette === 'tab10'")
    cols = page.evaluate("(s) => [...document.querySelector(s + ' .ccnt-plot').data].filter(t => t.type === 'scatter').map(t => t.marker.color)", S)
    assert cols[0] == "#1f77b4", cols


def test_screenshots_of_the_toolbar_and_each_popover(page, served):
    """Screenshots for a look, when ANNZARRO_WP6A_SHOTS names a folder (nothing is asserted beyond the pop-overs opening)."""
    folder = os.environ.get("ANNZARRO_WP6A_SHOTS")
    if not folder:
        pytest.skip("set ANNZARRO_WP6A_SHOTS to take the screenshots")
    shot = lambda name: page.screenshot(path=os.path.join(folder, f"{name}.png"))  # noqa: E731
    _open(page, served, {CC: _count(mode="hist2d", x=obs("depth"), y=obs("score"))})
    _drawn(page, "hist2d")
    page.locator(f"{S} .ccnt-controls").screenshot(path=os.path.join(folder, "toolbar.png"))
    for name, button, popover in [("binning", ".ccnt-bins", "binning"), ("color", ".ccnt-color-btn", "color")]:
        page.click(f"{S} {button}")
        page.wait_for_selector(f"[data-popover='{popover}']")
        shot(name)
        page.keyboard.press("Escape")
    _open(page, served, {CC: _count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    _drawn(page, "bar")
    page.click(f"{S} .ccnt-choose")
    page.wait_for_selector("[data-popover='levels']")
    shot("levels")


@pytest.mark.parametrize("name, config, button, popover", [
    ("count-levels", dict(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION), "[data-row='x'] .ccnt-choose", "levels"),
    ("count-bins", dict(mode="histogram", x=obs("depth")), "[data-row='x'] .ccnt-bins", "binning"),
    ("count-display", dict(mode="hist2d", x=obs("depth"), y=obs("score")), ".ccnt-toolbar .ccnt-color-btn", "color"),
])
def test_the_count_pop_overs_use_the_az_pop_body(page, served, name, config, button, popover):
    from annzarro.tests.browser.popover_standard import assert_body_standard, assert_placeholders_fit
    _open(page, served, {CC: _count(**config)})
    _drawn(page, config["mode"])
    page.click(f"{S} {button}")
    page.wait_for_selector(f"[data-popover='{popover}']")
    if popover == "binning":
        page.wait_for_selector("[data-popover='binning'] .pbc")
    assert_body_standard(page, f"[data-popover='{popover}']", sections=1 if popover != "color" else 2, help=False, shot=name)
    assert_placeholders_fit(page, f"[data-popover='{popover}']")


# ------------------------------------------------------------------ the Values pop-over is named and ordered as the Cell-Gene Plot's (A5 M7a)

# what both panels' Values pop-overs begin with, in this order (test_cell_gene_popover_parity.py asserts the same list)
COLOR_LEADING = ["Color map", "Color range"]
POPOVER_SECTIONS = """() => [...document.querySelectorAll("[data-popover='color'] details.az-pop-section")].filter((d) => !d.hidden)
    .map((d) => d.querySelector('summary').textContent.trim())"""


def test_the_values_pop_over_is_named_by_the_key_and_leads_with_color_map_then_color_range(page, served):
    depth, score = obs("depth"), obs("score")
    _open(page, served, {CC: _count(mode="hist2d", x=depth, y=score)})
    _drawn(page, "hist2d")
    name, button = values_menu(page)
    assert page.inner_text(f"{S} .ccnt-color-btn") == button
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color']")
    assert page.inner_text("[data-popover='color'] .az-popover-title") == name
    assert page.evaluate(POPOVER_SECTIONS)[:2] == COLOR_LEADING
    assert "Display" not in page.inner_text("[data-popover='color']") and "Display" not in page.inner_text(f"{S} .ccnt-toolbar")
    labels = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='color'] details:not([hidden]) .az-pop-field__label, [data-popover='color'] details:not([hidden]) .ccnt-opt\")].map((e) => e.textContent.trim())")
    assert labels[0] == "Map" and labels[1].startswith("Reverse"), labels


def test_a_level_palette_is_the_panels_own_section_after_the_two_leading_ones(page, served):
    depth, score = obs("depth"), obs("score")
    _open(page, served, {CC: _count(mode="density2d", x=depth, y=score, split=cc.CONDITION)})
    _drawn(page, "density2d")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color']")
    sections = page.evaluate(POPOVER_SECTIONS)
    assert sections[-1] == "Level palette" and "Cell points" not in sections and "Points" not in sections, sections


# ------------------------------------------------------------------ the Values body is built once and painted in place (A5 V0)

TAG_NODES = "window.__vnodes = (() => { const b = document.querySelector(\"[data-popover='color'] .az-pop-options\"); return [b, ...b.querySelectorAll('select, input, button, details')]; })()"
SAME_NODES = """() => { const b = document.querySelector("[data-popover='color'] .az-pop-options");
    const now = [b, ...b.querySelectorAll('select, input, button, details')];
    return now.length === window.__vnodes.length && now.every((n, i) => n === window.__vnodes[i]); }"""


def test_a_commit_and_a_redraw_leave_every_control_of_the_values_body_in_place_with_focus_where_it_was(page, served):
    depth, score = obs("depth"), obs("score")
    _open(page, served, {CC: _count(mode="hist2d", x=depth, y=score)})
    _drawn(page, "hist2d")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color']")
    page.evaluate(TAG_NODES)
    page.focus("[data-popover='color'] .ccnt-color-max")
    choose_map(page, "[data-popover='color'] .ccnt-color-map", "Cividis")
    _drawn(page, "hist2d", "c.color && c.color.map === 'Cividis'")
    page.check("[data-popover='color'] .ccnt-color-reverse")
    _drawn(page, "hist2d", "c.color.reverse === true")
    page.fill("[data-popover='color'] .ccnt-color-min", "2")
    page.press("[data-popover='color'] .ccnt-color-min", "Enter")
    _drawn(page, "hist2d", "c.color.min === 2")
    assert page.evaluate(SAME_NODES), "no control was replaced by a commit or the draw after it"
    # the plot is drawn again (a redraw with nothing changed in the config) and the nodes are still the same
    page.evaluate(f"() => window.PanelManager.getPanel('{CC}').updateConfig({{ title: 'Count renamed' }})")
    assert page.evaluate(SAME_NODES)
    assert _focus_is(page, "[data-popover='color'] .ccnt-color-min"), "focus stays where the user left it"
    assert page.input_value("[data-popover='color'] .ccnt-color-min") == "2"


def test_a_mode_that_changes_what_applies_hides_sections_and_does_not_remove_the_ones_it_keeps(page, served):
    depth, score = obs("depth"), obs("score")
    _open(page, served, {CC: _count(mode="hist2d", x=depth, y=score)})
    _drawn(page, "hist2d")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector("[data-popover='color']")
    page.evaluate("() => { window.__reverse = document.querySelector(\"[data-popover='color'] .ccnt-color-reverse\"); }")
    page.evaluate(f"() => window.PanelManager.getPanel('{CC}').updateConfig({{ mode: 'density2d', x: {{ source: {{ type: 'obs', key: 'depth' }} }}, y: {{ source: {{ type: 'obs', key: 'score' }} }}, split: {{ source: {{ type: 'obs', key: 'condition' }} }} }})")
    _drawn(page, "density2d")
    assert page.evaluate("() => window.__reverse === document.querySelector(\"[data-popover='color'] .ccnt-color-reverse\")")
    titles = page.evaluate("() => [...document.querySelectorAll(\"[data-popover='color'] details.az-pop-section\")].filter((d) => !d.hidden).map((d) => d.querySelector('summary').textContent.trim())")
    assert titles == ["Density range", "Level palette"], titles   # a Color by: no map, a density range and the palette
    assert not page.is_visible("[data-popover='color'] .ccnt-color-reverse"), "kept, and hidden"
    assert page.locator("[data-popover='color'] .ccnt-color-center").count() == 0, "a density's range has no Center"


def _undo_count(page):
    return page.evaluate(f"() => window.PanelManager.getPanel('{CC}')._debugState().undo")


def _zmax(page):
    return page.evaluate("(s) => document.querySelector(s + ' .ccnt-plot').data[0].zmax", S)


def test_a_transaction_previews_without_a_step_and_commits_one_and_cancel_and_outside_changes_go_back(page, served):
    depth, score = obs("depth"), obs("score")
    _open(page, served, {CC: _count(mode="hist2d", x=depth, y=score)})
    _drawn(page, "hist2d")
    steps = _undo_count(page)
    page.evaluate(f"""() => {{ const p = window.PanelManager.getPanel('{CC}'); window.__tx = p.transaction('color maximum');
        window.__tx.preview({{ ...p.getConfig(), color: {{ max: 7 }} }}); }}""")
    _drawn(page, "hist2d", "c.color && c.color.max === 7")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data[0].zmax === 7", S)
    assert _undo_count(page) == steps, "a preview is no step"
    page.evaluate("() => window.__tx.preview({ ...window.PanelManager.getPanel('%s').getConfig(), color: { max: 9 } })" % CC)
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data[0].zmax === 9", S)
    assert page.evaluate("() => window.__tx.commit()") is True
    assert _undo_count(page) == steps + 1, "one step for the whole gesture"
    assert _config(page)["color"]["max"] == 9
    page.click(f"{S} .ccnt-undo")
    _drawn(page, "hist2d", "c.color === undefined")
    assert _undo_count(page) == steps
    # cancel: back to what it was, no step
    page.evaluate(f"""() => {{ const p = window.PanelManager.getPanel('{CC}'); window.__tx = p.transaction('x');
        window.__tx.preview({{ ...p.getConfig(), color: {{ max: 4 }} }}); }}""")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data[0].zmax === 4", S)
    page.evaluate("() => window.__tx.cancel()")
    _drawn(page, "hist2d", "c.color === undefined")
    assert _undo_count(page) == steps
    # a change from outside (a link, Back, another panel) cancels the open one
    page.evaluate(f"""() => {{ const p = window.PanelManager.getPanel('{CC}'); window.__tx = p.transaction('y');
        window.__tx.preview({{ ...p.getConfig(), color: {{ max: 3 }} }}); }}""")
    until(page, "(s) => document.querySelector(s + ' .ccnt-plot').data[0].zmax === 3", S)
    page.evaluate(f"() => window.PanelManager.getPanel('{CC}').updateConfig({{ title: 'Renamed' }})")
    _drawn(page, "hist2d", "c.color === undefined")
    assert page.evaluate("() => window.__tx.commit()") is False and _undo_count(page) == steps
