"""A dataset of which one column holds more or fewer values than there are cells or genes (written by a script that ended early, or for another selection).

Whose the values are nobody can say, so the column is not shown, and the page says its name and both numbers: in a notice, and in a plot that has no axis without it.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.parse

import pytest
import zarr

from annzarro.tests.browser.loading_helpers import FIXTURE, REPO, start_server
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.ui_helpers import wait_for_open, wait_until_settled
from annzarro.tests.zarr_compat import open_group, write_array

UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None}
COUNTS = {"type": "obs", "key": "total_counts", "column": ""}


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    sizes = {}

    def prepare(data):
        for name, by in (("more", 10), ("fewer", -5)):
            store = data / f"{name}.zarr"
            shutil.copytree(FIXTURE, store)
            for axis in ("obs", "var"):
                table = open_group(store, mode="a")[axis]      # by the root: opened alone, "var" lists nothing
                n = sizes[axis] = int(table["total_counts" if axis == "obs" else "gene_name"].shape[0])
                write_array(table, "odd", [float(k % 7) for k in range(n + by)], dtype="f4")
                table.attrs["column-order"] = [*table.attrs["column-order"], "odd"]
            zarr.consolidate_metadata(str(store))
    root, proc, data = start_server(tmp_path_factory, prepare=prepare)
    yield root, data, sizes
    proc.terminate()
    proc.wait(20)


def _view(only=("cell-plot-A", "cell-plot-B", "cell-table-C", "gene-plot-D")):
    odd = {"type": "obs", "key": "odd", "column": ""}
    configs = {"cell-plot-A": {"id": "cell-plot-A", "title": "A", **UMAP, "color": odd}, "cell-plot-B": {"id": "cell-plot-B", "title": "B", **UMAP, "color": COUNTS},
               "cell-table-C": {"id": "cell-table-C", "title": "C", "columns": [odd]},
               "gene-plot-D": {"id": "gene-plot-D", "title": "D", "x": {"type": "var", "key": "odd", "column": ""}, "y": {"type": "var", "key": "odd", "column": ""}, "z": None, "color": {"type": "none"}}}
    configs = {i: configs[i] for i in only}
    return {"v": 1, "layout": {"v": 1, "controlState": {}, "panelConfigs": configs, "hierarchy": [
        {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 / len(configs)}] * len(configs), "children": [{"type": "tile", "id": i} for i in configs]}]}}


@pytest.mark.parametrize("name, by", [("more", 10), ("fewer", -5)])
def test_the_plots_and_the_table_say_the_column_and_both_numbers(page, served, name, by):  # noqa: F811
    """A user opens a link to a view of which three panels show the column."""
    root, data, sizes = served
    store = str(data / f"{name}.zarr")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={base64.urlsafe_b64encode(json.dumps(_view()).encode()).decode().rstrip('=')}")
    wait_for_open(page, store)
    wait_until_settled(page)
    texts = {i: page.inner_text(f".tile[data-tile-id='{i}']") for i in ("cell-plot-A", "cell-plot-B", "cell-table-C", "gene-plot-D")}
    notices = page.locator(".notification").all_inner_texts()
    print("SAYS", texts, "| NOTICES", notices)
    cells, genes = (f"odd holds {sizes[a] + by} values for {sizes[a]} {what}, so it cannot be shown." for a, what in (("obs", "cells"), ("var", "genes")))
    assert any(cells in n for n in notices) and any(genes in n for n in notices), "AT THE QUESTION: a notice says the column and both numbers, of the cells and of the genes"
    assert genes in texts["gene-plot-D"], "the plot without its axes says it too"
    assert "details" in texts["cell-plot-A"] and "Column failed" in texts["cell-table-C"], "the plot without its color and the table are marked"
    assert "holds" not in texts["cell-plot-B"]
    assert not [n for n in notices if "The dataset has changed" in n], "nothing has changed"
    assert page.locator(".notification button:has-text('Refresh')").count(), "the file may have been read while it was written: Refresh stays at hand"


def _command(data, tmp_path, view):
    (tmp_path / "set.json").write_text(json.dumps({"name": "s", "view": view}), encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "annzarro.cli", "export", str(data / "more.zarr"), "--panel-set", str(tmp_path / "set.json"), "--format", "png", "--out", str(tmp_path / "out"), "--json"],
                         cwd=str(tmp_path), env=dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", "")), capture_output=True, text=True, timeout=300)
    files = sorted(os.listdir(tmp_path / "out")) if (tmp_path / "out").is_dir() else []
    print("COMMAND", ran.returncode, files, "ERR", ran.stderr[-1200:])
    return ran, files


def test_the_command_writes_no_file_of_it_and_says_why(served, tmp_path):
    _, data, sizes = served
    ran, files = _command(data, tmp_path, _view())
    assert not [one for one in files if "plot-D" in one], "no image of the plot whose axes are the column"
    assert ran.returncode and f"odd holds {sizes['var'] + 10} values for {sizes['var']} genes, so it cannot be shown." in ran.stderr, "AT THE QUESTION: it ends with the reason"


def test_the_command_writes_no_file_of_a_plot_whose_color_it_is(served, tmp_path):
    """A set of two plots with their axes, one of them colored by the column: that one is refused, the other is made."""
    _, data, sizes = served
    ran, files = _command(data, tmp_path, _view(("cell-plot-A", "cell-plot-B")))
    assert not [one for one in files if "plot-A" in one], "AT THE QUESTION: no image without the color that was asked for"
    assert ran.returncode and f"odd holds {sizes['obs'] + 10} values for {sizes['obs']} cells, so it cannot be shown." in ran.stderr, "it ends with the reason"
    assert [one for one in files if "plot-B" in one], "the plot whose color is there has its image"
