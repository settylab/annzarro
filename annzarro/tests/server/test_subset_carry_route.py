"""GET /data/subset?carry=1: the subset a dataset can apply of a spec made on another (0.8.3, design-next/subset-keep-growth-guard.md 2.2).

Without the flag nothing changes: a column the dataset lacks is still 404 ``key_not_found``. With it the route prunes the spec
(core/subset.py carry_spec), resolves the pruned one as it always did, and says what was dropped in ``carry``.
"""
import json

import numpy as np
import pytest

from annzarro.core import subset as cell_subset
from annzarro.core import zarr_reader
from annzarro.server.core import create_app
from annzarro.tests.server.test_categorical_codes import _categorical, _frame
from annzarro.tests.zarr_compat import open_group, write_array, write_strings

N_OBS, N_VAR = 90, 4


@pytest.fixture
def api(tmp_path):
    path = str(tmp_path / "data" / "carry.zarr")
    root = open_group(path)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    x = write_array(root, "X", np.zeros((N_OBS, N_VAR), dtype=np.float32))
    x.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})

    def obs(g):
        _categorical(g, "cell_type", np.arange(N_OBS) % 3, ["B", "T", "NK"])
        a = write_array(g, "score", np.arange(N_OBS, dtype=np.float32))
        a.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})

    _frame(root, "obs", [f"c{i}" for i in range(N_OBS)], obs)
    _frame(root, "var", [f"g{i}" for i in range(N_VAR)], lambda g: None)
    zarr_reader.clear_cache()
    cell_subset.clear()
    client = create_app({"TESTING": True, "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "t.log"),
                         "auth_enabled": False}).test_client()

    def get(spec=None, carry=True, **query):
        query["dataset_path"] = path
        if spec is not None:
            query["subset"] = spec if isinstance(spec, str) else json.dumps(spec)
        if carry:
            query["carry"] = "1"
        return client.get("/api/v1/data/subset", query_string=query)

    yield get, client, path
    zarr_reader.clear_cache()
    cell_subset.clear()


def _in(col, *values):
    return {"col": col, "op": "in", "values": list(values)}


def test_the_server_lists_carry_among_its_features(api):
    get, _, _ = api
    assert "carry" in get(carry=False).get_json()["features"]


def test_without_the_flag_a_missing_column_is_still_404_key_not_found(api):
    get, _, _ = api
    resp = get({"n": 30, "where": [_in("batch", "b1")]}, carry=False)
    assert resp.status_code == 404 and resp.get_json()["reason"] == "key_not_found"


def test_with_the_flag_the_missing_column_is_dropped_and_said(api):
    get, _, _ = api
    resp = get({"n": 30, "seed": 2, "where": [_in("batch", "b1"), _in("cell_type", "B", "Mono")]})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["carry"] == {"dropped": [{"col": "batch", "op": "in", "reason": "no_column"}],
                             "missing_values": [{"col": "cell_type", "values": ["Mono"], "more": 0}],
                             "balance": None, "empty": False, "kept": 1}
    assert body["subset"]["where"] == [_in("cell_type", "B")]
    assert body["n"] == 30 and body["n_eligible"] == 30 and body["n_total"] == N_OBS


def test_the_key_of_the_reply_is_the_pruned_spec_and_names_the_cells(api):
    get, client, path = api
    body = get({"n": None, "where": [_in("cell_type", "T", "Mono")]}).get_json()
    cells = client.get("/api/v1/data/cells", query_string={"dataset_path": path, "subset": body["key"]})
    assert cells.status_code == 200 and len(cells.get_json()["cells"]) == body["n"] == 30


def test_a_filter_no_cell_passes_is_dropped_whole_and_empty_says_so(api):
    get, _, _ = api
    body = get({"n": 40, "where": [_in("cell_type", "B"), {"col": "score", "op": "between", "value": [1, 2]}]}).get_json()
    assert body["carry"]["empty"] is True and body["carry"]["kept"] == 0
    assert "where" not in body["subset"], "the filter is gone, the size stays"
    assert body["n"] == 40 and body["n_eligible"] == N_OBS


def test_a_balance_column_the_dataset_lacks_is_dropped_and_said(api):
    get, _, _ = api
    body = get({"n": 30, "balance": "donor"}).get_json()
    assert body["carry"]["balance"] == {"col": "donor", "reason": "no_column"}
    assert "balance" not in body["subset"]


def test_all_auto_and_no_subset_carry_nothing_but_still_answer_with_the_block(api):
    get, _, _ = api
    empty = {"dropped": [], "missing_values": [], "balance": None, "empty": False, "kept": 0}
    for spec in ("all", "auto", None):
        body = get(spec).get_json()
        assert body["carry"] == empty, spec


def test_a_bad_spec_is_still_refused_with_the_flag(api):
    get, _, _ = api
    resp = get("{not json")
    assert resp.status_code == 400
