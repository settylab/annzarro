"""An image holds its whole legend and is made taller for it. ``annzarro export`` says so, for the size that was set is not the size of the file."""
import json
import os
import re

import anndata
import numpy as np
import pandas as pd
import pytest

from annzarro.headless.driver import image_size
from annzarro.tests.headless.need_browser import require_browser
from annzarro.tests.integration.present_state import cell_plot, panel_set
from annzarro.tests.integration.test_export_headless import cli

require_browser()


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """Cells in 60 groups, and in two."""
    path, n = tmp_path_factory.mktemp("legend") / "x.zarr", 240
    level = np.arange(n) % 60
    obs = pd.DataFrame({"many": pd.Categorical([f"level {k:02d}" for k in level]), "few": pd.Categorical(np.where(level % 2, "odd", "even"))},
                       index=[f"cell_{i}" for i in range(n)])
    anndata.AnnData(np.ones((n, 3), np.float32), obs=obs, obsm={"X_umap": np.c_[np.arange(n) % 20, np.arange(n) // 20].astype(np.float32)}).write_zarr(path)
    return str(path)


@pytest.mark.parametrize("fmt, scale", [("png", 2), ("svg", 2), ("svg,png", 1)])
@pytest.mark.parametrize("groups", ["many", "few"])
def test_an_export_says_that_a_legend_made_the_image_taller(tmp_path, store, groups, fmt, scale):
    (tmp_path / "set.json").write_text(json.dumps(panel_set(cell_plot(color={"type": "obs", "key": groups, "column": ""}))))
    done = cli([store, "--panel-set", str(tmp_path / "set.json"), "--format", fmt, "--height", "400", "--scale", str(scale), "--out", str(tmp_path / "out") + os.sep,
                "--no-sandbox"], tmp_path)
    assert done.returncode == 0, done.stderr[-1500:]
    first = fmt.split(",")[0]
    file, = (tmp_path / "out").glob(f"*.{first}")
    high, asked = image_size(file.read_bytes(), first)[1], 400 * (1 if first == "svg" else scale)
    said = re.findall(r"Note: .* is (\d+) pixels high, not (\d+): it holds its whole legend\.", done.stderr)
    assert (high > asked + 100) if groups == "many" else high == asked, f"the case: {high} for {asked}"
    assert said == ([(str(high), str(asked))] if groups == "many" else []), done.stderr[-1500:]
