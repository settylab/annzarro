"""A panel that grows or moves into the room a closed panel leaves eases there; it does not jump.

Cases: the left and the right panel of a row of two, the left, the middle and the right of a row of three, and the top and the
bottom of a stack beside a panel. After the click the motion is read through the Web Animations API: every animation of the document is paused and set to 0, 50 and 100 % of
its own time (no frame counting, so a loaded machine cannot starve it), and the box of each panel is read at each point. A survivor whose left or top changed, or whose width or height grew, passes
through intermediate values on that axis (the box is eased from where it was); with prefers-reduced-motion it goes there at once.
The page eases the
live panels (utils/layout-motion.js). A panel that only gets smaller is clipped by its row, which has no new rectangle to show, and is not asserted.

ANNZARRO_MOVE_BROWSER=webkit or firefox runs the file in that browser.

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

from annzarro.tests.browser.test_memory_guard import STORE, _serve  # noqa: E402

A, B, C, X = "cell-plot-A", "cell-plot-B", "cell-plot-C", "cell-plot-X"
AXES = ("left", "top", "width", "height")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory)
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = getattr(p, os.environ.get("ANNZARRO_MOVE_BROWSER", "chromium")).launch()
        yield b
        b.close()


def tile(pid):
    return {"type": "tile", "id": pid, "controlsVisible": False}


def split(direction, kids):
    return {"type": "split", "direction": direction, "children": list(kids), "panes": [{"percentage": 100 / len(kids)}] * len(kids)}


def cfg(pid):
    return {"id": pid, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": None, "color": {"type": "obs", "key": "cell_type", "column": ""}}


def link(root, row, ids):
    layout = {"v": 2, "hierarchy": [dict(row, height=600), {"type": "selector"}], "controlState": {i: False for i in ids},
              "panelConfigs": {i: cfg(i) for i in ids}}
    enc = base64.urlsafe_b64encode(json.dumps({"v": 2, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={enc}"


# the live rectangles of the panels now
LIVE = """() => { const f = {}; for (const t of document.querySelectorAll('.tile[data-tile-id]')) { const r = t.getBoundingClientRect(); f[t.dataset.tileId] = [r.left, r.top, r.width, r.height]; } return f; }"""

# sample every frame from the click until the page has changed and then stood still for 20 frames
RECORD = """() => { window.__rec = []; window.__over = false; let still = 0, changed = false, last = null;
  const t0 = performance.now();
  const tick = () => {
    const f = {}; for (const t of document.querySelectorAll('.tile[data-tile-id]')) { const r = t.getBoundingClientRect(); f[t.dataset.tileId] = [r.left, r.top, r.width, r.height]; }
    const now = JSON.stringify(f);
    if (last !== null && now !== last) { changed = true; still = 0; } else if (changed) still += 1;
    last = now; window.__rec.push(f);
    if ((changed && still >= 20) || performance.now() - t0 > 4000) window.__over = true; else requestAnimationFrame(tick);
  }; tick(); }"""

# Deterministic sampling: not frames of a 180 ms window (a loaded machine gives few), but the animations themselves, paused and set to
# 0, 50 and 100 % of their own time. After the click: wait until the motion exists (the CSS transitions of the live
# panels), pause every one, and read each panel's box at each point.
SEEK = """async (ids) => {
  const boxes = () => { const f = {}; for (const id of ids) {
    const t = document.querySelector(`.tile[data-tile-id='${id}']`); if (t) { const r = t.getBoundingClientRect(); f[id] = [r.left, r.top, r.width, r.height]; } } return f; };
  // the transitions of the panels' boxes (see ARM), caught when they were created. Not looked for after the
  // click: on a loaded machine one can end before the first look, and the close button's hover colours (which start in the same
  // frame as the change) are no motion of the panels
  const mine = () => window.__box;
  const t0 = performance.now();
  while (!mine().length) { if (performance.now() - t0 > 5000) throw new Error('no animation started'); await new Promise(r => requestAnimationFrame(r)); }
  const anims = mine();
  for (const a of anims) a.pause();
  const out = {};
  for (const f of [0, 0.5, 1]) {
    for (const a of anims) { const end = a.effect.getComputedTiming().endTime; a.currentTime = f * end; }
    out[f] = boxes();
  }
  for (const a of anims) a.finish();
  return out;
}"""


# caught the moment the page creates them (before the click), each paused where it is, so a transition of a panel's box
# is neither missed nor over by the time it is looked for; later every one is set to 0, 50 and 100 % of its own time
ARM = """() => { window.__box = [];
  const BOX = ['max-width', 'max-height', 'height', 'transform'];
  document.addEventListener('transitionrun', (e) => {
    if (!BOX.includes(e.propertyName) || !e.target.closest || !e.target.closest('.tile-container')) return;
    for (const a of e.target.getAnimations()) if (a.transitionProperty === e.propertyName && !window.__box.includes(a)) { a.pause(); window.__box.push(a); }
  }, true); }"""


CASES = {
    "left of two": (split("horizontal", [tile(A), tile(B)]), A),
    "right of two": (split("horizontal", [tile(A), tile(B)]), B),
    "left of three": (split("horizontal", [tile(A), tile(B), tile(C)]), A),
    "middle of three": (split("horizontal", [tile(A), tile(B), tile(C)]), B),
    "right of three": (split("horizontal", [tile(A), tile(B), tile(C)]), C),
    "top of a stack": (split("horizontal", [tile(X), split("vertical", [tile(A), tile(B)])]), A),
    "bottom of a stack": (split("horizontal", [tile(X), split("vertical", [tile(A), tile(B)])]), B),
}


def ids_of(node):
    return [node["id"]] if node["type"] == "tile" else [i for c in node["children"] for i in ids_of(c)]


def close_and_sample(browser, server, row, closing, reduced):
    """The frames of the survivors from before the click to after the motion: (ids, frames, how many view transition groups were seen)."""
    ids = ids_of(row)
    ctx = browser.new_context(viewport={"width": 1500, "height": 1200}, reduced_motion="reduce" if reduced else "no-preference")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(link(server, row, ids))
        for pid in ids:
            page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
        page.wait_for_function("(ids) => ids.every(id => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);"
                               " return g && g._fullLayout && !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`); })", arg=ids)
        old = page.evaluate(LIVE)
        page.evaluate(RECORD)
        page.locator(f".tile[data-tile-id='{closing}'] .tile-close").click()
        page.wait_for_function("() => window.__over", polling="raf", timeout=15_000)
        frames = page.evaluate("() => window.__rec")
        assert not errors, errors
        return ids, frames
    finally:
        ctx.close()


def between(frames, pid, axis):
    """Frames in which the panel's value on the axis is neither its first nor its last (more than 2 px from both)."""
    k = AXES.index(axis)
    start, end = frames[0][pid][k], frames[-1][pid][k]
    return [f[pid][k] for f in frames if pid in f and abs(f[pid][k] - start) > 2 and abs(f[pid][k] - end) > 2]


def must_ease(frames, pid, axis):
    k = AXES.index(axis)
    start, end = frames[0][pid][k], frames[-1][pid][k]
    return abs(end - start) > 2 and (axis in ("left", "top") or end > start)


def seek_close(browser, server, row, closing):
    """Close a panel and read the motion at 0, 50 and 100 %: (ids, the boxes before, {fraction: boxes}, the boxes after)."""
    ids = ids_of(row)
    ctx = browser.new_context(viewport={"width": 1500, "height": 1200})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.goto(link(server, row, ids))
        for pid in ids:
            page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
        page.wait_for_function("(ids) => ids.every(id => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);"
                               " return g && g._fullLayout && !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`); })", arg=ids)
        old = page.evaluate(LIVE)
        page.evaluate(ARM)
        page.locator(f".tile[data-tile-id='{closing}'] .tile-close").click()
        samples = page.evaluate(SEEK, ids)
        page.wait_for_function(CLEAN, polling="raf", timeout=15_000)
        new = page.evaluate(LIVE)
        assert not errors, errors
        return ids, old, {float(k): v for k, v in samples.items()}, new
    finally:
        ctx.close()


def check_seek(old, samples, new, survivors, label=""):
    """The end equals the new box, the start the old one and the 50 % sample lies strictly between on every axis that moves or grows."""
    for pid in survivors:
        for k, axis in enumerate(AXES):
            a, z, mid = old[pid][k], new[pid][k], samples[0.5][pid][k]
            assert abs(samples[1.0][pid][k] - z) <= 2, (label, pid, axis, "end", samples[1.0][pid], new[pid])
            # a box that only gets smaller is clipped by its row, which has no earlier rectangle to show: not asserted at the start
            if abs(z - a) > 2 and (axis in ("left", "top") or z > a):
                assert abs(samples[0.0][pid][k] - a) <= 2, (label, pid, axis, "start", samples[0.0][pid], old[pid])
                assert min(a, z) + 0.5 < mid < max(a, z) - 0.5, (label, pid, axis, a, mid, z)


@pytest.mark.parametrize("name", list(CASES))
def test_a_survivor_eases_into_the_room_of_a_closed_panel(server, browser, name):
    row, closing = CASES[name]
    ids, old, samples, new = seek_close(browser, server, row, closing)
    survivors = [i for i in ids if i != closing]
    assert any(must_ease([old, new], i, axis) for i in survivors for axis in AXES), "something moved or grew"
    check_seek(old, samples, new, survivors, name)


@pytest.mark.parametrize("name", ["left of two", "middle of three", "top of a stack"])
def test_with_reduced_motion_the_survivor_goes_there_at_once(server, browser, name):
    row, closing = CASES[name]
    ids, frames = close_and_sample(browser, server, row, closing, reduced=True)
    for pid in [i for i in ids if i != closing]:
        for axis in AXES:
            assert not between(frames, pid, axis), (name, pid, axis)


# ------------------------------------------------------------------------------------------------------ other interaction

CLEAN = """() => !document.getAnimations().some(a => a.effect && a.effect.pseudoElement)
  && [...document.querySelectorAll('.tile[data-tile-id]')].every(t => !t.style.viewTransitionName && !t.style.transform && !t.style.transition && !t.style.maxWidth && !t.style.maxHeight)"""


def three_in_a_row(browser, server):
    row = split("horizontal", [tile(A), tile(B), tile(C)])
    ids = ids_of(row)
    ctx = browser.new_context(viewport={"width": 1500, "height": 1200})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(link(server, row, ids))
    for pid in ids:
        page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
    page.wait_for_function("(ids) => ids.every(id => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`);"
                           " return g && g._fullLayout && !document.querySelector(`.tile[data-tile-id='${id}'][aria-busy]`); })", arg=ids)
    return ctx, page, errors


def tile_ids(page):
    return page.evaluate("() => [...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId)")


def test_a_second_close_during_the_motion_is_taken_and_nothing_stays_pinned(server, browser):
    ctx, page, errors = three_in_a_row(browser, server)
    try:
        page.locator(f".tile[data-tile-id='{A}'] .tile-close").click()
        page.locator(f".tile[data-tile-id='{B}'] .tile-close").click()      # the first motion is still running (180 ms)
        page.wait_for_function("(id) => [...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId).join() === id", arg=C)
        page.wait_for_function(CLEAN, polling="raf")
        page.wait_for_function("() => { const g = document.querySelector('.tile .js-plotly-plot'); const w = g.getBoundingClientRect().width;"
                               " return Math.abs(w - g._fullLayout.width) <= 1; }", polling="raf")
        assert not errors, errors
    finally:
        ctx.close()


def test_a_drag_that_starts_during_the_motion_ends_cleanly(server, browser):
    ctx, page, errors = three_in_a_row(browser, server)
    try:
        grip = page.locator(f".tile[data-tile-id='{C}'] .tile-move-grip").bounding_box()
        page.locator(f".tile[data-tile-id='{A}'] .tile-close").click()
        x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 20, y + 40, steps=4)
        page.keyboard.press("Escape")
        page.mouse.up()
        page.wait_for_function("() => !document.body.classList.contains('az-panel-moving')")
        page.wait_for_function(CLEAN, polling="raf")
        assert sorted(tile_ids(page)) == [B, C]
        assert not errors, errors
    finally:
        ctx.close()


def test_closing_an_add_new_panel_chooser_eases_its_neighbour_like_closing_a_panel(server, browser):
    """A chooser opened beside a panel and then closed: the panel widens into its room by easing, (the chooser's
    own close button once bypassed the motion, and the neighbours jumped)."""
    ctx, page, errors = three_in_a_row(browser, server)
    try:
        page.locator(f".tile[data-tile-id='{C}'] .tile-split-h").click()
        page.wait_for_selector(".split-pane > .tile-selector", state="visible")
        page.wait_for_function(CLEAN, polling="raf")
        ids = [A, B, C]
        # the boxes the split left stand still before they are taken as the old ones (a plot refit can move a panel after the transition)
        page.wait_for_function("""() => { const now = JSON.stringify((""" + LIVE + """)()); const same = now === window.__still; window.__still = now;
            window.__stillN = same ? (window.__stillN || 0) + 1 : 0; return window.__stillN >= 15; }""", polling="raf", timeout=15_000)
        old = page.evaluate(LIVE)
        page.evaluate(ARM)
        page.locator(".split-pane > .tile-selector [id^='close-selection']").click()
        samples = {float(k): v for k, v in page.evaluate(SEEK, ids).items()}
        page.wait_for_function(CLEAN, polling="raf", timeout=15_000)
        new = page.evaluate(LIVE)
        assert not errors, errors
        assert any(must_ease([old, new], i, axis) for i in ids for axis in AXES), "a neighbour took the room"
        check_seek(old, samples, new, ids, "chooser")
    finally:
        ctx.close()


@pytest.mark.parametrize("kind", ["h", "v"])
def test_a_split_that_opens_a_chooser_leaves_the_console_clean(server, browser, kind):
    ctx, page, errors = three_in_a_row(browser, server)
    try:
        logged = []
        page.on("console", lambda m: logged.append(m.text) if m.type == "error" else None)
        page.locator(f".tile[data-tile-id='{B}'] .tile-split-{kind}").click()
        page.wait_for_selector(".tile-selector >> nth=1", state="visible")
        page.wait_for_function(CLEAN, polling="raf", timeout=15_000)
        assert not errors and not logged, (errors, logged)
    finally:
        ctx.close()


def test_undo_while_a_motion_runs_leaves_nothing_pinned(server, browser):
    ctx, page, errors = three_in_a_row(browser, server)
    try:
        page.locator(f".tile[data-tile-id='{A}'] .tile-close").click()
        page.wait_for_function("() => document.getElementById('view-undo').title.startsWith('Undo: close ')", timeout=15_000)
        page.click("#view-undo")
        page.locator(f".tile[data-tile-id='{B}'] .tile-close").click()      # during the undo's own rebuild
        page.wait_for_function(CLEAN, polling="raf", timeout=30_000)
        assert not errors, errors
    finally:
        ctx.close()


# ------------------------------------------------------------------------------------------------------ never the browser's own

SPY = "(() => { window.__vtCalls = 0; const o = document.startViewTransition; if (typeof o === 'function') document.startViewTransition = function (...a) { window.__vtCalls += 1; return o.apply(this, a); }; })()"


@pytest.fixture(scope="module")
def asking_server(tmp_path_factory):
    root, proc = _serve(tmp_path_factory, config="ui:\n  defaults:\n    layout_motion: view-transitions\n")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("asked", ["by nobody", "by the setting", "by the address"])
def test_no_view_transition_is_made_whoever_asks_for_one(server, asking_server, browser, asked):
    """While one plays, a press reaches no button (test_press_as_panels_move.py). An older configuration that names it still loads."""
    row = split("horizontal", [tile(A), tile(B)])
    ids = ids_of(row)
    ctx = browser.new_context(viewport={"width": 1500, "height": 1200})
    ctx.add_init_script(SPY)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        url = link(asking_server if asked == "by the setting" else server, row, ids)
        page.goto(url.replace("#view=", "&layout_motion=view-transitions#view=") if asked == "by the address" else url)
        for pid in ids:
            page.wait_for_selector(f".tile[data-tile-id='{pid}'] .js-plotly-plot", timeout=60_000)
        page.evaluate(ARM)
        page.locator(f".tile[data-tile-id='{B}'] .tile-close").click()
        page.wait_for_function("(id) => !document.querySelector(`.tile[data-tile-id='${id}']`) && window.__box.length > 0", arg=B)      # eased by the page
        page.evaluate("() => window.__box.forEach((a) => a.finish())")
        page.wait_for_function(CLEAN, polling="raf")
        assert page.evaluate("() => window.__vtCalls") == 0 and not errors, errors
    finally:
        ctx.close()
