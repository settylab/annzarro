"""A headless export never writes a thinned (preview) picture of a large plot.

A large plot previews on its open (every k-th point, ``data-az-lod`` ``preview``) and a large 3D plot while it turns; the full picture
follows when the level of detail settles. An export reads the plot's canvases and draws an off-screen clone, so it must never run
in a preview. These tests hold that for the headless route (static/js/app/headless.js):

1. ``status``/``settled`` do not call a plot final while it still shows its preview, and ``settled`` does not wait out the settle clock:
   a run forces the full frame (the clock is set to ten minutes here, so a wait on it would fail by timeout).
2. ``exportPanel`` taken straight from a preview (2D: the open; 3D: a turn) first draws the full picture, and the off-screen clone it
   exports holds every point (the clone's point traces add up to the dataset's 200 cells) and is not itself in a preview.
3. The export taken in the preview and the export taken after the full picture was confirmed are the same image.
4. Data-level sampling is not a preview: a view of one part of the cells exports as designed, with its coverage notice in the image.

The committed 200-cell fixture is served with ``large_plot_points`` 100 (every plot is large) and the level of detail's minimum
lowered by the test, as test_gesture_lod.py and test_large_3d.py do.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import base64
import json
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_large_3d as large3d  # noqa: E402
from annzarro.tests.browser.test_axis_title_restore import _start  # noqa: E402
from annzarro.tests.browser.test_gesture_lod import GD, PID, STATE, COUNTERS, page, server  # noqa: E402,F401  (fixtures)
from annzarro.tests.browser.test_gl_scene import DRAWN, _link  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CELLS = 200          # the fixture's cells
CLOCK = 600000       # the level of detail's settle clock: ten minutes, so only a forced full frame ends a preview in time

SET_CLOCK = """async ([id, config]) => { const { Config } = await import('/static/js/config.js');
    Object.assign(Config.DEFAULTS, config); await window.PanelManager.getPanel(id).refreshPlot(); }"""
OPEN = "([doc, opts]) => window.annzarroHeadless.open(doc, opts)"
SETTLED = "([ids, opts]) => window.annzarroHeadless.settled(ids, opts)"
STATUS = "(ids) => window.annzarroHeadless.status(ids)"
# every image the export draws off screen: the plot the page holds in the preview is the main one; the clone is what is exported
CAPTURE = """([pid]) => { const P = Plotly; const orig = P.Snapshot.toSVG; window.__clones = [];
    const main = document.querySelector(`.tile[data-tile-id="${pid}"] .js-plotly-plot`);
    P.Snapshot.toSVG = function (gd, ...a) {
      const scene = gd._fullLayout._plots && gd._fullLayout._plots.xy && gd._fullLayout._plots.xy._scene;
      window.__clones.push({ isMain: gd === main, main: main.dataset.azLod,
        points: gd.data.filter((t) => t.meta === 'az-points').reduce((s, t) => s + (t.x || []).length, 0),
        lod: scene && scene.lod ? scene.lod.state : null });
      return orig.call(this, gd, ...a);
    }; window.__restoreSvg = () => { P.Snapshot.toSVG = orig; }; }"""
# every change of the plot's level of detail while an export runs, with what was going on: lod events, Plotly calls on the plot, settle calls, camera
TIMELINE = """([g]) => { const gd = document.querySelector(g); const t0 = performance.now(); const log = window.__lodTimeline = [];
    const at = () => Math.round(performance.now() - t0);
    const cam = () => { const sc = gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene._scene; const c = sc && sc.getCamera && sc.getCamera(); return c ? [c.eye.x, c.eye.y, c.eye.z].map((v) => +v.toFixed(5)).join(',') : null; };
    const note = (what, extra) => log.push(`${at()}ms ${what}${extra ? ' ' + extra : ''}`);
    note('start', `${gd.dataset.azLod} cam=${cam()}`);
    new MutationObserver(() => note('data-az-lod ->', `${gd.dataset.azLod} cam=${cam()}`)).observe(gd, { attributes: true, attributeFilter: ['data-az-lod'] });
    gd.on('plotly_lod', (e) => note('plotly_lod', `${e.state} stride=${e.stride} shown=${e.shown}`));
    for (const ev of ['webglcontextlost', 'webglcontextrestored']) gd.addEventListener(ev, () => note(ev), true);
    gd.on('plotly_relayout', (e) => note('plotly_relayout', Object.keys(e || {}).join(',')));
    for (const name of ['relayout', 'react', 'newPlot', 'update', 'redraw', 'restyle']) {
      const orig = Plotly[name];
      Plotly[name] = function (target, ...a) { if (target === gd) note(`Plotly.${name}(main)`, (new Error().stack || '').split('\\n').slice(2, 5).map((l) => l.trim().replace(/^at /, '').replace(/\\(.*\\//, '(')).join(' < ')); return orig.call(this, target, ...a); };
    }
    const lod = gd.__azLod; if (lod && lod.settle) { const s = lod.settle; lod.settle = function () { note('settle()', `state=${gd.dataset.azLod}`); return s.apply(this, arguments); }; }
    window.__lodDone = () => note('toSVG of the clone', `main=${gd.dataset.azLod} cam=${cam()}`); }"""
EXPORT = "([id, opts]) => window.annzarroHeadless.exportPanel(id, opts)"


def _doc(url, store, **view):
    enc = url.split("#view=")[1]
    shown = json.loads(base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)))
    shown.update(view)
    return {"name": "headless full", "dataset": store, "view": shown}


def _start_2d_preview(page, server, **view):
    """The plot opened in its preview: the level of detail's clock is long, so the preview stays until something ends it."""
    root, store = server
    url = _link(root, store)
    page.goto(url)
    until(page, DRAWN, ["%s" % GD, True], timeout=60)
    page.evaluate(SET_CLOCK, [PID, {"LOD_MIN_POINTS": 100, "LOD_BUDGET": 60, "LOD_SETTLE_MS": CLOCK}])
    until(page, DRAWN, [GD, True], timeout=60)
    assert page.evaluate(STATE, GD) == "preview", "the open previews: the test needs a preview to export from"
    return _doc(url, store, **view)


def test_status_does_not_call_a_plot_final_while_it_shows_its_preview(page, server):
    _start_2d_preview(page, server)
    got = page.evaluate(STATUS, [PID])
    assert any(w["panel"] == PID and "all points" in w["why"] for w in got["waiting"]), got


def test_settled_forces_the_full_frame_and_does_not_wait_for_the_settle_clock(page, server):
    doc = _start_2d_preview(page, server)
    assert page.evaluate(OPEN, [doc, {"dataset": doc["dataset"]}])["status"] == "success"
    done = page.evaluate(SETTLED, [[PID], {"timeoutMs": 90000}])      # the clock is ten minutes: only a forced frame can end it
    assert done["ok"] is True and done["panels"][PID]["state"] == "ready", done
    c = page.evaluate(COUNTERS, GD)
    assert c["state"] == "full" and c["shown"] == c["total"], c


def test_an_export_taken_in_the_preview_holds_every_point_and_equals_the_one_after_it(page, server):
    _start_2d_preview(page, server)
    page.evaluate(CAPTURE, [PID])
    first = page.evaluate(EXPORT, [PID, {"formats": ["png"]}])         # straight from the preview: no settled() first
    assert first["png"].startswith("data:image/png;base64,"), first
    seen = page.evaluate("() => window.__clones")
    assert len(seen) == 1 and seen[0]["isMain"] is False, seen
    assert seen[0]["main"] == "full", "the plot on the page drew its full picture before the export read it"
    assert seen[0]["points"] == CELLS, "the exported clone holds every cell, not every 4th"
    assert seen[0]["lod"] in (None, "off"), "and is not itself in a preview"
    c = page.evaluate(COUNTERS, GD)
    assert c["shown"] == c["total"], c
    again = page.evaluate(EXPORT, [PID, {"formats": ["png"]}])         # after the full picture was confirmed
    assert again["png"] == first["png"], "the same image: the preview made no difference"
    page.evaluate("() => window.__restoreSvg()")


def test_a_3d_plot_whose_camera_is_still_gliding_is_in_full_when_the_export_draws(page, server3d):
    """The camera lags its target by a few frames: one forced full frame is put back into the preview by the glide that follows."""
    _start_3d_turning(page, server3d)
    page.evaluate(CAPTURE, [large3d.PID])
    got = page.evaluate("""async ([g, id]) => { const gd = document.querySelector(g); const c = gd._fullLayout.scene.camera.eye;
        await Plotly.relayout(gd, { 'scene.camera.eye': { x: c.x * 0.97, y: c.y * 1.03, z: c.z } });      // the camera starts to glide now
        return window.annzarroHeadless.exportPanel(id, { formats: ['png'] }); }""", [large3d.GD, large3d.PID])
    assert got["png"].startswith("data:image/png;base64,"), got
    clone = page.evaluate("() => window.__clones")[0]
    assert clone["main"] == "full", f"the page's plot was back in its preview when the export drew: {clone}"
    page.evaluate("() => window.__restoreSvg()")


def test_a_3d_plot_that_never_draws_in_full_is_refused_not_exported_as_a_preview(page, server3d):
    _start_3d_turning(page, server3d)
    # the scene is held in its preview: asking it for the full frame does nothing; the wait is cut short for the test
    page.evaluate("(g) => { window.__azDrawnInFullMs = 400; document.querySelector(g).__azLod.settle = () => {}; }", large3d.GD)
    got = page.evaluate(EXPORT, [large3d.PID, {"formats": ["png"]}])
    assert "png" not in got and "did not finish drawing in full" in got.get("refused", ""), got
    assert page.evaluate(STATE, large3d.GD) == "preview", "the plot was held in its preview throughout"


def test_a_view_of_part_of_the_cells_exports_as_designed_with_its_coverage_notice(page, server):
    root, store = server
    url = _link(root, store)
    doc = _doc(url, store, subset={"n": 50, "seed": 0})
    page.goto(f"{root}/?dataset_path={store}")
    page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
    assert page.evaluate(OPEN, [doc, {"dataset": store}])["status"] == "success"
    done = page.evaluate(SETTLED, [[PID], {"timeoutMs": 90000}])
    assert done["ok"] is True and done["panels"][PID]["state"] == "ready", done
    page.evaluate(CAPTURE, [PID])
    got = page.evaluate(EXPORT, [PID, {"formats": ["svg"]}])
    clone = page.evaluate("() => window.__clones")[0]
    assert 0 < clone["points"] < CELLS, "a part of the cells is the plot as designed, not a preview"
    assert "not in part 1 of 4" in got["svg"], "the coverage notice is in the image"
    page.evaluate("() => window.__restoreSvg()")


@pytest.fixture(scope="module")
def server3d(tmp_path_factory):
    proc, root = _start(tmp_path_factory.mktemp("home"), 100)
    yield root
    proc.terminate()
    proc.wait(10)


def _start_3d_turning(page, root):
    url = large3d.link(root, large3d.CELL_TYPE)
    page.goto(url)
    until(page, large3d.DRAWN, large3d.GD, timeout=60)
    page.evaluate(SET_CLOCK, [large3d.PID, {"LOD3D_MIN_POINTS": 100, "LOD3D_BUDGET": 60, "LOD_SETTLE_MS": CLOCK}])
    until(page, large3d.DRAWN, large3d.GD, timeout=60)
    page.evaluate(large3d.TURN, large3d.GD)      # turning it; with the clock at ten minutes the preview stays until something ends it
    until(page, "(g) => document.querySelector(g).dataset.azLod === 'preview'", large3d.GD, timeout=30)
    assert page.evaluate(STATE, large3d.GD) == "preview", "the plot is turning: the test needs a preview to export from"
    return _doc(url, large3d.plot_mode.STORE)


def test_a_3d_plot_that_is_turning_is_not_final_and_exports_every_point(page, server3d):
    doc = _start_3d_turning(page, server3d)
    got = page.evaluate(STATUS, [large3d.PID])
    assert any(w["panel"] == large3d.PID and "all points" in w["why"] for w in got["waiting"]), got
    page.evaluate(CAPTURE, [large3d.PID])
    page.evaluate(TIMELINE, [large3d.GD])
    page.evaluate("() => { const o = Plotly.Snapshot.toSVG; Plotly.Snapshot.toSVG = function (...a) { window.__lodDone(); return o.apply(this, a); }; }")
    first = page.evaluate(EXPORT, [large3d.PID, {"formats": ["png"]}])
    assert first["png"].startswith("data:image/png;base64,"), first
    clone = page.evaluate("() => window.__clones")[0]
    timeline = page.evaluate("() => window.__lodTimeline")
    assert clone["isMain"] is False and clone["main"] == "full", f"{clone}; level of detail of the page's plot during the export: {timeline}"
    assert clone["points"] == CELLS, "every cell is in the exported 3D picture"
    c = page.evaluate("(g) => { const l = document.querySelector(g).__azLod; return { shown: l.shown, total: l.total }; }", large3d.GD)
    assert c["shown"] == c["total"], c
    page.evaluate("() => window.__restoreSvg()")
    assert doc["view"]
