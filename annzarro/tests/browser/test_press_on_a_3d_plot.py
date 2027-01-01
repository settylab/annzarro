"""A press on a 3D plot turns, moves and zooms nothing: it is only the place a drag starts at.

The pointer comes to the place of the press without the page seeing it move, as from another program or from under a dialog: the
events of its way are held back before anything on the page hears them, and the press is a real one.

- The three buttons, and the left one with Shift, Control or Alt; after the window lost the focus, and after the pointer left the plot.
- A second press of the same button, where the page never saw the first one's release.
- Nothing is stored either: the plot's settings and the page's address are as before, and there is no step to go back.
- A drag from such a press asks the camera for the same way as the same drag from a place the page knew.
- A focus lost while the button is down, and a drag that begins outside the plot: the view goes on without a jump.
- A finger; a large plot, again after its scene was made anew.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.scroll_zoom import CAMERA_RESTED
from annzarro.tests.browser.test_large_3d import PID as LARGE, open_plot as open_large, server as large_server  # noqa: F401
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.test_plot_options import A, B, _cfgs, _link, _settings, page, server  # noqa: F401
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

Z = {"type": "obs", "key": "total_counts", "column": ""}
FRAMES = "() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))"
#: eye, center and up of the drawn camera, once two readings some frames apart are the same
CAMERA = """async (s) => { const g = document.querySelector(s), read = () => { const c = g._fullLayout.scene._scene.getCamera();
    return ['eye', 'center', 'up'].flatMap((k) => ['x', 'y', 'z'].map((d) => c[k][d])); };
  const frames = async (n) => { for (let i = 0; i < n; i++) await new Promise((r) => requestAnimationFrame(r)); };
  let last = read(); for (let i = 0; i < 40; i++) { await frames(4); const now = read(); if (JSON.stringify(now) === JSON.stringify(last)) return now; last = now; } return last; }"""
SCENE = """(s) => { const r = document.querySelector(s)._fullLayout.scene._scene.container.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; }"""
#: the page does not see the pointer move, from now on until SEE
UNSEEN = """() => { window.__unseen = (e) => e.stopImmediatePropagation();
  window.__ways = ['pointermove', 'pointerover', 'pointerout', 'mousemove', 'mouseover', 'mouseout', 'mouseenter', 'mouseleave'];
  for (const t of window.__ways) window.addEventListener(t, window.__unseen, true); }"""
SEE = "() => { for (const t of window.__ways) window.removeEventListener(t, window.__unseen, true); }"
KEPT = "() => [location.href, history.length]"


def _plot(pid):
    return f'.tile[data-tile-id="{pid}"] .js-plotly-plot'


def _open(page, server):
    page.goto(_link(server, _cfgs(extra_a={"z": Z, "equalAspect": False}, extra_b={"z": Z, "equalAspect": False})))
    for pid in (A, B):
        until(page, CAMERA_RESTED, _plot(pid), timeout=60)
    wait_until_settled(page)


def _camera(page, pid=A):
    return page.evaluate(CAMERA, _plot(pid))


def _at(page, x, y, pid=A):
    """A place in the scene, by its share of the width and the height. High up and to the right no cell is drawn."""
    box = page.evaluate(SCENE, _plot(pid))
    return box["x"] + x * box["w"], box["y"] + y * box["h"]


def _moved(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def _come(page, how, pid=A):
    """The pointer was at 30 % of the plot's width, where the page saw it, and stands at 75 % now, high up, where it did not."""
    page.mouse.move(*_at(page, 0.3, 0.5, pid))
    page.evaluate(FRAMES)
    if how == "left":
        x, y = _at(page, 0.02, 0.5, pid)
        page.mouse.move(x, y)
        page.mouse.move(x - 40, y)
    page.evaluate(UNSEEN)
    page.mouse.move(*_at(page, 0.75, 0.12, pid))
    page.evaluate(SEE)
    if how == "blur":
        page.evaluate("() => window.dispatchEvent(new Event('blur'))")
    page.evaluate(FRAMES)


def _press(page, button="left", key=None):
    if key:
        page.keyboard.down(key)
    page.mouse.down(button=button)
    page.evaluate(FRAMES)
    page.mouse.up(button=button)
    if key:
        page.keyboard.up(key)


@pytest.mark.parametrize("button,key,how", [
    ("left", None, "unseen"), ("left", None, "blur"), ("left", None, "left"), ("middle", None, "unseen"), ("right", None, "unseen"),
    ("left", "Shift", "unseen"), ("left", "Control", "unseen"), ("left", "Alt", "unseen"), ("middle", None, "blur"), ("right", None, "blur"),
])
def test_a_press_moves_nothing_and_keeps_nothing(page, server, button, key, how):
    _open(page, server)
    before, kept, stored = _camera(page), page.evaluate(KEPT), _settings(page, A).get("viewport3D")
    _come(page, how)
    _press(page, button, key)
    after = _camera(page)
    assert _moved(before, after) < 1e-9, f"the camera moved by {_moved(before, after):.3f}: {before} {after}"
    expect_stays(lambda: page.evaluate(KEPT) == kept and _settings(page, A).get("viewport3D") == stored, "a stored view would come now", page=page, seconds=1.2)


@pytest.mark.parametrize("button", ["left", "middle", "right"])
def test_a_second_press_after_a_release_nobody_saw_moves_nothing(page, server, button):
    _open(page, server)
    page.mouse.move(*_at(page, 0.3, 0.12))
    page.evaluate(FRAMES)
    page.mouse.down(button=button)
    before = _camera(page)
    page.evaluate(UNSEEN)
    page.evaluate("() => { for (const t of ['pointerup', 'mouseup']) window.addEventListener(t, (e) => e.stopImmediatePropagation(), { capture: true, once: true }); }")
    page.mouse.up(button=button)
    page.mouse.move(*_at(page, 0.75, 0.2))
    page.evaluate(SEE)
    _press(page, button)
    after = _camera(page)
    assert _moved(before, after) < 1e-9, f"the camera moved by {_moved(before, after):.3f}"


def _drag(page, dx, dy, steps=10):
    x, y = _at(page, 0.75, 0.12)
    page.mouse.down()
    for i in range(1, steps + 1):
        page.mouse.move(x + dx * i / steps, y + dy * i / steps)
        page.evaluate(FRAMES)


#: every turn asked of the plot's camera from now on, summed up. Where a drag ends is not the same twice: the camera leaves a step out by its own clock
ASKED = """(s) => { const view = document.querySelector(s)._fullLayout.scene._scene.camera.view, turn = view.rotate;
  view.rotate = function (t, ...way) { way.forEach((w, i) => { window.__asked[i] += w || 0; }); return turn.call(this, t, ...way); }; }"""


def test_a_drag_from_such_a_press_goes_the_whole_way(page, server):
    _open(page, server)
    page.evaluate(ASKED, _plot(A))
    asked = {}
    for how in ("seen", "unseen", "blur"):
        start = _camera(page)
        if how == "seen":
            page.mouse.move(*_at(page, 0.75, 0.12))
            page.evaluate(FRAMES)
        else:
            _come(page, how)
        page.evaluate("() => { window.__asked = [0, 0, 0]; }")
        _drag(page, -120, -20)      # three times from where the last one ended, and never over the pole
        page.mouse.up()
        assert _moved(start, _camera(page)) > 0.2, "the drag turned nothing"
        asked[how] = page.evaluate("() => window.__asked")
    assert abs(asked["seen"][0]) > 0.1 and abs(asked["seen"][1]) > 0.05, asked
    assert _moved(asked["seen"], asked["unseen"]) < 1e-9 and _moved(asked["seen"], asked["blur"]) < 1e-9, asked


def test_a_focus_lost_while_the_button_is_down_makes_no_jump(page, server):
    _open(page, server)
    page.mouse.move(*_at(page, 0.75, 0.12))
    page.evaluate(FRAMES)
    _drag(page, -60, 0)
    x, y = _at(page, 0.75, 0.12)
    before = _camera(page)
    page.evaluate("() => window.dispatchEvent(new Event('blur'))")
    page.mouse.move(x - 66, y)
    again = _camera(page)
    assert _moved(before, again) < 0.05, f"the camera jumped by {_moved(before, again):.3f}"
    page.mouse.move(x - 126, y, steps=10)
    assert _moved(again, _camera(page)) > 0.1, "the drag does not go on"
    page.mouse.up()


def test_a_drag_that_begins_outside_comes_in_without_a_jump(page, server):
    _open(page, server)
    before = _camera(page)
    page.mouse.move(*_at(page, 0.3, 0.5))
    page.evaluate(FRAMES)
    page.evaluate(UNSEEN)
    x, y = _at(page, 0.75, 0.12)
    page.evaluate("""() => { const d = document.body.appendChild(document.createElement('div'));      // something else of the page, to press on
      d.style.cssText = 'position:fixed;left:0;top:0;width:30px;height:30px;z-index:99999'; }""")
    page.mouse.move(10, 10)
    page.mouse.down()
    page.mouse.move(x, y)
    page.evaluate(SEE)
    page.mouse.move(x + 1, y)
    came = _camera(page)
    page.mouse.up()
    assert _moved(before, came) < 0.05, f"the camera jumped by {_moved(before, came):.3f}"


def test_a_finger_put_down_moves_nothing(page, server):
    context = page.context.browser.new_context(viewport={"width": 1500, "height": 1000}, has_touch=True)
    try:
        touched = context.new_page()
        _open(touched, server)
        before = _camera(touched)
        touched.touchscreen.tap(*_at(touched, 0.3, 0.12))
        touched.touchscreen.tap(*_at(touched, 0.75, 0.12))
        assert _moved(before, _camera(touched)) < 1e-9
    finally:
        context.close()


def test_a_large_plot_and_its_new_scene(page, large_server):
    open_large(page, large_server)
    wait_until_settled(page)
    for turn in ("first scene", "new scene"):
        before = _camera(page, LARGE)
        _come(page, "blur", LARGE)
        _press(page)
        assert _moved(before, _camera(page, LARGE)) < 1e-9, turn
        if turn == "first scene":
            page.evaluate("(s) => { window.__scene = document.querySelector(s)._fullLayout.scene._scene; }", _plot(LARGE))
            page.select_option(f'.tile[data-tile-id="{LARGE}"] select.axis-type-select[data-axis="color"]', "obs")
            until(page, "(s) => { const g = document.querySelector(s), f = g && g._fullLayout; return !!(f && f.scene && f.scene._scene && f.scene._scene !== window.__scene); }", _plot(LARGE), timeout=60)
            wait_until_settled(page)
