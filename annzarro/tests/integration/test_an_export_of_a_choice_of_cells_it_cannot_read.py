"""A panel set names the cells it shows. Where this version cannot read which, ``annzarro export`` says so and writes no image: it would be one of other cells."""
import json
import os

import pytest

from annzarro.tests.headless.need_browser import require_browser
from annzarro.tests.integration.figure_numbers import Figure
from annzarro.tests.integration.present_state import IN_T, N, UMAP, cell_plot, panel_set, write_store
from annzarro.tests.integration.test_export_headless import cli

require_browser()

WHERE = {"col": "population", "op": "in", "values": ["group_b"]}
SOUND = {"every cell": (None, N), "all": ("all", N), "a condition": ({"n": None, "seed": 0, "where": [WHERE]}, int(IN_T.sum())), "a number": ({"n": 300, "seed": 4}, 300)}
UNREADABLE = {"another operator": {"n": None, "seed": 0, "where": [{"col": "population", "op": "matches", "value": "group_b"}]},
              "a number written as text": {"n": "300", "seed": 4}, "no value": {"n": None, "seed": 0, "where": [{**WHERE, "values": []}]}, "a list": [1, 2]}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return write_store(tmp_path_factory.mktemp("choice") / "x.zarr")


def _export(folder, store, **view):
    (folder / "set.json").write_text(json.dumps(panel_set(cell_plot(), **view)))
    done = cli([store, "--panel-set", str(folder / "set.json"), "--format", "svg", "--out", str(folder / "out") + os.sep, "--no-sandbox"], folder)
    return done, list((folder / "out").glob("*")) if (folder / "out").exists() else []


@pytest.mark.parametrize("choice", list(UNREADABLE))
def test_no_image_is_made_where_the_cells_cannot_be_read(tmp_path, store, choice):
    done, files = _export(tmp_path, store, subset=UNREADABLE[choice])
    assert done.returncode != 0 and not files, f"{files} {done.stderr[-1500:]}"
    assert "This version of AnnZarro cannot read which cells the panel set names." in done.stderr, done.stderr[-1500:]


@pytest.mark.parametrize("choice", [*SOUND, "none named"])
def test_a_choice_that_can_be_read_is_drawn(tmp_path, store, choice):
    done, files = _export(tmp_path, store, **({} if choice == "none named" else {"subset": SOUND[choice][0]}))
    assert done.returncode == 0 and len(files) == 1, done.stderr[-1500:]
    drawn = int((Figure(files[0].read_text(encoding="utf-8")).points(UMAP[:, 0], UMAP[:, 1])[1] > 0.5).sum())
    want = N if choice == "none named" else SOUND[choice][1]
    assert drawn in (want, want + 1), f"{drawn} of {want}: the ring of the focused cell can stand beside them"
