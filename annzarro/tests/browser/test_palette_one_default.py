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
    until(page, "(t) => { const gd = document.querySelector(t + ' .js-plotly-plot'); return !!(gd && gd.data && gd.data.length > 5 && !document.querySelector(t + ' .loading-overlay')); }", PS)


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
