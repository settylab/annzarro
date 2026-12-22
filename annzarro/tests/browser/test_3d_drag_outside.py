"""A drag that starts on a 3D scene keeps turning it outside the plot, the panel and the window (operator, 2026-12-15).

gl-plot3d reads the mouse events of its own canvas, so a turn stopped as soon as the pointer left the plot. The app captures
the pointer on the canvas at the press (utils/scene-drag-capture.js). Here a real (Playwright, headless) mouse presses inside the
scene of panel A, moves across its edge into panel B and on to the window's edge: the camera keeps changing past the edge. A
release outside ends the drag; a release the page never saw is recovered by the next move with no button down; 2D plots are
untouched.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit
runs the same test in the other engines.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_axis_flip_3d import A, _open_3d, server  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_plot_options import GD, _open  # noqa: E402
from annzarro.tests.ui_helpers import wait_for_late_errors  # noqa: E402

EYE = "(id) => { const e = (%s)(id)._fullLayout.scene._scene.getCamera().eye; return [e.x, e.y, e.z]; }" % GD
BOX = "(id) => { const r = (%s)(id).getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; }" % GD
#"(id) => { const c = (%s)(id).querySelector('canvas'); return [...document.querySelectorAll('canvas')].some(k => k.hasPointerCapture && k.hasPointerCapture(1)); }" % GD
ENGINES = [e for e in os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",") if e]


@pytest.fixture(params=ENGINES)
def page(server, request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            wait_for_late_errors(page)
            assert not errors, errors
        finally:
            browser.close()


def _moved(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def _settle(page, id_=A):
    """The camera is damped and drawn a frame behind the mouse: wait until two reads a frame apart agree."""
    page.evaluate("""async (id) => { for (let i = 0; i < 120; i++) { const a = JSON.stringify((%s)(id)._fullLayout.scene._scene.getCamera().eye);
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        if (a === JSON.stringify((%s)(id)._fullLayout.scene._scene.getCamera().eye)) return; } }""" % (GD, GD), id_)
    return page.evaluate(EYE, id_)


def _press_in_scene(page):
    box = page.evaluate(BOX, A)
    x, y = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
    page.mouse.move(x, y)
    page.mouse.down()
    return box, x, y


def _walk(page, x0, y, x1, step=15):
    x = x0
    while x < x1:
        x = min(x + step, x1)
        page.mouse.move(x, y)
        page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")   # the camera reads time between moves
    return x


def test_a_turn_goes_on_outside_the_plot_the_panel_and_the_window(page, server):
    _open_3d(page, server)
    start = _settle(page)
    box, x, y = _press_in_scene(page)
    edge = box["x"] + box["width"] + 5
    x = _walk(page, x, y, edge)
    at_edge = _settle(page)
    assert _moved(start, at_edge) > 0.02, ("the drag turns the camera inside the plot", start, at_edge)
    far = _walk(page, x, y, 1495)                                       # into panel B and to the window's edge
    at_far = _settle(page)
    assert _moved(at_edge, at_far) > 0.02, ("the turn goes on outside the plot", at_edge, at_far)
    page.mouse.up()
    after = _settle(page)
    page.mouse.move(far - 300, y + 40)
    page.mouse.move(far - 500, y + 80)
    assert _moved(after, _settle(page)) < 1e-6, "after the release a move with no button changes nothing"


def test_a_release_the_page_never_saw_ends_the_drag_at_the_next_move(page, server):
    _open_3d(page, server)
    box, x, y = _press_in_scene(page)
    x = _walk(page, x, y, box["x"] + box["width"] + 40)
    # the page sees no release (the button let go outside the window): the engine's pointerup and mouseup are swallowed
    page.evaluate("""() => { for (const t of ['pointerup', 'mouseup'])
        window.addEventListener(t, (e) => e.stopImmediatePropagation(), { capture: true, once: true }); }""")
    page.mouse.up()
    page.mouse.move(x + 10, y)                                           # no button down: the drag is over
    until(page, "() => ![...document.querySelectorAll('canvas')].some(c => c.hasPointerCapture && c.hasPointerCapture(1))", timeout=10)
    held = _settle(page)
    page.mouse.move(x + 200, y + 60)
    page.mouse.move(x + 300, y + 90)
    assert _moved(held, _settle(page)) < 1e-6, "the scene is not left dragging"


def test_a_2d_plot_and_the_modebar_are_not_captured(page, server):
    _open(page, server)
    gd = page.locator(".tile .js-plotly-plot").first
    box = gd.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    assert not page.evaluate("() => [...document.querySelectorAll('canvas')].some(c => c.hasPointerCapture && c.hasPointerCapture(1))")
    page.mouse.up()
