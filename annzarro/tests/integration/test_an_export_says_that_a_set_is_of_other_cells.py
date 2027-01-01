"""A panel set in a dataset was saved on the cells and genes the dataset had then. Where they are others now, ``annzarro export`` draws the set and says so."""
import os

import pytest

from annzarro.core import dataset_panel_sets, fingerprint, get_reader
from annzarro.tests.headless.need_browser import require_browser
from annzarro.tests.integration.present_state import N, N_GENES, cell_plot, panel_set, write_store
from annzarro.tests.integration.test_export_headless import cli

require_browser()

COUNTS = f"Note: this panel set was saved on a dataset of 777 cells and 5 genes; this one has {N:,} cells and {N_GENES} genes."
NAMES = "Note: this panel set was saved on a dataset of other cells or genes than this one has."


@pytest.mark.parametrize("was, line", [({"n_obs": 777, "n_var": 5}, COUNTS), ({"data": "3" * 32}, NAMES), ({"n_obs": "many"}, NAMES), ({}, "")],
                         ids=["other counts", "other names", "a count that is no number", "the same"])
def test_an_export_draws_the_set_and_says_what_it_was_saved_on(tmp_path, was, line):
    here = write_store(tmp_path / "x.zarr")
    now = fingerprint.compute(get_reader(here), here)
    dataset_panel_sets.save_set(here, "Figure 2", panel_set(cell_plot(), store={"path": "x.zarr", "name": "x.zarr", "fp": {**now, **was}}))
    done = cli([here, "--panel-set", "dataset:Figure 2", "--out", str(tmp_path / "out") + os.sep, "--no-sandbox"], tmp_path)
    assert done.returncode == 0 and len(list((tmp_path / "out").iterdir())) == 1, done.stderr[-1500:]
    said = [one for one in done.stderr.splitlines() if "was saved on" in one]
    assert said == ([line] if line else []), done.stderr[-1500:]
