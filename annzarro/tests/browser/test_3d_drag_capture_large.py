"""A 3D drag goes on outside the plot in large-plot mode too, for turning and for panning (operator, v0.9.5 report).

The capture of scene drags (utils/scene-drag-capture.js) was installed by the regular draw path only, so a large 3D plot (drawn by
large-plot.js) stopped following the pointer at the plot's edge. It now listens on the document, so every 3D scene is covered.
A real (Playwright, headless) mouse presses in the scene, goes past its edge and on to the window's edge: the camera keeps changing
until the release, and after it a move changes nothing and no capture is left. The same is checked on the regular path.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser import test_large_3d as t3
from annzarro.tests.browser.test_large_3d import DRAWN, GD, link, page, regular_server, server  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402

CAM = "(g) => JSON.stringify(document.querySelector(g)._fullLayout.scene._scene.getCamera())"
BOX = "(g) => { const r = document.querySelector(g).getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; }"
CAPTURED = "() => [...document.querySelectorAll('canvas')].some(c => c.hasPointerCapture && c.hasPointerCapture(1))"
FRAMES = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"


def _settle(page):
    """The camera is damped: wait until two reads a frame apart agree."""
    page.evaluate("""async ([g, js]) => { const read = eval(js); let last = '';
        for (let i = 0; i < 120; i++) { const now = read(g); if (now === last) return; last = now;
            await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); } }""", [GD, CAM])
    return page.evaluate(CAM, GD)


def _walk(page, x, y, y1, step=15):
    """Move the pointer up from y to y1 and sideways 5 px per step, a frame between moves (the plot fills the page's width: the way
    out is the panel above; the sideways part keeps the turn from stopping at a pole of the scene)."""
    while y > y1:
        y = max(y - step, y1)
        x = (x + 5) % 1200 + 50
        page.mouse.move(x, y)
        page.evaluate(FRAMES)
    return x, y


def _drag_goes_on(page, root, button, **cfg):
    page.goto(link(root, **cfg))
    page.wait_for_function(DRAWN, arg=GD, timeout=60000)
    start = _settle(page)
    box = page.evaluate(BOX, GD)
    x, y = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
    page.mouse.move(x, y)
    page.mouse.down(button=button)
    x, y = _walk(page, x, y, box["y"] - 5)
    at_edge = _settle(page)
    assert at_edge != start, "the drag changes the camera inside the plot"
    assert page.evaluate(CAPTURED), "the pointer is captured"
    far = _walk(page, x, y, 5)[1]
    at_far = _settle(page)
    assert at_far != at_edge, "the drag goes on outside the plot"
    page.mouse.up(button=button)
    until(page, "() => ![...document.querySelectorAll('canvas')].some(c => c.hasPointerCapture && c.hasPointerCapture(1))", timeout=10)
    after = _settle(page)
    page.mouse.move(x + 100, far + 300)
    page.mouse.move(x + 200, far + 400)
    assert _settle(page) == after, "after the release a move with no button changes nothing"


@pytest.mark.parametrize("button", ["left", "right"])
def test_large_3d_drag_goes_on_outside_the_plot(page, server, button):
    _drag_goes_on(page, server, button)


@pytest.mark.parametrize("button", ["left", "right"])
def test_regular_3d_drag_goes_on_outside_the_plot(page, regular_server, button):
    page.goto(link(regular_server))
    page.wait_for_function("(g) => { const gd = document.querySelector(g); return !!gd && !!gd._fullLayout && !!gd._fullLayout.scene && !!gd._fullLayout.scene._scene && !gd.__isLarge; }", arg=GD, timeout=60000)
    start = _settle(page)
    box = page.evaluate(BOX, GD)
    x, y = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
    page.mouse.move(x, y)
    page.mouse.down(button=button)
    x, y = _walk(page, x, y, box["y"] - 5)
    at_edge = _settle(page)
    assert at_edge != start
    _walk(page, x, y, 5)
    assert _settle(page) != at_edge, "the drag goes on outside the plot"
    page.mouse.up(button=button)
    until(page, "() => ![...document.querySelectorAll('canvas')].some(c => c.hasPointerCapture && c.hasPointerCapture(1))", timeout=10)
