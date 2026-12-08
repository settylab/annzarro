"""A split, a close or a move redraws each plot whose box it changes exactly once, at its final size, and the others not at all.

Reported: on a top and bottom split the plot being compressed drew taller than its box for a moment (its x axis out of view, its y axis
stretched) and snapped back at the end. The plot kept its old picture until its resize observer's turn, ~100 ms after the box had its
new size. The layout change now fits the plots at once, in the same step as the change (layout-manager.js fitPlots), so each is drawn
once, at the size it ends at. The count is Plotly's own `plotly_afterplot` per plot from the click until the page is still, and no
later redraw comes. Both motion paths (view transitions and the page's own easing) are held to it.
With the fixed axis padding (design-090-axis-padding.md) the same holds for the DRAWING CALLS: each affected plot gets exactly one
Plotly.relayout or Plotly.react from the click until the page is still (the axes need no second relayout for the markers' padding), also
with Hide Outliers on (its axes were pinned by a relayout of their own).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_close_animation import A, B, C, X, browser, cfg, ids_of, link, server, split, tile  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import STORE  # noqa: E402
from annzarro.tests.browser.waits import expect_stays  # noqa: E402

# every plot counts its own afterplot events from now on
COUNT = """() => { window.__after = {}; for (const gd of document.querySelectorAll('.js-plotly-plot')) {
    const id = gd.closest('.tile').dataset.tileId; window.__after[id] = 0; gd.on('plotly_afterplot', () => { window.__after[id] += 1; }); } }"""
COUNTS = "() => ({ ...window.__after })"
# every plot counts its own Plotly.relayout / react / newPlot calls from now on (the drawing calls the page makes for it)
DRAWS = """() => { window.__draw = {}; const id = (gd) => gd.closest('.tile').dataset.tileId;
    for (const fn of ['relayout', 'react', 'newPlot']) { const o = Plotly[fn];
        Plotly[fn] = function (gd, ...a) { const k = id(gd); window.__draw[k] = (window.__draw[k] || 0) + 1; return o.call(this, gd, ...a); }; } }"""
DRAW_COUNTS = "() => ({ ...window.__draw })"
FITTED = """(ids) => ids.every((id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); if (!gd || !gd._fullLayout) return false;
    const s = getComputedStyle(gd); return Math.abs(parseFloat(s.width) - gd._fullLayout.width) <= 1 && Math.abs(parseFloat(s.height) - gd._fullLayout.height) <= 1; })
    && !document.getAnimations().some((a) => a.effect && a.effect.pseudoElement)"""


def drawn_page(browser, root, row, path):
    ids = ids_of(row)
    ctx = browser.new_context(viewport={"width": 1500, "height": 1200})
    if path == "fallback":
        ctx.add_init_script("delete Document.prototype.startViewTransition;")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(link(root, row, ids))
    for pid in ids:
        page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
    page.wait_for_function(FITTED, arg=ids)
    page.wait_for_function("(ids) => ids.every(id => !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`))", arg=ids)
    page.evaluate(COUNT)
    page.evaluate(DRAWS)
    return ctx, page, errors


CASES = {
    # name: (layout, what the user does to this plot, the plots whose box changes)
    "split top and bottom, the plot in a stack": (lambda: split("horizontal", [tile(X), tile(A)]), ("click", A, "tile-split-v"), [A]),
    "close the neighbour": (lambda: split("horizontal", [tile(A), tile(B)]), ("click", B, "tile-close"), [A]),
    "close the left of three": (lambda: split("horizontal", [tile(A), tile(B), tile(C)]), ("click", A, "tile-close"), [B, C]),
    "move below the neighbour": (lambda: split("horizontal", [tile(A), tile(B)]), ("move", B, None), [A, B]),
}


@pytest.mark.parametrize("path", ["view-transition", "fallback"])
@pytest.mark.parametrize("name", list(CASES))
def test_each_plot_whose_box_changes_is_drawn_once(server, browser, name, path):
    build, (_, target, button), affected = CASES[name]
    row = build()
    ids = ids_of(row)
    ctx, page, errors = drawn_page(browser, server, row, path)
    try:
        if button is None:
            # drag B's grip onto the lower half of A: A takes the whole row, B a row of its own
            grip = page.locator(f".tile[data-tile-id='{target}'] .tile-move-grip").bounding_box()
            onto = page.locator(f".tile[data-tile-id='{A}']").bounding_box()
            x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(onto["x"] + onto["width"] / 2, onto["y"] + onto["height"] * 0.9, steps=10)
            page.wait_for_function("() => document.querySelector('.az-drop-preview')?.dataset.zone === 'beside:cell-plot-A:bottom'")
            page.mouse.up()
        else:
            page.locator(f".tile[data-tile-id='{target}'] .{button}").click()
        left = [i for i in ids if not (button == "tile-close" and i == target)]
        page.wait_for_function(FITTED, arg=left, polling="raf")
        page.wait_for_function("(ids) => ids.every(id => window.__after[id] >= 1)", arg=affected)
        want = {pid: (1 if pid in affected else 0) for pid in left}
        expect_stays(lambda: {k: v for k, v in page.evaluate(COUNTS).items() if k in left} == want,
                     "a late redraw has no event to wait for: the counts stay at one for the affected plots and zero for the others",
                     page=page, seconds=1.0)
        draws = page.evaluate(DRAW_COUNTS)
        assert {k: v for k, v in draws.items() if k in left} == {pid: 1 for pid in affected}, ("drawing calls per plot", draws)
        assert not errors, errors
    finally:
        ctx.close()


def test_a_plot_with_hide_outliers_is_drawn_once_by_a_split(server, browser):
    """Hide Outliers used to pin the axes with a relayout of their own, a second one after every resize."""
    row = split("horizontal", [tile(X), tile(A)])
    ids = ids_of(row)
    layout = {"v": 2, "hierarchy": [dict(row, height=600), {"type": "selector"}], "controlState": {i: False for i in ids},
              "panelConfigs": {i: dict(cfg(i), hideOutliers=True) for i in ids}}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 2, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    ctx = browser.new_context(viewport={"width": 1500, "height": 1200})
    page = ctx.new_page()
    try:
        page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}")
        for pid in ids:
            page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
        page.wait_for_function(FITTED, arg=ids)
        page.wait_for_function("(ids) => ids.every(id => !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`))", arg=ids)
        page.evaluate(COUNT)
        page.evaluate(DRAWS)
        page.locator(f".tile[data-tile-id='{A}'] .tile-split-v").click()
        page.wait_for_function(FITTED, arg=ids, polling="raf")
        page.wait_for_function("(id) => window.__after[id] >= 1", arg=A)
        expect_stays(lambda: page.evaluate(DRAW_COUNTS).get(A) == 1 and page.evaluate(COUNTS)[A] == 1,
                     "a late redraw has no event to wait for: one drawing call and one draw for the plot", page=page, seconds=1.0)
    finally:
        ctx.close()


# the number of fits started when the first change to the page's panels has been made (the observer's microtask runs at the end of the
# step that made it): the plots are fitted in that step, not at the resize observer's turn about a hundred milliseconds later
STEP = """() => { window.__fits = 0; window.__atChange = null;
  const o = Plotly.relayout; Plotly.relayout = function (gd, ...a) { if (a[0] && a[0].autosize) window.__fits += 1; return o.call(this, gd, ...a); };
  new MutationObserver(() => { if (window.__atChange === null) window.__atChange = window.__fits; }).observe(document.querySelector('.tile-container'), { childList: true, subtree: true }); }"""


@pytest.mark.parametrize("path", ["view-transition", "fallback"])
@pytest.mark.parametrize("name", ["split top and bottom, the plot in a stack", "close the neighbour"])
def test_the_plot_is_fitted_in_the_step_that_changes_the_layout(server, browser, name, path):
    build, (_, target, button), affected = CASES[name]
    ctx, page, errors = drawn_page(browser, server, build(), path)
    try:
        page.evaluate(STEP)
        page.locator(f".tile[data-tile-id='{target}'] .{button}").click()
        page.wait_for_function("() => window.__atChange !== null")
        assert page.evaluate("() => window.__atChange") >= 1, "no plot was fitted in the step that changed the layout (it waited for its observer)"
        assert not errors, errors
    finally:
        ctx.close()
