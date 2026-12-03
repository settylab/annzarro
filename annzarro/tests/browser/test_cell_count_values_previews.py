"""The Cell Count Plot's Values pop-over previews what the plot draws (A5 V1, values-popover-sliders-082 section 3), in a real browser.

1.  The strip under Map is the gradient of the colour scale the drawn trace resolved, for every map and both directions, in both themes.
2.  A diverging measure with no stored map: Map says RdBu, Reverse is checked, the strip is RdBu reversed, and the note says it is automatic;
    choosing another map keeps the direction shown, and Reverse unchecked draws the map as it runs.
3.  Reverse's label says the direction a sequential map is drawn in.
4.  The chips beside Level palette are the colors of the legend's entries, "+N" past 12, and the select is described by how many are shown.
5.  No off-screen plot is drawn for a strip (the stops are read synchronously).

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
from annzarro.tests.ui_helpers import choose_palette  # noqa: E402
from annzarro.tests.ui_helpers import choose_map  # noqa: E402

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
_count, _open, _drawn = cc._count, cc._open, cc._drawn

POP = "[data-popover='color']"
STRIP = f"{POP} .az-map-picker-host:has(select.ccnt-color-map) .az-strip-picker__strip"


def obs(key):
    return {"source": {"type": "obs", "key": key}}


# does the strip's background equal scaleGradient of the stops the drawn trace resolved? (the browser normalises both sides)
STRIP_IS_TRUE = """async ([s, strip, reversedExpected]) => {
    const { scaleStops, scaleGradient } = await import('/static/js/utils/color-scales.js');
    const t = document.querySelector(s + ' .ccnt-plot').data.find((d) => d.type === 'heatmap' && d.colorscale);
    const stops = Array.isArray(t.colorscale) ? t.colorscale : scaleStops(t.colorscale);
    const probe = document.createElement('div');
    probe.style.backgroundImage = scaleGradient(stops, t.reversescale === true);
    const el = document.querySelector(strip);
    return { same: probe.style.backgroundImage === el.style.backgroundImage && el.style.backgroundImage !== '', reversed: t.reversescale === true,
             map: typeof t.colorscale === 'string' ? t.colorscale : 'stops' };
}"""


def _open_hist2d(page, served, **extra):
    _open(page, served, {CC: _count(mode="hist2d", x=obs("depth"), y=obs("score"), **extra)})
    _drawn(page, "hist2d")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector(POP)


def _maps(page):
    return page.evaluate("async () => (await import('/static/js/config.js')).Config.DEFAULTS.COLOR_SCALES")


def test_the_strip_is_the_drawn_color_scale_for_every_map_both_directions_in_both_themes(page, served):
    _open_hist2d(page, served)
    maps = _maps(page)
    assert len(maps) >= 20
    for theme in ("light", "dark"):
        page.evaluate("(t) => { document.documentElement.setAttribute('data-theme', t); document.documentElement.setAttribute('data-bs-theme', t); }", theme)
        for name in maps:
            for reverse in (False, True):
                color = {"map": name, **({"reverse": True} if reverse else {})}
                page.evaluate(f"() => window.PanelManager.getPanel('{CC}').updateConfig({{ color: {color!r} }})".replace("True", "true"))
                _drawn(page, "hist2d", f"c.color && c.color.map === '{name}' && (c.color.reverse === true) === {str(reverse).lower()}")
                got = page.evaluate(STRIP_IS_TRUE, [S, STRIP, reverse])
                assert got["same"], (theme, name, reverse, got)
                assert got["reversed"] is reverse and got["map"] in (name, "stops")


def test_a_diverging_measure_shows_rdbu_reversed_until_a_map_is_chosen_and_the_direction_stays(page, served):
    _open(page, served, {CC: _count(mode="heatmap", x=cc.CELL_TYPE, y=cc.CONDITION, value={"kind": "measure"},
                                    measure={"stat": "zscore", "source": {"type": "obs", "key": "score"}})})
    _drawn(page, "heatmap")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector(POP)
    assert page.input_value(f"{POP} .ccnt-color-map") == "RdBu"
    assert page.is_checked(f"{POP} .ccnt-color-reverse"), "Reverse is the direction drawn"
    assert page.is_visible(f"{POP} .ccnt-color-auto") and "Automatic for a diverging value." in page.inner_text(f"{POP} .ccnt-color-auto")
    assert page.evaluate(STRIP_IS_TRUE, [S, STRIP, True])["same"]
    # choosing a map keeps the direction shown
    choose_map(page, f"{POP} .ccnt-color-map", "Cividis")
    _drawn(page, "heatmap", "c.color && c.color.map === 'Cividis'")
    assert page.is_checked(f"{POP} .ccnt-color-reverse") and not page.is_visible(f"{POP} .ccnt-color-auto")
    assert page.evaluate(STRIP_IS_TRUE, [S, STRIP, True]) == {"same": True, "reversed": True, "map": "stops"} or page.evaluate(STRIP_IS_TRUE, [S, STRIP, True])["same"]
    # Reverse unchecked: the map as it runs, and the strip follows
    page.uncheck(f"{POP} .ccnt-color-reverse")
    _drawn(page, "heatmap", "!(c.color && c.color.reverse)")
    got = page.evaluate(STRIP_IS_TRUE, [S, STRIP, False])
    assert got["same"] and got["reversed"] is False


def test_reverse_says_the_direction_a_sequential_map_is_drawn_in(page, served):
    _open_hist2d(page, served)
    label = f"{POP} label:has(.ccnt-color-reverse)"
    assert page.inner_text(label).strip() == "Reverse (now dark → light)"
    page.check(f"{POP} .ccnt-color-reverse")
    until(page, "(s) => document.querySelector(s).textContent.includes('light → dark')", label)
    choose_map(page, f"{POP} .ccnt-color-map", "RdBu")
    until(page, "(s) => document.querySelector(s).textContent.trim() === 'Reverse'", label)


def test_the_strip_is_read_without_an_off_screen_plot(page, served):
    _open_hist2d(page, served)
    page.evaluate("() => { window.__plotlyCalls = 0; const orig = window.Plotly.newPlot; window.Plotly.newPlot = function () { window.__plotlyCalls++; return orig.apply(this, arguments); }; }")
    for name in ("Hot", "Cividis", "Electric"):
        choose_map(page, f"{POP} .ccnt-color-map", name)
        _drawn(page, "hist2d", f"c.color && c.color.map === '{name}'")
        assert page.evaluate(STRIP_IS_TRUE, [S, STRIP, False])["same"]
    # the plot itself draws with react; no throwaway plot is made for a strip, nor is one left in the page
    assert page.evaluate("() => window.__plotlyCalls") == 0
    assert page.evaluate("() => document.querySelectorAll('body > div.js-plotly-plot').length") == 0


CHIPS = f"{POP} .az-pop-chips"
LEGEND = """(s) => { const gd = document.querySelector(s + ' .ccnt-plot');
    const out = [...gd.data].filter((t) => t.name && t.showlegend !== false
        && ((t.marker && typeof t.marker.color === 'string') || (t.line && typeof t.line.color === 'string')))
        .map((t) => (t.marker && typeof t.marker.color === 'string') ? t.marker.color : t.line.color);
    // the legend's entries in the order it reads (an upside-down stack has its traces in reverse of its legend)
    return gd.layout.legend && gd.layout.legend.traceorder === 'reversed' ? out.reverse() : out; }"""
CHIP_COLOURS = """(sel) => { const probe = document.createElement('span'); document.body.append(probe);
    const out = [...document.querySelectorAll(sel + ' .az-pop-chip')].map((c) => getComputedStyle(c).backgroundColor);
    probe.remove(); return out; }"""
NORMALISE = """([list]) => list.map((c) => { const p = document.createElement('span'); p.style.background = c; document.body.append(p);
    const v = getComputedStyle(p).backgroundColor; p.remove(); return v; })"""


def test_the_chips_are_the_colors_the_legend_drew_and_the_select_says_how_many(page, served):
    _open(page, served, {CC: _count(mode="bar", x=cc.CELL_TYPE, split=cc.CONDITION)})
    _drawn(page, "bar")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector(f"{POP} .az-palette-menu:has(.ccnt-color-palette) .az-map-picker__button")
    want = page.evaluate(NORMALISE, [page.evaluate(LEGEND, S)])
    assert len(want) == 2
    got = page.evaluate(CHIP_COLOURS, POP)
    assert got == want, (got, want)
    said = page.evaluate("() => { const id = document.querySelector(\"[data-popover='color'] .ccnt-color-palette\").getAttribute('aria-describedby'); return document.getElementById(id).textContent; }")
    assert said == "2 of 2 level colors shown."
    # a new palette is drawn, and the chips follow it
    choose_palette(page, f"{POP} .ccnt-color-palette", "tab10")
    _drawn(page, "bar", "c.color && c.color.palette === 'tab10'")
    until(page, "([sel, want]) => JSON.stringify([...document.querySelectorAll(sel + ' .az-pop-chip')].map((c) => getComputedStyle(c).backgroundColor)) === JSON.stringify(want)",
          [POP, page.evaluate(NORMALISE, [page.evaluate(LEGEND, S)])])
    assert page.evaluate(CHIP_COLOURS, POP)[0] == "rgb(31, 119, 180)"


def test_over_twelve_levels_the_chips_stop_at_twelve_and_say_how_many_more(page, served):
    _open(page, served, {CC: _count(mode="bar", x=cc.CELL_TYPE, split=obs("sample"))})
    _drawn(page, "bar")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector(f"{POP} .az-palette-menu:has(.ccnt-color-palette) .az-map-picker__button")
    total = len(page.evaluate(LEGEND, S))
    assert total > 12
    assert page.locator(f"{CHIPS} .az-pop-chip").count() == 12
    assert page.inner_text(f"{CHIPS} .az-pop-chips__more").strip() == f"+{total - 12}"
    said = page.evaluate("() => { const id = document.querySelector(\"[data-popover='color'] .ccnt-color-palette\").getAttribute('aria-describedby'); return document.getElementById(id).textContent; }")
    assert said == f"12 of {total} level colors shown."


# ------------------------------------------------------------------ the Map menu is the picker (U4)

MAP_BUTTON = f"{POP} .az-map-picker-host:has(select.ccnt-color-map) .az-strip-picker__button"
MAP_LIST = f"{POP} .az-map-picker-host:has(select.ccnt-color-map) [role=listbox]"


def test_the_map_menu_is_the_picker_names_the_automatic_map_and_follows_reverse_and_the_keyboard(page, served):
    _open(page, served, {CC: _count(mode="heatmap", x=cc.CELL_TYPE, y=cc.CONDITION, value={"kind": "measure"},
                                    measure={"stat": "zscore", "source": {"type": "obs", "key": "score"}})})
    _drawn(page, "heatmap")
    page.click(f"{S} .ccnt-color-btn")
    page.wait_for_selector(MAP_BUTTON)
    # the automatic diverging map is named and painted on the button, in the direction drawn
    assert page.inner_text(f"{MAP_BUTTON} .az-strip-picker__name") == "RdBu"
    assert page.get_attribute(MAP_BUTTON, "aria-label") == "Color map: RdBu, reversed"
    assert page.evaluate(STRIP_IS_TRUE, [S, STRIP, True])["same"]
    painted = page.evaluate("(s) => document.querySelector(s + ' .az-strip-picker__strip').style.backgroundImage", f"{POP} .az-map-picker-host")
    assert "linear-gradient" in painted
    # arrow keys open the list and walk it, Escape closes with no change
    page.focus(MAP_BUTTON)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(MAP_LIST)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Escape")
    page.wait_for_selector(MAP_LIST, state="detached")
    assert page.inner_text(f"{MAP_BUTTON} .az-strip-picker__name") == "RdBu" and page.input_value(f"{POP} .ccnt-color-map") == "RdBu"
    assert not (_cfg(page).get("color") or {}).get("map"), "Escape chose nothing"
    # Enter on a map chooses it
    page.focus(MAP_BUTTON)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(MAP_LIST)
    page.evaluate("(l) => document.querySelector(l + ' [role=option][data-value=\"Cividis\"]').focus()", MAP_LIST)
    page.keyboard.press("Enter")
    _drawn(page, "heatmap", "c.color && c.color.map === 'Cividis'")
    assert page.inner_text(f"{MAP_BUTTON} .az-strip-picker__name") == "Cividis"
    assert page.get_attribute(MAP_BUTTON, "aria-label") == "Color map: Cividis, reversed", "the direction shown stays through the choice"
    # Reverse repaints the button's strip
    painted = page.evaluate("(b) => document.querySelector(b + ' .az-strip-picker__strip').style.backgroundImage", MAP_BUTTON)
    page.uncheck(f"{POP} .ccnt-color-reverse")
    _drawn(page, "heatmap", "!(c.color && c.color.reverse)")
    until(page, "([b, was]) => document.querySelector(b + ' .az-strip-picker__strip').style.backgroundImage !== was", [MAP_BUTTON, painted])
    assert page.get_attribute(MAP_BUTTON, "aria-label") == "Color map: Cividis"


def _cfg(page):
    return page.evaluate(f"() => window.PanelManager.getPanel('{CC}').getConfig()")
