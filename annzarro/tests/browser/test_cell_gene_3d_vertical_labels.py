"""A vertical label in the 3D Cell-Gene Plot always hangs down from its tick, whichever side the axis is on (0.8.2).

Labels turned 90 degrees (Rotation: X vertical, or Angle 90) read top to bottom, so the anchor that starts the text at its
tick hangs it below the tick, away from the scene. Where the axis is on the left of the screen the label took the other
anchor, which ends the text at its tick: it stood on the tick and ran up into the scene. The cameras below sit on both
sides of that switch, set the way Back and a panel set set them (a relayout of scene.camera); the sweep takes eight
angles round the scene and two heights.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import math

import pytest

from annzarro.tests.browser.test_cell_gene_3d import (  # noqa: F401
    LABEL_BOXES, PLOT, TICK_PX, _labels, _mesh_drawn, _open3d, page, served)
from annzarro.tests.browser.test_memory_guard import until

# every label's rendered box and tick unchanged over several polls in a row (the scene draws, then the labels follow)
SETTLED = """(s) => { const g = document.querySelector(s); const now = JSON.stringify(g._fullLayout.scene.annotations.map((a, i) => {
  const r = g.querySelector(`g.annotation-scene[data-index="${i}"] rect.bg`); const b = r && r.getBoundingClientRect();
  return b && a._pdata ? [b.x, b.y, b.width, b.height, a._pdata[0], a._pdata[1]] : null; }));
  const same = window.__vlprev === now && !now.includes('null'); window.__vlprev = now; window.__vlrun = same ? (window.__vlrun || 0) + 1 : 0;
  return window.__vlrun >= 5; }"""


# the boxes after the scene has drawn its annotations for the camera it has now, from the scene's own annotations (the ones
# it projects: `_pdata` on the copy in _fullLayout.scene can be of an earlier camera)
FRESH = ("(s) => { const sc = document.querySelector(s)._fullLayout.scene._scene; sc.drawAnnotations(sc); return ("
         + LABEL_BOXES.replace("fl.scene.annotations.map", "fl.scene._scene.fullSceneLayout.annotations.map") + ")(s); }")


def _camera(azimuth, height):
    a = math.radians(azimuth)
    return {"eye": {"x": round(1.9 * math.cos(a), 4), "y": round(1.9 * math.sin(a), 4), "z": height},
            "center": {"x": 0, "y": 0, "z": 0}, "up": {"x": 0, "y": 0, "z": 1}}


def _at(page, camera):
    page.evaluate("([s, c]) => window.Plotly.relayout(document.querySelector(s), {'scene.camera': c})", [PLOT, camera])
    page.wait_for_function("([s, x]) => Math.abs(document.querySelector(s)._fullLayout.scene._scene.getCamera().eye.x - x) < 1e-3",
                           arg=[PLOT, camera["eye"]["x"]])
    # the labels follow the camera (a relayout of the annotations): every box unchanged across two frames
    until(page, SETTLED, PLOT, timeout=15)


@pytest.mark.parametrize("labels", [{"rotation": "xvertical"}, {"rotation": "angle", "angle": 90}], ids=["xvertical", "angle90"])
def test_vertical_labels_hang_down_from_their_tick_at_cameras_either_side_of_the_flip(page, served, labels):
    _open3d(page, served, genes=8, view="3d", mode="dots", labels3d=labels)
    _mesh_drawn(page)
    _labels(page)
    want = ["x label"] if labels["rotation"] == "xvertical" else ["x label", "y label"]
    for azimuth in range(20, 380, 45):
        for height in (0.7, 1.4):
            camera = _camera(azimuth, height)
            _at(page, camera)
            boxes = [b for b in page.evaluate(FRESH, PLOT) if b and b["name"] in want]
            assert boxes
            for b in boxes:
                assert b["top"] >= b["tickY"] - TICK_PX, f"azimuth {azimuth}, height {height}: the label runs up from its tick: {b}"
                assert b["bottom"] > b["top"] + 5, b
