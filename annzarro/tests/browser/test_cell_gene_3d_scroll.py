"""Scrolling zooms the 3D plot of the Cell-Gene Plot at every wheel step, as the Cell Plot's does (0.8.2).

The panels set their 3D labels as the camera moves (utils/scene-camera.js watchSceneCamera). They did it with a
Plotly.relayout, which replots the scene, and the first wheel step after it did nothing: every other step of a scroll was
lost. Real wheel events, over the scene; the camera distance must shrink at every step and stay where the wheel left it.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_cell_gene_3d as CG3  # noqa: E402
from annzarro.tests.browser.scroll_zoom import scroll_in  # noqa: E402
from annzarro.tests.browser.test_cell_gene_3d import page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402


def test_cell_gene_3d_zooms_at_every_wheel_step(page, served):
    CG3._open3d(page, served, view="3d")
    CG3._mesh_drawn(page)
    scroll_in(page, CG3.PLOT)
    # the zoom is stored with the camera, as a turn is (no undo step, no redraw)
    until(page, "(id) => !!window.PanelManager.getPanel(id).getConfig().camera", CG3.P)
