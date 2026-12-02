"""Real wheel steps over a 3D scene (shared by the 3D scroll-zoom tests, 0.8.2)."""
import pytest  # noqa: F401

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_memory_guard import until

STEPS = 5
DISTANCE = """(s) => { const g = document.querySelector(s); const sc = g && g._fullLayout && g._fullLayout.scene && g._fullLayout.scene._scene;
  if (!sc) return null; const c = sc.getCamera(); return Math.hypot(c.eye.x - c.center.x, c.eye.y - c.center.y, c.eye.z - c.center.z); }"""
# gl-plot3d zooms a wheel step by the time since the camera's last change (its own clock: `view.lastT()`, which runs a
# couple of frames AHEAD of now while the camera is moving or has just been set, as a draw sets it). A step that lands
# before that clock has caught up with the real one moves nothing, so the step must wait for it: the camera has
# rested. A fixed pause is a guess at that; on a slow runner (software GL, four browsers at once) the scene is created
# a moment before the first wheel and the guess fails, on a fast machine it never does.
CAMERA_RESTED = """(s) => { const g = document.querySelector(s); const sc = g && g._fullLayout && g._fullLayout.scene && g._fullLayout.scene._scene;
  return !!sc && sc.camera.view.lastT() < performance.now(); }"""
CENTRE = """(s) => { const r = document.querySelector(s).getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + Math.min(r.height, innerHeight - r.top) / 2 }; }"""


def scroll_in(page, plot):
    """STEPS wheel steps over the scene, each waited for: the distance shrinks every time, then stays."""
    box = page.evaluate(CENTRE, plot)
    page.mouse.move(box["x"], box["y"])
    until(page, CAMERA_RESTED, plot, timeout=5)      # the distance read after it is the one the wheel starts from
    seen = [page.evaluate(DISTANCE, plot)]
    for step in range(STEPS):
        page.mouse.wheel(0, -100)
        try:
            until(page, "([s, d]) => { const g = document.querySelector(s); const c = g._fullLayout.scene._scene.getCamera();"
                        " return Math.hypot(c.eye.x - c.center.x, c.eye.y - c.center.y, c.eye.z - c.center.z) < d - 1e-3; }",
                  [plot, seen[-1]], timeout=5)
        except AssertionError:
            pytest.fail(f"wheel step {step + 1} did nothing: distances so far {seen}")
        # let the camera come to rest before the next step, as a person's scroll does
        until(page, CAMERA_RESTED, plot, timeout=5)
        seen.append(page.evaluate(DISTANCE, plot))
    assert all(b < a for a, b in zip(seen, seen[1:])), seen
    # and it stays where the wheel left it: no redraw puts it back
    last = seen[-1]
    waits.expect_stays(lambda: abs(page.evaluate(DISTANCE, plot) - last) < 1e-3, "nothing may move the camera once the wheel has stopped", page=page, seconds=1.5)
    return seen


