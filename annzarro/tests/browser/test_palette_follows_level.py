"""A level keeps its colour whatever else is shown (palette unification, design 3.2), in a real browser.

The Count Plot's levels are coloured by their place in the column's stored category list, so Choose levels (a subset of the
levels) and a level left out do not move the colours of the others, and the colours are the default palette's, Okabe and Ito first.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_count_panel as cc  # noqa: E402
from annzarro.tests.ui_helpers import choose_palette  # noqa: E402

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S

BAR = "(s) => Object.fromEntries([...document.querySelector(s + ' .ccnt-plot').data].filter((t) => t.name).map((t) => [t.name, t.marker.color]))"
DEFAULT = "async (n) => (await import('/static/js/utils/palettes.js')).paletteColours('default', n)"


def _bars(page, **config):
    cc._open(page, served_root[0], {CC: cc._count(mode="bar", x=cc.CONDITION, **config)})
    cc._drawn(page, "bar")
    return page.evaluate(BAR, S)


served_root = []


@pytest.fixture(autouse=True)
def _remember_served(served):
    served_root[:] = [served]


def test_the_default_palette_is_okabe_ito_first_in_category_order(page):
    full = _bars(page, split=cc.CELL_TYPE)
    categories = [str(c) for c in cc.DATA.obs["cell_type"].cat.categories]
    colours = page.evaluate(DEFAULT, len(categories))
    assert full == {name: colours[i].lower() for i, name in enumerate(categories)}, (full, colours)
    assert colours[:3] == ["#0072b2", "#e69f00", "#009e73"]


def test_choose_levels_moves_no_colour(page):
    full = _bars(page, split=cc.CELL_TYPE)
    names = list(full)
    assert len(names) >= 4, names
    keep = names[1::2]
    ids = ["c:" + n for n in keep]
    subset = _bars(page, split={**cc.CELL_TYPE, "levels": ids})
    assert set(subset) >= set(keep), (subset, keep)
    for name in keep:
        assert subset[name] == full[name], f"{name} moved from {full[name]} to {subset[name]} when other levels were left out"


def test_the_count_plot_level_palette_menu_says_default_colors_and_classic_gives_the_former_ones(page):
    _bars(page, split=cc.CELL_TYPE)
    page.click(f"{S} .ccnt-color-btn")
    sel = "[data-popover='color'] .ccnt-color-palette"
    page.wait_for_selector("[data-popover='color'] .az-palette-menu:has(.ccnt-color-palette) .az-map-picker__button")
    assert page.evaluate("(s) => document.querySelector(s + ' option').textContent", sel) == "Default colors"
    groups = dict(page.evaluate("(s) => [...document.querySelector(s).querySelectorAll('optgroup')].map((g) => [g.label, [...g.children].map((o) => o.value)])", sel))
    assert groups["Colorblind-safe"] == ["tol-bright", "tol-vibrant", "tol-muted"] and groups["More palettes"][0] == "classic"
    # the menu's span now holds the select: the line that carries the label Palette is one level further out
    assert page.evaluate("(s) => document.querySelector(s).parentElement.parentElement.parentElement.textContent.includes('Palette')", sel)
    choose_palette(page, sel, "classic")
    cc._drawn(page, "bar", "c.color && c.color.palette === 'classic'")
    categories = [str(c) for c in cc.DATA.obs["cell_type"].cat.categories]
    classic = page.evaluate("async (n) => (await import('/static/js/utils/palettes.js')).paletteColours('classic', n)", len(categories))
    assert page.evaluate(BAR, S) == {name: classic[i].lower() for i, name in enumerate(categories)}
    assert classic[:3] == ["#1f77b4", "#ff7f0e", "#2ca02c"]
