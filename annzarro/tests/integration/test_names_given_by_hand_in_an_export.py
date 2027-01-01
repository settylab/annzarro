"""Names and colors given to groups by hand belong to the groups they were given to: ``annzarro export`` uses them where the set is saved in the dataset or names
it by its file name, and else leaves them out and says so. A path is not enough: a dataset clustered anew in its place has the same path and other groups."""
import json
import re
import shutil

import anndata
import numpy as np
import pytest

from annzarro.core import dataset_panel_sets, fingerprint, get_reader
from annzarro.tests.headless.need_browser import require_browser
from annzarro.tests.integration.test_export_headless import FIXTURE, cli

require_browser()

NAME, RED, LINE = "My own name", "#ff0000", (
    "Note: the names and colors given to groups by hand were not used: the set does not say for certain that it was made on this dataset. "
    "A set saved in the dataset keeps them.")


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    """The dataset in a subfolder, a copy whose cells are in other groups of the same names, and one of other cells."""
    base = tmp_path_factory.mktemp("names")
    here, regrouped, other = base / "data" / "sub" / "x.zarr", base / "copies" / "sub" / "x.zarr", base / "other" / "sub" / "x.zarr"
    for path in (here, regrouped, other):
        path.parent.mkdir(parents=True)
        shutil.copytree(FIXTURE, path)
    for path, change in ((regrouped, "groups"), (other, "cells")):
        data = anndata.read_zarr(path)
        if change == "groups":
            data.obs["cell_type"] = data.obs["cell_type"].to_numpy()[np.random.default_rng(1).permutation(data.n_obs)]
            data.obs["cell_type"] = data.obs["cell_type"].astype("category")
        else:
            data = data[: data.n_obs - 5].copy()
        shutil.rmtree(path)
        data.write_zarr(path)
    return {"here": here, "regrouped": regrouped, "other": other, "group": str(anndata.read_zarr(here).obs["cell_type"].astype("category").cat.categories[0]),
            "fp": fingerprint.compute(get_reader(str(here)), str(here))}


def _set(stores, store, named=True):
    um = {"type": "obsm", "key": "X_umap"}
    group = f"c:{stores['group']}"
    names = {"labels": {group: NAME}, "colors": {"overrides": {group: RED}}} if named else {}
    view = {"v": 1, "layout": {"v": 1, "controlState": {}, "hierarchy": [{"type": "tile", "id": "cell-plot-1"}], "panelConfigs": {
        "cell-plot-1": {"id": "cell-plot-1", "x": {**um, "column": "0"}, "y": {**um, "column": "1"}, "color": {"type": "cell-group", "key": "cell-grouping-1"},
                        "exportWidth": 900, "exportHeight": 600, "scaleExport": False},
        "cell-grouping-1": {"id": "cell-grouping-1", "title": "Mine", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}, **names}]}}}}
    return {"name": "a set", "view": {**view, **({"store": store} if store else {})}}


def _made(folder, dataset, *args):
    """Whether the figure has the name, whether it has the color, what the command said, and the figure."""
    done = cli([str(dataset), *args, "--format", "svg", "--out", str(folder / "out"), "--no-sandbox"], folder, {"ANNZARRO_HOME": str(folder / "home")})
    assert done.returncode == 0, done.stderr[-1500:]
    file, = (folder / "out").glob("*.svg")
    drawn = re.sub(r"<metadata.*?</metadata>", "", file.read_text(encoding="utf-8"), flags=re.S)
    return NAME in re.sub(r"<[^>]*>", " ", drawn), bool(re.search(r"rgb\(255, 0, 0\)|#ff0000", drawn)), done.stderr + done.stdout, file


def _by_file(folder, stores, dataset, store, *args, named=True):
    (folder / "set.json").write_text(json.dumps(_set(stores, store, named)))
    return _made(folder, dataset, "--panel-set", str(folder / "set.json"), *args)


def _saved(stores, where):
    here = str(stores["here"])
    return {"no dataset named": None, "its file name": {"path": "x.zarr", "name": "x.zarr"},
            "a subfolder of the data folder": {"path": "sub/x.zarr", "abs": here, "name": "x.zarr"},
            "directly in the data folder, moved since": {"path": "x.zarr", "abs": "/nowhere/x.zarr", "name": "x.zarr"},
            "its full path": {"path": here, "name": "x.zarr"},
            "as downloaded": {"path": "sub/x.zarr", "name": "x.zarr", "outside": False, "fp": stores["fp"]},
            "as downloaded, no fingerprint": {"path": "sub/x.zarr", "name": "x.zarr", "outside": False},
            "another folder": {"path": "old/x.zarr", "abs": "/nowhere/old/x.zarr", "name": "x.zarr", "fp": stores["fp"]}}[where]


@pytest.mark.parametrize("where", ["no dataset named", "its file name", "directly in the data folder, moved since"])
def test_they_are_used_on_their_own_dataset_and_by_a_figure_made_again(stores, tmp_path, where):
    name, red, said, figure = _by_file(tmp_path, stores, stores["here"], _saved(stores, where))
    assert (name, red) == (True, True) and LINE not in said, said
    (tmp_path / "again").mkdir()
    name, red, said, _ = _made(tmp_path / "again", stores["here"], "--from", str(figure))
    assert (name, red) == (True, True) and LINE not in said, said


@pytest.mark.parametrize("where", ["a subfolder of the data folder", "its full path", "as downloaded", "as downloaded, no fingerprint", "another folder"])
def test_not_known_to_be_the_same_they_are_left_out_and_the_command_says_so(stores, tmp_path, where):
    name, red, said, _ = _by_file(tmp_path, stores, stores["here"], _saved(stores, where))
    assert (name, red) == (False, False) and LINE in said, said


@pytest.mark.parametrize("where", ["as downloaded", "a subfolder of the data folder"])
def test_never_on_other_groups_of_the_same_names(stores, tmp_path, where):
    """A copy of the dataset, at the same place in another data folder, whose cells lie in other groups: the fingerprint cannot tell."""
    store = _saved(stores, where) | {"fp": stores["fp"]}
    assert fingerprint.compute(get_reader(str(stores["regrouped"])), str(stores["regrouped"]))["data"] == stores["fp"]["data"], "the case: the same cells"
    name, red, said, _ = _by_file(tmp_path, stores, stores["regrouped"], store, "--allow-other-store")
    assert (name, red) == (False, False) and LINE in said, said


@pytest.mark.parametrize("where", ["a subfolder of the data folder", "its full path"])
def test_never_on_a_dataset_clustered_anew_in_its_place(stores, tmp_path, where):
    """The set names the dataset by its full path; its cells lie in other groups of the same names since."""
    at = str(stores["regrouped"])
    store = {"path": "sub/x.zarr", "abs": at, "name": "x.zarr", "fp": stores["fp"]} if "subfolder" in where else {"path": at, "name": "x.zarr", "fp": stores["fp"]}
    name, red, said, _ = _by_file(tmp_path, stores, stores["regrouped"], store)
    assert (name, red) == (False, False) and LINE in said, said


def test_never_by_a_figure_on_another_dataset_of_the_same_file_name(stores, tmp_path):
    """A figure the command makes names its dataset by the file name alone: what it left out does not come back with it."""
    first = _by_file(tmp_path, stores, stores["here"], _saved(stores, "a subfolder of the data folder"))
    (tmp_path / "again").mkdir()
    name, red, said, _ = _made(tmp_path / "again", stores["regrouped"], "--from", str(first[3]), "--allow-other-store")
    print("THE FIGURE", first[:2], LINE in first[2], "| ANOTHER DATASET", name, red, LINE in said)
    assert (name, red) == (False, False), said
    assert first[:2] == (False, False) and LINE in first[2], first[2]


@pytest.mark.parametrize("where", ["as downloaded", "a subfolder of the data folder"])
def test_never_on_a_dataset_of_other_cells(stores, tmp_path, where):
    """At the same relative path, and once at the same full path: its cells were changed since."""
    store = {**_saved(stores, where), "fp": stores["fp"], **({"abs": str(stores["other"])} if "subfolder" in where else {})}
    name, red, said, _ = _by_file(tmp_path, stores, stores["other"], store, "--allow-other-store")
    assert (name, red) == (False, False) and LINE in said, said


def test_a_set_without_such_names_says_nothing(stores, tmp_path):
    name, red, said, _ = _by_file(tmp_path, stores, stores["here"], _saved(stores, "another folder"), named=False)
    assert (name, red) == (False, False) and LINE not in said, said


@pytest.mark.parametrize("where", ["a subfolder of the data folder", "as downloaded", "another folder"])
def test_a_set_saved_in_the_dataset_keeps_them(stores, tmp_path, where):
    """The way out that the command names."""
    dataset = tmp_path / "own" / "x.zarr"
    shutil.copytree(stores["here"], dataset)
    dataset_panel_sets.save_set(str(dataset), "a set", _set(stores, _saved(stores, where)))
    name, red, said, _ = _made(tmp_path, dataset, "--panel-set", "dataset:a set")
    assert (name, red) == (True, True) and LINE not in said, said


@pytest.mark.parametrize("odd, used", [
    ({"path": ["old/x.zarr"]}, True), ({"path": "old/x.zarr", "abs": {"a": 1}}, False), ({"path": "old/x.zarr", "fp": [1]}, False)], ids=["path", "abs", "fp"])
def test_a_set_with_no_text_where_a_path_belongs_is_drawn(stores, tmp_path, odd, used):
    """A set may come from anybody. A path that is no text is none: the set names no dataset, and its names are used."""
    name, red, said, _ = _by_file(tmp_path, stores, stores["here"], odd)
    assert (name, red) == (used, used) and (LINE in said) is not used and "Traceback" not in said, said
