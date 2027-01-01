"""The WebGL canvas of an export (operator, 2026-12-10): its pixel ratio is chosen by the action, never by the screen.

1.  Export downloads, Copy at export size and the headless path draw the copy's WebGL layers at Scale: the same image on a 1x and a 2x screen.
2.  Copy at size on screen (Ctrl/Cmd+C) draws them at Scale x the screen's device pixel ratio.
3.  A 2x export has sharper points than the 1x one scaled up.
4.  A canvas the browser cannot draw (or the memory check refuses) is refused cleanly for a download and for Copy at export size, with nothing
    copied; Copy at size on screen falls back to the image as shown, and says so.

WIDE / LINUX-SENSITIVE: WebGL, so the rasterization differs by GPU driver; the checks compare one machine with itself.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_plot_options as po  # noqa: E402
from annzarro.tests.browser.test_export_on_screen import POP, TOTAL  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve, until  # noqa: E402
from annzarro.tests.browser.test_plot_options import server  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_refresh_reads_the_file_again import _pixels  # noqa: E402
from annzarro.tests.browser.test_render_drift import browser  # noqa: E402,F401  (fixture)

# The 3D copy on a 1x and a 2x screen: the WebGL ratio, the scene and the image size are asserted exactly. The pixels are compared with this much room: the
# axis text of a 3D scene (gl3d, vectorize-text) is rasterized into a 2D canvas, and its glyph outlines follow Linux font hinting at the screen's scale
# (measured on CI: 1.9e-5 of the image, edges of the axis labels only; 0 on the Mac). Everything else in the image is identical, and two copies on the
# same screen are bit-identical, which is asserted as well. The measure is the blurred accumulated distance (_distance, 3 x 3 box blur).
GL_TEXT_HINTING_TOL = 1e-4

PLOT = f".tile[data-tile-id='{po.A}'] .js-plotly-plot"
COPY_ON_SCREEN = f"{POP} .az-pop-copy-btn >> text=/^Copy at size on screen$/"
COPY_AT_EXPORT = f"{POP} .az-pop-copy-btn >> text=/^Copy at export size$/"

# the clipboard write is taken into the page, and each figure handed to Plotly's toSVG is described with the WebGL canvases it holds
HOOKS = """() => {
  window.__clips = []; window.__figs = [];
  navigator.clipboard.write = async (items) => { window.__clips.push(await items[0].getType('image/png')); };
  const S = window.Plotly.Snapshot, orig = S.toSVG;
  S.toSVG = function (gd) {
    window.__figs.push({ width: gd._fullLayout.width, ratio: gd._context.plotGlPixelRatio, scene: (() => { const sc = gd._fullLayout.scene && gd._fullLayout.scene._scene; return sc ? { ratio: sc.pixelRatio ?? (sc.glplot && sc.glplot.pixelRatio) ?? null, canvas: sc.canvas ? sc.canvas.width : null, staticMode: !!sc.staticMode } : null; })(), canvases: [...gd.querySelectorAll('canvas:not(.gl-canvas-pick)')].map((c) => c.width).concat([...gd.querySelectorAll('.gl-container img, .svg-container img')].map((i) => i.naturalWidth)) });
    return orig.apply(this, arguments);
  };
}"""

# a hash of the decoded pixels of the last clip, and its edge energy (the mean absolute difference of neighbours) at the size of the first, scaled up when it is smaller
PIXELS = """async ([i, upTo]) => {
  const bmp = await createImageBitmap(window.__clips[i]);
  const w = upTo ? upTo[0] : bmp.width, h = upTo ? upTo[1] : bmp.height;
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, w, h); g.imageSmoothingEnabled = true; g.drawImage(bmp, 0, 0, w, h);
  const d = g.getImageData(0, 0, w, h).data;
  let hash = 5381, edge = 0;
  for (let k = 0; k < d.length; k += 4) {
    hash = ((hash * 33) ^ d[k] ^ (d[k + 1] << 8) ^ (d[k + 2] << 16)) >>> 0;
    if (k >= 4 * w) edge += Math.abs(d[k] - d[k - 4]) + Math.abs(d[k] - d[k - 4 * w]);
  }
  return { w: bmp.width, h: bmp.height, hash, edge: edge / (w * h) };
}"""


# what a failing 1x/2x comparison of the 3D copy needs to show where the two screens differ: the live scene and the copy's figure and image
SCENE_FACTS = """async ([s, fig]) => {
  const gd = document.querySelector(s), fl = gd._fullLayout, sc = fl.scene, scene = sc && sc._scene;
  const bmp = await createImageBitmap(window.__clips[0]);
  const c = document.createElement('canvas'); c.width = bmp.width; c.height = bmp.height; const g = c.getContext('2d');
  g.drawImage(bmp, 0, 0); const d = g.getImageData(0, 0, c.width, c.height).data;
  const bg = [d[0], d[1], d[2], d[3]]; let off = 0;
  for (let k = 0; k < d.length; k += 4) if (d[k] !== bg[0] || d[k + 1] !== bg[1] || d[k + 2] !== bg[2] || d[k + 3] !== bg[3]) off++;
  const cam = scene && scene.getCamera ? scene.getCamera() : null;
  return { camera: cam && { eye: cam.eye, center: cam.center, up: cam.up },
    glCanvas: scene && scene.canvas ? [scene.canvas.width, scene.canvas.height] : null, liveGlCanvases: [...gd.querySelectorAll('canvas')].map((x) => [x.width, x.height]),
    ratioPassedIn: fig.ratio, sceneRatio: scene ? scene.pixelRatio : null, domain: sc && sc.domain, aspectratio: sc && sc.aspectratio,
    lod: gd.dataset.azLod, nonBackgroundPixels: off, image: [bmp.width, bmp.height], devicePixelRatio: window.devicePixelRatio };
}"""


def _png_difference(a, b):
    """Where two PNGs (bytes) differ: the count, bounding box, largest channel delta, and the 32 px cells holding most of them with a sample pixel each."""
    import io
    from PIL import Image
    ia, ib = Image.open(io.BytesIO(a)).convert("RGBA"), Image.open(io.BytesIO(b)).convert("RGBA")
    if ia.size != ib.size:
        return {"sizes": [ia.size, ib.size]}
    pa, pb = ia.load(), ib.load()
    cells, xs, ys, biggest = {}, [], [], 0
    for y in range(ia.size[1]):
        for x in range(ia.size[0]):
            u, v = pa[x, y], pb[x, y]
            if u != v:
                d = max(abs(i - j) for i, j in zip(u, v))
                biggest = max(biggest, d)
                xs.append(x), ys.append(y)
                cell = cells.setdefault((x // 32 * 32, y // 32 * 32), [0, (x, y, u, v)])
                cell[0] += 1
    if not xs:
        return {"differing_pixels": 0}
    top = sorted(cells.items(), key=lambda kv: -kv[1][0])[:8]
    return {"differing_pixels": len(xs), "bbox_x_y_x2_y2": [min(xs), min(ys), max(xs), max(ys)], "max_channel_delta": biggest, "image": list(ia.size),
            "busiest_32px_cells": [{"at": list(k), "count": n, "sample_x_y_1x_2x": [sx, sy, list(u), list(v)]} for k, (n, (sx, sy, u, v)) in top]}


def _open(page, server, three_d=False, **fields):
    cfgs = po._cfgs(extra_a={"exportWidth": 640, "exportHeight": 480, **({"z": TOTAL} if three_d else {}), **fields})
    page.goto(po._link(server, cfgs))
    if three_d:
        until(page, "(s) => { const g = document.querySelector(s); return !!g && !!g._fullLayout && !!g._fullLayout.scene && g.data.length > 0; }", PLOT, timeout=60)
    else:
        po._open(page, server, cfgs)
    page.evaluate(HOOKS)
    page.click(f"#aesthetics-menu-btn-{po.A}")
    page.wait_for_selector(f"{POP} .az-pop-section", state="attached")


def _context(browser, dpr):
    ctx = browser.new_context(viewport={"width": 1500, "height": 1000}, device_scale_factor=dpr, permissions=["clipboard-read", "clipboard-write"])
    ctx.set_default_timeout(60000)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return ctx, page


def _scale(page, on):
    page.set_checked(f"{POP} [data-option='export2x'], {POP} [data-option='scaleExport']", on)


def _copy(page, selector):
    page.evaluate("() => { window.__clips.length = 0; window.__figs.length = 0; }")
    page.click(selector)
    until(page, "() => window.__clips.length === 1 && window.__figs.length >= 1", None, timeout=90)
    return page.evaluate("() => window.__figs[window.__figs.length - 1]")


def _shot(page, size=None):
    return page.evaluate(PIXELS, [0, size])


@pytest.fixture(scope="module")
def large_server(tmp_path_factory):
    """The 200-cell fixture on a server whose large-plot mode starts above 100 points, so every plot of it is a large plot."""
    root, proc = _serve(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 100\n")
    yield root
    proc.terminate()
    proc.wait(10)


def _take(browser, server, large_server, dpr, three_d, large):
    """One Copy at export size on a screen of density `dpr`: (pixels summary, the PNG bytes or None, scene facts or None)."""
    ctx, page = _context(browser, dpr)
    try:
        _open(page, large_server if large else server, three_d)
        _scale(page, True)
        if large:
            until(page, "(s) => !!document.querySelector(s).__isLarge", PLOT, timeout=60)
        fig = _copy(page, COPY_AT_EXPORT)
        assert fig["ratio"] == 2, "Scale, not the screen's ratio"
        if three_d:
            assert fig["scene"] is not None, fig
            assert fig["scene"]["ratio"] in (2, None) and fig["scene"]["canvas"] in (1280, None), f"the scene is drawn at Scale: {fig}"
        else:
            assert fig["canvases"][0] == 2 * 640, fig
        shot = _shot(page)
        facts = png = None
        if three_d:
            facts = page.evaluate(SCENE_FACTS, [PLOT, fig])
            png = base64.b64decode(page.evaluate("""async () => { const b = new Uint8Array(await window.__clips[0].arrayBuffer()); let t = ''; for (let i = 0; i < b.length; i += 8192) t += String.fromCharCode(...b.subarray(i, i + 8192)); return btoa(t); }"""))
        assert not page.errors, page.errors
        return shot, png, facts
    finally:
        ctx.close()


def _distance(a, b, blur=False):
    """The accumulated pixel distance of two PNGs: the sum of |difference| over every channel, over 255 x pixels x 4 (0 = identical, 1 = opposite);
    blur=True: after a 3 x 3 box blur of both, which absorbs a difference in how much of an edge pixel a shape covers."""
    import io
    from PIL import Image, ImageChops, ImageFilter
    ia, ib = Image.open(io.BytesIO(a)).convert("RGBA"), Image.open(io.BytesIO(b)).convert("RGBA")
    if ia.size != ib.size:
        return None
    if blur:
        ia, ib = ia.filter(ImageFilter.BoxBlur(1)), ib.filter(ImageFilter.BoxBlur(1))
    total = sum(i * n for band in ImageChops.difference(ia, ib).split() for i, n in enumerate(band.histogram()))
    return total / (255 * ia.size[0] * ia.size[1] * 4)


def _amplified_difference(a, b):
    """The PNG (bytes) of |a - b| per channel, scaled so that a difference of 1 is 64 (alpha as a grey, so it shows)."""
    import io
    from PIL import Image, ImageChops
    ia, ib = Image.open(io.BytesIO(a)).convert("RGBA"), Image.open(io.BytesIO(b)).convert("RGBA")
    r, g, bl, al = ImageChops.difference(ia, ib).split()
    grey = ImageChops.lighter(ImageChops.lighter(r, g), ImageChops.lighter(bl, al)).point(lambda v: min(255, v * 64) if v else 0)
    out = io.BytesIO()
    grey.save(out, "PNG")
    return out.getvalue()


def _artifacts(pngs, same_screen):
    """Write the three copies, their differences and the measures to $ANNZARRO_TEST_ARTIFACTS (when set, pass or fail); the measures."""
    measures = {
        "1x_vs_2x": {"distance": _distance(pngs[1], pngs[2]), "distance_blurred_3x3": _distance(pngs[1], pngs[2], True)},
        "1x_vs_second_1x": {"distance": _distance(pngs[1], same_screen), "distance_blurred_3x3": _distance(pngs[1], same_screen, True)},
        "the_two_1x_copies_are_identical": pngs[1] == same_screen or _distance(pngs[1], same_screen) == 0,
        "pixels_1x_vs_2x": _png_difference(pngs[1], pngs[2]),
        "pixels_1x_vs_second_1x": _png_difference(pngs[1], same_screen),
    }
    folder = os.environ.get("ANNZARRO_TEST_ARTIFACTS")
    if folder:
        import json
        os.makedirs(folder, exist_ok=True)
        for name, data in (("3d-1x.png", pngs[1]), ("3d-2x.png", pngs[2]), ("3d-1x-second.png", same_screen),
                           ("3d-diff-1x-vs-2x-x64.png", _amplified_difference(pngs[1], pngs[2])),
                           ("3d-diff-1x-vs-second-1x-x64.png", _amplified_difference(pngs[1], same_screen))):
            with open(os.path.join(folder, name), "wb") as f:
                f.write(data)
        with open(os.path.join(folder, "3d-measures.json"), "w") as f:
            json.dump(measures, f, indent=1)
    return measures


@pytest.mark.parametrize("three_d, large", [(False, False), (True, False), (False, True)], ids=["2d", "3d", "large-plot-mode"])
def test_copy_at_export_size_is_the_same_image_on_a_1x_and_a_2x_screen(browser, server, large_server, three_d, large):
    out, facts, pngs = {}, {}, {}
    for dpr in (1, 2):
        out[dpr], pngs[dpr], facts[dpr] = _take(browser, server, large_server, dpr, three_d, large)
    assert (out[1]["w"], out[1]["h"]) == (1280, 960)
    if not three_d:
        assert out[1] == out[2], "the same pixels whatever the screen"
        return
    # a second copy on the same 1x screen: the renderer is deterministic, so a difference between screens comes from the screen
    _, again, _ = _take(browser, server, large_server, 1, three_d, large)
    measures = _artifacts(pngs, again)
    # by the pixels: Firefox writes a mark of its own into each image
    assert _pixels(pngs[1]) == _pixels(again), f"two copies on the same screen are the same image; measures: {measures}"
    assert measures["1x_vs_2x"]["distance_blurred_3x3"] <= GL_TEXT_HINTING_TOL, (
        f"the same image whatever the screen, to the axis text's hinting ({GL_TEXT_HINTING_TOL}); scene facts per screen: {facts}; "
        f"the two images differ: {_png_difference(pngs[1], pngs[2])}; measures: {measures}")


@pytest.mark.parametrize("dpr", [1, 2], ids=["1x", "2x"])
def test_copy_at_size_on_screen_draws_webgl_at_scale_times_the_screens_ratio(browser, server, dpr):
    ctx, page = _context(browser, dpr)
    try:
        _open(page, server)
        _scale(page, True)
        live = page.evaluate("(s) => Math.round(document.querySelector(s)._fullLayout.width)", PLOT)
        fig = _copy(page, COPY_ON_SCREEN)
        assert fig["ratio"] == 2 * dpr, fig
        assert fig["canvases"][0] == live * 2 * dpr, fig
        assert _shot(page)["w"] == live * 2, "the image is Scale x the size, the layer is supersampled into it"
    finally:
        ctx.close()


def test_a_2x_export_has_sharper_points_than_the_1x_export_scaled_up(browser, server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, server)
        _scale(page, False)
        _copy(page, COPY_AT_EXPORT)
        one = _shot(page, [1280, 960])
        _scale(page, True)
        _copy(page, COPY_AT_EXPORT)
        two = _shot(page)
        assert two["w"] == 1280
        assert two["edge"] > one["edge"] * 1.05, f"edge energy {two['edge']:.3f} against {one['edge']:.3f} for the 1x image scaled up"
    finally:
        ctx.close()


# ------------------------------------------------------------------ the limit of a canvas

LIMIT = "() => import('/static/js/config.js').then(({ Config }) => { Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), canvas_px: 1000 }; })"
TAG = f".tile[data-tile-id='{po.A}'] .ps-tag[data-tag='memory']"


def test_a_canvas_the_browser_cannot_draw_is_refused_cleanly_for_a_download_and_copy_at_export_size(browser, server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, server)
        _scale(page, True)
        page.evaluate(LIMIT)
        page.evaluate("() => { window.__clips.length = 0; window.__figs.length = 0; }")
        page.click(COPY_AT_EXPORT)
        page.wait_for_selector(TAG)
        assert "canvas size" in page.inner_text(TAG), page.inner_text(TAG)
        # the whole sentence names the pixels and says what to do
        text = page.evaluate("(s) => document.querySelector(s).title", TAG)
        assert "1,280 by 960 pixels" in text and "at most 1,000 on a side" in text and "lower Scale" in text, text
        # a download of the same figure is refused by the same check, before anything is drawn
        page.evaluate("() => { window.__downloads = 0; document.addEventListener('click', (e) => { if (e.target.closest && e.target.closest('a[download]')) window.__downloads++; }, true); }")
        page.click(f"#download-png-{po.A}")
        until(page, "() => !!document.querySelector('.ps-tag[data-tag=\"memory\"]')", None, timeout=30)
        assert page.evaluate("() => window.__clips.length + window.__figs.length + window.__downloads") == 0, "nothing was drawn, copied or saved"
        # at Scale 1 the canvas is 640 wide: it fits
        _scale(page, False)
        page.evaluate("() => { window.__clips.length = 0; window.__figs.length = 0; }")
        page.click(COPY_AT_EXPORT)
        until(page, "() => window.__clips.length === 1", None, timeout=60)
    finally:
        ctx.close()


def test_copy_at_size_on_screen_falls_back_to_the_image_as_shown_and_says_so(browser, server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, server)
        _scale(page, True)
        page.evaluate(LIMIT)
        box = page.locator(PLOT).bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.evaluate("() => { window.__clips.length = 0; window.__figs.length = 0; }")
        page.keyboard.press("ControlOrMeta+c")
        until(page, "() => window.__clips.length === 1", None, timeout=60)
        page.wait_for_selector("text=Copied at screen resolution: 2x was too large for this browser")
        assert page.evaluate("() => window.__figs.length") == 0, "no second drawing: the image is made of what is drawn"
        assert page.evaluate(PIXELS, [0, None])["w"] > 0
    finally:
        ctx.close()


def test_scale_1_draws_webgl_at_1x_not_at_a_hidden_2x(browser, server):
    ctx, page = _context(browser, 2)
    try:
        _open(page, server)
        _scale(page, False)
        fig = _copy(page, COPY_AT_EXPORT)
        assert fig["ratio"] == 1 and fig["canvases"][0] == 640, fig
        _scale(page, True)
        fig = _copy(page, COPY_AT_EXPORT)
        assert fig["ratio"] == 2 and fig["canvases"][0] == 1280, fig
    finally:
        ctx.close()


# ------------------------------------------------------------------ 3D: the copy at size on screen is drawn again at a lower ratio, not refused

def _press_copy_key(page):
    box = page.locator(PLOT).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.evaluate("() => { window.__clips.length = 0; window.__figs.length = 0; }")
    page.keyboard.press("ControlOrMeta+c")


def test_a_3d_copy_at_size_on_screen_that_is_too_big_is_drawn_again_at_scale_1_with_the_notice(browser, server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, server, True)
        _scale(page, True)
        live = page.evaluate("(s) => Math.round(document.querySelector(s)._fullLayout.width)", PLOT)
        page.evaluate("() => import('/static/js/config.js').then(({ Config }) => { Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), canvas_px: %d }; })" % (live + 100))
        _press_copy_key(page)
        until(page, "() => window.__clips.length === 1 && window.__figs.length === 1", None, timeout=90)
        page.wait_for_selector("text=Copied at screen resolution: 2x was too large for this browser")
        fig = page.evaluate("() => window.__figs[0]")
        assert fig["ratio"] == 1 and fig["scene"]["ratio"] == 1, "drawn again at the screen's density, which is 1 here, with no 2x"
        assert page.evaluate(PIXELS, [0, None])["w"] == live, "Scale 1: the image is the size on screen"
    finally:
        ctx.close()


def test_a_3d_copy_that_does_not_fit_even_at_scale_1_is_refused_cleanly(browser, server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, server, True)
        _scale(page, True)
        page.evaluate("() => import('/static/js/config.js').then(({ Config }) => { Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), canvas_px: 300 }; })")
        _press_copy_key(page)
        page.wait_for_selector(TAG)
        assert page.inner_text(TAG) == "Not copied: canvas size"
        assert page.evaluate("() => window.__clips.length + window.__figs.length") == 0
    finally:
        ctx.close()


# ------------------------------------------------------------------ the image as shown allocates no point buffers

COUNT = """() => {
  window.__big = []; window.__draws = 0;
  const n = 200;
  for (const name of ['Float32Array', 'Float64Array', 'Int32Array', 'Uint32Array', 'Int16Array', 'Uint16Array']) {
    const Orig = window[name];
    window[name] = new Proxy(Orig, { construct(target, args, nt) { const a = Reflect.construct(target, args, nt); if (a.length >= n) window.__big.push([name, a.length]); return a; } });
  }
  for (const fn of ['newPlot', 'react']) { const orig = window.Plotly[fn]; window.Plotly[fn] = function () { window.__draws++; return orig.apply(this, arguments); }; }
  window.__canvases = document.querySelectorAll('canvas').length;
  window.__heap0 = performance.memory ? performance.memory.usedJSHeapSize : 0;
}"""


def test_the_fallback_to_the_image_as_shown_draws_nothing_and_allocates_no_point_buffers_in_large_plot_mode(browser, large_server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, large_server)
        _scale(page, True)
        until(page, "(s) => !!document.querySelector(s).__isLarge", PLOT, timeout=60)
        page.evaluate("() => import('/static/js/config.js').then(({ Config }) => { Config.DEFAULTS.MEMORY = { ...(Config.DEFAULTS.MEMORY || {}), canvas_px: 1000 }; })")
        page.evaluate(COUNT)
        _press_copy_key(page)
        until(page, "() => window.__clips.length === 1", None, timeout=90)
        page.wait_for_selector("text=Copied at screen resolution: 2x was too large for this browser")
        got = page.evaluate("() => ({ big: window.__big, draws: window.__draws, canvases: document.querySelectorAll('canvas').length - window.__canvases, "
                            "heap: performance.memory ? performance.memory.usedJSHeapSize - window.__heap0 : null })")
        assert got["draws"] == 0, "no second plot is drawn"
        assert got["big"] == [], f"no typed array of a point count or more was made: {got['big']}"
        assert got["canvases"] <= 0, "no WebGL canvas was added"
        if got["heap"] is not None:
            assert got["heap"] < 64 * 1024 * 1024, f"the heap grew by {got['heap']} bytes"
    finally:
        ctx.close()


# ------------------------------------------------------------------ Scale 3 (an override: the headless export's --scale; the menu offers 1x and 2x)

def test_a_scale_3_override_draws_webgl_at_3x_and_makes_a_3x_image(browser, server):
    ctx, page = _context(browser, 1)
    try:
        _open(page, server)
        page.evaluate("() => { window.__figs.length = 0; }")
        got = page.evaluate("""async (id) => {
            const images = await window.annzarroHeadless.exportPanel(id, { formats: ['png'], width: 640, height: 480, scale: 3 });
            const bmp = await createImageBitmap(await (await fetch(images.png)).blob());
            return { w: bmp.width, h: bmp.height, fig: window.__figs[window.__figs.length - 1] };
        }""", po.A)
        assert (got["w"], got["h"]) == (1920, 1440), "the image is Scale x the size"
        assert got["fig"]["ratio"] == 3 and got["fig"]["canvases"][0] == 3 * 640, f"the WebGL layer is drawn at Scale, not at a fixed 2: {got['fig']}"
    finally:
        ctx.close()
