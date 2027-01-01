"""``annzarro export DATASET --panel-set SET`` for a dataset above the size that opens whole: a set made with every cell shown gives a figure of every cell
of DATASET, whatever the set says of where it was made, and a set of a part gives that part. The cells are counted in the file: the store's cells lie on a
grid, each at a place of its own.
"""
import json
import os

import numpy as np
import pytest

from annzarro.core import dataset_panel_sets
from annzarro.export import encode_view_payload
from annzarro.tests.headless.need_browser import require_browser
from annzarro.tests.integration.figure_numbers import Figure
from annzarro.tests.integration.present_state import CELLS, N, POP, UMAP, cell_plot, panel_set, write_store
from annzarro.tests.integration.test_export_headless import cli

require_browser()

IN_B = POP == "group_b"
#: a dataset of more than 500 cells opens on 200 of them
LIMIT = "ui:\n  defaults:\n    subset_threshold: 500\n    subset_size: 200\n"


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    """The dataset in a subfolder of the data folder, as many keep theirs."""
    base = tmp_path_factory.mktemp("every_cell")
    (base / "data" / "sub").mkdir(parents=True)
    write_store(base / "data" / "sub" / "x.zarr")
    (base / "limit.yaml").write_text(LIMIT)
    return base


def _saved(work, where):
    """What the view says of the dataset it was made on (static/js/utils/view-store.js storeRecord)."""
    here = str(work / "data" / "sub" / "x.zarr")
    return {"a subfolder of the data folder": {"path": "sub/x.zarr", "abs": here, "name": "x.zarr"},
            "outside the data folder": {"path": here, "name": "x.zarr"},
            "its file name alone": {"path": "x.zarr", "name": "x.zarr"},
            "a subfolder, as downloaded": {"path": "sub/x.zarr", "name": "x.zarr", "outside": False},
            "renamed since": {"path": "sub/old.zarr", "abs": here.replace("x.zarr", "old.zarr"), "name": "old.zarr"},
            "moved since": {"path": "elsewhere/x.zarr", "abs": "/srv/elsewhere/x.zarr", "name": "x.zarr"},
            "no dataset named": None}[where]


def _document(store=None, **cells):
    """Without the ring of the focused cell: it is drawn also where the part does not hold that cell."""
    return panel_set(cell_plot(highlightFocusedCell=False), **cells, **({"store": store} if store else {}))


def _drawn(work, folder, *args, cwd=None, limit=True):
    """The cells of the store that the figure shows, True for each, from the one file the command wrote."""
    done = cli([*args, "--format", "svg", "--out", str(folder / "out") + os.sep, "--timeout", "120", "--no-sandbox",
                *(["--config", str(work / "limit.yaml")] if limit else [])], cwd or folder, {"ANNZARRO_HOME": str(folder / "home")})
    assert done.returncode == 0, done.stderr[-1500:]
    file, = (folder / "out").iterdir()
    return Figure(file.read_text(encoding="utf-8")).points(UMAP[:, 0], UMAP[:, 1])[1] > 0.5


def _file(folder, document):
    path = folder / "set.json"
    path.write_text(json.dumps(document))
    return str(path)


WHERE = ["a subfolder of the data folder", "a subfolder, as downloaded", "outside the data folder", "its file name alone", "renamed since", "moved since", "no dataset named"]


@pytest.mark.parametrize("where", WHERE)
def test_a_set_of_every_cell_draws_every_cell(work, tmp_path, where):
    shown = _drawn(work, tmp_path, str(work / "data" / "sub" / "x.zarr"), "--panel-set", _file(tmp_path, _document(_saved(work, where), subset=None)))
    assert shown.sum() == N, "every cell of the dataset"


@pytest.mark.parametrize("where", WHERE)
def test_a_set_of_a_part_draws_that_part(work, tmp_path, where):
    """By a condition: which cells they are is known without the server."""
    part = {"n": None, "seed": 0, "where": [{"col": "population", "op": "in", "values": ["group_b"]}]}
    shown = _drawn(work, tmp_path, str(work / "data" / "sub" / "x.zarr"), "--panel-set", _file(tmp_path, _document(_saved(work, where), subset=part)))
    assert np.array_equal(shown, IN_B), f"{shown.sum()} cells, {(shown & IN_B).sum()} of the {IN_B.sum()} chosen"


def test_a_set_of_a_number_of_cells_draws_that_many(work, tmp_path):
    document = _document(_saved(work, "moved since"), subset={"n": 300, "seed": 4})
    assert _drawn(work, tmp_path, str(work / "data" / "sub" / "x.zarr"), "--panel-set", _file(tmp_path, document)).sum() == 300


def test_a_set_that_names_no_cells_draws_what_the_server_opens(work, tmp_path):
    """Made below the size that opens whole, or by an older version."""
    document = _document(_saved(work, "a subfolder of the data folder"))
    assert _drawn(work, tmp_path, str(work / "data" / "sub" / "x.zarr"), "--panel-set", _file(tmp_path, document)).sum() == 200


@pytest.mark.parametrize("given", ["a relative path", "a symbolic link"])
@pytest.mark.parametrize("where", ["a subfolder of the data folder", "no dataset named"])
def test_however_the_dataset_is_written(work, tmp_path, given, where):
    here = work / "data" / "sub" / "x.zarr"
    if given == "a symbolic link":
        (tmp_path / "other-name.zarr").symlink_to(here, target_is_directory=True)
        here = tmp_path / "other-name.zarr"
    else:
        here = os.path.relpath(here, tmp_path)
    assert _drawn(work, tmp_path, str(here), "--panel-set", _file(tmp_path, _document(_saved(work, where), subset=None))).sum() == N


@pytest.mark.parametrize("form", ["a set in the dataset", "the default set of the dataset", "a share link", "the older --store and --panel"])
def test_whatever_brings_the_set(work, tmp_path, form):
    document = _document(_saved(work, "a subfolder of the data folder"), subset=None)
    here = str(work / "data" / "sub" / "x.zarr")
    if "in the dataset" in form or "default" in form:
        here = write_store(tmp_path / "with-sets.zarr")
        dataset_panel_sets.save_set(here, "Figure 2", document, default=True)
        args = [here] + ([] if "default" in form else ["--panel-set", "Figure 2"])
    elif form == "a share link":
        args = [here, "--panel-set", "http://localhost/?dataset_path=sub/x.zarr#view=" + encode_view_payload(document["view"])]
    else:
        args = [_file(tmp_path, document), "--store", here, "--panel", CELLS]
    assert _drawn(work, tmp_path, *args).sum() == N


def test_a_figure_made_again_from_its_file(work, tmp_path):
    """Made where the dataset opens whole, and again where it opens on a part."""
    here = str(work / "data" / "sub" / "x.zarr")
    first, again = tmp_path / "first", tmp_path / "again"
    first.mkdir(), again.mkdir()
    shown = _drawn(work, first, here, "--panel-set", _file(tmp_path, _document(_saved(work, "a subfolder of the data folder"), subset=None)), limit=False)
    assert shown.sum() == N, "the case: the first figure shows every cell"
    figure, = (first / "out").iterdir()
    assert _drawn(work, again, here, "--from", str(figure)).sum() == N


@pytest.mark.parametrize("form", ["a file", "a share link"])
def test_another_dataset_named_by_hand_shows_every_cell_of_its_own(work, tmp_path, form):
    """``--allow-other-store``: the set was made on a dataset of other cells. Nothing is asked: the command ends."""
    store = {**_saved(work, "moved since"), "fp": {"v": 1, "n_obs": 777, "n_var": 5}}
    document = _document(store, subset=None)
    given = _file(tmp_path, document) if form == "a file" else "http://localhost/?dataset_path=elsewhere/x.zarr#view=" + encode_view_payload(document["view"])
    assert _drawn(work, tmp_path, str(work / "data" / "sub" / "x.zarr"), "--panel-set", given, "--allow-other-store").sum() == N
