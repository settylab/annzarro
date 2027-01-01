"""A Box Plot draws at most the 20 lowest and the 20 highest outliers of a box of many cells. Its image says how many it leaves out: those beyond the
whiskers, counted here from the dataset with numpy, less the points that are in the picture."""
import base64
import html
import json

import numpy as np
import pytest

from annzarro import export
from annzarro.tests.browser.test_a_cell_gene_image_says_what_it_leaves_out import WATCH, _text
from annzarro.tests.browser.test_a_cell_gene_plot_counts_the_cells_it_draws import NOTICE
from annzarro.tests.browser.test_a_box_plots_whiskers_are_those_chosen import CELLS, GROUPS, MANY, ONE, TWO, TYPES, VALUES, _beyond, _configs, _open, served, shipped  # noqa: F401  (fixtures)
from annzarro.tests.browser.test_cell_gene_panel import DATA, GA, GENES, P, S1, TP, _drawn, _plot, _sig, _url, page  # noqa: F401  (a fixture)
from annzarro.tests.integration.test_export_headless import cli, split_recipe

BY_TYPE = [VALUES[TYPES == name, gene] for gene in (5, 6) for name in sorted(set(TYPES))]
#: the plot's settings, its genes, and the values of each box
VIEWS = {"one box of single cells": (CELLS, ONE, [VALUES[:, 5]]), "two boxes of single cells": (CELLS, TWO, [VALUES[:, 5], VALUES[:, 6]]),
         "a tight group and a few far above": (CELLS, GENES[7:8], [VALUES[:, 7]]),
         "the cells of each group": (GROUPS, TWO, BY_TYPE), "axes swapped": ({**GROUPS, "swap": True}, TWO, BY_TYPE),
         "a gene over 1,200 groups, past the matrix limit": ({"boxes": "gene_groups", "cellAxis": {"type": "obs", "key": "many"}}, TWO, [VALUES[:, 5], VALUES[:, 6]]),
         "more than 20,000 in all": ({"boxes": "gene_groups", "cellAxis": {"type": "obs", "key": "many"}}, [GENES[gene] for gene in MANY], [VALUES[:, gene] for gene in MANY])}
#: the views below the matrix limit, on a server as it comes
AS_SHIPPED = {"more than 20,000 in all"}
#: the points of the picture, beside the page's own
COUNT = """() => { const made = window.Plotly.newPlot; window.__points = []; window.Plotly.newPlot = async function (div, data, layout, config) {
    if (config && config._exportedPlot) window.__points.push(data.filter((t) => t.name === 'points').reduce((n, t) => n + t.x.length, 0)); return made.apply(this, arguments); }; }"""


def _said(page):  # noqa: F811
    notices = page.evaluate(NOTICE, TP)
    assert len(notices) == 1, notices
    return html.unescape(notices[0]).split("<br>")


def _image(page, way="full"):  # noqa: F811
    page.evaluate(WATCH)
    page.evaluate(COUNT)
    if way == "camera":
        page.locator(f"{TP} .js-plotly-plot .main-svg").first.hover(force=True)
        with page.expect_download(timeout=60000):
            page.click(f"{TP} .modebar-btn[data-title='Download plot as a png']")
    else:
        page.click(f"{TP} .cgene-options-btn")
        if way == "copy":
            page.evaluate("() => { Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { write: async (items) => { await items[0].getType('image/png'); } } }); }")
            page.click("[data-popover='plot-options'] .az-pop-copy-btn")
            page.wait_for_function("() => window.__svgs.length > 0", timeout=60000)
        else:
            with page.expect_download(timeout=60000):
                page.click("[data-popover='plot-options'] .az-pop-export-btn[data-format='png'][data-how='full']")
    return _text(page.evaluate("() => window.__svgs[window.__svgs.length - 1]")), page.evaluate("() => window.__points")[-1]


@pytest.mark.parametrize("view", VIEWS)
def test_the_image_says_how_many_outliers_it_does_not_draw(page, request, view):  # noqa: F811
    """Wherever the strip says "Outliers capped"."""
    settings, genes, boxes = VIEWS[view]
    _open(page, request.getfixturevalue("shipped" if view in AS_SHIPPED else "served"), _configs(settings, genes))
    said = _said(page)
    words, points = _image(page)
    left = sum(_beyond(values) for values in boxes) - points
    assert left > 0 and points > 0, "the case"
    if view in AS_SHIPPED:
        assert points == 20000, "the case: the limit of a whole plot"
    line = f"{left:,} {'outlier' if left == 1 else 'outliers'} not drawn; {'the box counts' if len(boxes) == 1 else 'the boxes count'} all"
    assert said == ["<b>1,200 cells</b>", line], f"{points} points in the picture: {said}"
    assert line.replace(" ", "") in words, f"{line}: {words[:400]}"
    page.keyboard.press("Escape")
    page.click(f"{TP} .plot-status button:has-text('Outliers capped')")
    page.wait_for_function("(n) => document.body.innerText.includes(n + ' outliers are beyond the whiskers and not drawn')", arg=f"{left:,}", timeout=10000)


@pytest.mark.parametrize("way", ["camera", "copy"])
def test_the_other_ways_out_say_it_too(page, served, way):  # noqa: F811
    _open(page, served, _configs(CELLS, ONE))
    line = _said(page)[1]
    words, points = _image(page, way)
    assert line == f"{_beyond(VALUES[:, 5]) - points} outliers not drawn; the box counts all" and line.replace(" ", "") in words, words[:400]


@pytest.mark.parametrize("box", [{"whiskers": "range"}, {"points": "none"}], ids=["whiskers from Min to max", "no points"])
def test_a_plot_that_leaves_none_out_by_itself_says_nothing(page, shipped, box):  # noqa: F811
    """A gene over 1,200 groups, whose values the page holds."""
    _open(page, shipped, _configs({"boxes": "gene_groups", "cellAxis": {"type": "obs", "key": "many"}}, TWO, **box))
    words, points = _image(page)
    assert points == 0 and page.evaluate(NOTICE, TP) == [] and "notdrawn" not in words, words[:400]


def test_the_command_says_it_too_and_once_in_a_figure_made_again(served, tmp_path):
    view = json.loads(base64.urlsafe_b64decode(_url(served, [P, S1], _configs(GROUPS, TWO)).split("#view=")[1] + "=="))
    export.export_panels(served[1], {"name": "box", "view": view}, formats="png", out=tmp_path, timeout=240)
    figure, = tmp_path.glob("*.png")
    done = cli([str(served[1]), "--from", str(figure), "--out", str(tmp_path / "again.svg")], tmp_path)
    assert done.returncode == 0, done.stderr
    words = _text(split_recipe((tmp_path / "again.svg").read_bytes(), "svg")[0])
    assert words.count("outliersnotdrawn;theboxescountall") == 1, words[:400]


@pytest.mark.parametrize("why, height", [("a part of the cells", 600), ("four reasons", 600), ("four reasons", 160)])
def test_the_line_stands_under_the_reasons_for_the_cells_and_in_a_low_image(page, served, why, height):  # noqa: F811
    """A part of the cells alone; and with it two types in no group, a group turned off in the grouping and one unticked in the plot."""
    if why == "a part of the cells":
        configs, drawn = _configs(GROUPS, TWO), sorted(set(TYPES))
    else:
        configs, drawn = _configs({"boxes": "group_cells", "cellAxis": {"type": "cell-group", "key": GA, "unticked": ["c:T cell"]}}, TWO), ["NK cell", "Monocyte"]
        configs[GA] = {"id": GA, "title": "Types", "version": 1, "visible": {"mode": "except", "keys": [["c:B cell"]]},
                       "partitionings": [{"source": {"type": "obs", "key": "cell_type"}, "levels": ["c:B cell", "c:T cell", "c:NK cell", "c:Monocyte"], "rest": "exclude"}]}
    configs[P]["look"]["exportHeight"] = height
    _open(page, served, configs, {"n": 1000, "seed": 0})
    said = _said(page)
    mine = np.isin(DATA.obs_names, page.evaluate("async () => Array.from((await import('/static/js/data-manager.js')).DataManager.getCells())"))
    assert mine.sum() == 1000, "the case"
    words, points = _image(page)
    left = sum(_beyond(VALUES[mine & (TYPES == name), gene]) for gene in (5, 6) for name in drawn) - points
    line = f"{left:,} outliers not drawn; the boxes count all"
    assert left > 0 and said[-1] == line and len(said) == (3 if why == "a part of the cells" else 6), said
    assert why == "a part of the cells" or said[4] == "...and 1 more", said
    assert line.replace(" ", "") in words, words[:400]
