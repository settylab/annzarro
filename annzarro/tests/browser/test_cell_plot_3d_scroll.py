"""Scrolling zooms the 3D plot of the Cell Plot (the reference) at every wheel step, as the Cell Plot's does (0.8.2).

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

from annzarro.tests.browser import test_keep_3d_camera as K  # noqa: E402
from annzarro.tests.browser.scroll_zoom import scroll_in  # noqa: E402
from annzarro.tests.browser.test_keep_3d_camera import server  # noqa: E402,F401


def test_the_cell_plot_3d_control_zooms_at_every_wheel_step(server):
    root, store = server
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(K._link(root, store))
            K._settle(page, lambda s: s["part"] == "1" and s["mark"] is not None)
            scroll_in(page, K.PLOT)
        finally:
            browser.close()
