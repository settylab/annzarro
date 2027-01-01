"""The whiskers of a Box Plot are those chosen in Plot options, for every kind of box: with "Min to max" they end at the lowest and the highest value of the
box, and no value is an outlier. The numbers are counted here from the dataset with numpy."""
import base64
import copy
import csv
import io
import json

import numpy as np
import pytest

from annzarro import export
from annzarro.tests.browser import test_cell_gene_panel as panel
from annzarro.tests.browser.figure_reads import DATA_OF
from annzarro.tests.browser.test_cell_gene_box_cells import _serve_limits
from annzarro.tests.browser.test_cell_gene_panel import DATA, GENES, P, S1, TP, _drawn, _plot, _sig, _url, page  # noqa: F401  (a fixture)
from annzarro.tests.integration.test_export_headless import split_recipe

TYPES = DATA.obs["cell_type"].astype(str).to_numpy()
VALUES = DATA.logged.copy()
_rng = np.random.default_rng(5)
for _gene in (5, 6):        # most cells about 3, every fifth far above and every tenth far below
    VALUES[:, _gene] = _rng.normal(3, 0.1, len(TYPES))
    VALUES[::5, _gene] = _rng.uniform(5, 9, len(TYPES[::5]))
    VALUES[1::10, _gene] = _rng.uniform(0.1, 1, len(TYPES[1::10]))
VALUES[:, 7] = _rng.normal(5, 0.3, len(TYPES))        # and a tight group near 5 with six in a hundred spread far above it
VALUES[::17, 7] = np.linspace(20, 40, len(TYPES[::17]))
VALUES[:, 3] = np.nan                                 # and a gene without a value
MANY = [gene for gene in range(len(GENES)) if gene not in (3, 5, 6, 7)]      # near a quarter of the cells beyond each whisker, in every other gene that is expressed
for _gene in MANY:
    VALUES[:, _gene] = _rng.normal(5, 0.05, len(TYPES))
    _far = _rng.permutation(len(TYPES))[:576]
    VALUES[_far[:288], _gene], VALUES[_far[288:], _gene] = _rng.uniform(0.1, 2, 288), _rng.uniform(8, 10, 288)
ONE, TWO = GENES[5:6], GENES[5:7]
CELLS, GROUPS = {"boxes": "gene_cells"}, {"boxes": "group_cells", "cellAxis": {"type": "obs", "key": "cell_type"}}
MANY_GROUPS = {"boxes": "gene_groups", "cellAxis": {"type": "obs", "key": "many"}}


def _server(tmp_path_factory, config):
    was = panel.DATA
    panel.DATA = copy.copy(DATA)
    panel.DATA.logged = VALUES
    try:
        proc, root, store = _serve_limits(tmp_path_factory, config)
    finally:
        panel.DATA = was
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    """A small matrix limit: a plot over many groups is computed by the server."""
    yield from _server(tmp_path_factory, "limits:\n  matrix_values: 1000\n")


@pytest.fixture(scope="module")
def shipped(tmp_path_factory):
    yield from _server(tmp_path_factory, "limits:\n  matrix_values: 400000\n")


def _beyond(values):
    """The values beyond the whiskers of a box, as numpy counts them."""
    q1, q3 = np.quantile(values.astype(float), [0.25, 0.75])
    return int(np.sum((values < q1 - 1.5 * (q3 - q1)) | (values > q3 + 1.5 * (q3 - q1))))


def _configs(settings, genes, **box):
    return {P: _plot(mode="box", sections=[{"source": S1, "rows": "genes"}], look={"exportWidth": 900, "exportHeight": 600, "export2x": False}, **settings, **({"box": box} if box else {})),
            S1: _sig(S1, "Markers", genes)}


def _open(page, served, configs, subset=None):  # noqa: F811
    head, code = _url(served, [P, S1], configs).split("#view=")
    view = {**json.loads(base64.urlsafe_b64decode(code + "==")), **({"subset": subset} if subset else {})}
    page.goto(head + "#view=" + base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("="))
    page.wait_for_function("(s) => { const gd = document.querySelector(s + ' .cgene-plot'); return !!(gd && gd.data && gd.data.some((t) => t.name === 'whiskers')); }", arg=TP, timeout=60000)
    _drawn(page)


#: the ends of the whiskers, the points drawn, the hovers of the boxes
FIGURE = """(s) => { const gd = document.querySelector(s + ' .cgene-plot'), of = (name) => gd.data.find((t) => t.name === name), side = gd.layout.xaxis.tickvals ? 'y' : 'x', v = of('whiskers')[side].filter((n) => Number.isFinite(n));
    return { ends: [Math.min(...v), Math.max(...v)], points: (of('points') || { x: [] }).x.length, hovers: of('boxes').hovertext, all: JSON.stringify(gd.data) }; }"""
#: whether the upper whisker ends at a value
ENDS_AT = "([s, high]) => { const lines = ((" + DATA_OF + ")(s + ' .cgene-plot') || []).find((t) => t.name === 'whiskers'); return !!lines && Math.abs(Math.max(...lines.y.filter((n) => Number.isFinite(n))) - high) < 1e-4; }"
#: the plot's settings, and the server: the page's own boxes come from a server as shipped, the others past a small matrix limit
WAYS = {"single cells": (CELLS, "served"), "the cells of each group": (GROUPS, "served"), "a gene over groups, by the server": (MANY_GROUPS, "served"),
        "a gene over groups, by the page": (MANY_GROUPS, "shipped"), "each gene split by the groups": ({**CELLS, "cellAxis": GROUPS["cellAxis"], "cells": "groups"}, "served"), "axes swapped": ({**CELLS, "swap": True}, "served"), "a log axis": ({**GROUPS, "valueScale": "log"}, "served")}


def _table(page):  # noqa: F811
    page.click(f"{TP} .cgene-options-btn")
    with page.expect_download() as got:
        page.click("[data-popover='plot-options'] .cgene-export .cgene-csv-btn")
    page.keyboard.press("Escape")
    with open(got.value.path(), encoding="utf-8") as file:
        return list(csv.DictReader(io.StringIO(file.read())))


@pytest.mark.parametrize("way", WAYS)
def test_min_to_max_ends_at_the_lowest_and_the_highest_value(page, request, way):  # noqa: F811
    settings, server = WAYS[way]
    _open(page, request.getfixturevalue(server), _configs(settings, ONE, whiskers="range"))
    shown, values = page.evaluate(FIGURE, TP), VALUES[:, 5].astype(np.float32)
    assert np.allclose(shown["ends"], [values.min(), values.max()], rtol=1e-5), shown["ends"]
    assert shown["points"] == 0 and not any("outlier" in text for text in shown["hovers"]), shown["hovers"]
    rows = _table(page)
    assert min(float(row["min"]) for row in rows) == pytest.approx(values.min(), rel=1e-5)
    assert all((row["lower whisker"], row["upper whisker"], row["outliers"]) == (row["min"], row["max"], "0") for row in rows), rows


@pytest.mark.parametrize("way", ["single cells", "each gene split by the groups", "a gene over groups, by the server"])
def test_a_box_without_a_value_stays_empty_beside_the_others(page, request, way):  # noqa: F811
    settings, server = WAYS[way]
    _open(page, request.getfixturevalue(server), _configs(settings, [GENES[3], GENES[5]], whiskers="range"))
    shown, values = page.evaluate(FIGURE, TP), VALUES[:, 5].astype(np.float32)
    assert np.allclose(shown["ends"], [values.min(), values.max()], rtol=1e-5) and shown["points"] == 0, shown["ends"]


@pytest.mark.parametrize("way", ["single cells", "the cells of each group", "a gene over groups, by the server"])
def test_the_choice_can_be_taken_back(page, request, way):  # noqa: F811
    settings, server = WAYS[way]
    _open(page, request.getfixturevalue(server), _configs(settings, ONE))
    first, values = page.evaluate(FIGURE, TP), VALUES[:, 5]
    table = _table(page)
    assert first["points"] > 0 and first["ends"][1] < values.max(), "the case: outliers beyond the whiskers"
    page.click(f"{TP} .cgene-options-btn")
    page.select_option("[data-popover='plot-options'] [data-option='boxWhiskers']", "range")
    page.wait_for_function(ENDS_AT, arg=[TP, float(values.max())], timeout=20000)
    page.select_option("[data-popover='plot-options'] [data-option='boxWhiskers']", "tukey")
    page.wait_for_function(ENDS_AT, arg=[TP, first["ends"][1]], timeout=20000)
    page.keyboard.press("Escape")
    _drawn(page)
    assert page.evaluate(FIGURE, TP)["all"] == first["all"]
    assert _table(page) == table


def test_the_command_draws_them_too(served, tmp_path):
    points = []
    for whiskers in ("tukey", "range"):
        view = json.loads(base64.urlsafe_b64decode(_url(served, [P, S1], _configs(CELLS, ONE, whiskers=whiskers)).split("#view=")[1] + "=="))
        export.export_panels(served[1], {"name": whiskers, "view": view}, formats="svg", out=tmp_path / whiskers, timeout=240)
        figure, = (tmp_path / whiskers).glob("*.svg")
        points.append(split_recipe(figure.read_bytes(), "svg")[0].count('class="point"'))
    assert points[0] > points[1], f"outliers in the first alone: {points}"


@pytest.mark.parametrize("way", ["single cells", "a gene over groups, by the server"])
def test_a_violin_has_no_whiskers_to_choose(page, request, way):  # noqa: F811
    """A violin draws no whiskers: the choice says so, and a plot that kept "Min to max" from a Box Plot still counts its CSV's whiskers and outliers
    at 1.5 x IQR."""
    settings, server = WAYS[way]
    configs = _configs(settings, ONE, whiskers="range")
    configs[P]["mode"] = "violin"
    served = request.getfixturevalue(server)
    page.goto(_url(served, [P, S1], configs))
    page.wait_for_function("(s) => { const gd = document.querySelector(s + ' .cgene-plot'); return !!(gd && gd.data && gd.data.some((t) => t.name === 'violins')); }", arg=TP, timeout=60000)
    _drawn(page)
    rows, values = _table(page), VALUES[:, 5].astype(np.float32)
    assert any(row["outliers"] != "0" and float(row["upper whisker"]) < float(row["max"]) for row in rows), rows
    if way == "single cells":
        assert sum(int(row["outliers"]) for row in rows) == _beyond(values)
    page.click(f"{TP} .cgene-options-btn")
    choice = page.locator("[data-popover='plot-options'] [data-option='boxWhiskers']")
    assert choice.is_disabled()
    assert "A violin draws no whiskers." in page.locator("[data-popover='plot-options']").inner_html()
