"""Flip x, y and z in Plot options for a 3D Cell or Gene Plot (operator, 2026-12-03).

In 3D, Flip x and Flip y reverse scene.xaxis and scene.yaxis and Flip z (shown in 3D only) reverses scene.zaxis. A flip switched on a
drawn 3D plot is a relayout: the points are not redrawn (no Plotly.newPlot or react, the same trace arrays) and the camera stays.
Flip z travels in a link and in a panel set, and a 2D plot has no Flip z.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import time

import pytest

from annzarro.tests.browser.test_cell_gene_panel import _save_set  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import (  # noqa: F401  (fixtures and helpers)
    A, B, GD, _cfgs, _link, _menu, page, server)

Z = {"type": "obs", "key": "total_counts", "column": ""}
DRAWN_3D = """(id) => { const gd = (%s)(id); return !!(gd && gd._fullLayout && gd._fullLayout.scene && gd._fullLayout.scene.zaxis
    && gd._fullLayout.scene.zaxis.range && gd.data && gd.data.some(t => t.type === 'scatter3d' && t.x && t.x.length > 1)); }""" % GD
# Plotly keeps a scene axis's range as [low, high] and says the direction in `autorange` ('reversed'); the drawing is mirrored (see test_the_points_are_drawn_mirrored)
REV = "([id, a]) => (%s)(id)._fullLayout.scene[a + 'axis'].autorange === 'reversed'" % GD
EYE = "(id) => { const e = (%s)(id)._fullLayout.scene.camera.eye; return [e.x, e.y, e.z]; }" % GD


def _open_3d(page, server, **extra):
    page.goto(_link(server, _cfgs(extra_a={"z": Z, **extra})))
    page.wait_for_function(DRAWN_3D, arg=A, timeout=60000)


def _reversed(page, axis, pid=A):
    return page.evaluate(REV, [pid, axis])


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_each_flip_reverses_its_scene_axis_and_only_that_one(page, server, axis):
    _open_3d(page, server)
    assert not any(_reversed(page, a) for a in "xyz")
    _menu(page, A, "axes")
    assert page.is_enabled(f"#flip-{axis}-{A}")
    page.check(f"#flip-{axis}-{A}")
    until(page, REV, [A, axis], timeout=15)
    assert [_reversed(page, a) for a in "xyz"] == [a == axis for a in "xyz"]
    assert page.evaluate("([id, k]) => PanelManager.getPanel(id).getConfig()[k]", [A, "flip" + axis.upper()]) is True
    page.uncheck(f"#flip-{axis}-{A}")
    until(page, "([id, a]) => (%s)(id)._fullLayout.scene[a + 'axis'].autorange === true" % GD, [A, axis], timeout=15)


def test_a_flip_keeps_the_camera_and_redraws_nothing(page, server):
    _open_3d(page, server)
    # the 2D plot beside it has had its own first draw: the count below is of every plot's
    until(page, "(id) => { const gd = (%s)(id); return !!gd && (gd.data || []).some(t => t.x && t.x.length > 1); }" % GD, B)
    # a camera the user turned to, and a count of every full draw from now on
    page.evaluate("""(id) => { const gd = (%s)(id); window.__draws = 0;
        for (const f of ['newPlot', 'react']) { const o = Plotly[f]; Plotly[f] = function (...a) { window.__draws++; return o.apply(this, a); }; }
        window.__first = gd.data[0]; window.__x = gd.data[0].x;
        return Plotly.relayout(gd, { 'scene.camera.eye': { x: 0.4, y: -1.9, z: 0.7 } }); }""" % GD, A)
    eye = page.evaluate(EYE, A)
    assert abs(eye[1] + 1.9) < 1e-6
    _menu(page, A, "axes")
    for axis in "xyz":
        page.check(f"#flip-{axis}-{A}")
    until(page, "(id) => [...'xyz'].every(a => (%s)(id)._fullLayout.scene[a + 'axis'].autorange === 'reversed')" % GD, A, timeout=15)
    assert all(abs(a - b) < 1e-6 for a, b in zip(page.evaluate(EYE, A), eye)), "the camera stays where the user put it"
    assert page.evaluate("() => window.__draws") == 0, "no full draw"
    assert page.evaluate("(id) => (%s)(id).data[0] === window.__first && (%s)(id).data[0].x === window.__x" % (GD, GD), A), "the points are the same arrays"


def test_flip_z_is_shown_in_3d_only_and_x_y_are_enabled_there(page, server):
    page.goto(_link(server, _cfgs()))
    page.wait_for_selector(f".tile[data-tile-id='{A}'] .js-plotly-plot", timeout=60000)
    _menu(page, A, "axes")
    assert page.is_visible(f"#flip-y-{A}")
    assert not page.is_visible(f"#flip-z-{A}"), "a 2D plot has no Flip z"
    _open_3d(page, server)
    _menu(page, A, "axes")
    assert page.is_visible(f"#flip-z-{A}") and page.is_enabled(f"#flip-z-{A}")
    assert page.is_enabled(f"#flip-x-{A}") and page.is_enabled(f"#flip-y-{A}")


def test_flip_z_comes_back_from_a_link(page, server):
    _open_3d(page, server, flipZ=True, flipX=True)
    assert [_reversed(page, a) for a in "xyz"] == [True, False, True]
    assert page.evaluate("(id) => PanelManager.getPanel(id).getConfig().flipZ", A) is True
    # the saved layout carries it
    layout = page.evaluate("() => JSON.stringify(PanelManager.saveLayout())")
    assert '"flipZ":true' in layout.replace(" ", "")


def test_flip_z_comes_back_from_a_panel_set(page, server):
    _open_3d(page, server, flipZ=True)
    name = f"flip3d-set-{int(time.time() * 1000)}"
    _save_set(page, name)
    page.click("#btn-load-session")
    page.locator(f".session-card[data-session-name='{name}'] .session-add-closed").first.click()
    until(page, "() => PanelManager.getAllPanels().filter(p => p.getType() === 'cell-plot').length > 2", timeout=30)
    added = page.evaluate("""([a, b]) => PanelManager.getAllPanels().filter(p => p.getType() === 'cell-plot' && p.getId() !== a && p.getId() !== b)
        .map(p => ({ id: p.getId(), z: !!p.getConfig().z, flipZ: p.getConfig().flipZ === true }))""", [A, B])
    assert any(p["z"] and p["flipZ"] for p in added), added
    # the added plot is closed (a set added closed draws nothing); what it holds is the setting, which draws as the link test shows


MIRROR = """async ([axis, flip]) => {
  const div = document.createElement('div'); div.style.cssText = 'position:fixed;left:0;top:0;width:400px;height:400px;z-index:99999;background:#fff'; document.body.appendChild(div);
  const d = { x: [0, 0], y: [0, 0], z: [0, 0] }; d[axis] = [0, 3];
  const r = [-0.2, 3.2];
  const sc = { xaxis: { visible: false, range: r }, yaxis: { visible: false, range: r }, zaxis: { visible: false, range: r }, aspectmode: 'cube',
    camera: { eye: axis === 'z' ? { x: 0, y: -2.5, z: 0.0001 } : { x: 0, y: 0, z: 2.5 }, up: axis === 'z' ? { x: 0, y: 0, z: 1 } : { x: 0, y: 1, z: 0 }, projection: { type: 'orthographic' } } };
  await Plotly.newPlot(div, [{ type: 'scatter3d', mode: 'markers', x: d.x, y: d.y, z: d.z, marker: { size: 30, color: ['rgb(255,0,0)', 'rgb(0,0,255)'] } }],
    { width: 400, height: 400, margin: { l: 0, r: 0, t: 0, b: 0 }, scene: sc }, { displayModeBar: false });
  if (flip) await Plotly.relayout(div, { ['scene.' + axis + 'axis.autorange']: 'reversed' });
  const img = new Image(); img.src = await Plotly.toImage(div, { format: 'png', width: 400, height: 400 }); await img.decode();
  const c = document.createElement('canvas'); c.width = 400; c.height = 400; const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const px = g.getImageData(0, 0, 400, 400).data; let rx = 0, rn = 0, bx = 0, bn = 0, ry = 0, by = 0;
  for (let i = 0; i < px.length; i += 4) { const x = (i / 4) % 400, y = Math.floor(i / 4 / 400);
    if (px[i] > 200 && px[i + 1] < 80 && px[i + 2] < 80) { rx += x; ry += y; rn++; } if (px[i + 2] > 200 && px[i] < 80 && px[i + 1] < 80) { bx += x; by += y; bn++; } }
  Plotly.purge(div); div.remove();
  return { red: [rx / (rn || 1), ry / (rn || 1)], blue: [bx / (bn || 1), by / (bn || 1)] }; }"""


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_the_points_are_drawn_mirrored_by_a_reversed_scene_axis(page, server, axis):
    """The bundle's 3D honours autorange 'reversed': the first and last point change places along the axis."""
    _open_3d(page, server)
    plain = page.evaluate(MIRROR, [axis, False])
    flipped = page.evaluate(MIRROR, [axis, True])
    i = 0 if axis == "x" else 1          # x runs along the screen's x; y and z along its y
    assert (plain["red"][i] < plain["blue"][i]) != (flipped["red"][i] < flipped["blue"][i]), (plain, flipped)


FLIPPED = """async () => {
  const X = await import('/static/js/utils/plot-export.js');
  const { withScenePoints } = await import('/static/js/utils/scene-points.js');      // the markers AnnZarro draws
  const div = document.createElement('div'); div.id = 'flipped3d';
  div.style.cssText = 'position:fixed;left:0;top:0;width:400px;height:300px;background:#fff;z-index:99999';
  document.body.appendChild(div);
  const axis = { visible: false, range: [-2, 2] };
  // a red marker at x = +1 and a blue one at x = -1, seen from +z with x to the right: flipped, red is drawn on the left
  await Plotly.newPlot(div, [{ type: 'scatter3d', mode: 'markers', x: [1, -1], y: [0, 0], z: [0, 0], text: ['p0', 'p1'], hoverinfo: 'text',
      marker: { size: 40, color: ['rgb(255,0,0)', 'rgb(0,0,255)'] } }],
    withScenePoints({ width: 400, height: 300, margin: { l: 0, r: 0, t: 0, b: 0 },
      scene: { xaxis: { ...axis, autorange: 'reversed', range: undefined }, yaxis: axis, zaxis: axis, aspectmode: 'cube',
               camera: { eye: { x: 0, y: 0, z: 2.2 }, up: { x: 0, y: 1, z: 0 }, projection: { type: 'orthographic' } } } }), { displayModeBar: false });
  window.__ev = { hover: 0, last: null };
  div.on('plotly_hover', (e) => { window.__ev.hover++; window.__ev.last = e.points[0].pointNumber; });
  const image = await X.exportImageData(div, 'full', { format: 'png', width: 400, height: 300, scale: 1, transparent: true });
  const img = new Image(); img.src = image; await img.decode();
  const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const at = (x, y) => Array.from(g.getImageData(x, y, 1, 1).data);
  return { w: c.width, h: c.height, left: at(Math.round(c.width * 0.25), Math.round(c.height / 2)), right: at(Math.round(c.width * 0.75), Math.round(c.height / 2)), corner: at(2, 2) };
}"""


def test_a_flipped_3d_axis_hovers_and_exports_where_it_draws(page, server):
    """Hover (and so the click, which reads the same pick) finds the point where the flipped axis draws it, and a transparent export draws it there too."""
    _open_3d(page, server)
    got = page.evaluate(FLIPPED)
    w, h = got["w"], got["h"]
    assert got["left"][0] > 200 and got["left"][2] < 80 and got["left"][3] == 255, f"red is on the left once x is flipped: {got}"
    assert got["right"][2] > 200 and got["right"][0] < 80 and got["right"][3] == 255, f"blue on the right: {got}"
    assert got["corner"][3] == 0, f"a transparent background elsewhere: {got}"
    box = page.locator("#flipped3d").bounding_box()
    x, y = box["x"] + box["width"] * 0.25, box["y"] + box["height"] / 2
    page.mouse.move(x - 8, y)
    page.mouse.move(x, y)
    until(page, "() => window.__ev.hover > 0", timeout=15)
    # the pick is the point drawn there (the click handler reads the same pick): the red one, number 0, not the blue one
    assert page.evaluate("() => window.__ev.last") == 0
    page.mouse.move(box["x"] + box["width"] * 0.75 - 8, y)
    page.mouse.move(box["x"] + box["width"] * 0.75, y)
    until(page, "() => window.__ev.last === 1", timeout=15)
