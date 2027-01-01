"""Moving a panel: drag it by its grip, click it and click a place, or use the keyboard; one rectangle shows where it lands.

The layout is four Cell Plots and a pane chooser: row 0 is A beside B, row 1 is C, row 2 is D beside an "Add new panel"
chooser, and the bottom chooser. Every test starts from that link. Checks, each with real pointer and key events:

* every kind of drop zone puts the panel where the layout says, and the layout the page saves is the one the zone names;
* the preview: one rectangle, over the right half, morphing from zone to zone (and jumping with reduced motion), in both
  themes; the source is veiled; nothing in the layout changes until the drop;
* Escape, a release on the panel itself and a release outside end the move with nothing changed;
* click mode and the keyboard end in the same layouts as the drag;
* the panel that moved is the same panel: same tile node, same panel object, same graph element, same filter link;
* a move adds no history entry, the address holds the new layout (a reload shows it), a saved layout opens again;
* a panel that loads while it is dragged draws once, in the same place, whether the data comes before or after the drop;
* a large plot is relaid out once by a move that changes its size, and not at all by one that does not;
* a narrow header keeps its grip and its title.

ANNZARRO_MOVE_BROWSER=webkit runs the file in WebKit (no moveBefore there: the insertBefore path).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os
import re
import shutil
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_memory_guard import STORE, _serve, until  # noqa: E402

BROWSER = os.environ.get("ANNZARRO_MOVE_BROWSER", "chromium")
A, B, C, D = (f"cell-plot-{k}" for k in "ABCD")
NEW = "cell-plot-E"
ROW_HEIGHT = 360
GRIP = ".tile-move-grip"
PREVIEW = ".az-drop-preview"


# ------------------------------------------------------------------------------------------------------ the layout

def h(*kids):
    return {"d": "h", "c": list(kids)}


def v(*kids):
    return {"d": "v", "c": list(kids)}


CHOOSER = "-"
START = [h(A, B), C, h(D, CHOOSER), CHOOSER]

ARRANGEMENT = """() => {
  const strip = (n) => n.type === 'tile' ? n.id : n.type === 'selector' ? '-'
      : { d: n.direction[0], c: n.children.map(strip) };
  return window.PanelManager.saveLayout().hierarchy.map(strip);
}"""


def _cfg(pid, colour="cell_type"):
    return {"id": pid, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": None, "color": {"type": "obs", "key": colour, "column": ""}}


def _node(kind, **fields):
    return {"type": kind, **fields}


def _tile(pid):
    return {"type": "tile", "id": pid, "controlsVisible": False}


def _view(hierarchy, cfgs):
    layout = {"v": 1, "hierarchy": hierarchy, "controlState": {k: False for k in cfgs}, "panelConfigs": cfgs}
    return {"v": 1, "subset": None, "layout": layout}


def link(root, view=None):
    if view is None:
        split = lambda a, b: {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}], "children": [a, b]}
        rows = [dict(split(_tile(A), _tile(B)), height=ROW_HEIGHT), dict(_tile(C), height=ROW_HEIGHT),
                dict(split(_tile(D), {"type": "selector"}), height=ROW_HEIGHT), {"type": "selector"}]
        view = _view(rows, {k: _cfg(k, "total_counts" if k == B else "cell_type") for k in (A, B, C, D)})
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}"


# ------------------------------------------------------------------------------------------------------ fixtures

@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def panel_set_server(tmp_path_factory):
    """A server with a data directory of its own: a panel set is a file written under it."""
    from annzarro.tests.browser.test_memory_guard import DATA_DIR
    data = tmp_path_factory.mktemp("sets")
    shutil.copytree(os.path.join(DATA_DIR, "fixture_small.zarr"), data / "fixture_small.zarr")
    root, proc = _serve(tmp_path_factory, data_dir=str(data))
    yield root, str(data / "fixture_small.zarr")
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory, config="ui:\n  defaults:\n    large_plot_points: 100\n    three_d_max_points: 0\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = getattr(p, BROWSER).launch()
        yield b
        b.close()


@pytest.fixture
def make_page(browser):
    pages = []

    def make(url, viewport=None, ids=(A, B, C, D), **options):
        context = browser.new_context(viewport=viewport or {"width": 1500, "height": 1500}, **options)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: errors.append(f"browser dialog: {d.message}") or d.dismiss())
        pages.append((context, errors))
        page.goto(url)
        drawn(page, ids)
        return page

    yield make
    for context, errors in pages:
        context.close()
        assert not errors, errors


@pytest.fixture
def page(server, make_page):
    return make_page(link(server))


def drawn(page, ids=(A, B, C, D)):
    """Every panel's graph is on the page and the page has nothing left to draw."""
    for pid in ids:
        page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
    page.wait_for_function("(ids) => ids.every(id => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);"
                           " return g && g.data && g.data.length && !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`); })",
                           arg=list(ids), timeout=60_000)


# ------------------------------------------------------------------------------------------------------ helpers

def arrangement(page):
    return page.evaluate(ARRANGEMENT)


def box(page, selector):
    b = page.locator(selector).first.bounding_box()
    assert b, selector
    return b


def tile_box(page, pid):
    return box(page, f".tile[data-tile-id='{pid}']")


def at(page, pid, side):
    """A point well inside one edge zone of a panel."""
    b = tile_box(page, pid)
    return {
        "left": (b["x"] + 0.12 * b["width"], b["y"] + 0.5 * b["height"]),
        "right": (b["x"] + 0.88 * b["width"], b["y"] + 0.5 * b["height"]),
        "top": (b["x"] + 0.5 * b["width"], b["y"] + 0.16 * b["height"]),
        "bottom": (b["x"] + 0.5 * b["width"], b["y"] + 0.84 * b["height"]),
        "middle": (b["x"] + 0.5 * b["width"], b["y"] + 0.5 * b["height"]),
    }[side]


def chooser_point(page, n=0):
    b = page.locator(".split-pane > .tile-selector").nth(n).bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def row_edge(page, row, edge):
    """A point in the 24 px band at a row's top or bottom edge (a new row)."""
    b = page.locator(".tile-container > .panel-wrapper").nth(row).bounding_box()
    return b["x"] + b["width"] / 2, (b["y"] + 8) if edge == "top" else (b["y"] + b["height"] - 8)


def grip_center(page, pid):
    b = box(page, f".tile[data-tile-id='{pid}'] {GRIP}")
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


# a layout change made as a view transition holds the pointer until it ends (the page is not hit-testable meanwhile, and the
# transition names are on the panels): raw mouse steps wait for it to end, on that real condition
TRANSITION_OVER = "() => !document.querySelector('[style*=\"view-transition-name\"]')"

def start_drag(page, pid, to=None):
    page.wait_for_function(TRANSITION_OVER)
    x, y = grip_center(page, pid)
    page.mouse.move(x, y)
    page.mouse.down()
    if to:
        page.mouse.move(*to, steps=10)
    page.wait_for_function("() => document.body.classList.contains('az-panel-moving')")


def preview_state(page):
    return page.evaluate("""() => { const p = document.querySelector('.az-drop-preview');
        if (!p) return null; const r = p.getBoundingClientRect();
        return { state: p.dataset.state, zone: p.dataset.zone || null, x: r.x, y: r.y, w: r.width, h: r.height, bar: p.classList.contains('is-bar') }; }""")


def wait_zone(page, zone):
    page.wait_for_function("(z) => { const p = document.querySelector('.az-drop-preview'); return p && p.dataset.state === 'shown' && p.dataset.zone === z; }", arg=zone)


def drag(page, pid, to, zone=None):
    """Press the grip, move to a point and release there; the layout changes only if the drop is a move."""
    start_drag(page, pid, to)
    if zone:
        wait_zone(page, zone)
    page.mouse.up()
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")


ADDRESS = """async (want) => {
  const m = await import('/static/js/utils/deeplink.js');
  const view = await m.decodeViewPayload(location.hash.replace(/^#view=/, ''));
  const strip = (n) => n.type === 'tile' ? n.id : n.type === 'selector' ? '-' : { d: n.direction[0], c: n.children.map(strip) };
  return JSON.stringify(view.layout.hierarchy.map(strip)) === JSON.stringify(want);
}"""


def wait_address(page, expected):
    """The address holds this layout (it is written a quiet moment after a change)."""
    until(page, ADDRESS, expected, timeout=30.0)


def back_to_the_top(page):
    """A new panel scrolls itself to the top of the page (after a moment, instantly with reduced motion); the places above it are wanted."""
    page.wait_for_function("() => document.querySelector('.tile-container').scrollTop > 0")
    page.evaluate("() => { document.querySelector('.tile-container').scrollTop = 0; }")


def spy_history(page):
    page.evaluate("""() => { window.__h = { push: 0, replace: 0 };
        for (const k of ['pushState', 'replaceState']) { const o = history[k].bind(history);
            history[k] = (...a) => { window.__h[k === 'pushState' ? 'push' : 'replace']++; return o(...a); }; } }""")


def history_calls(page):
    return page.evaluate("() => ({ ...window.__h, length: history.length })")


# ------------------------------------------------------------------------------------------------------ the zones

ZONES = [
    # id, source, where, expected layout
    ("beside-left", C, lambda p: at(p, A, "left"), "beside:cell-plot-A:left", [h(C, A, B), h(D, CHOOSER), CHOOSER]),
    ("beside-bottom", C, lambda p: at(p, B, "bottom"), "beside:cell-plot-B:bottom", [h(A, v(B, C)), h(D, CHOOSER), CHOOSER]),
    ("beside-right-of-whole-row-panel", D, lambda p: at(p, C, "right"), "beside:cell-plot-C:right", [h(A, B), h(C, D), CHOOSER]),
    ("beside-top-leaves-a-chooser-row", D, lambda p: at(p, C, "top"), "row:1", [h(A, B), D, C, CHOOSER]),
    ("replace-chooser", A, lambda p: chooser_point(p), "replace:2.1", [B, C, h(D, A), CHOOSER]),
    ("row-at-top", C, lambda p: row_edge(p, 0, "top"), "row:0", [C, h(A, B), h(D, CHOOSER), CHOOSER]),
    ("row-between", D, lambda p: row_edge(p, 1, "top"), "row:1", [h(A, B), D, C, CHOOSER]),
    ("row-at-the-end", A, lambda p: (750, 1480), "row:3", [B, C, h(D, CHOOSER), A, CHOOSER]),
    ("swap-siblings", A, lambda p: at(p, B, "right"), "beside:cell-plot-B:right", [h(B, A), C, h(D, CHOOSER), CHOOSER]),
    ("turn-siblings", A, lambda p: at(p, B, "bottom"), "beside:cell-plot-B:bottom", [B, A, C, h(D, CHOOSER), CHOOSER]),
    # 0.9.0: above or below a full-width panel is the row boundary, and a side of a panel in a row adds an equal sibling
    ("above-a-full-width-panel-is-a-row", D, lambda p: at(p, C, "top"), "row:1", [h(A, B), D, C, CHOOSER]),
    ("below-a-full-width-panel-is-a-row", A, lambda p: at(p, C, "bottom"), "row:2", [B, C, A, h(D, CHOOSER), CHOOSER]),
    ("beside-a-panel-of-a-row-is-an-equal-sibling", C, lambda p: at(p, B, "right"), "beside:cell-plot-B:right", [h(A, B, C), h(D, CHOOSER), CHOOSER]),
]


@pytest.mark.parametrize("name,source,where,zone,expected", ZONES, ids=[z[0] for z in ZONES])
def test_each_drop_zone_puts_the_panel_there(page, name, source, where, zone, expected):
    assert arrangement(page) == START
    drag(page, source, where(page), zone)
    assert arrangement(page) == expected
    # every panel is still drawn, once, inside its own tile and above the bottom chooser
    drawn(page)
    assert page.evaluate("() => document.querySelectorAll('.tile[data-tile-id]').length") == 4


@pytest.mark.parametrize("name,source,where,zone", [
    ("equal-sibling-in-a-row", C, lambda p: at(p, B, "right"), "beside:cell-plot-B:right"),
    ("equal-sibling-on-the-left", C, lambda p: at(p, A, "left"), "beside:cell-plot-A:left"),
    ("reorder-in-a-row", A, lambda p: at(p, B, "right"), "beside:cell-plot-B:right"),
], ids=lambda x: x if isinstance(x, str) and x.startswith(("equal", "reorder")) else None)
def test_the_preview_is_where_the_panel_lands(page, name, source, where, zone):
    """The rectangle shown (outset by its 4 px inset) is the box the dropped panel has afterwards, within 3 px."""
    start_drag(page, source, where(page))
    wait_zone(page, zone)
    page.wait_for_function("() => { const p = document.querySelector('.az-drop-preview'); return p && !p.classList.contains('az-no-anim'); }")
    # the rectangle is at its place (it eases there from the zone before it, at the end by less than a pixel per frame)
    page.wait_for_function("() => document.querySelector('.az-drop-preview').getAnimations().length === 0", polling="raf")
    shown = preview_state(page)
    page.mouse.up()
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    landed = tile_box(page, source)
    for got, want in [(shown["x"] - 4, landed["x"]), (shown["y"] - 4, landed["y"]), (shown["w"] + 8, landed["width"]), (shown["h"] + 8, landed["height"])]:
        assert abs(got - want) <= 3, (name, shown, landed)


def test_a_panel_picked_up_at_the_top_does_not_scroll_the_page(page):
    """Near the upper edge a drag scrolls up; at the top there is nothing to scroll."""
    page.evaluate("""() => { window.__scrolled = []; const c = document.querySelector('.tile-container');
        c.addEventListener('scroll', () => window.__scrolled.push(c.scrollTop)); }""")
    for _ in range(4):
        start_drag(page, A, at(page, B, "right"))
        wait_zone(page, "beside:cell-plot-B:right")
        page.keyboard.press("Escape")
        page.mouse.up()
        page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    assert page.evaluate("() => window.__scrolled") == []


def test_nothing_changes_until_the_drop_and_the_preview_is_one_rectangle(page):
    rects = "() => [...document.querySelectorAll('.tile[data-tile-id]')].map(t => { const r = t.getBoundingClientRect(); return [t.dataset.tileId, r.x, r.y, r.width, r.height]; })"
    before = page.evaluate(rects)
    start_drag(page, C, at(page, A, "left"))
    wait_zone(page, "beside:cell-plot-A:left")
    # the layout is the layout it was; the source is veiled; one preview element exists
    assert arrangement(page) == START
    assert page.evaluate(rects) == before, "no tile moved or changed size during the drag"
    assert page.locator(".tile.is-moving").count() == 1
    assert page.locator(f".tile[data-tile-id='{C}']").evaluate("(t) => t.classList.contains('is-moving')")
    assert page.locator(PREVIEW).count() == 1
    # the slot C gets in the row: an equal third of the split (the two panes there are now two thirds), inset 4 px
    group = box(page, ".tile-container .split-container")
    gap = box(page, ".tile-container .split-container > .split-handle")["width"]
    slot = (group["width"] - 2 * gap) / 3
    a = tile_box(page, A)
    p = preview_state(page)
    assert abs(p["x"] - (group["x"] + 4)) <= 2 and abs(p["y"] - (a["y"] + 4)) <= 2, (p, group)
    assert abs(p["w"] - (slot - 8)) <= 2 and abs(p["h"] - (a["height"] - 8)) <= 3, (p, slot)
    # the veil is a sheet over the panel, in the page's colour
    veil = page.locator(f".tile[data-tile-id='{C}']").evaluate("(t) => getComputedStyle(t, '::after').backgroundColor")
    assert veil not in ("rgba(0, 0, 0, 0)", "transparent")
    page.mouse.up()
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    assert page.locator(".tile.is-moving").count() == 0
    assert page.locator(PREVIEW).count() == 0


def test_the_preview_morphs_between_zones_and_jumps_with_reduced_motion(server, make_page):
    def morph(page):
        start_drag(page, C, at(page, A, "left"))
        wait_zone(page, "beside:cell-plot-A:left")
        page.evaluate("""() => { window.__samples = []; const p = document.querySelector('.az-drop-preview');
            const tick = () => { const r = p.getBoundingClientRect(); window.__samples.push([r.x, r.y, r.width, r.height]);
                if (p.isConnected) requestAnimationFrame(tick); }; tick(); }""")
        page.mouse.move(*at(page, B, "bottom"))         # one step: one zone change, nothing in between to cross
        wait_zone(page, "beside:cell-plot-B:bottom")
        # the rectangle has arrived: over the bottom half of B, inset 4 px (the zone name changes at once, the rectangle follows)
        b = tile_box(page, B)
        want = [b["x"] + 4, b["y"] + b["height"] / 2 + 4, b["width"] - 8, b["height"] / 2 - 8]
        page.wait_for_function("(want) => { const s = window.__samples; const a = s[s.length - 1]; return a.every((v, i) => Math.abs(v - want[i]) <= 3); }", arg=want)
        samples = page.evaluate("() => window.__samples")
        page.keyboard.press("Escape")
        page.mouse.up()                                 # Firefox gives the next page no pointer while this one's button is down
        return samples

    animated = morph(make_page(link(server)))
    def between(samples):
        first, last = samples[0], samples[-1]
        far = lambda a, b: max(abs(p - q) for p, q in zip(a, b)) > 4
        return [s for s in samples if far(s, first) and far(s, last)]

    assert animated[0] != animated[-1]
    assert between(animated), "the rectangle moved from one half to the other through places in between"
    still = morph(make_page(link(server), reduced_motion="reduce"))
    assert still[0] != still[-1]
    assert not between(still), "with reduced motion it jumps"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_preview_is_blue_with_a_translucent_fill_in_both_themes(page, theme):
    page.evaluate("(t) => document.documentElement.setAttribute('data-theme', t)", theme)
    start_drag(page, C, at(page, A, "left"))
    wait_zone(page, "beside:cell-plot-A:left")
    style = page.evaluate("""() => { const p = document.querySelector('.az-drop-preview'); const s = getComputedStyle(p);
        const probe = document.createElement('i'); probe.style.color = 'var(--az-link-alt)'; document.body.appendChild(probe);
        const link = getComputedStyle(probe).color; probe.remove();
        return { border: s.borderTopColor, width: s.borderTopWidth, radius: s.borderTopLeftRadius, fill: s.backgroundColor, link }; }""")
    assert style["border"] == style["link"]
    assert style["width"] == "2px" and style["radius"] == "8px"
    alpha = re.search(r"/ ([\d.]+)\)|rgba\([^)]*, ([\d.]+)\)", style["fill"])
    assert alpha, style["fill"]
    value = float(alpha.group(1) or alpha.group(2))
    assert abs(value - (0.22 if theme == "dark" else 0.14)) < 0.02, style
    # the blue is the theme's own: light and dark differ
    assert style["link"] == ("rgb(110, 168, 254)" if theme == "dark" else "rgb(11, 94, 215)")
    page.keyboard.press("Escape")


# ------------------------------------------------------------------------------------------------------ cancel and no-op

def test_escape_cancels_and_nothing_changed(page):
    spy_history(page)
    start_drag(page, C, at(page, A, "left"))
    wait_zone(page, "beside:cell-plot-A:left")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    assert arrangement(page) == START
    assert page.locator(PREVIEW).count() == 0 and page.locator(".tile.is-moving").count() == 0
    page.mouse.up()
    # the release after Escape is no drop and no click
    assert arrangement(page) == START
    assert page.evaluate("() => document.body.dataset.moveMode") is None
    assert history_calls(page)["push"] == 0


@pytest.mark.parametrize("where", ["itself", "its own row edge", "its sibling's side it is on", "outside the window", "the app header"])
def test_a_drop_that_changes_nothing_shows_no_preview_and_does_nothing(page, where):
    if where == "outside the window" and page.context.browser.browser_type.name == "firefox":
        pytest.skip("not asked: Playwright's Firefox gives every point outside the window as (0, -86), no button held, and no release")
    spy_history(page)
    source = A if where == "its sibling's side it is on" else C
    target = {
        "itself": lambda: at(page, C, "middle"),
        "its own row edge": lambda: row_edge(page, 1, "top"),
        "its sibling's side it is on": lambda: at(page, B, "left"),
        "outside the window": lambda: (-30, 400),
        "the app header": lambda: (300, 20),
    }[where]()
    start_drag(page, source, target)
    page.wait_for_function("() => document.querySelector('.az-drop-preview')?.dataset.state === 'hidden'")
    page.mouse.up()
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    assert arrangement(page) == START
    assert history_calls(page)["push"] == 0


def test_a_press_that_does_not_move_is_a_click_and_a_small_move_is_not_a_drag(page):
    x, y = grip_center(page, C)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 3, y + 2)
    assert not page.evaluate("() => document.body.classList.contains('az-panel-moving')")
    page.mouse.up()
    # a click on the grip picks the panel up (click mode), it is not a drag
    page.wait_for_function("() => document.body.dataset.moveMode === 'click'")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.body.dataset.moveMode")
    assert arrangement(page) == START


# ------------------------------------------------------------------------------------------------------ click and keyboard

def test_click_mode_every_step_is_a_click(page):
    x, y = grip_center(page, C)
    page.mouse.click(x, y)
    page.wait_for_function("() => document.body.dataset.moveMode === 'click'")
    page.mouse.move(*at(page, A, "left"), steps=6)
    wait_zone(page, "beside:cell-plot-A:left")
    page.mouse.click(*at(page, A, "left"))
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    assert arrangement(page) == [h(C, A, B), h(D, CHOOSER), CHOOSER]
    # the click that ended it did not pick the panel up again
    assert page.evaluate("() => document.body.dataset.moveMode") is None


def test_click_mode_a_second_click_on_the_grip_cancels(page):
    x, y = grip_center(page, C)
    page.mouse.click(x, y)
    page.wait_for_function("() => document.body.dataset.moveMode === 'click'")
    page.mouse.click(x, y)
    page.wait_for_function("() => !document.body.dataset.moveMode")
    assert arrangement(page) == START


def test_the_click_that_follows_a_drop_is_swallowed_and_the_next_one_is_not(page):
    toggle = f".tile[data-tile-id='{D}'] .tile-toggle-controls"
    shown = f".tile[data-tile-id='{D}'] .plot-controls"
    assert page.evaluate("(s) => document.querySelector(s).style.display", shown) == "none"
    drag(page, C, at(page, A, "left"), "beside:cell-plot-A:left")
    assert page.evaluate("() => document.body.dataset.moveMode") is None, "the click that ends a drag did not start click mode"
    page.click(toggle)                       # the user's own click, right after: it is not lost
    page.wait_for_function("(s) => document.querySelector(s).style.display !== 'none'", arg=shown)


def test_click_mode_swallows_clicks_on_other_panels_controls(page):
    x, y = grip_center(page, C)
    page.mouse.click(x, y)
    page.wait_for_function("() => document.body.dataset.moveMode === 'click'")
    close = page.locator(f".tile[data-tile-id='{A}'] .tile-close")
    b = close.bounding_box()
    page.mouse.move(b["x"] + 4, b["y"] + 4)
    page.mouse.click(b["x"] + 4, b["y"] + 4)
    page.wait_for_function("() => !document.body.dataset.moveMode")
    # the click chose a place (A's header: a zone of A) and closed nothing
    assert page.evaluate("() => document.querySelectorAll('.tile[data-tile-id]').length") == 4


def test_keyboard_arrows_choose_a_place_and_enter_drops(page):
    page.focus(f".tile[data-tile-id='{C}'] {GRIP}")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.body.dataset.moveMode === 'key'")
    assert arrangement(page) == START
    page.keyboard.press("ArrowUp")
    page.wait_for_function("() => document.querySelector('.az-drop-preview')?.dataset.state === 'shown'")
    zone = page.evaluate("() => document.querySelector('.az-drop-preview').dataset.zone")
    assert zone.startswith("beside:cell-plot-") and zone.endswith(("bottom", "right", "left")), zone
    assert "cell-plot-C" not in zone
    # words for the screen reader
    text = page.locator(".az-move-status").inner_text()
    assert text, "the place is announced"
    page.keyboard.press("Enter")
    page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    after = arrangement(page)
    assert after != START and len(after) == 3, after
    # focus is back on the moved panel's grip, and Enter's click did not start another move
    assert page.evaluate("() => document.activeElement.classList.contains('tile-move-grip') && document.activeElement.closest('.tile').dataset.tileId") == C
    assert page.evaluate("() => document.body.dataset.moveMode") is None


def test_keyboard_m_aims_at_the_panel_under_the_pointer_and_escape_leaves(page):
    page.mouse.move(*at(page, D, "middle"))
    page.keyboard.press("m")
    page.wait_for_function("() => document.body.dataset.moveMode === 'key'")
    assert page.evaluate("() => document.querySelector('.tile.is-moving').dataset.tileId") == D
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("Escape")
    page.wait_for_function("() => !document.body.dataset.moveMode")
    assert arrangement(page) == START


def test_keyboard_m_is_ignored_while_typing(page):
    page.click(f".tile[data-tile-id='{C}'] .tile-title")
    page.keyboard.type("mm")
    assert page.evaluate("() => document.body.dataset.moveMode") is None
    assert page.locator(f".tile[data-tile-id='{C}'] .tile-title").input_value().endswith("mm")


def test_keyboard_enter_with_no_place_chosen_moves_nothing(page):
    page.mouse.move(*at(page, C, "middle"))
    page.keyboard.press("m")
    page.wait_for_function("() => document.body.dataset.moveMode === 'key'")
    page.keyboard.press("Enter")
    assert page.evaluate("() => document.body.dataset.moveMode") == "key"
    assert arrangement(page) == START
    page.keyboard.press("Escape")


# ------------------------------------------------------------------------------------------------------ identity

def test_the_panel_that_moved_is_the_same_panel(server, make_page):
    root = server
    cfgs = {k: _cfg(k, "total_counts" if k == B else "cell_type") for k in (A, B, C, D)}
    cfgs[B]["tableFilter"] = "cell-table-T"
    cfgs["cell-table-T"] = {"id": "cell-table-T"}
    rows = [dict({"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
                  "children": [_tile(A), _tile("cell-table-T")]}, height=ROW_HEIGHT),
            dict(_tile(B), height=ROW_HEIGHT), dict(_tile(C), height=ROW_HEIGHT), dict(_tile(D), height=ROW_HEIGHT), {"type": "selector"}]
    page = make_page(link(root, _view(rows, cfgs)))
    page.wait_for_selector(".tile[data-tile-id='cell-table-T'] table", timeout=60_000)
    mark = """() => { const q = (id) => document.querySelector(`.tile[data-tile-id='${id}']`);
        for (const id of ['cell-plot-A', 'cell-plot-B', 'cell-table-T']) { const t = q(id);
            window['__t_' + id] = t; window['__p_' + id] = window.PanelManager.getPanel(id);
            const g = t.querySelector('.js-plotly-plot'); if (g) g.__kept = id; }
        return true; }"""
    page.evaluate(mark)
    grid = page.locator(".tile[data-tile-id='cell-table-T'] .dataTables_scrollBody")
    cfg_before = page.evaluate("() => window.PanelManager.getPanel('cell-plot-B').getConfig().tableFilter")
    assert cfg_before == "cell-table-T"
    drag(page, "cell-table-T", at(page, B, "right"), "beside:cell-plot-B:right")
    same = page.evaluate("""() => ['cell-plot-A', 'cell-plot-B', 'cell-table-T'].map((id) => {
        const t = document.querySelector(`.tile[data-tile-id='${id}']`); const g = t.querySelector('.js-plotly-plot');
        return [t === window['__t_' + id], window.PanelManager.getPanel(id) === window['__p_' + id], g ? g.__kept === id : true]; })""")
    assert same == [[True, True, True]] * 3, same
    assert page.evaluate("() => window.PanelManager.getPanel('cell-plot-B').getConfig().tableFilter") == "cell-table-T"
    assert grid.count() == 1


# ------------------------------------------------------------------------------------------------------ history and address

MARK = """() => { for (const id of ['cell-plot-A', 'cell-plot-B', 'cell-plot-C', 'cell-plot-D']) { const t = document.querySelector(`.tile[data-tile-id='${id}']`);
    if (!t) continue; window['__p_' + id] = window.PanelManager.getPanel(id); const g = t.querySelector('.js-plotly-plot'); if (g) g.__kept = id; } }"""
KEPT = """() => ['cell-plot-A', 'cell-plot-B', 'cell-plot-C', 'cell-plot-D'].filter((id) => document.querySelector(`.tile[data-tile-id='${id}']`))
    .map((id) => [id, window.PanelManager.getPanel(id) === window['__p_' + id], (document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`) || {}).__kept === id])"""


def test_a_move_is_one_history_entry_and_the_address_holds_the_new_layout(page, make_page):
    spy_history(page)
    length = page.evaluate("() => history.length")
    expected = [h(C, A, B), h(D, CHOOSER), CHOOSER]
    drag(page, C, at(page, A, "left"), "beside:cell-plot-A:left")
    wait_address(page, expected)
    calls = history_calls(page)
    assert calls["push"] == 1 and calls["length"] == length + 1, calls
    assert arrangement(page) == expected
    # the address is truthful: opening it shows the layout the page shows (a reload is not that: it waits for a view that did not finish)
    fresh = make_page(page.url)
    assert arrangement(fresh) == expected


def test_back_undoes_a_move_and_forward_does_it_again(page):
    """Back takes the layout through the restore path: every panel keeps its identity and its drawn graph."""
    page.evaluate(MARK)
    spy_history(page)
    expected = [h(C, A, B), h(D, CHOOSER), CHOOSER]
    drag(page, C, at(page, A, "left"), "beside:cell-plot-A:left")
    wait_address(page, expected)
    page.go_back()
    page.wait_for_function("() => document.querySelectorAll('.split-pane > .tile-selector').length === 1 && document.querySelectorAll('.tile-container > .panel-wrapper').length === 3")
    assert arrangement(page) == START
    drawn(page)
    assert page.evaluate(KEPT) == [[i, True, True] for i in (A, B, C, D)]
    page.go_forward()
    page.wait_for_function("() => document.querySelectorAll('.tile-container > .panel-wrapper').length === 2")
    drawn(page)
    assert arrangement(page) == expected
    assert page.evaluate(KEPT) == [[i, True, True] for i in (A, B, C, D)]
    assert history_calls(page)["push"] == 1, "Back and Forward wrote no entry of their own"


def test_a_user_change_after_a_move_is_the_next_entry(page):
    """The entries are: the opening view, the move, then the change. Back from the change lands on the move, not before it."""
    expected = [h(C, A, B), h(D, CHOOSER), CHOOSER]
    drag(page, C, at(page, A, "left"), "beside:cell-plot-A:left")
    wait_address(page, expected)
    length = page.evaluate("() => history.length")
    page.click(f".tile[data-tile-id='{D}'] .tile-toggle-controls")
    page.wait_for_function("(n) => history.length > n", arg=length)
    page.go_back()
    page.wait_for_function(f"() => document.querySelector(\".tile[data-tile-id='{D}'] .plot-controls\").style.display === 'none'")
    assert arrangement(page) == expected


def test_the_layout_after_a_move_is_saved_and_opens_again(page):
    drag(page, A, chooser_point(page), "replace:2.1")
    expected = [B, C, h(D, A), CHOOSER]
    assert arrangement(page) == expected
    layout = page.evaluate("() => window.PanelManager.saveLayout()")
    page.evaluate("async (l) => { await window.PanelManager.restoreLayout(JSON.parse(JSON.stringify(l))); }", layout)
    drawn(page)
    assert arrangement(page) == expected
    again = page.evaluate("() => window.PanelManager.saveLayout().hierarchy")
    assert [n.get("height") for n in again[:-1]] == [n.get("height") for n in layout["hierarchy"][:-1]]


def test_a_panel_set_saved_after_a_move_opens_with_the_moved_layout(panel_set_server, make_page):
    root, store = panel_set_server
    page = make_page(link(root).replace(urllib.parse.quote(STORE, safe="/"), urllib.parse.quote(store, safe="/")))
    drag(page, A, chooser_point(page), "replace:2.1")
    expected = [B, C, h(D, A), CHOOSER]
    assert arrangement(page) == expected
    page.click("#btn-save-session")
    page.fill("#session-name", "moved-layout")
    page.click("#btn-confirm-session")
    page.wait_for_function("() => document.getElementById('session-modal').offsetParent === null")
    # the dialog closes before the server has written the file
    until(page, """async () => { const r = await (await fetch('/api/v1/sessions/load?name=moved-layout')).json(); return !!r.view; }""")
    fresh = make_page(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}", ids=())
    fresh.locator(".session-item", has_text="moved-layout").first.locator(".session-load").click()
    drawn(fresh)
    assert arrangement(fresh) == expected


# ------------------------------------------------------------------------------------------------------ loading during a move

COUNT_DRAWS = """() => { window.__draws = {}; for (const k of ['newPlot', 'react']) { const o = Plotly[k];
    Plotly[k] = function (gd, ...a) { const id = (gd && gd.closest && gd.closest('.tile') || {}).dataset ? gd.closest('.tile').dataset.tileId : '?';
        window.__draws[id] = (window.__draws[id] || 0) + 1; return o.call(this, gd, ...a); }; } }"""


def _hold_data(page):
    held = []

    def hold(route):
        held.append(route)

    page.route(re.compile(r".*/api/.*columns=leiden.*"), hold)
    return held


@pytest.mark.parametrize("order", ["data-before-the-drop", "data-after-the-drop"])
def test_a_panel_that_loads_while_it_is_dragged_draws_once(server, make_page, order):
    """The veiled source keeps working. Held replies: the data arrives either before the drop (drawn in the veiled panel) or after it (drawn where it landed)."""
    page = make_page(link(server), reduced_motion="reduce")
    page.evaluate(COUNT_DRAWS)
    held = _hold_data(page)
    cfg = _cfg(NEW, "leiden")          # a column no panel has read yet: it is a request on the wire, and we hold it
    page.evaluate("(c) => window.PanelManager.createPanelNextTo('cell-plot', 'cell-plot-C', c, 'horizontal')", cfg)
    page.wait_for_selector(f".tile[data-tile-id='{NEW}']")
    back_to_the_top(page)
    # the new panel's data is held back: it is loading
    assert page.evaluate("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`)", NEW)
    start_drag(page, NEW, at(page, A, "left"))
    wait_zone(page, "beside:cell-plot-A:left")
    if order == "data-before-the-drop":
        for route in held:
            route.continue_()
        page.wait_for_function("(id) => !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`)", arg=NEW, timeout=60_000)
        drew = page.evaluate("(id) => (window.__draws || {})[id] || 0", NEW)
        assert drew >= 1, "drawn in the veiled panel while it was dragged"
        page.mouse.up()
        page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
    else:
        page.mouse.up()
        page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
        assert page.evaluate("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`)", NEW)
        for route in held:
            route.continue_()
        page.wait_for_function("(id) => !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`)", arg=NEW, timeout=60_000)
    drawn(page, (A, B, C, D, NEW))
    assert page.evaluate("(id) => !!document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`)", NEW)
    assert arrangement(page)[0] == h(NEW, A, B)
    # one draw: not lost, not repeated
    assert page.evaluate("(id) => window.__draws[id]", NEW) == 1


# ------------------------------------------------------------------------------------------------------ re-parenting

def test_the_browser_under_test_is_the_one_asked_for(browser):
    assert browser.browser_type.name == BROWSER


@pytest.mark.parametrize("native", [True, False], ids=["moveBefore-when-there-is-one", "insertBefore"])
def test_a_moved_table_keeps_its_scroll_and_its_focus(server, make_page, native):
    """Element.moveBefore keeps scroll and focus; without it the tile is inserted and both are put back."""
    rows = [dict(_tile("cell-table-T"), height=ROW_HEIGHT), dict(_tile(A), height=ROW_HEIGHT), {"type": "selector"}]
    page = make_page(link(server, _view(rows, {A: _cfg(A), "cell-table-T": {"id": "cell-table-T"}})), ids=(A,))
    if not native:
        page.evaluate("() => { delete Element.prototype.moveBefore; }")
    page.wait_for_selector(".tile[data-tile-id='cell-table-T'] .dataTables_scrollBody")
    set_scroll = """() => { const b = document.querySelector(".tile[data-tile-id='cell-table-T'] .dataTables_scrollBody");
        b.scrollTop = 120; const i = document.querySelector(".tile[data-tile-id='cell-table-T'] .tile-title"); i.focus(); return b.scrollTop; }"""
    page.wait_for_function("() => document.querySelector(\".tile[data-tile-id='cell-table-T'] .dataTables_scrollBody\").scrollHeight > 200")
    got = page.evaluate(set_scroll)
    assert got > 0
    drag(page, "cell-table-T", at(page, A, "right"), "beside:cell-plot-A:right")
    assert arrangement(page) == [h(A, "cell-table-T"), CHOOSER]
    state = page.evaluate("""() => [document.querySelector(".tile[data-tile-id='cell-table-T'] .dataTables_scrollBody").scrollTop,
        document.activeElement.classList.contains('tile-move-grip')]""")
    assert state[0] == got, "the table's scroll position survived the move"
    assert state[1], "and focus is on the moved panel's grip"
    if not native:
        assert page.evaluate("() => typeof Element.prototype.moveBefore") == "undefined"


# ------------------------------------------------------------------------------------------------------ a large plot

WATCH_RESIZES = """() => { window.__relayouts = {}; window.__redraws = {};
  const count = (bucket, gd) => { const id = gd.closest('.tile').dataset.tileId; bucket[id] = (bucket[id] || 0) + 1; };
  // a fit is Plotly.relayout(gd, {autosize: true}); the overlay's own relayouts (shapes) follow a fit and are not counted
  const rl = Plotly.relayout; Plotly.relayout = function (gd, ...a) { if (a[0] && a[0].autosize) count(window.__relayouts, gd); return rl.call(this, gd, ...a); };
  for (const k of ['newPlot', 'react']) { const o = Plotly[k]; Plotly[k] = function (gd, ...a) { count(window.__redraws, gd); return o.call(this, gd, ...a); }; } }"""

FITTED = """(ids) => ids.every((id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); if (!gd || !gd._fullLayout) return false;
  const w = parseFloat(getComputedStyle(gd).width), h = parseFloat(getComputedStyle(gd).height);
  return Math.abs(w - gd._fullLayout.width) <= 1 && Math.abs(h - gd._fullLayout.height) <= 1; })"""


def test_a_moved_large_plot_is_fitted_once_and_a_swap_costs_nothing(large_server, make_page):
    page = make_page(link(large_server))
    page.wait_for_selector(f".tile[data-tile-id='{C}'] .plot-status .ps-tag[data-tag='large']")
    page.wait_for_function(FITTED, arg=[A, B, C, D])
    page.evaluate(WATCH_RESIZES)
    spy_history(page)
    # the plots on the other side of the swap are as wide as each other: nobody is fitted again
    drag(page, A, at(page, B, "right"), "beside:cell-plot-B:right")
    assert arrangement(page)[0] == h(B, A)
    page.wait_for_function(FITTED, arg=[A, B, C, D])
    assert page.evaluate("() => [window.__relayouts, window.__redraws]") == [{}, {}], "a swap between equal panes fits nothing"
    # C goes from the whole row to a quarter of the first row: it and the panel it is split from change size, once each
    drag(page, C, at(page, A, "left"), "beside:cell-plot-A:left")
    assert arrangement(page)[0] == h(B, C, A)
    page.wait_for_function(FITTED, arg=[A, B, C, D])
    relayouts, redraws = page.evaluate("() => [window.__relayouts, window.__redraws]")
    # equal shares: C takes a third of the row and every neighbour is fitted to the narrower pane, once each (design 6.3)
    assert relayouts == {C: 1, A: 1, B: 1}, relayouts
    assert redraws == {}, "no plot was drawn again"
    # the fits that settled afterwards wrote no entry of their own: two drops, two entries (the address writes a quiet moment later)
    wait_address(page, arrangement(page))
    page.evaluate("() => window.dispatchEvent(new Event('pagehide'))")
    assert history_calls(page)["push"] == 2, history_calls(page)
    # Back undoes the move: the plots that change size are fitted once more, none is drawn again, and nothing writes a second entry
    page.evaluate("() => { window.__relayouts = {}; window.__redraws = {}; }")
    page.go_back()
    page.wait_for_function("() => document.querySelectorAll('.tile-container > .panel-wrapper').length === 3")
    page.wait_for_function(FITTED, arg=[A, B, C, D])
    relayouts, redraws = page.evaluate("() => [window.__relayouts, window.__redraws]")
    assert all(n <= 1 for n in relayouts.values()) and all(n <= 1 for n in redraws.values()), (relayouts, redraws)


# ------------------------------------------------------------------------------------------------------ a narrow header

def _nested(*ids):
    """One row, split in halves down to the panels."""
    def build(items):
        if len(items) == 1:
            return _tile(items[0])
        mid = len(items) // 2
        return {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}], "children": [build(items[:mid]), build(items[mid:])]}
    return dict(build(list(ids)), height=ROW_HEIGHT)


HEADER = """(id) => { const t = document.querySelector(`.tile[data-tile-id='${id}']`), hd = t.querySelector('.tile-header');
  const box = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return { shown: s.display !== 'none' && r.width > 0, x: r.left - hd.getBoundingClientRect().left, w: r.width, h: r.height, right: r.right }; };
  return { header: hd.getBoundingClientRect().width, right: hd.getBoundingClientRect().right,
    grip: box(hd.querySelector('.tile-move-grip')), title: box(hd.querySelector('.tile-title')), more: box(hd.querySelector('.tile-more')),
    split: box(hd.querySelector('.tile-split-h')), close: box(hd.querySelector('.tile-close')) }; }"""


@pytest.mark.parametrize("width,narrow", [(1500, False), (1000, False), (500, True)])
def test_a_narrow_header_keeps_its_grip_and_its_title(server, make_page, width, narrow):
    rows = [_nested(A, B, C, D), {"type": "selector"}]
    page = make_page(link(server, _view(rows, {k: _cfg(k) for k in (A, B, C, D)})), viewport={"width": width, "height": 900})
    head = page.evaluate(HEADER, A)
    assert head["grip"]["shown"] and head["grip"]["w"] >= 14 and head["grip"]["h"] >= 22, head
    # what takes the press is at least 24 px wide, drawn or not (WCAG 2.5.8)
    grip = box(page, f".tile[data-tile-id='{A}'] {GRIP}")
    cx, cy = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2
    for dx in (-10, 10):
        assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.tile-move-grip')", [cx + dx, cy]), (dx, head)
    assert head["title"]["w"] >= 40, "the title is still a place to read and click"
    assert head["close"]["shown"] and head["close"]["right"] <= head["right"] + 1
    # the buttons that split and fold give way to a menu only where there is no room (the header's room, inside its padding, is 140 px or less)
    assert head["more"]["shown"] == (head["header"] - 16 <= 140) == narrow, head
    assert head["split"]["shown"] != narrow


def test_the_more_menu_does_what_the_hidden_buttons_do(server, make_page):
    rows = [_nested(A, B, C, D), {"type": "selector"}]
    page = make_page(link(server, _view(rows, {k: _cfg(k) for k in (A, B, C, D)})), viewport={"width": 500, "height": 900})
    page.click(f".tile[data-tile-id='{A}'] .tile-more")
    menu = page.locator("[data-popover='tile-more-menu'] [role=menuitem]")
    assert menu.all_inner_texts()[:2] == ["Split side by side", "Split top and bottom"]
    menu.nth(1).click()
    page.wait_for_function("() => document.querySelectorAll('.split-pane > .tile-selector').length === 1")
    assert arrangement(page)[0]["c"][0] == v(A, CHOOSER)
    # and the grip still moves the panel (the panes are too narrow for a side: the row above is the place)
    drag(page, B, row_edge(page, 0, "top"), "row:0")
    assert arrangement(page)[0] == B


def test_the_views_undo_button_names_a_move_and_takes_it_back_and_redo_does_it_again(page):
    """Undo of a move: its name in the tooltip, the layout back by the restore path; Redo moves it again."""
    expected = [h(C, A, B), h(D, CHOOSER), CHOOSER]
    drag(page, C, at(page, A, "left"), "beside:cell-plot-A:left")
    wait_address(page, expected)
    page.wait_for_function("() => document.getElementById('view-undo').title.startsWith('Undo: move ')", timeout=15_000)
    page.click("#view-undo")
    page.wait_for_function("() => document.querySelectorAll('.tile-container > .panel-wrapper').length === 3")
    drawn(page)
    assert arrangement(page) == START
    page.wait_for_function("() => document.getElementById('view-redo').title.startsWith('Redo: move ')", timeout=15_000)
    page.click("#view-redo")
    page.wait_for_function("() => document.querySelectorAll('.tile-container > .panel-wrapper').length === 2")
    drawn(page)
    assert arrangement(page) == expected
