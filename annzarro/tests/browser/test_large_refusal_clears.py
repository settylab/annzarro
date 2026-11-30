"""A refusal of large-plot mode is not sticky: when the input it refused changes, the plot is drawn with the new choice.

Large-plot mode is on above 100 points here (the fixture has 200 cells; a 50-cell subset is a regular plot). A colour from an obsp
row is not drawn in large-plot mode. The operator's case: a plot coloured by an obsp row on a subset, the subset turned off (the
panel now says "Not drawn: see why" over the plot that was there), and then another colour, or None, chosen: the message stayed and
nothing was drawn. The new choice must clear the refusal and draw the plot, coloured by it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_large_plot_mode import (  # noqa: F401  (the server fixture and the helpers)
    STATE, _link, _set_subset, _wait, server)

try:
    import playwright.sync_api as playwright
except ImportError:  # pragma: no cover
    playwright = pytest.importorskip("playwright.sync_api")

TILE = '.tile[data-tile-id="cell-plot-L"] '
OBSP = {"type": "obsp", "key": "distances", "column": ""}
REFUSAL = "Color by an obsp column is not available for 200 points: turn on a subset, or choose an obs column or a gene"
SEEN = """() => { const tile = document.querySelector('.tile[data-tile-id="cell-plot-L"]'); const g = tile.querySelector('.js-plotly-plot');
  const tags = [...tile.querySelectorAll('.plot-status .ps-tag')].map(t => ({ kind: t.dataset.tag, title: t.getAttribute('title') || '' }));
  return { refusal: tile.innerText.includes('is not available for') || tags.some(t => t.title.includes('is not available for')),
           tags: tags.map(t => t.kind), large: !!(g && g.__isLarge),
           names: g && g.data ? [...new Set(g.data.map(t => t.name).filter(Boolean))] : [] }; }"""


def _open_refused(page, server):
    page.goto(_link(server, OBSP, {"n": 50, "seed": 0}))
    _wait(page, lambda s: s["points"] == 50 and not s["busy"])
    _set_subset(page, False)
    # the plot that was there stays, with the refusal over it
    page.wait_for_function("(js) => eval('(' + js + ')')().refusal", arg=SEEN, timeout=30000)


def _pick(page, kind, key=None):
    page.select_option(TILE + '.axis-type-select[data-axis="color"]', kind)
    if key:
        sel = TILE + '.axis-key-select[data-axis="color"]'
        page.wait_for_function("([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", arg=[sel, key], timeout=15000)
        page.select_option(sel, key)


def _settled(page, condition):
    """Wait until the JS `condition` (over `seen`, the state of SEEN) holds; the state then."""
    page.wait_for_function("([js, c]) => { const seen = eval('(' + js + ')')(); return !!eval(c); }", arg=[SEEN, condition], timeout=30000)
    return page.evaluate(SEEN)


def test_a_refused_colour_is_cleared_by_choosing_an_obs_column_and_the_plot_is_drawn_by_it(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            _open_refused(page, server)
            _pick(page, "obs", "cell_type")
            seen = _settled(page, "!seen.refusal && seen.large && seen.names.length >= 3")
            assert not seen["refusal"], seen
            assert seen["large"] and len(seen["names"]) >= 3, ("drawn large, one trace per cell type", seen)
        finally:
            browser.close()


def test_a_refused_colour_is_cleared_by_choosing_none_and_the_plot_is_drawn(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            _open_refused(page, server)
            _pick(page, "none")
            seen = _settled(page, "!seen.refusal && seen.large")
            assert not seen["refusal"] and seen["large"], seen
        finally:
            browser.close()


def test_the_refusal_says_color_in_us_spelling(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            page.goto(_link(server, OBSP, None))
            s = _wait(page, lambda s: s["placeholder"] and "not available" in s["placeholder"])
            assert REFUSAL in s["placeholder"] and "Colour" not in s["placeholder"]
        finally:
            browser.close()
