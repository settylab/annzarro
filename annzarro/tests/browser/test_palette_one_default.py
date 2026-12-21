"""One default palette for a column with no stored colours (palette unification S3, the observed bug), in a real browser.

A Cell Plot coloured by an obs column used to draw evenly spaced hues for it while a Count Plot of the same column drew the
app's group colours. Both now draw the default palette (Okabe and Ito first) by the category's place in the column's list, so
a level has one colour in every plot; the Cell Plot's palette menu accepts 'default'; a subset of the cells keeps the colours.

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

served = cc.served
page = cc.page
CC, S = cc.CC, cc.S
P = "cell-plot-P"
PS = f'.tile[data-tile-id="{P}"]'

BAR = "(s) => Object.fromEntries([...document.querySelector(s + ' .ccnt-plot').data].filter((t) => t.name).map((t) => [t.name, t.marker.color]))"
CELLS = """(t) => { const gd = document.querySelector(t + ' .js-plotly-plot');
    return gd && gd.data ? Object.fromEntries(gd.data.filter((d) => d.showlegend !== false && d.name && d.name !== 'NA' && d.marker && typeof d.marker.color === 'string')
        .map((d) => [d.name, d.marker.color.toLowerCase()])) : null; }"""
DEFAULT = "async (n) => (await import('/static/js/utils/palettes.js')).paletteColours('default', n)"


def _plot_config(**extra):
    return {"id": P, "title": "Cell Plot", "z": None,
            "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "color": {"type": "obs", "key": "cell_type", "column": ""}, **extra}


def _open(page, served, **plot):
    configs = {CC: cc._count(mode="bar", x=cc.CONDITION, split=cc.CELL_TYPE), P: _plot_config(**plot)}
    page.goto(cc._url(served, [CC, P], configs))
    page.wait_for_selector(f"{S} .ccnt-panel[data-state]", timeout=30000)
    cc._drawn(page, "bar")
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!(gd && gd.data && gd.data.length > 5 && !document.querySelector(t + ' .az-wait[data-state=working]')); }", PS)


def test_a_cell_plot_and_a_count_plot_draw_a_level_in_one_colour(page, served):
    _open(page, served)
    categories = [str(c) for c in cc.DATA.obs["cell_type"].cat.categories]
    default = [c.lower() for c in page.evaluate(DEFAULT, len(categories))]
    expected = dict(zip(categories, default))
    count = {k: v.lower() for k, v in page.evaluate(BAR, S).items()}
    cells = page.evaluate(CELLS, PS)
    assert count == expected, count
    assert cells == expected, "the Cell Plot colours the column's levels as the Count Plot does (not evenly spaced hues)"
    assert default[:2] == ["#0072b2", "#e69f00"]


def test_the_cell_plot_palette_default_is_accepted_and_draws_the_same(page, served):
    _open(page, served, categoryPalette="default")
    categories = [str(c) for c in cc.DATA.obs["cell_type"].cat.categories]
    default = [c.lower() for c in page.evaluate(DEFAULT, len(categories))]
    assert page.evaluate(CELLS, PS) == dict(zip(categories, default))


FIRST = "(t) => { const s = document.querySelector('#category-palette-' + t); return s ? [s.querySelector('option').textContent, s.value] : null; }"
GROUPS = """(id) => { const s = document.querySelector('#category-palette-' + id);
    return [...s.querySelectorAll('optgroup')].map((g) => [g.label, [...g.children].map((o) => o.value)]); }"""


def test_the_palette_menu_says_what_is_drawn_and_lists_classic_under_more_palettes(page, served):
    _open(page, served)
    assert page.evaluate(FIRST, P) == ["Default colors", "uns"], "a column with no stored colors: the default colors"
    groups = dict(page.evaluate(GROUPS, P))
    assert groups["Colorblind-safe"] == ["tol-bright", "tol-vibrant", "tol-muted"]
    assert groups["More palettes"][:2] == ["classic", "Accent"], groups["More palettes"]
    assert groups["From a color map"][0] == "hue", "Evenly spaced hues opens the folded group of color maps"
    assert "tab10" in groups["More palettes"]
    options = page.evaluate("(id) => [...document.querySelectorAll('#category-palette-' + id + ' option')].map((o) => o.textContent)", P)
    assert "Okabe-Ito" not in options and not any("adata.uns" in o for o in options)


def test_choosing_classic_gives_the_former_default_colors_and_choosing_a_tol_set_its_colors(page, served):
    _open(page, served)
    categories = [str(c) for c in cc.DATA.obs["cell_type"].cat.categories]
    for palette, expected in (("classic", "classic"), ("tol-muted", "tol-muted")):
        choose_palette(page, f"#category-palette-{P}", palette)
        want = [c.lower() for c in page.evaluate("async ([id, n]) => (await import('/static/js/utils/palettes.js')).paletteColours(id, n)", [expected, len(categories)])]
        until(page, "([t, want]) => { const gd = document.querySelector(t + ' .js-plotly-plot'); if (!gd || !gd.data) return false;"
                    " const got = gd.data.filter((d) => d.showlegend !== false && d.name && d.name !== 'NA' && d.marker && typeof d.marker.color === 'string').map((d) => d.marker.color.toLowerCase());"
                    " return want.every((c) => got.includes(c)); }", [PS, want])
    assert page.evaluate("async () => (await import('/static/js/utils/palettes.js')).paletteColours('classic', 3)") == ["#1f77b4", "#ff7f0e", "#2ca02c"]
