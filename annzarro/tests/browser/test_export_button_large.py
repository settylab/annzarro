"""The image of a plot whose Export size is larger than the browser can draw: a user sets 4096 by 4096 at 2x, and presses PNG, the camera of the plot's toolbar, or
Copy at export size.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import io

import numpy as np
import pytest
from PIL import Image

from annzarro.tests.browser.test_plot_options import A, _cfgs, _close_menu, _menu, _open, page, playwright, server  # noqa: F401  (`page` and `server` are fixtures)

PNG_BUTTON = "[data-popover='plot-options'] .az-pop-export-btn[data-format='png'][data-how='full']"


def _set(page, server, side, height=None):  # noqa: F811
    _open(page, server, _cfgs({"exportWidth": side, "exportHeight": height or side, "scaleExport": True}))
    _menu(page, A)


def _button(page):  # noqa: F811
    page.locator(PNG_BUTTON).first.click()


def _camera(page):  # noqa: F811
    _close_menu(page, A)
    page.hover(f".tile[data-tile-id='{A}'] .js-plotly-plot .nsewdrag")
    page.locator(f".tile[data-tile-id='{A}'] .modebar-btn[data-title='Download plot as a png']").click()


def _copy(page):  # noqa: F811
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.click("[data-popover='plot-options'] .az-pop-copy-btn >> text=/^Copy at export size$/")


@pytest.mark.parametrize("press,said", [(_button, "Export failed"), (_camera, "Export failed"), (_copy, "Not copied")], ids=["the Export button", "the toolbar's camera", "Copy at export size"])
def test_a_size_the_browser_cannot_draw_makes_no_image_and_says_so(page, server, press, said):  # noqa: F811
    """The image had its axes and its legend, and not one point."""
    files = []
    page.on("download", lambda file: files.append(file.suggested_filename))
    _set(page, server, 4096)
    press(page)
    page.wait_for_function("([id, said]) => { const s = document.querySelector(`.tile[data-tile-id='${id}'] .plot-status`); return !!s && s.textContent.includes(said); }",
                           arg=[A, said], timeout=90000)
    told = page.locator(f".tile[data-tile-id='{A}'] .plot-status").first.text_content()
    assert "This browser cannot draw an image this large. Lower its size or its scale." in told and not files, (told, files)
    if press is _copy:
        assert not page.evaluate("async () => (await navigator.clipboard.read()).some((item) => item.types.includes('image/png'))"), "and nothing was copied"


def test_an_image_of_too_large_an_area_is_not_made_though_neither_side_is(page, server):  # noqa: F811
    files = []
    page.on("download", lambda file: files.append(file.suggested_filename))
    _set(page, server, 3800)
    _button(page)
    page.wait_for_function("(id) => { const s = document.querySelector(`.tile[data-tile-id='${id}'] .plot-status`); return !!s && s.textContent.includes('Export failed'); }", arg=A, timeout=90000)
    told = page.locator(f".tile[data-tile-id='{A}'] .plot-status").first.text_content()
    assert "This browser cannot draw an image this large. Lower its size or its scale." in told and not files, (told, files)


@pytest.mark.parametrize("width,height", [(3500, 3500), (4096, 3000)])
def test_a_size_just_below_is_drawn(page, server, width, height):  # noqa: F811
    """Holds what is right already."""
    _set(page, server, width, height)
    with page.expect_download(timeout=90000) as got:
        page.locator(PNG_BUTTON).first.click()
    with open(got.value.path(), "rb") as file:
        image = Image.open(io.BytesIO(file.read())).convert("RGB")
    rgb = np.asarray(image).astype(int)
    assert image.size == (2 * width, 2 * height) and ((rgb.max(-1) - rgb.min(-1)) > 40).sum() > 5000, "its points are there (its legend alone has some 1,500)"


def test_a_plot_whose_levels_are_all_hidden_is_still_an_image(page, server):  # noqa: F811
    """Holds what is right already: it has no point to draw, and none is missing."""
    _open(page, server, _cfgs({"exportWidth": 800, "exportHeight": 600}))
    names = page.evaluate("(a) => [...new Set(document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`).data.filter((t) => t.meta === 'az-legend').map((t) => t.name))]", A)
    assert len(names) > 1
    color = {"type": "obs", "key": "cell_type", "column": "", "hiddenLevels": names}
    page.goto("about:blank")
    _open(page, server, _cfgs({"exportWidth": 800, "exportHeight": 600, "color": color}))
    _menu(page, A)
    with page.expect_download(timeout=90000) as got:
        page.locator(PNG_BUTTON).first.click()
    with open(got.value.path(), "rb") as file:
        image = Image.open(io.BytesIO(file.read()))
    assert image.size[0] % 800 == 0


@pytest.mark.parametrize("case", ["every group hidden in the legend", "every point outside the axes", "no cell chosen"])
def test_a_plot_without_a_point_to_draw_is_still_an_image(page, server, case):  # noqa: F811
    """Holds what is right already. The user clicked each group away in the legend, or drew the axes to an empty place; or (forced: not known to come about by itself) the drawn traces have no cell."""
    _open(page, server, _cfgs({"exportWidth": 800, "exportHeight": 600}))
    if case == "every group hidden in the legend":
        groups = page.locator(f".tile[data-tile-id='{A}'] .legend .traces .legendtoggle")
        for i in range(groups.count()):
            groups.nth(i).click()
            page.wait_for_function("([a, n]) => document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`)._fullData.filter((t) => t.showlegend && t.visible === true).length === n",
                                   arg=[A, groups.count() - i - 1], timeout=20000)
    elif case == "no cell chosen":
        page.evaluate("async (a) => { const gd = document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`); await Plotly.restyle(gd, { x: [[]], y: [[]] }); }", A)
    else:
        page.evaluate("async (a) => { const gd = document.querySelector(`.tile[data-tile-id='${a}'] .js-plotly-plot`); await Plotly.relayout(gd, { 'xaxis.range': [900, 901], 'yaxis.range': [900, 901] }); }", A)
    _menu(page, A)
    with page.expect_download(timeout=90000) as got:
        page.locator(PNG_BUTTON).first.click()
    with open(got.value.path(), "rb") as file:
        image = Image.open(io.BytesIO(file.read())).convert("RGB")
    rgb = np.asarray(image).astype(int)
    assert image.size[0] % 800 == 0 and ((rgb.max(-1) - rgb.min(-1)) > 40).sum() < 2500, "the case: its legend alone is colored"


#: a browser without graphics: started so, set so by the user, and (WebKit has no such switch) asked in vain
OFF = {"chromium": {"args": ["--disable-3d-apis"]}, "firefox": {"firefox_user_prefs": {"webgl.disabled": True}}, "webkit": {}}
NONE = "(() => { const get = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (kind, ...rest) { return /webgl/.test(kind) ? null : get.call(this, kind, ...rest); }; })()"


def _said(page, words):  # noqa: F811
    page.wait_for_function("([id, words]) => { const s = document.querySelector(`.tile[data-tile-id='${id}'] .plot-status`); return !!s && s.textContent.includes(words); }", arg=[A, words], timeout=90000)


@pytest.fixture
def other(request):
    """A page in the engine asked for, with what it is started with."""
    engine, given = request.param
    with playwright.sync_playwright() as p:
        browser = getattr(p, engine).launch(**given)
        page = browser.new_page(viewport={"width": 1500, "height": 1000})  # noqa: F811
        yield engine, page
        browser.close()


@pytest.mark.parametrize("other", OFF.items(), ids=OFF, indirect=True)
def test_a_browser_without_graphics_is_told_so_at_any_size(other, server):  # noqa: F811
    """A smaller image would not help there, and none is written."""
    engine, page = other  # noqa: F811
    if engine == "webkit":
        page.add_init_script(NONE)
    files = []
    page.on("download", lambda file: files.append(file.suggested_filename))
    _set(page, server, 400)
    _button(page)
    _said(page, "This browser draws no points now: graphics (WebGL) are off for this page.")
    assert "this large" not in page.locator(f".tile[data-tile-id='{A}'] .plot-status").first.text_content() and not files, files


def test_a_second_press_after_the_plots_went_blank_is_told_the_same(page, server):  # noqa: F811
    """How a user comes there: the image was too large, the browser took the page's graphics, and they press again."""
    _set(page, server, 4096)
    _button(page)
    _said(page, "this large")
    assert not page.evaluate("() => !!document.createElement('canvas').getContext('webgl')"), "the case: no graphics on this page any more"
    _button(page)
    _said(page, "graphics (WebGL) are off for this page")
    _said(page, "Close the browser and open it again.")
    address, engine = page.url, page.context.browser.browser_type
    page.context.browser.close()
    with engine.launch() as browser:
        new = browser.new_page()
        new.goto(address)
        new.wait_for_function("(id) => { const g = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`); return !!(g && g._fullLayout && g.calcdata); }", arg=A, timeout=60000)
        assert new.evaluate("() => !!document.createElement('canvas').getContext('webgl')"), "the browser started again has them, as the sentence says"


@pytest.mark.parametrize("side,drawn", [(4096, True), (8000, False)])
def test_in_webkit(server, side, drawn):  # noqa: F811
    """It draws larger images than Chromium, and gives the canvas back lost where it cannot."""
    with playwright.sync_playwright() as p:
        browser = p.webkit.launch()
        try:
            page, files = browser.new_page(viewport={"width": 1500, "height": 1000}), []  # noqa: F811
            page.on("download", lambda file: files.append(file))
            _set(page, server, side)
            if drawn:
                with page.expect_download(timeout=90000):
                    _button(page)
            else:
                _button(page)
                _said(page, "This browser cannot draw an image this large. Lower its size or its scale.")
                assert not files
                return
            with open(files[0].path(), "rb") as file:
                rgb = np.asarray(Image.open(io.BytesIO(file.read())).convert("RGB")).astype(int)
            assert rgb.shape[:2] == (8192, 8192) and ((rgb.max(-1) - rgb.min(-1)) > 40).sum() > 5000
        finally:
            browser.close()
