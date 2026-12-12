"""A panel set written by hand, as an agent writes it (no ``id`` inside any configuration, a grouping beside a count), applied once
and rendered on the fixture store: every tile must end ``ready``.

Before the fix the page gave a panel the configuration as it was written, so a count or a Cell-Gene Plot without its own ``id`` had no
source of its own and said "The count was deleted." / "The grouping was deleted." (``nodata``); and a Cell Grouping, which has neither a
graph nor a table, was never counted as drawn (``timeout``, "not drawn yet"). The user's page does the same when it opens such a link,
so this is the app and not only ``render_check``. Needs a browser; skipped without one unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import copy
import os
import shutil

import pytest

from annzarro.tests.headless.need_browser import require_browser

require_browser()

from annzarro.agent.render import render_check  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")
OBS = {"type": "obs", "key": "cell_type"}


def written(configs, ids):
    return {"name": "by hand", "view": {"v": 1, "constants": {"focusedGene": "GENE003"}, "layout": {
        "v": 1, "controlState": {}, "panelConfigs": configs,
        "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 // len(ids)}] * len(ids),
                       "children": [{"type": "tile", "id": i} for i in ids]}]}}}


SETS = {
    "count": written({"cell-count-c": {"mode": "bar", "x": {"source": OBS}}}, ["cell-count-c"]),
    "cell-gene": written({"cell-gene-b": {"mode": "dots", "sections": [{"gene": "GENE003"}], "cellAxis": OBS,
                                          "color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"}}},
                         ["cell-gene-b"]),
    "grouping-and-count": written({"cell-grouping-g": {"partitionings": [{"source": OBS}]},
                                   "cell-count-c": {"mode": "bar", "x": {"source": {"type": "obs", "key": "leiden"}},
                                                    "split": {"source": {"type": "cell-group", "key": "cell-grouping-g"}}}},
                                  ["cell-grouping-g", "cell-count-c"]),
}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    path = tmp_path_factory.mktemp("hand-written") / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    return str(path)


@pytest.mark.parametrize("name", sorted(SETS))
def test_a_set_without_ids_in_its_configurations_ends_ready(name, store, tmp_path):
    result = render_check(store, copy.deepcopy(SETS[name]), str(tmp_path), "1400x900", timeout=180)
    assert [(p["panel"], p["state"], p.get("message")) for p in result["panels"] if p["state"] != "ready"] == []
    assert {p["panel"] for p in result["panels"]} == set(SETS[name]["view"]["layout"]["panelConfigs"])
