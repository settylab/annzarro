"""The palette menus show a strip of colors per palette (static/js/ui/palette-picker.js; design-next palette-unify-083 section 10).

Each of the four menus (Cell Plot and Gene Plot Palette, Count Plot Level palette, a factor's Palette, a grouping's Palette)
is a button and a list, with a hidden <select> as value holder. Every strip is blocks, one per color; the list marks what
it paints in data attributes: `data-colours` on a strip (lower-case hex, comma-separated), `data-count`, `data-checked`
(how many of the first colors are colorblind-checked, the underlined ones), and `data-value` on a row.

Checked here, in each menu: the list opens from the keyboard; the default's strip has the first 20 of its 64 colors and none generated after
them, all 20 checked; the Tol sets are checked in every block; Classic has 20 and none checked; a strip is as long as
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
from annzarro.tests.browser.test_cell_grouping_panel import CELL_TYPE, CONDITION, GA, _grouping, _url  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401  (fixtures and helpers of the grouping harness)
    A, CC, GROUP_NAMES, LEVELS, P, SETTINGS, SETTINGS_BUTTON, SC, TWO, TYPES, UNS, _config, _count_ready, _open, _open_levels,
    _plot_colours, _rgb, _wait_plot, page, served)
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def _open_count(page, served, configs):
    page.goto(_url(served, list(configs), configs))
    _count_ready(page, SC, "bar")

DEFAULT = "async (n) => (await import('/static/js/utils/palettes.js')).paletteColours('default', n)"
ROWS = """(root) => Object.fromEntries([...document.querySelectorAll(root + ' [role=option]')].map((o) => {
    const strip = o.querySelector('.az-map-picker__option-strip');
    const run = strip.querySelector('.az-strip__run'), tail = strip.querySelector('.az-strip__tail');
    return [o.dataset.value, {name: o.querySelector('.az-map-picker__option-name').textContent,
        colours: strip.dataset.colours ? strip.dataset.colours.split(',') : [], stops: strip.dataset.stops ? strip.dataset.stops.split('|') : [],
        gradient: getComputedStyle(strip).backgroundImage !== 'none', checked: strip.dataset.checked,
        count: o.querySelector('.az-map-picker__direction').textContent, aria: o.getAttribute('aria-label'),
        tail: tail ? tail.dataset.colours.split(',') : [], width: run ? run.getBoundingClientRect().width : 0,
        underline: strip.querySelector('.az-strip__checked') ? strip.querySelector('.az-strip__checked').getBoundingClientRect().width : 0}];
  })) """


def _menu(scope, select):
    """(button selector, listbox selector) of the menu whose value holder is `select`, inside `scope`."""
    root = f"{scope} .az-palette-menu:has({select}) .az-map-picker"
    return f"{root} .az-map-picker__button", f"{root} [role=listbox]"


def _rgb_of(page, css):
    return page.evaluate("(c) => { const e = document.createElement('i'); e.style.color = c; document.body.append(e); const v = getComputedStyle(e).color.match(/\\d+/g).map(Number); e.remove(); return v; }", css)


def _default(page, n):
    return [c.lower() for c in page.evaluate(DEFAULT, n)]


def _check_rows(page, rows, default_key="default"):
    """What every list says about the registered palettes (the same in all four menus)."""
    default = _default(page, 20)
    bare = [k for k, r in rows.items() if not r["colours"] and not r["stops"]]
    assert not bare, ("an entry with no strip: neither blocks nor the stops of a gradient", bare[:10], len(bare))
    assert all(r["gradient"] or r["colours"] for r in rows.values()), "and every sampled entry paints its gradient"
    d = rows[default_key]
    assert d["colours"] == default and d["tail"] == [], "20 of its 64 colors, and none generated"
    assert (d["checked"], d["count"]) == ("20", "64"), d
    assert d["aria"] == "Default colors, 64 colors, the first 24 colorblind-checked", d
    for key, n in (("tol-bright", 6), ("tol-vibrant", 6), ("tol-muted", 9)):
        r = rows[key]
        assert (len(r["colours"]), r["checked"], r["count"], r["tail"]) == (n, str(n), str(n), []), (key, r)
    c = rows["classic"]
    assert (len(c["colours"]), c["checked"], c["count"]) == (20, "0", "20"), c
    assert rows["tol-bright"]["width"] == 30 and rows["tol-muted"]["width"] == 45 and c["width"] == 100, "a strip is 5 px a color"
    assert rows["tol-muted"]["underline"] == rows["tol-muted"]["width"], "every Tol color is underlined"
    assert 0 < d["width"] < 100 and abs(d["underline"] - d["width"]) <= 1, "all 20 shown are underlined; +44 beside them takes some of the column"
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
    assert rows[""]["name"] == "Default colors" and rows[""]["colours"] == _default(page, 20), "no grouping colors entry here: the default first"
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
    _check_rows(page, rows)
    assert rows[""]["name"] == "Grouping colors" and len(rows[""]["colours"]) == len(TYPES), "the split is a grouping: its colors first"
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
    # the color maps are a folded group: closed, none of its rows is in the list; opened with the keyboard they all have a strip
    assert not any(k == "viridis" or k.startswith("chroma:") for k in rows), "folded: its rows are not in the list"
    fold = f"{listbox} [data-az-toggle]"
    assert page.get_attribute(fold, "aria-expanded") == "false" and page.inner_text(fold).startswith("\u25b8 From a color map (")
    page.evaluate("(f) => document.querySelector(f).focus()", fold)
    page.keyboard.press("Enter")
    until(page, "(f) => document.querySelector(f).getAttribute('aria-expanded') === 'true'", fold)
    assert page.evaluate("(f) => document.activeElement === document.querySelector(f)", fold), "the heading keeps the focus"
    rows = page.evaluate(ROWS, listbox)
    _check_rows(page, rows)
    sampled = [k for k, r in rows.items() if r["stops"]]
    # the Chroma.js duplicates of ColorBrewer's names are not listed (LIST_CHROMA_PALETTES off, operator 2026-12-03); a stored one still shows (below)
    assert not any(k.startswith("chroma:") for k in rows), "no chroma: row is listed"
    assert "viridis" in sampled and "hue" in sampled, "continuous and hue entries are drawn from their sampled colors"
    assert all(len(rows[k]["stops"]) == 17 for k in sampled), [(k, len(rows[k]["stops"])) for k in sampled if len(rows[k]["stops"]) != 17][:8]
    first, last = (_rgb_of(page, rows["viridis"]["stops"][i]) for i in (0, -1))
    assert first[0] < 100 and first[2] > 60 and last[0] > 230 and last[1] > 220 and last[2] < 100, ("viridis runs from dark purple to yellow", first, last)
    assert rows["uns"]["name"] == "Grouping colors"
    assert _rgb(page, rows["uns"]["colours"]) == _rgb(page, drawn[:len(TYPES)]), "the strip shows the colors of the groups, as drawn"
    assert rows["uns"]["count"] == str(len(TYPES))
    page.evaluate("(l) => document.querySelector(l + ' [role=option][data-value=\"tol-bright\"]').focus()", listbox)
    page.keyboard.press("Enter")
    page.wait_for_selector(listbox, state="detached")
    want = _default_of(page, "tol-bright", 6)
    assert page.input_value(f"#category-palette-{P}") == "tol-bright"
    assert page.inner_text(f"{button} .az-map-picker__name") == "Tol bright"
    until(page, "([s, want]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return !!gd && want.every((c) => gd.data.some((d) => d.marker && typeof d.marker.color === 'string' && d.marker.color.toLowerCase() === c)); }",
          [f'.tile[data-tile-id="{P}"]', want])


# ------------------------------------------------------------------ the default, however it is stored (operator bug, 0.8.3)
#
# A menu whose first entry is Default colors lists no separate 'default' entry. A palette stored as 'default' (a Cell or Gene
# Plot's categoryPalette, a Count Plot's level palette, a factor's or a grouping's palette: what 0.8.3 writes when the default
# is chosen explicitly, and what a link from a menu that had it holds) used to be appended as an extra last entry named
# "default" and selected there. It selects the top entry and adds none, whichever way the default is stored.

SNAPSHOT = """([select, button]) => {
  const s = document.querySelector(select);
  return {options: [...s.options].map((o) => o.value), value: s.value,
          button: document.querySelector(button + ' .az-map-picker__name').textContent};
}"""
ROW_NAMES = """(listbox) => [...document.querySelectorAll(listbox + ' [role=option]')]
    .map((o) => [o.querySelector('.az-map-picker__option-name').textContent, o.getAttribute('aria-selected')])"""
OBS_CONDITION = {"type": "obs", "key": "condition", "column": ""}       # the dataset stores no colors for it: the first entry is Default colors


def _assert_default_on_top(page, select, button, listbox, baseline):
    """The menu with the default stored lists what the one with nothing stored lists, and shows the top entry."""
    now = page.evaluate(SNAPSHOT, [select, button])
    assert now["options"] == baseline["options"], ("an entry was added", now["options"], baseline["options"])
    assert now["value"] == baseline["value"] and now["button"] == baseline["button"] == "Default colors", (now, baseline)
    page.focus(button)
    page.keyboard.press("Enter" if button.startswith("#category-palette-button") else "ArrowDown")      # a popover opens on Enter, an inline list on Arrow Down
    page.wait_for_selector(listbox)
    rows = page.evaluate(ROW_NAMES, listbox)
    assert rows[0] == ["Default colors", "true"], rows
    assert all(name != "default" and sel != "true" for name, sel in rows[1:]), rows
    # the rows of a folded group (closed) are in the select and not in the list: its heading says how many
    folded = page.evaluate("(l) => [...document.querySelectorAll(l + ' [data-az-toggle]')].filter((h) => h.getAttribute('aria-expanded') === 'false')"
                           ".reduce((n, h) => n + Number(h.textContent.match(/\\((\\d+)\\)/)[1]), 0)", listbox)
    assert len(rows) == len(baseline["options"]) - folded, (len(rows), folded, baseline["options"])
    page.keyboard.press("Escape")


def test_the_cell_plot_menu_with_the_default_stored_shows_the_top_entry_and_adds_none(page, served):
    button, select, listbox = f"#category-palette-button-{P}", f"#category-palette-{P}", f'.az-popover[data-popover="palette-{P}"] [role=listbox]'
    seen = []
    for stored in ("uns", "default"):
        configs = {P: _plot(color=OBS_CONDITION, categoryPalette=stored)}
        page.goto(_url(served, [P], configs))
        page.wait_for_selector(button)
        seen.append(page.evaluate(SNAPSHOT, [select, button]))
    assert seen[0]["options"][0] == "uns" and seen[0]["button"] == "Default colors", seen[0]
    _assert_default_on_top(page, select, button, listbox, seen[0])


def test_the_factor_menu_with_the_default_stored_shows_the_top_entry_and_adds_none(page, served):
    button, select = f"{LEVELS} .az-palette-menu:has(select.cgrp-palette) .az-map-picker__button", f"{LEVELS} select.cgrp-palette"
    listbox = f"{LEVELS} .az-palette-menu:has(select.cgrp-palette) [role=listbox]"
    seen = []
    for colors in ({}, {"colors": {"palette": "default"}}):
        _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[{**CONDITION, **colors}])}, (P, GA))
        _open_levels(page)
        seen.append(page.evaluate(SNAPSHOT, [select, button]))
    assert seen[0]["button"] == "Default colors", seen[0]
    _assert_default_on_top(page, select, button, listbox, seen[0])


def test_the_grouping_menu_with_the_default_stored_shows_the_top_entry_and_adds_none(page, served):
    button, select = f"{SETTINGS} .az-palette-menu:has(select.cgrp-group-palette) .az-map-picker__button", f"{SETTINGS} select.cgrp-group-palette"
    listbox = f"{SETTINGS} .az-palette-menu:has(select.cgrp-group-palette) [role=listbox]"
    seen = []
    for colors in ({}, {"colors": {"palette": "default"}}):
        _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=TWO, **colors)}, (P, GA))
        page.click(SETTINGS_BUTTON)
        page.wait_for_selector(SETTINGS, state="visible")
        seen.append(page.evaluate(SNAPSHOT, [select, button]))
    assert seen[0]["button"] == "Default colors", seen[0]
    _assert_default_on_top(page, select, button, listbox, seen[0])


def test_the_count_plot_menu_with_the_default_stored_shows_the_top_entry_and_adds_none(page, served):
    button, select = "[data-popover='color'] .az-palette-menu:has(select.ccnt-color-palette) .az-map-picker__button", "[data-popover='color'] select.ccnt-color-palette"
    listbox = "[data-popover='color'] .az-palette-menu:has(select.ccnt-color-palette) [role=listbox]"
    seen = []
    for color in ({}, {"color": {"palette": "default"}}):
        configs = {CC: {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CELL_TYPE, "split": CONDITION, **color}}
        _open_count(page, served, configs)
        page.click(f"{SC} .ccnt-color-btn")
        page.wait_for_selector(button)
        seen.append(page.evaluate(SNAPSHOT, [select, button]))
    assert seen[0]["button"] == "Default colors", seen[0]
    _assert_default_on_top(page, select, button, listbox, seen[0])


# ------------------------------------------------------------------ the short list (U3)

def _cell_plot_with(page, served, palette):
    # A link opened over another in the same tab changes only the fragment: the app answers a hashchange with a reload, which comes
    # after goto has returned, so the old page (and its old palette button) is what a read right away finds. Starting from a blank page
    # makes every link a document load that goto waits for.
    page.goto("about:blank")
    page.goto(_url(served, [P, GA], {P: _plot(color=by(GA), categoryPalette=palette), GA: _grouping(partitionings=[CELL_TYPE])}))
    _wait_plot(page, TYPES)
    button = f"#category-palette-button-{P}"
    listbox = f'.az-popover[data-popover="palette-{P}"] [role=listbox]'
    page.wait_for_selector(button)
    return button, listbox


def test_the_default_list_is_short_and_the_folded_group_opens_from_the_keyboard(page, served):
    button, listbox = _cell_plot_with(page, served, "uns")
    page.focus(button)
    page.keyboard.press("Enter")
    page.wait_for_selector(listbox)
    shown = page.evaluate("(l) => document.querySelectorAll(l + ' [role=option], ' + l + ' [data-az-toggle]').length", listbox)
    assert shown <= 35, shown
    # arrow keys walk the open rows and stop on the heading; Enter opens the group
    page.evaluate("(l) => document.querySelector(l + ' [role=option]:last-of-type').focus()", listbox)
    page.evaluate("(l) => { const rows = [...document.querySelectorAll(l + ' [role=option], ' + l + ' [data-az-toggle]')]; const last = rows.filter((r) => r.dataset.value !== undefined).pop(); last.focus(); }", listbox)
    page.keyboard.press("ArrowDown")
    assert page.evaluate("() => document.activeElement.dataset.azToggle") == "From a color map"
    page.keyboard.press("Space")
    until(page, "(l) => document.querySelectorAll(l + ' [role=option]').length > 100", listbox)
    page.keyboard.press("Escape")


def test_an_old_link_with_a_map_or_chroma_palette_draws_and_shows_its_choice(page, served):
    for palette, shows in (("viridis", "viridis"), ("chroma:Spectral", "chroma:Spectral")):
        button, listbox = _cell_plot_with(page, served, palette)
        assert page.inner_text(f"{button} .az-map-picker__name") == shows, "the button shows the stored palette, not an unknown id"
        assert page.evaluate("(b) => document.querySelector(b + ' .az-strip-picker__strip').dataset.stops.split('|').length", button) == 17, "with its strip"
        page.focus(button)
        page.keyboard.press("Enter")
        page.wait_for_selector(listbox)
        assert page.input_value(f"#category-palette-{P}") == palette
        # the group that holds the current choice is open from the start (a link to chroma: lists it, or shows it as the current choice)
        selected = page.evaluate("(l) => document.querySelector(l + ' [role=option][aria-selected=true]').dataset.value", listbox)
        assert selected == palette
        page.keyboard.press("Escape")
        page.wait_for_selector(listbox, state="detached")
