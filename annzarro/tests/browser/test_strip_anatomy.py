"""One row anatomy for both pickers (palette unification U1, design 11.1), read from the page.

A palette row (blocks), a row of a palette that is a sampled map, and a color map row have the same strip column, strip height
and border, name position and row height; every menu's footer has the link to the guide, and the legend of the underline is in the footer only of a list with an underlined row; both buttons name what is chosen
the same way.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    import pytest
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_group_plots import by, _plot, UMAP_X, UMAP_Y  # noqa: E402
from annzarro.tests.browser.test_cell_grouping_panel import CELL_TYPE, GA, _grouping, _url  # noqa: E402
from annzarro.tests.browser.test_grouping_palettes import P, _wait_plot, TYPES, page, served  # noqa: E402,F401

N = "cell-plot-N"
ROW = """([root, value]) => {
  const o = document.querySelector(root + ' [role=option][data-value="' + value + '"]');
  if (!o) return null;
  const rect = (e) => e.getBoundingClientRect();
  const strip = o.querySelector('.az-strip-picker__option-strip');
  const box = strip.querySelector('.az-strip__blocks') || strip;
  const cs = getComputedStyle(box);
  const name = o.querySelector('.az-strip-picker__option-name'), meta = o.querySelector('.az-strip-picker__meta');
  return {row: Math.round(rect(o).height * 10) / 10, column: Math.round(rect(strip).width), stripLeft: Math.round(rect(box).left - rect(o).left),
          stripHeight: Math.round(rect(box).height * 10) / 10, border: cs.borderTopWidth + ' ' + cs.borderTopStyle, radius: cs.borderTopLeftRadius,
          nameLeft: Math.round(rect(name).left - rect(o).left), metaRight: Math.round(rect(o).right - rect(meta).right),
          metaSize: getComputedStyle(meta).fontSize, metaAlign: getComputedStyle(meta).textAlign, nameWeight: getComputedStyle(name).fontWeight};
}"""
GROUP = """(root) => [...document.querySelectorAll(root + ' [role=group] > div[aria-hidden=true]')].map((h) => h.className)"""


def _same(a, b, why):
    assert a == b, (why, a, b)


def test_a_palette_row_a_sampled_row_and_a_map_row_have_one_anatomy(page, served):
    num = {"id": N, "title": "Cell Plot N", "x": UMAP_X, "y": UMAP_Y, "z": None, "pointSize": 6, "pointOpacity": 1, "categoryPalette": "uns",
           "color": {"type": "obs", "key": "depth", "column": ""}}
    page.goto(_url(served, [P, N, GA], {P: _plot(color=by(GA)), N: num, GA: _grouping(partitionings=[CELL_TYPE])}))
    _wait_plot(page, TYPES)
    palette_list = f'.az-popover[data-popover="palette-{P}"]'
    page.click(f"#category-palette-button-{P}")
    page.wait_for_selector(palette_list)
    blocks = page.evaluate(ROW, [palette_list, "tol-muted"])
    page.click(f"{palette_list} [data-az-toggle]")                # the folded group of color maps: open it for a sampled row
    page.wait_for_selector(f'{palette_list} [role=option][data-value="Blues"]')
    sampled = page.evaluate(ROW, [palette_list, "Blues"])         # a palette that is a sampled map
    palette_groups = page.evaluate(GROUP, palette_list)
    palette_footer = page.locator(f"{palette_list} .az-strip-picker__footer").count()
    palette_footer_text = page.inner_text(f"{palette_list} .az-strip-picker__footer")
    page.keyboard.press("Escape")
    page.wait_for_selector(palette_list, state="detached")
    page.wait_for_selector(f"#color-scale-button-{N}")
    map_list = f'.az-popover[data-popover="color-map-{N}"]'
    page.click(f"#color-scale-button-{N}")
    page.wait_for_selector(map_list)
    gradient = page.evaluate(ROW, [map_list, "Viridis"])
    map_groups = page.evaluate(GROUP, map_list)
    map_footer = page.locator(f"{map_list} .az-strip-picker__footer").count()
    map_footer_text = page.inner_text(f"{map_list} .az-strip-picker__footer")
    map_link = page.locator(f"{map_list} .az-strip-picker__footer a[data-az-link]").count()
    for row in (blocks, sampled, gradient):
        assert row is not None
    for key in ("row", "column", "stripLeft", "stripHeight", "border", "radius", "nameLeft", "metaRight", "metaSize", "metaAlign"):
        _same(blocks[key], gradient[key], f"{key}: a palette row and a map row")
        _same(sampled[key], gradient[key], f"{key}: a sampled row and a map row")
    assert gradient["column"] == 100 and gradient["stripHeight"] == 12 and gradient["border"] == "1px solid" and gradient["radius"] == "2px", gradient
    assert palette_footer == 1 and map_footer == 1 and map_link == 1, "every list has one footer, with the link to the guide"
    assert "Underlined colors" in palette_footer_text, "the footer explains the underline when a row has it"
    assert "Underlined" not in map_footer_text and map_footer_text.strip() == "Choosing colors", ("no legend in a list with no underlined row", map_footer_text)
    assert set(palette_groups) == set(map_groups) and len(set(palette_groups)) == 1, ("one heading style", palette_groups, map_groups)


def test_both_buttons_name_what_is_chosen_the_same_way(page, served):
    num = {"id": N, "title": "Cell Plot N", "x": UMAP_X, "y": UMAP_Y, "z": None, "pointSize": 6, "pointOpacity": 1, "categoryPalette": "uns",
           "color": {"type": "obs", "key": "depth", "column": ""}}
    page.goto(_url(served, [P, N, GA], {P: _plot(color=by(GA)), N: num, GA: _grouping(partitionings=[CELL_TYPE])}))
    _wait_plot(page, TYPES)
    palette = page.get_attribute(f"#category-palette-button-{P}", "aria-label")
    page.wait_for_selector(f"#color-scale-button-{N}")
    color_map = page.get_attribute(f"#color-scale-button-{N}", "aria-label")
    assert palette.startswith("Palette: ") and color_map.startswith("Color map: "), (palette, color_map)
    for button in (f"#category-palette-button-{P}", f"#color-scale-button-{N}"):
        box = page.evaluate("(b) => { const e = document.querySelector(b); const s = e.querySelector('.az-strip-picker__strip'); const r = s.getBoundingClientRect();"
                            " return {h: Math.round(r.height), border: getComputedStyle(s.querySelector('.az-strip__blocks') || s).borderTopWidth}; }", button)
        assert box["h"] == 12 and box["border"] == "1px", (button, box)
