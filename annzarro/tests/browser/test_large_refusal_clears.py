"""A refusal of large-plot mode is not sticky, and a stored 3D view can be turned to 2D there.

Large-plot mode is on above 100 points here (the fixture has 200 cells; a 50-cell subset is a regular plot). A 3D view is what the
mode refuses (an obsp row is drawn, as a color or an axis). A link or stored view can open a large plot with 3D set: the panel
says why instead of a plot, and the 3D toggle, which cannot turn 3D on in this mode, turns it off and draws the 2D plot. Also
the operator's case: a plot on a subset, the subset turned off ("Not drawn: see why" over the plot that was there), a color
picked meanwhile (the old plot is not repainted under the refusal), then the toggle: the large plot is drawn with that color
and the refusal tag is gone.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.waits import expect_stays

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
REFUSAL = "3D plots above 100 cells are drawn only on request, and this plot has 200: show up to 100 cells, turn 3D off, or try it anyway"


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
  return { refusal: tile.innerText.includes('or try it anyway') || tags.some(t => t.title.includes('or try it anyway')),
           tags: tags.map(t => t.kind), large: !!(g && g.__isLarge),
           names: g && g.data ? [...new Set(g.data.map(t => t.name).filter(Boolean))] : [] }; }"""


def _open_refused(page, server):
    page.goto(_link(server, OBSP, {"n": 50, "seed": 0}))
    _wait(page, lambda s: s["points"] == 50 and not s["busy"])
    _set_subset(page, False)
    # the plot that was there stays, with the refusal over it
    until(page, f"() => ({SEEN})().refusal", timeout=30)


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
    until(page, f"() => {{ const seen = ({SEEN})(); return !!({condition}); }}", timeout=30)
    return page.evaluate(SEEN)


TOGGLE = TILE + 'button[id^="z-axis-toggle-"]'


def _toggle_off(page):
    """Click the 3D toggle as a user does: it is enabled while 3D is set, so a stored 3D view can be turned to 2D."""
    page.wait_for_function("(sel) => { const b = document.querySelector(sel); return !!b && !b.disabled; }", arg=TOGGLE, timeout=30000)
    page.click(TOGGLE)


def test_a_link_with_3d_is_refused_and_the_toggle_turns_it_to_a_large_2d_plot(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            page.goto(_link(server, OBSP, None))
            _wait(page, lambda s: s["placeholder"] and "drawn only on request" in s["placeholder"])
            _toggle_off(page)
            seen = _settled(page, "!seen.refusal && seen.large && seen.names.length >= 2")
            assert seen["large"] and not seen["refusal"] and "refused" not in seen["tags"], seen
            # and 3D cannot be turned on again in this mode
            # the toggle does not turn 3D on without the question (amendment 1): it carries the reason, and is not disabled
            assert page.evaluate("(sel) => document.querySelector(sel).getAttribute('aria-describedby') !== null && !document.querySelector(sel).disabled", TOGGLE) is True
        finally:
            browser.close()


def test_a_color_chosen_while_refused_waits_and_turning_3d_off_draws_with_it(server):
    """Refused over the plot that was there: a color picked meanwhile does not repaint the old plot, and the toggle draws the
    large plot with it and clears the refusal tag."""
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            _open_refused(page, server)
            before = _settled(page, "seen.refusal && !seen.large")["names"]
            _pick(page, "color", "obs", "leiden")
            assert _settled(page, "seen.refusal && !seen.large")["refusal"]
            expect_stays(lambda: page.evaluate(SEEN)["names"] == before and page.evaluate(SEEN)["refusal"],
                         "the old plot stays as it was, with the refusal over it", page=page, seconds=1.5)
            _toggle_off(page)
            seen = _settled(page, "!seen.refusal && seen.large && seen.names.length >= 2")
            assert "refused" not in seen["tags"] and seen["names"] != before, ("drawn large, colored by leiden", seen, before)
        finally:
            browser.close()


def test_the_refusal_says_color_in_us_spelling(server):
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1300, "height": 900})
            page.goto(_link(server, OBSP, None))
            s = _wait(page, lambda s: s["placeholder"] and "drawn only on request" in s["placeholder"])
            assert REFUSAL in s["placeholder"] and "Colour" not in s["placeholder"]
        finally:
            browser.close()
