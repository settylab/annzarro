"""The grouping's palette control in Settings, Colors (palette unification S5, design 6.2), in a real browser.

It is shown for every grouping (one factor too) and never disabled: it edits whatever colors the groups now. One factor: that
factor's palette, labeled Palette. Several factors, Own palette: the recipe's. Colored by factor k: factor k's, labeled
"Palette of <factor>". Moving through its list previews the palette on the groups with no step; Escape restores; a choice is one
undo step. Groups with colors saved by hand keep them, and a note under the control counts them with a Reset group colors link.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    import pytest
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_group_plots import by, _plot  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import CELL_TYPE, CONDITION, GA, _grouping  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401  (fixtures and helpers of the grouping harness)
    A, C, GROUP_NAMES, P, SETTINGS, SETTINGS_BUTTON, TWO, TYPES, UNS, _config, _grid, _open, _plot_colours, _rgb, _undo_size,
    _wait_plot, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

MENU = f"{SETTINGS} .az-palette-menu:has(select.cgrp-group-palette)"
BUTTON, LISTBOX = f"{MENU} .az-map-picker__button", f"{MENU} [role=listbox]"
PALETTE = "async ([id, n]) => (await import('/static/js/utils/palettes.js')).paletteColours(id, n)"


def _settings(page):
    page.click(SETTINGS_BUTTON)
    page.wait_for_selector(SETTINGS, state="visible")


def _label(page):
    return page.inner_text(f"{SETTINGS} .az-pop-field:has(select.cgrp-group-palette) .az-pop-field__label")


def _choose(page, value):
    """Open the list from the keyboard, walk to `value`, Enter."""
    page.focus(BUTTON)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(LISTBOX)
    values = page.evaluate("(l) => [...document.querySelectorAll(l + ' [role=option]')].map((o) => o.dataset.value)", LISTBOX)
    at = page.evaluate("() => document.activeElement.dataset.value")
    for _ in range(values.index(value) - values.index(at)):
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_selector(LISTBOX, state="detached")


def _plot_has(page, want):
    until(page, "([s, want]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && want.every((c) => gd.data.some((d) => d.marker && typeof d.marker.color === 'string' && d.marker.color.toLowerCase() === c)); }",
          [C, want])


def test_one_factor_shows_the_palette_and_a_choice_reaches_the_groups_in_one_undo_step(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CONDITION])}, (P, GA))
    until(page, "([s]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && gd.data.length >= 2; }", [C])
    _settings(page)
    assert page.is_visible(BUTTON) and not page.is_disabled(BUTTON), "shown for one factor, never disabled"
    assert _label(page) == "Palette"
    steps = _undo_size(page)
    _choose(page, "tol-muted")
    want = page.evaluate(PALETTE, ["tol-muted", 2])
    assert _config(page)["partitionings"][0]["colors"] == {"palette": "tol-muted"}, "the factor's own palette: the factor card edits the same field"
    assert "colors" not in {k: v for k, v in _config(page).items() if k != "partitionings"}
    _plot_has(page, want)
    assert _undo_size(page) == steps + 1
    assert sorted(_rgb(page, list(_grid(page).values()))) == sorted(_rgb(page, want))
    page.evaluate(f"() => window.PanelManager.getPanel('{GA}').undo()")
    until(page, f"() => !window.PanelManager.getPanel('{GA}').getConfig().partitionings[0].colors")


def test_several_factors_edit_the_recipe_palette_or_the_palette_of_the_factor_they_are_colored_by(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=TWO)}, (P, GA))
    _wait_plot(page, GROUP_NAMES)
    _settings(page)
    assert _label(page) == "Palette" and not page.is_disabled(BUTTON)
    _choose(page, "tol-bright")
    assert _config(page)["colors"] == {"palette": "tol-bright"}
    assert all("colors" not in p for p in _config(page)["partitionings"]), "Own palette: the recipe's, no factor's"
    assert len(set(_rgb(page, list(_grid(page).values())))) == len(GROUP_NAMES), "twelve groups, twelve colors, past the six of Tol bright"
    note = page.inner_text(f"{SETTINGS} .cgrp-palette-note")
    assert "Tol bright has 6 colors" in note and "7 to 12" in note, note
    page.select_option(f"{SETTINGS} select.cgrp-color-by", "1")
    until(page, f"() => document.querySelector(\"{SETTINGS} .az-pop-field:has(select.cgrp-group-palette) .az-pop-field__label\").textContent === 'Palette of condition'")
    assert not page.is_disabled(BUTTON), "never disabled: it edits the factor the groups are colored by"
    _choose(page, "tol-vibrant")
    colors = [p.get("colors") for p in _config(page)["partitionings"]]
    assert colors == [None, {"palette": "tol-vibrant"}], colors
    assert _config(page)["colors"]["palette"] == "tol-bright", "the recipe's palette stays"
    want = page.evaluate(PALETTE, ["tol-vibrant", 2])
    until(page, "([s, want]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && want.every((c) => gd.data.some((d) => d.marker && typeof d.marker.color === 'string' && d.marker.color.toLowerCase() === c)); }", [C, want])


def test_walking_the_list_previews_with_no_step_and_escape_restores(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}, (P, GA))
    _wait_plot(page, TYPES)
    before = _grid(page)
    steps = _undo_size(page)
    config = _config(page)
    _settings(page)
    page.focus(BUTTON)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(LISTBOX)
    values = page.evaluate("(l) => [...document.querySelectorAll(l + ' [role=option]')].map((o) => o.dataset.value)", LISTBOX)
    at = page.evaluate("() => document.activeElement.dataset.value")
    for _ in range(values.index("tol-muted") - values.index(at)):
        page.keyboard.press("ArrowDown")
    want = _rgb(page, page.evaluate(PALETTE, ["tol-muted", len(TYPES)]))
    until(page, "([want]) => [...document.querySelectorAll('.cgg-row .cgg-swatch')].map((e) => getComputedStyle(e).backgroundColor).filter((c) => want.includes(c)).length >= want.length", [want])
    assert _undo_size(page) == steps, "a preview is no step"
    assert _config(page)["partitionings"][0]["colors"] == {"palette": "tol-muted"}, "the groups show the previewed palette"
    page.keyboard.press("Escape")
    page.wait_for_selector(LISTBOX, state="detached")
    until(page, "([want]) => JSON.stringify([...document.querySelectorAll('.cgg-row .cgg-swatch')].map((e) => getComputedStyle(e).backgroundColor)) === JSON.stringify(want)",
          [_rgb(page, list(before.values()))])
    assert _config(page) == config, "Escape puts the recipe back"
    assert _undo_size(page) == steps
    assert page.input_value(f"{SETTINGS} select.cgrp-group-palette") == ""


def test_groups_with_saved_colors_keep_them_and_the_note_resets_them(page, served):
    cfg = _grouping(partitionings=[CELL_TYPE], groupOverrides=[{"name": "B cell", "color": "#fedcba", "key": ["c:B cell"]}])
    _open(page, served, {P: _plot(color=by(GA)), GA: cfg}, (P, GA))
    _wait_plot(page, TYPES)
    _settings(page)
    assert page.is_visible(f"{SETTINGS} .cgrp-group-colors-reset")
    assert page.inner_text(f"{SETTINGS} .cgrp-saved-note") == "1 group keeps its saved color."
    assert page.inner_text(f"{SETTINGS} .cgrp-group-colors-reset") == "Reset group colors (1)"
    _choose(page, "classic")
    assert _rgb(page, [_plot_colours(page)["B cell"]]) == _rgb(page, ["#fedcba"]), "a saved color wins over the palette"
    page.click(f"{SETTINGS} .cgrp-group-colors-reset")
    until(page, "([s]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && !gd.data.some((d) => d.marker && d.marker.color === '#fedcba'); }", [C])
    assert _config(page)["partitionings"][0]["colors"] == {"palette": "classic"}, "the palette stays"
    assert page.is_hidden(f"{SETTINGS} .cgrp-group-colors-reset")
