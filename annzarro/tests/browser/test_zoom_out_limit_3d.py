"""How far a 3D Cell Plot can be zoomed out: twice the distance that shows it whole, by the wheel, the toolbar's zoom mode and a drag with Alt.

- That is twice the distance a plot opens at, and more for a flat or a long box or a narrow window: at the limit the whole box is in the picture.
- At the limit the wheel does nothing more, the page does not scroll, and one step in works at once.
- The limit holds after a change of the window's size and after a new drawing, for each plot of the page, and Reset camera is as before.
- A view stored farther out than the limit opens where it was stored: the picture, the plot's settings and a copied address have the same
  distance; so has a step back to it.
- No frame is drawn past the limit, by a burst of small steps, one very large one or a pinch; and at the limit nothing is drawn at all.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import math

import pytest

from annzarro.tests.browser.scroll_zoom import CAMERA_RESTED, CENTRE, DISTANCE
from annzarro.tests.browser.test_large_3d import DRAWN as LARGE_DRAWN, PID as LARGE, open_plot as open_large, server as large_server  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.browser.test_plot_options import A, B, _cfgs, _link, _settings, page, server  # noqa: F401
from annzarro.tests.ui_helpers import wait_until_settled

OPENING = math.sqrt(3) * 1.55                 # utils/scene-3d.js CLOUD_CAMERA
LIMIT = 2 * OPENING
Z = {"type": "obs", "key": "total_counts", "column": ""}
UP = {"x": 0, "y": 0, "z": 1}


def _plot(pid):
    return f'.tile[data-tile-id="{pid}"] .js-plotly-plot'


def _far(times):
    return {"eye": {k: round(1.55 * times, 4) for k in "xyz"}, "center": {"x": 0, "y": 0, "z": 0}, "up": UP}


def _length(camera):
    return math.dist([camera["eye"][k] for k in "xyz"], [camera["center"][k] for k in "xyz"])


#: the camera moves no more, frame after frame, and the page has recorded it (utils/scene-camera.js recordCamera)
AT_REST = """(s) => new Promise((done) => { let last = null, same = 0;
  const far = (c) => Math.hypot(c.eye.x - c.center.x, c.eye.y - c.center.y, c.eye.z - c.center.z);
  const look = (left) => { const g = document.querySelector(s), box = g && g._fullLayout && g._fullLayout.scene, sc = box && box._scene;
    if (!sc) return done(false);
    const now = far(sc.getCamera()); same = now === last && Math.abs(now - far(box.camera)) < 1e-6 ? same + 1 : 0; last = now;
    if (same > 12) return done(true);
    return left ? requestAnimationFrame(() => look(left - 1)) : done(false); };
  look(120); })"""
FRAMES = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"


def _rest(page, pid):
    """The distance drawn, once the camera rests."""
    until(page, AT_REST, _plot(pid), timeout=30)
    return page.evaluate(DISTANCE, _plot(pid))


def _open(page, server, **a):
    page.goto(_link(server, _cfgs(extra_a={"z": Z, "equalAspect": False, **a}, extra_b={"z": Z, "equalAspect": False})))
    for pid in (A, B):
        until(page, CAMERA_RESTED, _plot(pid), timeout=60)
    wait_until_settled(page)
    return _rest(page, A)


def _wheel(page, pid, dy, steps=30):
    box = page.evaluate(CENTRE, _plot(pid))
    page.mouse.move(box["x"], box["y"])
    for _ in range(steps):
        page.mouse.wheel(0, dy)
        page.evaluate(FRAMES)                 # Plotly makes a step by the time since the last
    return _rest(page, pid)


def _drag(page, pid, dy, alt=False):
    """One drag straight up or down over the scene."""
    box = page.evaluate(CENTRE, _plot(pid))
    if alt:
        page.keyboard.down("Alt")
    page.mouse.move(box["x"], box["y"] - dy / 2)
    page.mouse.down()
    page.mouse.move(box["x"], box["y"] + dy / 2, steps=12)
    page.mouse.up()
    if alt:
        page.keyboard.up("Alt")
    return _rest(page, pid)


def _at_limit(distance, limit=LIMIT):
    assert distance == pytest.approx(limit, rel=0.01), f"{distance / OPENING:.2f} times the opening distance"


def test_the_wheel_stops_at_twice_the_opening_distance_and_goes_in_again_at_once(page, server):
    assert _open(page, server) == pytest.approx(OPENING, rel=0.01)
    scrolled = "() => [scrollY, ...[...document.querySelectorAll('*')].filter(e => e.scrollTop).map(e => e.scrollTop)]"
    before = page.evaluate(scrolled)
    _at_limit(_wheel(page, A, 200))
    stored = _settings(page, A)["viewport3D"]
    _at_limit(_wheel(page, A, 200, steps=5))
    assert _settings(page, A)["viewport3D"] == stored, "a turn that moved nothing changed the stored view"
    assert page.evaluate(scrolled) == before, "the page scrolled under the plot"
    assert _wheel(page, A, -100, steps=1) < LIMIT * 0.99, "a step in did nothing"


@pytest.mark.parametrize("hand", ["zoom-mode", "alt"])
def test_a_drag_stops_there_too(page, server, hand):
    _open(page, server)
    if hand == "zoom-mode":
        page.evaluate("(s) => document.querySelector(s).querySelector('.modebar-btn[data-attr=\"scene.dragmode\"][data-val=\"zoom\"]').click()", _plot(A))
    out = 220 if _drag(page, A, 220, alt=hand == "alt") > OPENING else -220
    far = max(_drag(page, A, out, alt=hand == "alt") for _ in range(12))
    _at_limit(far)


def test_the_limit_holds_after_a_resize_and_a_new_drawing_and_for_each_plot(page, server):
    _open(page, server)
    page.set_viewport_size({"width": 1100, "height": 800})
    wait_until_settled(page)
    _at_limit(_wheel(page, A, 200))
    _at_limit(_wheel(page, B, 200))
    # a new drawing: another column on the third axis
    page.evaluate("""(id) => { const l = window.PanelManager.saveLayout(); l.panelConfigs[id].z = { type: 'obsm', key: 'X_umap', column: '0' };
        return window.PanelManager.restoreLayout ? window.PanelManager.restoreLayout(l) : window.PanelManager.loadLayout(l); }""", B)
    wait_until_settled(page)
    until(page, CAMERA_RESTED, _plot(B), timeout=60)
    assert _wheel(page, B, 200) < LIMIT * 1.01


@pytest.mark.parametrize("how", ["narrow", "hidden"])
def test_a_plot_that_was_very_small_for_a_while_has_its_limit_again(page, server, how):
    """A narrow window needs a camera farther out to show the whole box, a window without a width none at all: neither stays."""
    _open(page, server)
    tile = f'.tile[data-tile-id="{A}"]'
    if how == "narrow":
        page.set_viewport_size({"width": 480, "height": 900})
        wait_until_settled(page)
        page.set_viewport_size({"width": 1500, "height": 1000})
    else:
        page.evaluate("async (s) => { const g = document.querySelector(s); g.style.width = '0px'; await Plotly.Plots.resize(g).catch(() => {}); await Plotly.relayout(g, { 'width': 10 }); }", _plot(A))
        page.evaluate("async (s) => { const g = document.querySelector(s); g.style.width = ''; await Plotly.relayout(g, { 'width': null, 'autosize': true }); }", _plot(A))
    wait_until_settled(page)
    assert page.is_visible(tile)
    _at_limit(_wheel(page, A, 200))


#: the eight corners of the scene's box in the picture: how far the outermost stands from the middle (1: at the edge), and the window's shape
CORNERS = """(s) => { const sc = document.querySelector(s)._fullLayout.scene._scene, { projection, view, model } = sc.glplot.cameraParams;
  const by = (m, v) => [0, 1, 2, 3].map(r => m[r] * v[0] + m[4 + r] * v[1] + m[8 + r] * v[2] + m[12 + r] * v[3]);
  let most = 0; const ax = ['xaxis', 'yaxis', 'zaxis'].map(a => sc.fullSceneLayout[a].range);
  for (let i = 0; i < 8; i++) {
    const at = [0, 1, 2].map(k => ax[k][(i >> k) & 1] * sc.dataScale[k]), p = by(projection, by(view, by(model, [...at, 1])));
    most = Math.max(most, Math.abs(p[0] / p[3]), Math.abs(p[1] / p[3])); }
  return { most, window: [...sc.glplot.shape] }; }"""


@pytest.mark.parametrize("window", [(1500, 900), (900, 1000)], ids=["wide", "narrow"])
@pytest.mark.parametrize("box,times", [((1, 1, 1), 2), ((4.64, 4.64, 0.0464), 6.4), ((4.64, 0.464, 0.464), 4.6)], ids=["cube", "flat", "long"])
def test_the_whole_box_is_in_the_picture_at_the_limit(page, server, box, times, window, tmp_path):
    """Equal aspect draws a stack of thin sections as a flat box and a long cloud as a long one: at the opening distance their ends are cut off."""
    page.set_viewport_size({"width": window[0], "height": window[1]})
    _open(page, server)
    page.evaluate("([s, x, y, z]) => Plotly.relayout(document.querySelector(s), { 'scene.aspectmode': 'manual', 'scene.aspectratio': { x, y, z } })", [_plot(A), *box])
    far = _wheel(page, A, 200, steps=60)
    seen = page.evaluate(CORNERS, _plot(A))
    page.locator(_plot(A)).screenshot(path=str(tmp_path / "at-the-limit.png"))
    print("ZZ", box, "window", seen["window"], f"at the limit {far / OPENING:.2f} x, outermost corner {seen['most']:.2f}", tmp_path)
    assert 0.2 < seen["most"] < 0.75, seen
    if seen["window"][0] >= seen["window"][1]:
        assert far / OPENING == pytest.approx(times, rel=0.02)


def test_a_large_plot_has_the_limit_too_and_again_once_it_is_drawn_from_nothing(page, large_server):
    """Above ui.defaults.large_plot_points a new color clears the graph and makes its scene anew."""
    open_large(page, large_server)
    wait_until_settled(page)
    _at_limit(_wheel(page, LARGE, 200))
    page.evaluate("(s) => { window.__scene = document.querySelector(s)._fullLayout.scene._scene; }", _plot(LARGE))
    page.select_option(f'.tile[data-tile-id="{LARGE}"] select.axis-type-select[data-axis="color"]', "obs")
    until(page, "(s) => { const g = document.querySelector(s), f = g && g._fullLayout; return !!(f && f.scene && f.scene._scene && f.scene._scene !== window.__scene); }", _plot(LARGE), timeout=60)
    wait_until_settled(page)
    until(page, LARGE_DRAWN, _plot(LARGE), timeout=60)
    _at_limit(_wheel(page, LARGE, 200))
    page.keyboard.press("Control+z")
    wait_until_settled(page)
    until(page, LARGE_DRAWN, _plot(LARGE), timeout=60)
    assert _wheel(page, LARGE, 200) < LIMIT * 1.01
    page.set_viewport_size({"width": 1000, "height": 700})
    wait_until_settled(page)
    _at_limit(_wheel(page, LARGE, 200))


def test_reset_camera_goes_to_the_opening_distance(page, server):
    _open(page, server)
    _wheel(page, A, 200)
    page.evaluate("(s) => document.querySelector(s).querySelector('.modebar-btn[data-attr=\"resetDefault\"]').click()", _plot(A))
    assert _rest(page, A) == pytest.approx(OPENING, rel=0.01)


def test_a_view_stored_farther_out_is_drawn_where_it_was_stored(page, server):
    camera = _far(10)
    assert _open(page, server, viewport3D=camera) == pytest.approx(10 * OPENING, rel=0.01)
    assert _length(_settings(page, A)["viewport3D"]) == pytest.approx(10 * OPENING, rel=0.01)
    asked = page.evaluate("(s) => { const c = document.querySelector(s)._fullLayout.scene.camera; return { eye: c.eye, center: c.center }; }", _plot(A))
    assert _length(asked) == pytest.approx(10 * OPENING, rel=0.01)
    _at_limit(_wheel(page, A, 200, steps=5), 10 * OPENING)
    assert _wheel(page, A, -100, steps=1) < 9.99 * OPENING


def test_a_step_back_to_a_farther_view_draws_it_there(page, server):
    """The limit is that of the last view drawn: a farther one that comes later is not cut to it."""
    _open(page, server)
    page.evaluate("([s, c]) => Plotly.relayout(document.querySelector(s), { 'scene.camera': c })", [_plot(A), _far(10)])
    drawn = _rest(page, A)
    stored = _settings(page, A)["viewport3D"]
    assert (round(drawn / OPENING, 1), round(_length(stored) / OPENING, 1)) == (10.0, 10.0), "the picture and the stored view differ"
    # drawn anew at a near view, then again at the far one, as a step back does
    page.evaluate("""async ([s, near, far]) => { const gd = document.querySelector(s);
        for (const camera of [near, far]) await Plotly.react(gd, gd.data, { ...gd.layout, uirevision: Math.random(), scene: { ...gd.layout.scene, camera } }); }""",
                  [_plot(A), _far(1), _far(10)])
    assert _rest(page, A) == pytest.approx(10 * OPENING, rel=0.01)


#: from now on, at each frame of the page: the farthest distance the camera had; and every drawing of the scene, and every call that draws or styles
WATCH = """(s) => { const gd = document.querySelector(s), sc = () => gd._fullLayout.scene._scene; const w = window.__watch = { far: 0, frames: 0, draws: 0, points: 0, calls: [] };
  const far = () => { const c = sc().getCamera(); return Math.hypot(c.eye.x - c.center.x, c.eye.y - c.center.y, c.eye.z - c.center.z); };
  const each = () => { w.frames += 1; w.far = Math.max(w.far, far()); requestAnimationFrame(each); }; each();
  const pl = sc().glplot, was = pl.onrender; pl.onrender = function (...a) { w.draws += 1; w.far = Math.max(w.far, far()); return was && was.apply(this, a); };
  for (const name of ['drawArrays', 'drawElements']) { const o = pl.gl[name]; pl.gl[name] = function (...a) { w.points += 1; return o.apply(this, a); }; }
  for (const fn of ['relayout', 'react', 'newPlot', 'restyle', 'update']) { const o = Plotly[fn]; Plotly[fn] = function (g, ...a) { if (g === gd) w.calls.push(fn + ' ' + Object.keys(a[0] || {}).join(',')); return o.call(this, g, ...a); }; } }"""
WATCHED = "() => { const { far, frames, draws, points, calls } = window.__watch; return { far, frames, draws, points, calls }; }"


def _burst(page, pid, how):
    """One slip of the hand: a trackpad's run of small steps that dies away, one very large step, a pinch (the wheel with Control)."""
    box = page.evaluate(CENTRE, _plot(pid))
    page.mouse.move(box["x"], box["y"])
    if how == "one-large-step":
        return page.mouse.wheel(0, 20000)
    if how == "pinch":
        page.keyboard.down("Control")
    for i in range(60):
        page.mouse.wheel(0, 60 * 0.94 ** i + 2)
    if how == "pinch":
        page.keyboard.up("Control")


@pytest.mark.parametrize("large", [False, True], ids=["normal", "large"])
@pytest.mark.parametrize("how", ["momentum", "one-large-step", "pinch"])
def test_no_frame_is_past_the_limit_and_nothing_is_drawn_at_it(page, request, how, large):
    pid = LARGE if large else A
    if large:
        open_large(page, request.getfixturevalue("large_server"))
        wait_until_settled(page)
    else:
        _open(page, request.getfixturevalue("server"))
    _rest(page, pid)
    page.evaluate(WATCH, _plot(pid))
    for _ in range(4):
        _burst(page, pid, how)
        _rest(page, pid)
    way = page.evaluate(WATCHED)
    print("ZZ", how, "large" if large else "normal", "farthest frame", round(way["far"] / OPENING, 4), way)
    assert way["frames"] > 20 and way["draws"] > 0, way
    assert way["far"] <= LIMIT * 1.0001, f"a frame at {way['far'] / OPENING:.3f} times the opening distance"
    for _ in range(6):                            # to the end of the way, if the steps were small
        _wheel(page, pid, 400, steps=10)
    _at_limit(page.evaluate(DISTANCE, _plot(pid)))
    # the picture is at rest, the full one of a large plot too: then fifty events that move nothing
    page.evaluate("() => { window.__last = -1; window.__since = 0; }")
    until(page, "() => { const n = window.__watch.draws; if (n !== window.__last) { window.__last = n; window.__since = performance.now(); } return performance.now() - window.__since > 1500; }", timeout=30)
    before = page.evaluate(WATCHED)
    for _ in range(10):
        _wheel(page, pid, 120, steps=5)
    expect_stays(lambda: page.evaluate(WATCHED)["frames"] > 0, "a late drawing would come now", page=page, seconds=1.5)
    after = page.evaluate(WATCHED)
    print("ZZ at the limit", how, "large" if large else "normal", "frames", after["frames"] - before["frames"], "draws", after["draws"] - before["draws"],
          "gl", after["points"] - before["points"], "calls", after["calls"][len(before["calls"]):])
    assert (after["draws"], after["calls"]) == (before["draws"], before["calls"]), (before, after)
    assert _wheel(page, pid, -100, steps=1) < LIMIT * 0.99, "a step in did nothing"


def test_the_limit_costs_no_drawing(page, server):
    _open(page, server)
    page.evaluate("""(s) => { const gd = document.querySelector(s); window.__drawn = [];
        for (const fn of ['relayout', 'react', 'newPlot', 'restyle']) { const o = Plotly[fn]; Plotly[fn] = function (g, ...a) { if (g === gd) window.__drawn.push([fn, Object.keys(a[0] || {})]); return o.call(this, g, ...a); }; } }""", _plot(A))
    _wheel(page, A, 200)
    drawn = [d for d in page.evaluate("() => window.__drawn") if d[1] != ["scene.annotations"]]
    assert drawn == [], json.dumps(drawn)
