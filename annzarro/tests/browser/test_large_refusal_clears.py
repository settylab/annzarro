"""A refusal of large-plot mode is not sticky: when the input it refused changes, the plot is drawn with the new choice.

Large-plot mode is on above 100 points here (the fixture has 200 cells; a 50-cell subset is a regular plot). A 3D view is not
drawn in large-plot mode (an obsp row is, as a color or an axis). The operator's case, then with a colour from obsp
which large mode refused, and 3D the setting large mode still refuses: a plot on a subset, the subset turned off (the panel says "Not drawn: see why" over the plot that was
there), and then another setting chosen: the message stayed and nothing was drawn, whatever was chosen. A change to the setting
the mode refused must clear the refusal and draw the plot with every choice made meanwhile.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser import test_large_plot_mode as plot_mode
from annzarro.tests.browser.test_large_plot_mode import _set_subset, _wait  # noqa: F401  (helpers)
from annzarro.tests.browser.test_large_obsp_color import server  # noqa: F401  (a store with obsp, large above 100)

try:
    import playwright.sync_api as playwright
except ImportError:  # pragma: no cover
    playwright = pytest.importorskip("playwright.sync_api")

TILE = '.tile[data-tile-id="cell-plot-L"] '
OBSP = {"type": "obs", "key": "cell_type", "column": ""}
Z_AXIS = {"type": "obsm", "key": "X_umap", "column": "2"}
REFUSAL = "3D is not available for 200 points: turn on a subset, or turn 3D off"


def _link(server, colour, subset, x=None):
    """plot_mode._link, for the served store, with a 3D view (z from obsm) that large-plot mode refuses."""
    root, store = server
    saved = plot_mode.STORE
    plot_mode.STORE = urllib.parse.quote(store, safe="/")
    try:
        link = plot_mode._link(root, colour, subset, x=x)
    finally:
        plot_mode.STORE = saved
    head, enc = link.split("#view=")
    view = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    view["layout"]["panelConfigs"]["cell-plot-L"]["z"] = Z_AXIS
    return head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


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


def _3d_off(page):
    """Turn 3D off as the toggle does (its button is disabled in large-plot mode, which is why the plot is refused)."""
    page.evaluate("""() => { const b = document.querySelector('%s button[id^="z-axis-toggle-"]'); b.disabled = false; b.click(); }""" % TILE.strip())


def _pick(page, axis, kind, key=None, column=None):
    page.select_option(TILE + f'.axis-type-select[data-axis="{axis}"]', kind)
    for part, value in (("key", key), ("column", column)):
        if value:
            sel = TILE + f'.axis-{part}-select[data-axis="{axis}"]'
            page.wait_for_function("([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)",
                                   arg=[sel, value], timeout=15000)
            page.select_option(sel, value)


def _settled(page, condition):
    """Wait until the JS `condition` (over `seen`, the state of SEEN) holds; the state then."""
    page.wait_for_function("([js, c]) => { const seen = eval('(' + js + ')')(); return !!eval(c); }", arg=[SEEN, condition], timeout=30000)
    return page.evaluate(SEEN)


def test_a_change_while_refused_decides_again_and_turning_3d_off_draws_with_the_colour_chosen_meanwhile(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            _open_refused(page, server)
            # a colour chosen while 3D is refused: still refused (the setting it refused is unchanged)
            _pick(page, "color", "obs", "leiden")
            assert _settled(page, "seen.refusal && !seen.large")["refusal"]
            _3d_off(page)
            seen = _settled(page, "!seen.refusal && seen.large && seen.names.length >= 2")
            assert not seen["refusal"], seen
            assert seen["large"] and len(seen["names"]) >= 2, ("drawn large, colored by leiden", seen)
        finally:
            browser.close()


def test_choosing_none_for_the_color_while_refused_and_then_turning_3d_off_draws(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            _open_refused(page, server)
            _pick(page, "color", "none")
            assert _settled(page, "seen.refusal && !seen.large")["refusal"]
            _3d_off(page)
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
