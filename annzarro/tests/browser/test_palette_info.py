"""Every palette and color map says what it is (static/js/ui/info-tip.js, utils/colour-info.js, ui/strip-picker.js; palette-info-085).

A flyout beside the menu, never over the row: after the pointer rests on a row, at once for the row that has the focus, and by
long press on touch (the Node test info-tip.test.mjs holds the timers and the click-skip). The row has no native title; it has
`aria-describedby` on a hidden copy of the text. Escape closes the flyout and the list in one press. Every menu has a link to the
guide at its foot, the last stop of the arrow keys.

Checked here: the Cell Plot's Palette (hover, the default's explanation, keyboard, the folded group, light and dark, a narrow
screen, the footer link), the Map menu (RdBu says Center; Reverse shows on the button), and the Count Plot's Level palette
(inline: the flyout stands outside the Values pop-over, Escape closes the list and the flyout and leaves the pop-over).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    import pytest
    playwright = pytest.importorskip("playwright.sync_api")

import pytest  # noqa: E402

from annzarro.tests.browser.map_picker import button as map_button, listbox as map_listbox  # noqa: E402
from annzarro.tests.browser.test_cell_group_plots import by  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import CELL_TYPE, CONDITION, _grouping  # noqa: E402
from annzarro.tests.browser.test_colour_controls import server  # noqa: E402,F401
from annzarro.tests.browser.test_grouping_palettes import (  # noqa: E402,F401  (fixtures and helpers of the grouping harness)
    CC, GA, P, SC, TYPES, _count_ready, _open, _wait_plot, page, served)
from annzarro.tests.browser.test_map_picker import _link  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_palette_picker import _plot, _walk_to  # noqa: E402

TIP = ".az-info-tip"
GUIDE_END = "cell-and-gene-plots.html#choosing-colours"
BUTTON = f"#category-palette-button-{P}"
LIST = f'.az-popover[data-popover="palette-{P}"] [role=listbox]'
BOX = "(s) => { const r = document.querySelector(s).getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; }"


def _row(value):
    return f'{LIST} [role=option][data-value="{value}"]'


def _tip_text(page):
    return page.evaluate("() => { const t = document.querySelector('.az-info-tip'); return t ? t.textContent : null; }")


def _tip_says(page, needle):
    until(page, "(n) => { const t = document.querySelector('.az-info-tip'); return !!t && t.textContent.includes(n); }", needle)


def _apart(a, b):
    """Whether two boxes {x, y, w, h} do not overlap."""
    return a["x"] + a["w"] <= b["x"] + 1 or b["x"] + b["w"] <= a["x"] + 1 or a["y"] + a["h"] <= b["y"] + 1 or b["y"] + b["h"] <= a["y"] + 1


def _open_cell_menu(page, served, narrow=False, open_list=True):
    _open(page, served, {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE])}, (P, GA))
    _wait_plot(page, TYPES)
    until(page, "(b) => { const e = document.querySelector(b); return !!e && e.offsetParent !== null; }", BUTTON)
    if narrow:                       # a pop-over under 480 px is a full-width sheet: neither side of it has room
        page.set_viewport_size({"width": 420, "height": 900})
    if open_list:
        page.click(BUTTON)
        page.wait_for_selector(LIST)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_hovering_a_row_opens_the_flyout_beside_the_menu_on_the_pop_over_surface(page, served, scheme):
    page.emulate_media(color_scheme=scheme)
    _open_cell_menu(page, served)
    row = _row("tol-muted")
    page.hover(row)
    _tip_says(page, "Paul Tol")
    tip, row_box, list_box = (page.evaluate(BOX, s) for s in (TIP, row, LIST))
    assert _apart(tip, row_box) and _apart(tip, list_box), ("beside the menu, never over its rows", tip, row_box, list_box)
    assert page.get_attribute(row, "title") is None, "no native title: one tooltip"
    said = page.evaluate("(s) => document.getElementById(document.querySelector(s).getAttribute('aria-describedby')).textContent", row)
    assert "Paul Tol" in said and "Distinct under red-green and blue-yellow color blindness." in said, said
    assert "Past its 9 colors, generated colors follow, which are not colorblind-checked." in said
    got = page.evaluate("() => ({ tip: getComputedStyle(document.querySelector('.az-info-tip')).backgroundColor,"
                        " pop: getComputedStyle(document.querySelector('.az-popover')).backgroundColor })")
    assert got["tip"] == got["pop"], got
    assert page.evaluate("() => document.querySelector('.az-info-tip').dataset.infoFor") == "tol-muted"
    # the flyout is not a target: it never takes the pointer
    assert page.evaluate("() => getComputedStyle(document.querySelector('.az-info-tip')).pointerEvents") == "none"


def test_the_default_explains_its_smaller_blocks_and_no_row_has_a_native_title(page, served):
    _open_cell_menu(page, served)
    page.hover(_row("default"))
    _tip_says(page, "smaller blocks after the gap")
    assert "Okabe-Ito" in _tip_text(page)
    titled = page.evaluate("(l) => [...document.querySelectorAll(l + ' [role=option], ' + l + ' [data-az-toggle]')].filter((o) => o.hasAttribute('title')).length", LIST)
    assert titled == 0
    assert page.get_attribute(BUTTON, "title") is None


def test_the_keyboard_walks_the_texts_and_one_escape_closes_the_flyout_and_the_list(page, served):
    _open_cell_menu(page, served, open_list=False)
    # the focused closed button shows the flyout of the current choice, under it
    page.focus(BUTTON)
    _tip_says(page, page.inner_text(f"{BUTTON} .az-map-picker__name"))
    box_tip, box_button = (page.evaluate(BOX, s) for s in (TIP, BUTTON))
    assert _apart(box_tip, box_button), "under the button, not over it"
    page.keyboard.press("Enter")
    page.wait_for_selector(LIST)
    page.keyboard.press("ArrowDown")
    until(page, "() => { const t = document.querySelector('.az-info-tip'); return !!t && t.dataset.infoFor === document.activeElement.dataset.value && t.dataset.infoFor !== ''; }")
    page.keyboard.press("ArrowDown")
    until(page, "() => { const t = document.querySelector('.az-info-tip'); return !!t && t.dataset.infoFor === document.activeElement.dataset.value; }")
    page.keyboard.press("Escape")
    page.wait_for_selector(LIST, state="detached")
    assert page.evaluate("() => document.querySelector('.az-info-tip')") is None, "one Escape closes the flyout too"
    assert page.evaluate("(b) => document.activeElement === document.querySelector(b)", BUTTON), "focus is on the button"
    # and the focus the list gave back shows no flyout: it would be the flyout of the choice just left
    assert page.evaluate("() => document.querySelector('.az-info-tip')") is None


def test_the_folded_group_and_its_maps_say_what_they_are(page, served):
    _open_cell_menu(page, served)
    fold = f"{LIST} [data-az-toggle]"
    page.evaluate("(f) => document.querySelector(f).focus()", fold)
    _tip_says(page, "cut into as many colors as there are categories")
    page.keyboard.press("Enter")
    until(page, "(f) => document.querySelector(f).getAttribute('aria-expanded') === 'true'", fold)
    page.keyboard.press("ArrowDown")
    _walk_to(page, LIST, "viridis")
    _tip_says(page, "evenly spaced color along the map")
    assert "perceptually uniform" in _tip_text(page)
    assert page.evaluate("() => document.querySelector('.az-info-tip').dataset.infoFor") == "viridis"


def test_on_a_narrow_screen_the_flyout_does_not_cover_the_row(page, served):
    _open_cell_menu(page, served, narrow=True)
    row = _row("Set1")
    page.hover(row)
    _tip_says(page, "ColorBrewer's Set1")
    tip, row_box = (page.evaluate(BOX, s) for s in (TIP, row))
    assert _apart(tip, row_box), ("under the row, never over it", tip, row_box)
    assert tip["x"] >= 0 and tip["x"] + tip["w"] <= 420 + 1


def test_the_foot_of_the_menu_has_a_link_to_the_guide_that_the_keyboard_reaches(page, served):
    _open_cell_menu(page, served)
    link = f"{LIST} a[data-az-link]"
    assert page.inner_text(link) == "Choosing colors"
    href = page.get_attribute(link, "href")
    assert href.endswith(GUIDE_END), href
    assert page.get_attribute(link, "target") == "_blank" and "noopener" in page.get_attribute(link, "rel")
    # nothing leaves the test: the click is caught
    page.evaluate("(l) => { window.__guide = null; document.querySelector(l).addEventListener('click', (e) => { e.preventDefault(); window.__guide = e.target.href; }); }", link)
    page.focus(_row("default"))
    page.keyboard.press("End")
    assert page.evaluate("(l) => document.activeElement === document.querySelector(l)", link), "the link is the last stop"
    page.keyboard.press("Enter")
    assert page.evaluate("() => window.__guide").endswith(GUIDE_END)
    assert page.evaluate("(l) => !!document.querySelector(l)", LIST), "the list stays open"


def test_the_map_menu_says_what_a_map_is_and_the_button_says_reverse_is_on(server):  # noqa: F811
    pid = "cell-plot-a"
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 1100})
            page.goto(_link(server, pid, colorScale="Blues"))
            page.wait_for_selector(f'.tile[data-tile-id="{pid}"] .js-plotly-plot', timeout=30000)
            page.wait_for_selector(map_button(pid), state="visible", timeout=30000)
            page.click(map_button(pid))
            row = f'{map_listbox(pid)} [role=option][data-map="RdBu"]'
            page.hover(row)
            _tip_says(page, "Center")
            assert page.get_attribute(row, "title") is None
            tip, row_box = (page.evaluate(BOX, s) for s in (TIP, row))
            assert _apart(tip, row_box)
            page.keyboard.press("Escape")
            page.wait_for_selector(map_listbox(pid), state="detached")
            assert page.evaluate("() => document.querySelector('.az-info-tip')") is None
            page.click(f"#reverse-colormap-{pid}")
            until(page, "(b) => document.querySelector(b).getAttribute('aria-describedby') !== null", map_button(pid))
            page.hover(map_button(pid))
            _tip_says(page, "Reverse is on: low and high are swapped.")
            assert "Blues" in _tip_text(page)
            assert page.get_attribute(map_button(pid), "title") is None
        finally:
            browser.close()


def test_the_count_plot_level_palette_stands_outside_the_values_pop_over_and_escape_closes_the_list(page, served):
    configs = {P: _plot(color=by(GA)), GA: _grouping(partitionings=[CELL_TYPE]),
               CC: {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CONDITION, "split": {"source": {"type": "cell-group", "key": GA}}}}
    _open(page, served, configs, (P, GA, CC))
    _count_ready(page, SC, "bar")
    page.click(f"{SC} .ccnt-color-btn")
    pop = "[data-popover='color']"
    root = f"{pop} .az-palette-menu:has(select.ccnt-color-palette) .az-map-picker"
    button, listbox = f"{root} .az-map-picker__button", f"{root} [role=listbox]"
    page.wait_for_selector(button)
    page.focus(button)
    page.keyboard.press("ArrowDown")
    page.wait_for_selector(listbox)
    row = f'{listbox} [role=option][data-value="Set1"]'
    page.hover(row)
    _tip_says(page, "gray of cells without a value")
    tip, values = (page.evaluate(BOX, s) for s in (TIP, pop))
    assert _apart(tip, values), ("outside the Values pop-over", tip, values)
    assert page.evaluate("(r) => document.querySelector(r).hasAttribute('title')", row) is False
    page.focus(f'{listbox} [role=option][aria-selected=true]')
    page.keyboard.press("Escape")
    page.wait_for_selector(listbox, state="detached")
    assert page.evaluate("() => document.querySelector('.az-info-tip')") is None
    assert page.evaluate("(p) => !!document.querySelector(p)", pop), "the Values pop-over stays open"
