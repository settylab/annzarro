"""What the bytes of an exported figure hold (static/js/utils/recipe-view.js).

A dataset in a folder of its own, with words that must not leave with a figure: a column the plot does not use, a
field, a gene list, a table's search and another panel's title. The figure is read byte by byte, and ``--from`` makes
the same picture from what is left.

Needs a Chrome, Chromium or Edge; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import json
import re
import shutil

import pytest
from PIL import Image

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.export import read_recipe
from annzarro.tests.integration.test_export_reproducible import FIXTURE, UMAP, _export

MARKS = [b"MARK_folder", b"MARK_listed", b"MARK_search", b"MARK_title", b"MARK_closed"]


#: the plot filtered by a table's search or by a condition of it, colored by a signature's score, with a legend entry
#: hidden (of a column, of a grouping), or a Cell-Gene plot whose one row per section is scored by the z-score
CASES = ["plain", "search", "condition", "score", "hidden", "hidden-group", "cell-score"]
GROUPING = {"id": "cell-grouping-3", "title": "Grouping 1", "version": 1,
            "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}
#: a setting a user chose, and what differs when it is taken away
CHOICES = {"hidden": ("color", "hiddenLevels"), "hidden-group": ("color", "hiddenLevels"), "cell-score": (None, "cellScore")}


def _plot_of(case):
    return "cell-gene-1" if case == "cell-score" else "cell-plot-1"
CONDITION = {"logic": "AND", "criteria": [{"condition": "=", "data": "cell_type", "origData": "obs_cell_type_main",
                                          "type": "string", "value": ["Kupffer"]}]}


def _set(case, without=False):
    plot = {"id": "cell-plot-1", **UMAP, "color": {"type": "obs", "key": "cell_type", "column": ""},
            "exportWidth": 600, "exportHeight": 400, "scaleExport": False}
    filtered = case in ("search", "condition")
    if filtered:
        plot["tableFilter"] = "cell-table-1"
    if case == "score":
        plot["color"] = {"type": "gene-score", "key": "gene-signature-2", "column": "mean", "layer": "X"}
    if case == "hidden":
        plot["color"]["hiddenLevels"] = ["Kupffer"]
    if case == "hidden-group":
        plot["color"] = {"type": "cell-group", "key": GROUPING["id"], "column": "", "hiddenLevels": ['["c:Kupffer"]']}
    scored = {"id": "cell-gene-1", "version": 1, "mode": "box", "boxes": "group_cells", "cellScore": "zscore_mean",
              "cellAxis": {"type": "obs", "key": "cell_type"}, "sections": [{"source": "gene-signature-2", "rows": "set"}],
              "color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"},
              "exportWidth": 600, "exportHeight": 400, "scaleExport": False}
    if without:
        where, key = CHOICES[case]
        del (plot[where] if where else scored)[key]
    table = {"id": "cell-table-1", "title": "MARK_title table", "searchText": "" if filtered else "MARK_search",
             "columns": [{"type": "obs", "key": "cell_type", "column": ""}]}
    if case == "search":
        table["searchText"] = "Kupffer"
    if case == "condition":
        table["searchBuilderConfig"] = CONDITION
    return {"name": "s", "view": {"v": 1, "constants": {"focusedGene": "GENE004", "focusedCell": "cell_0011"},
                                  "layout": {"v": 1, "controlState": {},
                                             "hierarchy": [{"type": "split", "direction": "horizontal",
                                                            "panes": [{"percentage": 50}, {"percentage": 50}],
                                                            "children": [{"type": "tile", "id": "cell-plot-1"},
                                                                         {"type": "tile", "id": "cell-table-1"}]}],
                                             "panelConfigs": {
                                                 "cell-plot-1": plot, "cell-table-1": table, GROUPING["id"]: GROUPING, "cell-gene-1": scored,
                                                 "gene-signature-1": {"id": "gene-signature-1", "genes": ["MARK_listed"], "version": 1},
                                                 "gene-signature-2": {"id": "gene-signature-2", "genes": ["GENE001", "GENE004"], "version": 1},
                                                 "cell-plot-9": {"id": "cell-plot-9", "title": "MARK_closed"}}}}}


@pytest.fixture(scope="module", params=CASES)
def made(request, tmp_path_factory):
    base = tmp_path_factory.mktemp("contents")
    store = base / "MARK_folder" / "fixture_small.zarr"
    shutil.copytree(FIXTURE, store)
    (base / "view.json").write_text(json.dumps(_set(request.param)))
    files = {}
    for fmt in ("png", "svg"):
        target = base / f"fig.{fmt}"
        proc = _export([str(base / "view.json"), "--store", str(store), "--panel", _plot_of(request.param), "--out", str(target)], base)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        files[fmt] = target
    return base, store, files, request.param


def test_the_bytes_hold_no_word_the_plot_does_not_need(made):
    _, _, files, case = made
    for path in files.values():
        data = path.read_bytes()
        assert not [m for m in MARKS if m in data], path.name
        recipe = read_recipe(str(path))
        view = recipe["panel_set"]["view"]
        read = {"search": {"cell-table-1"}, "condition": {"cell-table-1"}, "score": {"gene-signature-2"},
                "hidden-group": {GROUPING["id"]}, "cell-score": {"gene-signature-2"}}.get(case, set())
        assert set(view["layout"]["panelConfigs"]) == {_plot_of(case)} | read
        if case == "score":
            assert view["layout"]["panelConfigs"]["cell-plot-1"]["color"]["layer"] == "X"
        if case in CHOICES:
            where, key = CHOICES[case]
            kept = view["layout"]["panelConfigs"][_plot_of(case)]
            assert (kept[where] if where else kept)[key], key
        assert recipe["panel_set"]["dataset"] == view["store"]["path"] == "fixture_small.zarr"
        assert "fields" not in view["store"]["fp"] and view["store"]["fp"]["data"]
        assert (b"gene-score" if case == "score" else b"cell_type") in data          # the control: what draws the plot is found where the words are looked for


@pytest.mark.parametrize("case", list(CHOICES))
def test_what_the_user_chose_changes_the_picture(tmp_path, case):
    """The control of those cases: without the choice the picture is another one, so a figure that forgot it would lie."""
    store = tmp_path / "fixture_small.zarr"
    shutil.copytree(FIXTURE, store)
    pixels = []
    for without in (False, True):
        (tmp_path / f"{without}.json").write_text(json.dumps(_set(case, without)))
        target = tmp_path / f"{without}.png"
        proc = _export([str(tmp_path / f"{without}.json"), "--store", str(store), "--panel", _plot_of(case), "--out", str(target)], tmp_path)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        pixels.append(Image.open(target).tobytes())
    assert pixels[0] != pixels[1]


def test_from_the_figure_makes_the_same_figure(made, tmp_path):
    base, store, files, _ = made
    for fmt, original in files.items():
        again = tmp_path / f"again.{fmt}"
        proc = _export(["--from", str(original), "--store", str(store), "--out", str(again)], base)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert again.read_bytes() == original.read_bytes(), f"--from {fmt} is not the same figure"
