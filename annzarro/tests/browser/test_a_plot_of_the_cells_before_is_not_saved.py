"""Other cells are chosen, and Cancel is pressed when the page has them already: a plot that was stopped stands with what it drew of the cells before,
under the choice of the new ones. No image is made of such a plot, by any way, until Load has drawn it.

Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more
engines (default chromium).
"""
import pytest

from annzarro.tests.browser.test_a_cancel_once_the_other_cells_are_there import CELLS, SAY, SHOWN, VIEWS, _canceled, _shown_beside, _until, _wait, limited, page, server  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_a_plot_beside_its_settings_is_not_saved import SAYS, WHY
from annzarro.tests.browser.test_image_and_its_recipe import _file, _press
from annzarro.tests.integration.test_export_headless import split_recipe
from annzarro.tests.browser.waits import expect_stays
from annzarro.tests.ui_helpers import wait_until_settled


def _none_is_made(page, plot, format, how):  # noqa: F811
    """The user's own press gives the word that there is no image, and neither a file nor "Plot copied"."""
    files = []
    page.on("download", lambda file: files.append(file))
    if how == "copy":
        if page.context.browser.browser_type.name == "chromium":      # the others let a key press write
            page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        box = page.locator(f".tile[data-tile-id='{plot}'] .js-plotly-plot").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.keyboard.press("ControlOrMeta+c")
    else:
        _press(page, plot, format, how)

    def given():
        return "a file" if files else "a copy" if page.evaluate("() => document.body.innerText.includes('Plot copied')") else ""
    _wait(page, lambda: given() or page.evaluate(SAYS, [plot, WHY]), "an image, or the word that there is none")
    assert not given(), f"{given()} of the cells before was given"
    page.keyboard.press("Escape")
    expect_stays(lambda: not given(), "an image would come within the two seconds a small one takes", page=page, seconds=2, interval=0.25)


@pytest.mark.parametrize("format, how", [("png", "full"), ("svg", "full"), ("png", "copy")], ids=["PNG", "SVG", "Copy"])
@pytest.mark.parametrize("panel", [one for one in VIEWS if one != "Cell Table"])
def test_no_image_until_load_has_drawn_it(page, server, limited, monkeypatch, panel, format, how):  # noqa: F811
    stopped, at, n = _shown_beside(page, server, limited, monkeypatch, VIEWS[panel])
    plot = VIEWS[panel] or at
    release = _canceled(page, at, n)
    _wait(page, lambda: plot in page.evaluate(SAY), "the plot says that its load was canceled")
    release()
    wait_until_settled(page)
    _until(page, CELLS, n, "the page keeps the new cells")
    _none_is_made(page, plot, format, how)
    page.locator(f".tile[data-tile-id='{plot}'] .ps-tag[data-tag='cancelled']").filter(visible=True).first.click()
    page.locator(".ps-pop button").filter(has_text="Load").filter(visible=True).first.click()
    _wait(page, lambda: plot not in page.evaluate(SAY), "Load reads again")
    wait_until_settled(page)
    if panel != "Gene Plot":
        assert page.evaluate(SHOWN, [plot])[plot] in (n, n + 1), "the new cells (and the one in focus)"
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "png", "full")
    assert split_recipe(_file(got), "png")[1]["panel_set"]["view"]["subset"]["n"] == n
