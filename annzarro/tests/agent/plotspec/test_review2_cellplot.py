"""Round-2 review of M3b lane 10, family cellplot (evaluators/cellplot.py): new independent cases.

Every expected number is computed by hand in numpy from the store's arrays (or by the page's own JS under node); no evaluator or reference
function of the family gives an expectation. ``test_finding_*`` hold what the page draws and FAIL on the head under review.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.evaluators import cellplot
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as st

RARE_GROUPING = {"id": "cell-grouping-r", "version": 1, "partitionings": [{"source": cs.obs("rare")}]}


@pytest.fixture(scope="module")
def data():
    return st.make_data(st.SEED)


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    return st.make_store(tmp_path_factory.mktemp("review2_cellplot") / "store.zarr")


def _node(script):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not on PATH")
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def _static(rel):
    return (Path(cellplot.__file__).parents[4] / "static" / "js" / rel).resolve().as_uri()


def rare_colour(grouping, **plot):
    configs = {"cell-grouping-r": grouping,
               "cell-plot-r": {"id": "cell-plot-r", **cs.umap(color={"type": "cell-group", "key": "cell-grouping-r"}), **plot}}
    return configs


# ------------------------------------------------------------------------------------------------ A: a 0.8.2 entry's off: true

LEGACY = {**RARE_GROUPING, "groupOverrides": [{"name": "group_c", "key": ["c:group_c"], "off": True}]}


def test_the_page_moves_a_legacy_off_entry_into_visible():
    """cell-grouping.js normalizeGrouping: an entry ``off: true`` with a key joins ``visible`` (withMigratedOff)."""
    script = (f"import {{ normalizeGrouping }} from {json.dumps(_static('utils/cell-grouping.js'))};\n"
              f"const r = normalizeGrouping({json.dumps(LEGACY)}).recipe;\n"
              "console.log(JSON.stringify(r.visible ?? null));\n")
    assert _node(script) == {"mode": "except", "keys": [["c:group_c"]]}


def test_finding_a_legacy_off_entry_turns_its_group_off(path, data):
    answer = nh.run(cs.panel_set("review2_legacy", rare_colour(LEGACY)), path)
    rare = data.obs["rare"].astype(str).to_numpy()
    assert np.isfinite(data.obsm["X_umap"]).all()
    expected = int(np.count_nonzero(rare != "group_c"))                         # 9000 - 1999
    made = nh.number(answer, "cell-plot-r#mask", "points.drop", "drawn")
    assert made.get("why") is not None or made == nh.held("int", expected), made


# ------------------------------------------------------------------------------------------------ B: centred range, grey points past the outlier bounds

def centred_grey_doc():
    table = {"id": "cell-table-g", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cs.rows_where("population", "group_a")}
    plot = {"id": "cell-plot-g", **cs.umap(color={"type": "obs", "key": "signed"}), "tableFilter": "cell-table-g",
            "removeNonTableEntries": False, "hideOutliers": True, "colorMin": -1.0, "colorMax": 1.0, "centeringActive": True}
    return cs.panel_set("review2_centred", {"cell-table-g": table, "cell-plot-g": plot})


def test_centred_grey_case_counts(path, data):
    """The mask is right in this case: only the table's points outside [-1, 1] are hidden (createFilterMask, table entities only)."""
    answer = nh.run(centred_grey_doc(), path)
    pop = data.obs["population"].astype(str).to_numpy()
    c = data.obs["signed"].to_numpy(dtype=np.float32).astype(np.float64)
    table = pop == "group_a"
    out = table & ((c < -1) | (c > 1))
    assert nh.number(answer, "cell-plot-g#mask", "points.drop", "drawn") == nh.held("int", st.N_OBS - int(out.sum()))
    assert nh.number(answer, "cell-plot-g#mask", "points.drop", "outliers") == nh.held("int", int(out.sum()))


def test_finding_centred_range_holds_the_grey_points_past_the_outlier_bounds(path, data):
    """plot-make.js table branch: updateColorSliderUI(filteredData) -> applyCentering: absMax over filteredData, which holds every grey point
    (the outlier mask applies to table entities only). The evaluator's color_domain drops every value outside [-1, 1], grey ones included."""
    answer = nh.run(centred_grey_doc(), path)
    pop = data.obs["population"].astype(str).to_numpy()
    c = data.obs["signed"].to_numpy(dtype=np.float32).astype(np.float64)
    table = pop == "group_a"
    drawn = ~table | ((c >= -1) & (c <= 1))
    top = float(np.abs(c[drawn]).max())
    assert top > 1.5                                                             # the grey points reach past the bounds
    assert nh.number(answer, "cell-plot-g#colorScale", "color.domain", "hi") == nh.held("float32", top)
    assert nh.number(answer, "cell-plot-g#colorScale", "color.domain", "lo") == nh.held("float32", -top)


# ------------------------------------------------------------------------------------------------ C: groups off and grey points (table, no remove)

def test_a_group_turned_off_hides_its_grey_points_too(path, data):
    """plot-make.js offMask is pushed for every point, table or not."""
    table = {"id": "cell-table-o", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cs.rows_where("population", "group_a")}
    grouping = {**RARE_GROUPING, "visible": {"mode": "except", "keys": [["c:group_b"], ["c:nope"]]}}
    configs = {"cell-table-o": table, **rare_colour(grouping, tableFilter="cell-table-o", removeNonTableEntries=False)}
    answer = nh.run(cs.panel_set("review2_off_grey", configs), path)
    rare = data.obs["rare"].astype(str).to_numpy()
    assert nh.number(answer, "cell-plot-r#mask", "points.drop", "drawn") == nh.held("int", int(np.count_nonzero(rare != "group_b")))


# ------------------------------------------------------------------------------------------------ D: the table trace keeps a NaN colour under hideOutliers (hide NaN off)

def test_the_table_trace_keeps_a_nan_colour_under_hide_outliers(path, data):
    table = {"id": "cell-table-n", "columns": [{"type": "obs", "key": "population"}], "searchBuilderEnabled": True,
             "searchBuilderConfig": cs.rows_where("population", "group_a")}
    plot = {"id": "cell-plot-n", **cs.umap(color={"type": "obs", "key": "measure"}), "tableFilter": "cell-table-n",
            "removeNonTableEntries": True, "hideOutliers": True, "hideNaN": False}
    answer = nh.run(cs.panel_set("review2_nan_trace", {"cell-table-n": table, "cell-plot-n": plot}), path)
    pop = data.obs["population"].astype(str).to_numpy()
    c = data.obs["measure"].to_numpy(dtype=np.float32).astype(np.float64)
    table_ = pop == "group_a"
    assert np.isnan(c[table_]).any()
    # createFilterMask: no typed bound, cmax = max of the non-NaN values = +inf, so nothing is an outlier: every table point is drawn
    assert nh.number(answer, "cell-plot-n#mask", "points.drop", "drawn") == nh.held("int", int(table_.sum()))
    # the table trace: a NaN colour stays (not an outlier), an infinite one goes (outside the slider's finite range)
    trace = c[table_][np.isnan(c[table_]) | np.isfinite(c[table_])]
    fin = trace[np.isfinite(trace)]
    lo, hi = fin.min(), fin.max()
    key = np.where(np.isfinite(trace), np.clip((trace - lo) / (hi - lo), 0, 1), -np.inf)
    order = np.argsort(key, kind="stable").astype(np.int64)
    assert nh.number(answer, "cell-plot-n#draw", "draw.order", "order") == nh.held("cells:int64", order)
