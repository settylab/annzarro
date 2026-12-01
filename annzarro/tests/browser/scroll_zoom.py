"""Real wheel steps over a 3D scene (shared by the 3D scroll-zoom tests, 0.8.2)."""
import pytest  # noqa: F401

from annzarro.tests.browser import waits
from annzarro.tests.browser.test_memory_guard import until

STEPS = 5
DISTANCE = """(s) => { const g = document.querySelector(s); const sc = g && g._fullLayout && g._fullLayout.scene && g._fullLayout.scene._scene;
  if (!sc) return null; const c = sc.getCamera(); return Math.hypot(c.eye.x - c.center.x, c.eye.y - c.center.y, c.eye.z - c.center.z); }"""
CENTRE = """(s) => { const r = document.querySelector(s).getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + Math.min(r.height, innerHeight - r.top) / 2 }; }"""


def scroll_in(page, plot):
    """STEPS wheel steps over the scene, each waited for: the distance shrinks every time, then stays."""
    box = page.evaluate(CENTRE, plot)
    page.mouse.move(box["x"], box["y"])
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
        waits.expect_stays(lambda: True, "the camera is read again once its damped zoom has rested", page=page, seconds=0.3)
        seen.append(page.evaluate(DISTANCE, plot))
    assert all(b < a for a, b in zip(seen, seen[1:])), seen
    # and it stays where the wheel left it: no redraw puts it back
    last = seen[-1]
    waits.expect_stays(lambda: abs(page.evaluate(DISTANCE, plot) - last) < 1e-3, "nothing may move the camera once the wheel has stopped", page=page, seconds=1.5)
    return seen


