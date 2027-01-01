"""The axis lines, tick labels and titles of a 3D plot are drawn whole in every frame.

A frame with translucent points ends with the depth of the canvas locked. The next one asks to clear it, in vain while it is locked: its
axes are then drawn against their own depth of the frame before and lose single pixels, where the browser keeps the canvas between frames.

- As a plot opens, while it is turned: every frame begins with the depth cleared.
- The picture itself: the dark pixels of the canvas are those of the same view drawn over a cleared depth, as opened and while turning. The
  canvas is kept between frames here in every engine, as Safari has it.
- An exported image is read from a frame that began with the depth cleared, the second export too: the copies share one canvas.
- A large plot, whose legend is drawn before its points; a scene that Plotly makes anew for another projection.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.scroll_zoom import CAMERA_RESTED
from annzarro.tests.browser.test_large_3d import GD as LARGE, link as large_link, server as large_server  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_plot_options import A, B, _cfgs, _link, page, server  # noqa: F401
from annzarro.tests.ui_helpers import wait_until_settled

Z = {"type": "obs", "key": "total_counts", "column": ""}
SOFT = {"z": Z, "equalAspect": False, "autoPointSize": False, "pointSize": 5, "pointOpacity": 0.5}
#: before the page's scripts: each clear of a canvas' depth, 1 where it was writable; `read` is that of the frame an image was read from
WATCH = """(keep) => { window.__clears = []; window.__read = []; const real = HTMLCanvasElement.prototype.getContext, seen = new WeakSet();
  HTMLCanvasElement.prototype.getContext = function (kind, want) {
    const gl = real.call(this, kind, keep && /webgl/.test(kind) ? { ...want, preserveDrawingBuffer: true } : want);
    if (!gl || !/webgl/.test(kind) || seen.has(gl)) return gl;
    seen.add(gl);
    const { clear, readPixels } = gl; let last = 1;
    const onCanvas = () => gl.getParameter(gl.FRAMEBUFFER_BINDING) === null;
    gl.clear = (bits) => { if ((bits & gl.DEPTH_BUFFER_BIT) && onCanvas()) window.__clears.push(last = gl.getParameter(gl.DEPTH_WRITEMASK) ? 1 : 0); return clear.call(gl, bits); };
    gl.readPixels = (...a) => { if (onCanvas() && a[2] === gl.drawingBufferWidth) window.__read.push(last); return readPixels.apply(gl, a); };
    return gl; }; }"""
#: the dark gray pixels on the scene's canvas as it stands, and in the same view drawn once more over a depth that is surely cleared
DARK = """async (s) => { const plot = document.querySelector(s)._fullLayout.scene._scene.glplot, gl = plot.gl, w = gl.drawingBufferWidth, h = gl.drawingBufferHeight;
  const frames = async (n) => { for (let i = 0; i < n; i++) await new Promise((r) => requestAnimationFrame(r)); };
  const count = () => { const b = new Uint8Array(4 * w * h); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, b); let n = 0;
    for (let i = 0; i < b.length; i += 4) { const hi = Math.max(b[i], b[i + 1], b[i + 2]); if (b[i + 3] > 200 && hi < 140 && hi - Math.min(b[i], b[i + 1], b[i + 2]) < 25) n++; } return n; };
  const eye = () => JSON.stringify(document.querySelector(s)._fullLayout.scene._scene.getCamera());
  for (let was = '', i = 0; i < 60 && was !== eye(); i++) { was = eye(); await frames(4); }
  const shown = count(); gl.depthMask(true); plot.redraw(); return [shown, count()]; }"""
CLEARS = "() => window.__clears.splice(0)"


def _plot(pid):
    return f'.tile[data-tile-id="{pid}"] .js-plotly-plot'


def _open(page, server, keep=False):
    page.add_init_script(f"({WATCH})({'true' if keep else 'false'})")
    page.goto(_link(server, _cfgs(extra_a=SOFT, extra_b=SOFT)))
    for pid in (A, B):
        until(page, CAMERA_RESTED, _plot(pid), timeout=60)
    wait_until_settled(page)
    _translucent(page, _plot(A))


def _centre(page, plot):
    r = page.evaluate("(s) => { const r = document.querySelector(s)._fullLayout.scene._scene.container.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }", plot)
    return r


def _turn(page, plot, look=lambda: None):
    x, y = _centre(page, plot)
    page.mouse.move(x, y)
    page.mouse.down()
    for i in range(1, 7):
        page.mouse.move(x + 7 * i, y + 3 * i, steps=3)
        look()
    page.mouse.up()


def _translucent(page, plot):
    """The frames of an opaque plot leave the depth writable: nothing would be asked here."""
    seen = page.evaluate("(s) => document.querySelector(s)._fullData.map((t) => (t.opacity ?? 1) * (t.marker && Number.isFinite(t.marker.opacity) ? t.marker.opacity : 1))", plot)
    assert min(seen) < 1, seen


def _all_cleared(page, what):
    clears = page.evaluate(CLEARS)
    assert clears and all(clears), f"{what}: {clears.count(0)} of {len(clears)} frames began over the depth of the frame before"


def test_every_frame_begins_with_the_depth_cleared(page, server):
    _open(page, server)
    _all_cleared(page, "as opened")
    _turn(page, _plot(A))
    wait_until_settled(page)
    _all_cleared(page, "turned")


def test_a_scene_made_anew_by_plotly_the_same(page, server):
    _open(page, server)
    before = page.evaluate_handle("(s) => document.querySelector(s)._fullLayout.scene._scene.glplot", _plot(A))
    page.evaluate("(s) => Plotly.relayout(document.querySelector(s), { 'scene.camera.projection.type': 'orthographic' })", _plot(A))
    until(page, "([s, old]) => { const now = document.querySelector(s)._fullLayout.scene._scene.glplot; return !!now && now !== old && now.objects.length > 0; }", [_plot(A), before])
    until(page, CAMERA_RESTED, _plot(A), timeout=60)
    page.evaluate(CLEARS)
    _turn(page, _plot(A))
    wait_until_settled(page)
    _all_cleared(page, "turned")


def test_the_axes_are_whole_as_opened_and_while_turning(page, server):
    _open(page, server, keep=True)
    seen = [page.evaluate(DARK, _plot(A))]
    _turn(page, _plot(A), lambda: seen.append(page.evaluate(DARK, _plot(A))))
    assert min(whole for _, whole in seen) > 200, f"no axes to look at: {seen}"
    assert [shown for shown, _ in seen] == [whole for _, whole in seen], f"dark pixels shown | of the same view, whole: {seen}"


def test_an_image_is_read_from_a_frame_with_the_depth_cleared(page, server):
    _open(page, server)
    for pid in (A, B):
        page.evaluate("() => { window.__read = []; }")
        page.evaluate("""async (s) => { const { fullImage } = await import('/static/js/utils/plot-export.js');
          return (await fullImage(document.querySelector(s), { format: 'png', width: 600, height: 400, scale: 1 })).length; }""", _plot(pid))
        read = page.evaluate("() => window.__read")
        assert read and all(read), f"the image of {pid}: {read}"


def test_a_large_plot_the_same(page, large_server):
    page.add_init_script(f"({WATCH})(false)")
    page.goto(large_link(large_server, autoPointSize=False, pointSize=5, pointOpacity=0.5))
    until(page, CAMERA_RESTED, LARGE, timeout=60)
    wait_until_settled(page)
    _translucent(page, LARGE)
    _all_cleared(page, "as opened")
    _turn(page, LARGE)
    wait_until_settled(page)
    _all_cleared(page, "turned")
