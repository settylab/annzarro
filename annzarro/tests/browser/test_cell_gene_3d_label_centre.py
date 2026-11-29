"""A vertical 3D label is centred on its tick and keeps one gap to the scene at every camera (0.8.2).

Plotly anchors the bounding box of a turned label. Anchored by a corner, a vertical x label had an edge of its box on the
tick, so its gap to the scene changed with the camera. Now the box's centre line passes through the tick and its near end
hangs a constant gap below it. The Cell Count Plot has no rotation option yet, so its test draws the shared
`sceneLabels` through the Cell-Gene panel's scene only (see the note in the report).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.browser.test_cell_gene_3d_vertical_labels import (  # noqa: F401
    FRESH, PLOT, _at, _camera, _labels, _mesh_drawn, _open3d, page, served)


def _gaps(page, labels, name):
    out = []
    for azimuth in range(10, 370, 22):
        for height in (0.7, 1.4):
            _at(page, _camera(azimuth, height))
            for b in (b for b in page.evaluate(FRESH, PLOT) if b and b["name"] == name):
                out.append((azimuth, height, (b["left"] + b["right"]) / 2 - b["tickX"], b["top"] - b["tickY"]))
    return out


@pytest.mark.parametrize("labels", [{"rotation": "xvertical"}, {"rotation": "angle", "angle": 90}], ids=["xvertical", "angle90"])
def test_vertical_labels_are_centred_on_their_tick_and_keep_one_gap(page, served, labels):
    _open3d(page, served, genes=8, view="3d", mode="dots", labels3d=labels)
    _mesh_drawn(page)
    _labels(page)
    gaps = _gaps(page, labels, "x label")
    assert len(gaps) >= 32
    for azimuth, height, across, down in gaps:
        assert abs(across) <= 1, f"azimuth {azimuth}, height {height}: the centre line is {across:.1f} px off the tick"
    downs = [d for *_, d in gaps]
    assert max(downs) - min(downs) <= 2, f"the gap to the near end varies from {min(downs):.1f} to {max(downs):.1f} px"
