"""How many cells a Cell-Gene Plot says it shows, on the page and in its image: those of the groups it draws, counted here from the dataset's own column.

Each row opens a view as its link brings it: a group unticked in the plot, one turned off in the grouping, cells in no group, a small group hidden.
"""
import base64
import copy
import html
import json
import re

import numpy as np
import pytest

from annzarro.tests.browser import test_cell_gene_panel as panel
from annzarro.tests.browser.test_a_cell_gene_image_says_what_it_leaves_out import WATCH, _budget, _text
from annzarro.tests.browser.test_cell_gene_panel import DATA, GA, GENES, P, S1, TP, _drawn, _plot, _sig, _url, page, served  # noqa: F401  (fixtures)

TYPE_OF = dict(zip(DATA.obs_names, DATA.obs["cell_type"].astype(str)))
COLUMN, GROUPING = {"type": "obs", "key": "cell_type"}, {"type": "cell-group", "key": GA}
ALL = {"B cell", "T cell", "NK cell", "Monocyte", "Dendritic", "Platelet"}
#: how the user made the view: the plot's groups, the grouping's own settings, the types drawn, and the words of each cause
VIEWS = {
    "every group": (COLUMN, None, ALL, []),
    "one unticked": ({**COLUMN, "unticked": ["c:B cell"]}, None, ALL - {"B cell"}, ["filtered out"]),
    "two unticked": ({**COLUMN, "unticked": ["c:B cell", "c:T cell"]}, None, ALL - {"B cell", "T cell"}, ["filtered out"]),
    "one of a grouping unticked": ({**GROUPING, "unticked": ["c:B cell"]}, {}, ALL - {"B cell"}, ["filtered out"]),
    "small groups collected and one unticked": ({**GROUPING, "unticked": ["c:B cell"]}, {"small": {"mode": "collect"}}, ALL - {"B cell"}, ["filtered out"]),
    "one turned off in the grouping": (GROUPING, {"visible": {"mode": "except", "keys": [["c:B cell"]]}}, ALL - {"B cell"}, ["1 group of 'Types' turned off"]),
    "one turned off and another unticked": ({**GROUPING, "unticked": ["c:T cell"]}, {"visible": {"mode": "except", "keys": [["c:B cell"]]}}, ALL - {"B cell", "T cell"},
                                            ["1 group of 'Types' turned off", "filtered out"]),
    "cells in no group": (GROUPING, {"levels": ["c:B cell", "c:T cell"]}, {"B cell", "T cell"}, ["in no group of 'Types'"]),
    "a small group hidden": (GROUPING, {"small": {"mode": "hide"}}, ALL - {"Platelet"}, ["in no group of 'Types'"]),
    "only a small group (the part has none of its cells)": (GROUPING, {"levels": ["c:Platelet"]}, {"Platelet"}, ["in no group of 'Types'"])}
KINDS = {"dots": {}, "heatmap": {"mode": "heatmap"}, "3-D": {"view": "3d"}, "box of groups": {"mode": "box"},
         "box": {"mode": "box", "boxes": "group_cells"}, "violin": {"mode": "violin", "boxes": "group_cells"}, "swarm": {"mode": "swarm", "boxes": "group_cells"}}
NOTICE = "(s) => (document.querySelector(s + ' .cgene-plot').layout.annotations || []).filter((one) => one.name === 'coverage-notice').map((one) => one.text)"


def _open(page, served, axis, grouping, part, **plot):  # noqa: F811
    more = dict(grouping or {})
    factor = {"source": COLUMN, **({"levels": more.pop("levels"), "rest": "exclude"} if "levels" in more else {})}
    configs = {P: _plot(cellAxis=axis, sections=[{"source": S1, "rows": "genes"}], look={"exportWidth": 900, "exportHeight": 600, "export2x": False}, **plot), S1: _sig(S1, "Markers", GENES[5:7])}
    if grouping is not None:
        configs[GA] = {"id": GA, "title": "Types", "version": 1, "partitionings": [factor], **more}
    head, code = _url(served, [P, S1], configs).split("#view=")
    view = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
    page.goto(head + "#view=" + base64.urlsafe_b64encode(json.dumps({**view, **({"subset": {"n": 200, "seed": 0}} if part else {})}).encode()).decode().rstrip("="))
    page.wait_for_selector(f"{TP} .cgene-panel[data-state]", timeout=30000)
    _drawn(page)
    page.wait_for_function("(s) => { const gd = document.querySelector(s + ' .cgene-plot'); return !!(gd && gd.data && gd.data.length); }", arg=TP)


def _notice(page):  # noqa: F811
    return [html.unescape(one) for one in page.evaluate(NOTICE, TP)]


def _image(page):  # noqa: F811
    page.evaluate(WATCH)
    page.click(f"{TP} .cgene-options-btn")
    with page.expect_download(timeout=60000):
        page.click("[data-popover='plot-options'] .az-pop-export-btn[data-format='png'][data-how='full']")
    return _text(page.evaluate("() => window.__svgs[window.__svgs.length - 1]"))


@pytest.mark.parametrize("part", [False, True], ids=["all cells", "a part of them"])
@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("kind", KINDS)
def test_the_number_is_that_of_the_cells_whose_groups_are_drawn(page, served, kind, view, part):  # noqa: F811
    axis, grouping, drawn, causes = VIEWS[view]
    _open(page, served, axis, grouping, part, **KINDS[kind])
    cells = page.evaluate("async () => Array.from((await import('/static/js/data-manager.js')).DataManager.getCells())")
    assert len(cells) == (200 if part else 1200), "the case"
    count = sum(TYPE_OF[cell] in drawn for cell in cells)
    said, image = _notice(page), _image(page)
    if count == 1200:
        assert said == [] and "cellsshown" not in image, "every cell is drawn, and nothing is said of it"
        return
    first = f"{count:,} of 1,200 cells shown"
    assert len(said) == 1 and first in said[0], f"{first}: {said}"
    counts = [int(line.split(" ")[0].replace(",", "")) for line in re.sub(r"</?b>", "", said[0]).split("<br>")]
    assert min(counts) >= 0 and sum(counts) == 1200, f"the cells shown and those of each cause are all the cells: {counts}"
    assert first.replace(" ", "") in image, "the image says the same"
    left = len(cells) - count
    assert all(cause in said[0] for cause in causes if left), f"and why: {said}"


def test_a_swarm_that_draws_a_sample_counts_the_groups_left_out_beside_it(page, served):  # noqa: F811
    _budget(page, 60)
    _open(page, served, *VIEWS["one unticked"][:2], False, **KINDS["swarm"])
    points = page.evaluate("(s) => { const gd = document.querySelector(s + ' .cgene-plot'), x = gd.data.filter((t) => t.name === 'swarm points'); return x.reduce((n, t) => n + t.x.length, 0); }", TP)
    said = _notice(page)
    assert len(said) == 1 and "of 1,200 cells shown" in said[0] and "500 filtered out" in said[0] and "not drawn as points: a sample; the statistics use all" in said[0], said
    assert said[0].startswith(f"<b>{points // 2} of"), f"two genes, each with the same cells: {points} points, {said}"


@pytest.mark.parametrize("axis", [COLUMN, {**COLUMN, "unticked": ["c:B cell"]}], ids=["the groups all ticked", "one unticked before"])
@pytest.mark.parametrize("kind", ["box", "swarm"])
def test_single_cells_without_groups_are_all_shown(page, served, kind, axis):  # noqa: F811
    _open(page, served, axis, None, False, mode=kind, boxes="gene_cells")
    assert _notice(page) == [], "every cell is in the box of its gene"


def test_a_sample_of_single_cells_says_that_the_statistics_use_all(page, served):  # noqa: F811
    _budget(page, 60)
    _open(page, served, COLUMN, None, False, mode="swarm", boxes="gene_cells")
    said = _notice(page)
    assert len(said) == 1 and "of 1,200 cells shown" in said[0] and "not drawn as points: a sample; the statistics use all" in said[0] and "group" not in said[0], said


@pytest.fixture(scope="module")
def without_values(tmp_path_factory):
    """A dataset of which 30 cells have no condition."""
    was, make, obs = panel.DATA, panel._focus._make_store, DATA.obs.copy()
    obs.loc[obs.index[:30], "condition"] = np.nan
    panel.DATA = copy.copy(DATA)
    panel.DATA.obs = obs
    panel._focus._make_store = panel._make_store
    try:
        proc, root, store = panel._serve(tmp_path_factory)
    finally:
        panel.DATA, panel._focus._make_store = was, make
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("kind", ["dots", "box"])
def test_cells_without_a_value_in_a_column_are_a_group_and_shown(page, without_values, kind):  # noqa: F811
    _open(page, without_values, {"type": "obs", "key": "condition"}, None, False, **KINDS[kind])
    sizes = page.evaluate("(s) => { const p = document.querySelector(s + ' .cgene-plot'); return JSON.stringify(p.layout.yaxis.ticktext || p.layout.xaxis.ticktext) + JSON.stringify(p.data.map((t) => t.name)); }", TP)
    assert _notice(page) == [], f"they are drawn: {sizes}"
    if kind == "dots":
        assert page.evaluate("(s) => document.querySelector(s + ' .cgene-plot').layout.yaxis.ticktext.length", TP) == 3, f"two conditions and the cells without one: {sizes}"
