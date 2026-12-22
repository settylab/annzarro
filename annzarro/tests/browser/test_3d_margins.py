"""A 3D scene draws its axis titles inside its own canvas, so it takes the whole graph but for the toolbar's room; the margins
of a 2D plot cut the titles off (UI review 2, A3). Margins the user chose apply in 3D too.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
from annzarro.tests.browser.test_focused_style import A, B, _link, _open, page, server  # noqa: F401  (fixtures)

MARGINS = """(id) => { const m = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)._fullLayout.margin;
    return [m.l, m.b, m.t]; }"""
EYE = """(id) => document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)._fullLayout.scene.camera.eye.x"""


def test_a_3d_plot_takes_no_2d_margins_and_keeps_chosen_ones(page, server):
    page.goto("about:blank")
    _open(page, _link(server))
    left, bottom, top = page.evaluate(MARGINS, B)
    assert (left, bottom, top) == (0, 0, 30)
    assert page.evaluate(MARGINS, A)[:2] != [0, 0]          # the 2D plot keeps its room for ticks and titles
    assert page.evaluate(EYE, B) == 1.55                    # far enough that the titles outside the box stay on the canvas

    page.goto("about:blank")
    saved = {"eye": {"x": 1, "y": 1, "z": 1}, "center": {"x": 0, "y": 0, "z": 0}, "up": {"x": 0, "y": 0, "z": 1}}
    _open(page, _link(server, {B: {"margins": {"l": 40, "r": 40, "t": 50, "b": 40, "pad": 4}, "viewport3D": saved}}))
    assert page.evaluate(MARGINS, B) == [40, 40, 50]
    assert page.evaluate(EYE, B) == 1                       # the camera of a saved view is taken as it is
