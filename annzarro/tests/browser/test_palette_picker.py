"""The palette menus show a strip of colors per palette (static/js/ui/palette-picker.js; design-next palette-unify-083 section 10).

Each of the four menus (Cell Plot and Gene Plot Palette, Count Plot Level palette, a factor's Palette, a grouping's Palette)
is a button and a list, with a hidden <select> as value holder. Every strip is blocks, one per color; the list marks what
it paints in data attributes: `data-colours` on a strip (lower-case hex, comma-separated), `data-count`, `data-checked`
(how many of the first colors are colorblind-checked, the underlined ones), and `data-value` on a row.

Checked here, in each menu: the list opens from the keyboard; the default's strip has its 13 colors and 4 generated ones after
them, the first 10 checked; the Tol sets are checked in every block; Classic has 20 and none checked; a strip is as long as
its palette; choosing with the keyboard repaints the plot and the button; Escape closes without a change. The Dataset
colors entry shows the colors the dataset stores, and Grouping colors the groups' colors.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    import pytest
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_group_plots import by, _plot, _traces  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import CELL_TYPE, CONDITION, GA, _grouping  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401  (fixtures and helpers of the grouping harness)
    A, CC, GROUP_NAMES, LEVELS, P, SETTINGS, SETTINGS_BUTTON, SC, TWO, TYPES, UNS, _config, _count_ready, _open, _open_levels,
    _plot_colours, _rgb, _wait_plot, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

DEFAULT = "async (n) => (await import('/static/js/utils/palettes.js')).paletteColours('default', n)"
ROWS = """(root) => Object.fromEntries([...document.querySelectorAll(root + ' [role=option]')].map((o) => {
    const strip = o.querySelector('.az-map-picker__option-strip');
    const run = strip.querySelector('.az-strip__run'), tail = strip.querySelector('.az-strip__tail');
    return [o.dataset.value, {name: o.querySelector('.az-map-picker__option-name').textContent,
        colours: strip.dataset.colours ? strip.dataset.colours.split(',') : [], checked: strip.dataset.checked,
        count: o.querySelector('.az-map-picker__direction').textContent, aria: o.getAttribute('aria-label'),
        tail: tail ? tail.dataset.colours.split(',') : [], width: run ? run.getBoundingClientRect().width : 0,
        underline: strip.querySelector('.az-strip__checked') ? strip.querySelector('.az-strip__checked').getBoundingClientRect().width : 0}];
  })) """


def _menu(scope, select):
    """(button selector, listbox selector) of the menu whose value holder is `select`, inside `scope`."""
    root = f"{scope} .az-palette-menu:has({select}) .az-map-picker"
    return f"{root} .az-map-picker__button", f"{root} [role=listbox]"


def _default(page, n):
    return [c.lower() for c in page.evaluate(DEFAULT, n)]


def _check_rows(page, rows, default_key="default"):
    """What every list says about the registered palettes (the same in all four menus)."""
    default = _default(page, 17)
    d = rows[default_key]
    assert d["colours"] == default[:13] and d["tail"] == default[13:17], d
    assert (d["checked"], d["count"]) == ("10", "13 +"), d
    assert d["aria"] == "Default colors, 13 colors, the first 10 colorblind-checked, then generated", d
    for key, n in (("tol-bright", 6), ("tol-vibrant", 6), ("tol-muted", 9)):
        r = rows[key]
        assert (len(r["colours"]), r["checked"], r["count"], r["tail"]) == (n, str(n), str(n), []), (key, r)
    c = rows["classic"]
    assert (len(c["colours"]), c["checked"], c["count"]) == (20, "0", "20"), c
    assert rows["tol-bright"]["width"] == 30 and rows["tol-muted"]["width"] == 45 and c["width"] == 100, "a strip is 5 px a color"
    assert rows["tol-muted"]["underline"] == rows["tol-muted"]["width"], "every Tol color is underlined"
    assert abs(d["underline"] - 10 * 5) <= 1, "the first 10 default colors are underlined"
    assert c["underline"] == 0


def _walk_to(page, listbox, value):
    """From the focused row, Arrow Down to the row with `value`."""
    values = page.evaluate("(l) => [...document.querySelectorAll(l + ' [role=option]')].map((o) => o.dataset.value)", listbox)
    at = page.evaluate("() => document.activeElement.dataset.value")
    for _ in range(values.index(value) - values.index(at)):
        page.keyboard.press("ArrowDown")
    assert page.evaluate("() => document.activeElement.dataset.value") == value


# ------------------------------------------------------------------ a factor's Palette (inline)

def test_the_factor_menu_strips_and_keyboard(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}, (P, GA))
    _wait_plot(page, TYPES)
    _open_levels(page)
    button, listbox = _menu(LEVELS, "select.cgrp-palette")
    page.focus(button)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(listbox)
    rows = page.evaluate(ROWS, listbox)
    _check_rows(page, rows)
    assert rows[""]["name"] == "Dataset colors" and rows[""]["colours"] == [c.lower() for c in UNS[:6]], rows[""]
    assert rows[""]["count"] == "6"
    # Escape closes with no change
    page.keyboard.press("Escape")
    page.wait_for_selector(listbox, state="detached")
    assert "colors" not in _config(page)["partitionings"][0]
    # Enter on Tol muted: stored, drawn, shown on the button
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(listbox)
    _walk_to(page, listbox, "tol-muted")
    page.keyboard.press("Enter")
    page.wait_for_selector(listbox, state="detached")
    assert _config(page)["partitionings"][0]["colors"] == {"palette": "tol-muted"}
    want = _default_of(page, "tol-muted", 6)
    until(page, "([s, want]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && want.every((c) => gd.data.some((d) => d.marker && typeof d.marker.color === 'string' && d.marker.color.toLowerCase() === c)); }",
          [f'.tile[data-tile-id="{P}"]', want])
    assert page.inner_text(f"{button} .az-map-picker__name") == "Tol muted"
    assert page.get_attribute(button, "aria-label").endswith("Tol muted, 9 colors, colorblind-checked")
    assert page.input_value(f"{LEVELS} select.cgrp-palette") == "tol-muted"


def _default_of(page, palette, n):
    return page.evaluate("async ([id, n]) => (await import('/static/js/utils/palettes.js')).paletteColours(id, n)", [palette, n])


# ------------------------------------------------------------------ the grouping's Palette (inline, in Settings)

def test_the_grouping_menu_strips(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=TWO)}, (P, GA))
    _wait_plot(page, GROUP_NAMES)
    page.click(SETTINGS_BUTTON)
    page.wait_for_selector(SETTINGS, state="visible")
    button, listbox = _menu(SETTINGS, "select.cgrp-group-palette")
    page.focus(button)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(listbox)
    rows = page.evaluate(ROWS, listbox)
    _check_rows(page, rows, default_key="")
    assert rows[""]["name"] == "Default colors" and rows[""]["colours"] == _default(page, 13), "no grouping colors entry here: the default first"
    page.keyboard.press("Escape")


# ------------------------------------------------------------------ the Count Plot's Level palette (inline)

def test_the_count_plot_menu_strips_and_keyboard(page, served):
    configs = {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE]),
               CC: {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CONDITION, "split": {"source": {"type": "cell-group", "key": GA}}}}
    _open(page, served, configs, (P, GA, CC))
    _count_ready(page, SC, "bar")
    page.click(f"{SC} .ccnt-color-btn")
    button, listbox = _menu("[data-popover='color']", "select.ccnt-color-palette")
    page.wait_for_selector(button)
    page.focus(button)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(listbox)
    rows = page.evaluate(ROWS, listbox)
    _check_rows(page, rows, default_key="")
    assert rows[""]["name"] == "Default colors"
    _walk_to(page, listbox, "tol-vibrant")
    page.keyboard.press("Enter")
    page.wait_for_selector(listbox, state="detached")
    _count_ready(page, SC, "bar")
    assert page.input_value("[data-popover='color'] select.ccnt-color-palette") == "tol-vibrant"
    assert page.inner_text(f"{button} .az-map-picker__name") == "Tol vibrant"


# ------------------------------------------------------------------ the Cell Plot's Palette (popover)

def test_the_cell_plot_menu_strips_grouping_colors_and_choice(page, served):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}, (P, GA))
    _wait_plot(page, TYPES)
    button = f"#category-palette-button-{P}"
    listbox = f'.az-popover[data-popover="palette-{P}"] [role=listbox]'
    until(page, "(b) => { const e = document.querySelector(b); return !!e && e.offsetParent !== null; }", button)
    page.focus(button)
    page.keyboard.press("Enter")
    page.wait_for_selector(listbox)
    rows = page.evaluate(ROWS, listbox)
    _check_rows(page, rows)
    drawn = [c for _, c, _ in _traces(page)]
    assert rows["uns"]["name"] == "Grouping colors"
    assert _rgb(page, rows["uns"]["colours"]) == _rgb(page, drawn[:len(TYPES)]), "the strip shows the colors of the groups, as drawn"
    assert rows["uns"]["count"] == str(len(TYPES))
    _walk_to(page, listbox, "tol-bright")
    page.keyboard.press("Enter")
    page.wait_for_selector(listbox, state="detached")
    want = _default_of(page, "tol-bright", 6)
    assert page.input_value(f"#category-palette-{P}") == "tol-bright"
    assert page.inner_text(f"{button} .az-map-picker__name") == "Tol bright"
    until(page, "([s, want]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && want.every((c) => gd.data.some((d) => d.marker && typeof d.marker.color === 'string' && d.marker.color.toLowerCase() === c)); }",
          [f'.tile[data-tile-id="{P}"]', want])
