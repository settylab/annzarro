"""An obs/var member that is a group with no encoding-type (the live 0.8.2 report: obs/module_score_B holding one child,
Plasma_marker, "Unsupported AnnData encoding 'None'"), on h5ad and on zarr.

Every child a 1-D array as long as the table: the children are columns named <group>/<child>, readable like any column.
Anything else (a child of the wrong length, a 2-D child, a child group): one column that is listed and answers its reason,
never breaking the dataset info, the listing or the other columns.
"""
import h5py
import numpy as np
import pytest
import zarr

from annzarro.tests import zarr_compat

from annzarro.tests.server.test_h5ad_sparse_x import N_OBS, _write

KINDS = ("h5ad", "zarr")


def _add_groups(path, kind):
    n = _n_obs(path, kind)
    good = np.arange(n, dtype="float64") + 0.5
    """module_score_B (1 child), pair_scores (2 children), short (a child of the wrong length), plus a plain column."""
    members = {"module_score_B": {"Plasma_marker": good},
               "pair_scores": {"a": good, "b": good * 2},
               "short": {"x": good[:3]},
               "NucleusHD": {"Cell area ratio": good},
               "plain": None}
    if kind == "h5ad":
        with h5py.File(path, "a") as f:
            for name, kids in members.items():
                if kids is None:
                    f["obs"].create_dataset(name, data=good * 10)
                    continue
                g = f["obs"].create_group(name)
                for child, values in kids.items():
                    g.create_dataset(child, data=values)
    else:
        root = zarr.open_group(path, mode="a")
        obs = root["obs"]
        for name, kids in members.items():
            if kids is None:
                zarr_compat.write_array(obs, name, good * 10)
                continue
            g = obs.create_group(name)
            for child, values in kids.items():
                zarr_compat.write_array(g, child, values)
        zarr_compat.consolidate(path)


def _n_obs(path, kind):
    if kind == "h5ad":
        return N_OBS
    return len(zarr.open_group(path, mode="r")["obs"]["_index"][:])


def _good(n):
    return np.arange(n, dtype="float64") + 0.5


@pytest.fixture(params=KINDS)
def served(request, tmp_path):
    from annzarro.server.core import create_app
    import annzarro.core as core
    if request.param == "h5ad":
        path = _write(tmp_path / "u.h5ad", "csr")
    else:
        from annzarro.tests.server.test_listed_members_read import _store
        path = _store(tmp_path / "z")
    _add_groups(path, request.param)
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log")}).test_client()
    yield client, path, request.param
    core.h5ad_reader_obj.clear_cache()


def _obs(client, path, **query):
    return client.get("/api/v1/data/obs", query_string=dict(dataset_path=path, **query))


def test_the_children_of_a_group_of_arrays_are_columns_named_group_slash_child(served):
    client, path, kind = served
    info = client.get("/api/v1/data/info", query_string={"dataset_path": path})
    assert info.status_code == 200, info.get_data(as_text=True)
    cols = info.get_json()["obs_columns"]
    assert "module_score_B/Plasma_marker" in cols and "pair_scores/a" in cols and "pair_scores/b" in cols
    assert "module_score_B" not in cols and "pair_scores" not in cols
    r = _obs(client, path, columns="module_score_B/Plasma_marker,pair_scores/b,plain")
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()["data"]
    n = len(data["plain"])
    assert data["module_score_B/Plasma_marker"] == _good(n).tolist() and data["pair_scores/b"] == (_good(n) * 2).tolist()
    assert "errors" not in r.get_json()


def test_a_group_that_cannot_be_columns_is_one_unreadable_column_with_its_reason(served):
    client, path, kind = served
    info = client.get("/api/v1/data/info", query_string={"dataset_path": path})
    assert info.status_code == 200 and "short" in info.get_json()["obs_columns"]
    listing = _obs(client, path)                   # every column: the bad one is reported, the rest read
    assert listing.status_code == 200, listing.get_data(as_text=True)
    body = listing.get_json()
    assert body["errors"]["short"]["reason"] == "unsupported_type"
    assert len(body["data"]["plain"]) and body["data"]["module_score_B/Plasma_marker"]
    named = _obs(client, path, columns="short")    # asked for by name: a 400 with the reason
    assert named.status_code == 400 and named.get_json()["reason"] == "unsupported_type"
    assert "has 3 values" in named.get_json()["error"]
    structure = client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": path})
    assert structure.status_code == 200, structure.get_data(as_text=True)
    info_cols = structure.get_json()["obs"]["columns_info"]
    assert "reason" in info_cols["short"] and "3" in info_cols["short"]["reason"]


def test_asking_for_the_group_itself_names_the_columns_to_ask_for(served):
    """An old link that names obs/module_score_B (the group) answers 404 key_not_found and says which names work."""
    client, path, kind = served
    r = _obs(client, path, columns="module_score_B")
    assert r.status_code == 404 and r.get_json()["reason"] == "key_not_found", r.get_data(as_text=True)
    assert "module_score_B/Plasma_marker" in r.get_json()["error"]


def test_the_columns_of_a_group_are_in_the_structure_with_their_type(served):
    client, path, kind = served
    cols = client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": path}).get_json()["obs"]["columns_info"]
    assert cols["module_score_B/Plasma_marker"]["type"] == "float64" and cols["pair_scores/b"]["type"] == "float64"


def test_the_visium_hd_nucleus_table_is_read_as_a_column_with_a_space_and_a_slash(served):
    """visiumHD writes obs/Nucleus (here NucleusHD: the zarr fixture already has a Nucleus near miss) with one child, 'Cell area ratio', as long as the table. Its column is 'Nucleus/Cell area
    ratio': listed, in the structure, and read by that name through the query string."""
    client, path, kind = served
    name = "NucleusHD/Cell area ratio"
    info = client.get("/api/v1/data/info", query_string={"dataset_path": path}).get_json()
    assert name in info["obs_columns"] and "NucleusHD" not in info["obs_columns"]
    r = _obs(client, path, columns=name)
    assert r.status_code == 200, r.get_data(as_text=True)
    values = r.get_json()["data"][name]
    assert values == _good(len(values)).tolist() and len(values) == _n_obs(path, kind)
    two = _obs(client, path, columns="plain," + name)
    assert two.status_code == 200 and set(two.get_json()["data"]) == {"plain", name}
