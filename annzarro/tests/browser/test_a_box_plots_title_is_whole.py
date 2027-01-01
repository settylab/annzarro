"""The title a user gives a Box, a Violin or a Swarm of a Cell-Gene Plot stands whole above the plot, on the page and in its image."""
import pytest

from annzarro.tests.browser.test_image_and_its_recipe import _open, _press, page, server  # noqa: F401  (fixtures: Chromium and WebKit)
from annzarro.tests.browser.test_status_strip import SUBSET

P = "cell-gene-A"
VIEW = {"version": 1, "cellAxis": {"type": "obs", "key": "cell_type"}, "sections": [{"gene": "GENE004"}, {"gene": "GENE005"}], "titles": {"plot": "Two genes by group"}}
#: where the title's letters stand from the figure's upper edge, and where the plot's area begins
AT = """(gd) => { const from = gd.getBoundingClientRect().top, r = gd.querySelector('.gtitle').getBoundingClientRect(); return [r.top - from, r.bottom - from, gd._fullLayout._size.t]; }"""
WATCH = """() => { const plotly = window.Plotly, made = plotly.newPlot; window.__at = [];
    plotly.newPlot = async function (div, data, layout, config) { const out = await made.apply(this, arguments);
        if (config && config._exportedPlot) window.__at.push((""" + AT + """)(div)); return out; }; }"""


@pytest.mark.parametrize("part", [False, True], ids=["all cells", "with the notice of a part"])
@pytest.mark.parametrize("size", [12, 21])
@pytest.mark.parametrize("mode, boxes", [("box", "group_cells"), ("violin", "group_cells"), ("swarm", "group_cells"), ("box", "group_genes")])
def test_the_title_is_whole_and_above_the_plot(page, server, mode, boxes, size, part):  # noqa: F811
    look = {"exportWidth": 900, "exportHeight": 600, "export2x": False, "fontSize": size}
    _open(page, server, {P: {**VIEW, "mode": mode, "boxes": boxes, "look": look}}, **({"subset": SUBSET} if part else {}))
    page.evaluate(WATCH)
    places = [page.evaluate(f"() => ({AT})(document.querySelector('.tile .js-plotly-plot'))")]
    with page.expect_download(timeout=60000):
        _press(page, P, "png", "full")
    places += page.evaluate("() => window.__at")
    assert len(places) == 2, "on the page and in the image"
    for top, bottom, area in places:
        assert top >= 0 and bottom <= area + 1, f"the letters from {top} to {bottom}, the plot from {area}"
