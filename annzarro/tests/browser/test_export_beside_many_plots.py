"""A page with as many Cell Plots as the browser keeps canvases for (16): saving the image of a plot takes no plot's points away.

The user saves a Cell Count Plot, which has no such points, as PNG or SVG, or a Cell Plot as it is on screen, by the buttons of the plot's options.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.test_memory_guard import _serve
from annzarro.tests.browser.test_plot_options import STORE, page  # noqa: F401  (fixture)
from annzarro.tests.browser.waits import expect_stays

PLOTS = [f"cell-plot-{i}" for i in range(16)]
COUNT = "cell-count-A"
SAVED = (PLOTS[5], COUNT)      # their controls are open
#: for each Cell Plot: its canvases still draw
ALIVE = """(ids) => ids.map((id) => { const gd = document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`), all = [];
    if (!gd || !gd._fullLayout || !gd._fullLayout._glcanvas) return null;
    gd._fullLayout._glcanvas.each((d) => { if (d && d.regl) all.push(!d.regl._gl.isContextLost()); });
    return all.length > 0 && all.every(Boolean); })"""


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """The memory check is off, as a server may set it: with it a page stops at 8 plots, unless its user presses "Draw anyway"."""
    root, proc = _serve(tmp_path_factory, "ui:\n  memory:\n    enforce: off\n")
    yield root
    proc.terminate()
    proc.wait(10)


def _tree(ids, across=True):
    if len(ids) == 1:
        return {"type": "tile", "id": ids[0], "controlsVisible": ids[0] in SAVED}
    half = len(ids) // 2
    return {"type": "split", "direction": "horizontal" if across else "vertical", "panes": [{"percentage": 50}, {"percentage": 50}],
            "children": [_tree(ids[:half], not across), _tree(ids[half:], not across)]}


def _full_page(page, server):  # noqa: F811
    axis = lambda i: {"type": "obsm", "key": "X_umap", "column": str(i)}  # noqa: E731
    configs = {pid: {"id": pid, "title": pid, "x": axis(0), "y": axis(1), "z": None, "color": {"type": "obs", "key": "cell_type", "column": ""}} for pid in PLOTS}
    configs[COUNT] = {"id": COUNT, "title": "Count", "version": 1, "mode": "bar", "x": {"source": {"type": "obs", "key": "cell_type"}}}
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 80}, {"percentage": 20}], "children": [_tree(PLOTS), _tree([COUNT])]}],
              "controlState": {pid: pid in SAVED for pid in configs}, "panelConfigs": configs}
    payload = base64.urlsafe_b64encode(json.dumps({"v": 1, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    page.set_viewport_size({"width": 2600, "height": 1700})
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={payload}")
    page.wait_for_function(f"(ids) => ({ALIVE})(ids).every((one) => one !== null)", arg=PLOTS, timeout=60000)
    page.locator(f".tile[data-tile-id='{COUNT}'] .js-plotly-plot .bars").first.wait_for(state="attached", timeout=60000)


@pytest.mark.parametrize("panel,file,how", [(COUNT, "png", "full"), (COUNT, "svg", "full"), (PLOTS[5], "png", "shown")], ids=["a count plot as PNG", "a count plot as SVG", "a cell plot as shown"])
def test_an_image_without_new_points_takes_none_from_the_page(page, server, panel, file, how):  # noqa: F811
    _full_page(page, server)
    assert page.evaluate(ALIVE, PLOTS) == [True] * len(PLOTS), "the case: every plot has its points"
    page.locator(f".tile[data-tile-id='{panel}']").locator(".ccnt-options-btn, .az-plot-options-btn").first.click()
    with page.expect_download(timeout=60000):
        page.locator(f"[data-popover='plot-options'] .az-pop-export-btn[data-format='{file}'][data-how='{how}']").first.click()
    expect_stays(lambda: page.evaluate(ALIVE, PLOTS) == [True] * len(PLOTS), "a canvas that was taken back is told a moment later", page=page, seconds=3.0, interval=0.25)


def test_a_cell_plot_drawn_anew_takes_the_one_canvas_it_is_drawn_on(page, server):  # noqa: F811
    """A copy with points needs a canvas for a moment, so the browser empties its oldest plot; asking what the browser can draw empties no second."""
    _full_page(page, server)
    page.locator(f".tile[data-tile-id='{PLOTS[5]}'] .az-plot-options-btn").first.click()
    with page.expect_download(timeout=60000):
        page.locator("[data-popover='plot-options'] .az-pop-export-btn[data-format='png'][data-how='full']").first.click()
    expect_stays(lambda: page.evaluate(ALIVE, PLOTS).count(True) >= len(PLOTS) - 1, "a canvas that was taken back is told a moment later", page=page, seconds=3.0, interval=0.25)
