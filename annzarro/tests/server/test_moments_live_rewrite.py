"""A store rewritten while the server runs and a Gene Plot colours by the z-score mean of a group (package G1c).

The route, end to end on a CSR store: the first z-score request sums the layer into the moments file and says so; a chunk
rewritten in place through zarr (same name, same size) is seen by the next request, whose values are the new ones and whose
reply says the reference was updated; the ETag of a cached read of the layer moves with it (the freshness gap this closes);
a header Refresh on a store whose deep walk is partial reports the change the listing found; the plain statistics of the
same group are not touched; a store written this second answers ``store_changing`` and then settles.
"""
import functools
import os

import numpy as np
import pytest

from annzarro.core import cell_groups
from annzarro.core import freshness
from annzarro.core import moments_cache as mc
from annzarro.core import zarr_reader
from annzarro.server.core import create_app
from annzarro.server.routes import cell_groups as route
from annzarro.tests import zarr_compat
from annzarro.tests.core import grouping_store as gstore
from annzarro.tests.core.moments_helpers import age_recent, chunk_file, overwrite_a_chunk, settle
from annzarro.tests.core.test_gene_moments_zscore import reference as z_reference
from annzarro.tests.server.test_cell_groups_route import parse, post

CELL_TYPE = {"type": "obs", "key": "cell_type"}
pytestmark = pytest.mark.skipif(zarr_compat.SHARDED, reason="one shard is one chunk: nothing to rewrite part way")


@pytest.fixture(scope="module")
def data():
    return gstore.make_data()


@pytest.fixture
def served(tmp_path, data):
    (tmp_path / "data").mkdir()
    original = gstore._write_matrix
    gstore._write_matrix = functools.partial(original, chunks=2048)
    try:
        gstore.make_store(tmp_path / "data" / "csr.zarr", "csr", "zarr", data=data)
    finally:
        gstore._write_matrix = original
    zarr_reader.clear_cache()
    route.CODES.clear()
    app = create_app({"TESTING": True, "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "t.log"),
                      "refresh_min_interval_s": 0})
    yield tmp_path, app.test_client(), str(tmp_path / "data" / "csr.zarr")
    zarr_reader.clear_cache()
    route.CODES.clear()


def zscore(client, base, **kw):
    body = {"shape": "genes", "partitionings": [{"source": CELL_TYPE}], "group": ["c:B cell"], "layer": "logged",
            "transform": "zscore", **kw}
    resp = post(client, base, body, name="csr.zarr")
    assert resp.status_code == 200, resp.get_data(as_text=True)
    frames, blocks = parse(resp.get_data())
    return frames, blocks["moments"].reshape(gstore.N_VAR, -1)


def logged_of(path):
    """The ``logged`` layer as it is on disk now, through zarr."""
    import zarr
    import scipy.sparse as sp
    folder = os.path.join(path, "layers", "logged")
    part = {n: np.asarray(zarr.open_array(os.path.join(folder, n), mode="r")[:]) for n in ("data", "indices", "indptr")}
    return sp.csr_matrix((part["data"], part["indices"], part["indptr"]), shape=(gstore.N_OBS, gstore.N_VAR)).toarray()


def rewrite_a_chunk(path, layer="logged"):
    """A chunk of the layer rewritten in place by another process: same file, same size, other values, long ago."""
    k, _, _ = overwrite_a_chunk(path, "csr", 1, layer=layer)
    age_recent(path, 400)
    return k


def want(data, mask, path=None):
    layer = data.logged if path is None else logged_of(path)
    return z_reference(layer, mask, 10.0)


def test_the_first_request_sums_the_layer_and_says_so_and_the_second_reads_nothing_of_it(served, data):
    base, client, path = served
    settle(path)
    frames, moments = zscore(client, base)
    mask = (data.obs["cell_type"] == "B cell").to_numpy()
    np.testing.assert_allclose(moments[:, :3], want(data, mask)[:, :3], rtol=1e-9, atol=1e-9)
    result = frames[-1]
    assert result["reference"]["state"] == "built" and result["reference"]["signature"]
    assert result["estimate"]["reference"]["state"] == "build" and result["estimate"]["reference"]["entries"] > 0
    stages = [f["stage"] for f in frames if f["type"] == "progress" and "stage" in f]
    assert "reference" in stages and stages.index("reference") < len(stages) - 1 and stages[-1] == "genes"
    again, moments2 = zscore(client, base)
    assert again[-1]["reference"]["state"] == "kept" and again[-1]["reference"]["signature"] == result["reference"]["signature"]
    assert again[-1]["estimate"]["reference"]["state"] == "valid"
    np.testing.assert_array_equal(moments, moments2)


def test_a_chunk_rewritten_in_place_is_seen_by_the_next_request(served, data):
    base, client, path = served
    settle(path)
    first, before = zscore(client, base)
    k = rewrite_a_chunk(path)
    frames, after = zscore(client, base)
    mask = (data.obs["cell_type"] == "B cell").to_numpy()
    assert frames[-1]["reference"]["state"] == "updated" and frames[-1]["reference"]["changed"] == 1
    assert frames[-1]["reference"]["signature"] != first[-1]["reference"]["signature"]
    assert not np.allclose(before, after), "the new values are in"
    np.testing.assert_allclose(after[:, :3], want(data, mask, path)[:, :3], rtol=1e-9, atol=1e-9)


def test_the_etag_of_a_cached_read_moves_when_a_rewrite_is_seen(served):
    base, client, path = served
    settle(path)
    zscore(client, base)
    url = "/api/v1/data/layer/logged"
    query = {"dataset_path": path, "cols": "0,1"}
    first = client.get(url, query_string=query)
    assert first.status_code == 200
    etag = first.headers["ETag"]
    assert client.get(url, query_string=query, headers={"If-None-Match": etag}).status_code == 304
    rewrite_a_chunk(path)
    stale = client.get(url, query_string=query, headers={"If-None-Match": etag})
    assert stale.status_code == 304, "the gap: until something validates, the old tag still matches"
    zscore(client, base)                                      # the next z-score request validates the layer
    fresh = client.get(url, query_string=query, headers={"If-None-Match": etag})
    assert fresh.status_code == 200 and fresh.headers["ETag"] != etag, "the validation bumped every cache of the dataset"


def test_a_header_refresh_reports_the_change_the_listing_found_when_the_walk_is_partial(served, monkeypatch):
    base, client, path = served
    settle(path)
    zscore(client, base)
    monkeypatch.setattr(freshness, "deep_fingerprint", lambda p, budget_s=3.0: (None, False))
    quiet = client.post("/api/v1/data/refresh", query_string={"dataset_path": path}).get_json()
    assert quiet["status"] == "partial" and quiet["changed"] is False and "reference_stale" not in quiet
    rewrite_a_chunk(path)
    body = client.post("/api/v1/data/refresh", query_string={"dataset_path": path}).get_json()
    assert body["status"] == "partial" and body["changed"] is True
    assert list(body["reference_stale"]) == ["logged"] and body["reference_stale"]["logged"]["blocks"] == 1


def test_the_plain_statistics_of_the_group_do_not_touch_the_file(served, data):
    base, client, path = served
    settle(path)
    plain = {"shape": "genes", "partitionings": [{"source": CELL_TYPE}], "group": ["c:B cell"], "layer": "logged"}
    resp = post(client, base, plain, name="csr.zarr")
    frames, _ = parse(resp.get_data())
    assert resp.status_code == 200 and "reference" not in frames[-1] and "reference" not in frames[-1]["estimate"]
    assert not os.path.exists(mc.dataset_dir(path))


def test_a_store_written_just_now_answers_store_changing_and_then_settles(served, data):
    base, client, path = served
    frames, moments = zscore(client, base)
    assert frames[-1]["reference"]["status"] == "store_changing" and frames[-1]["reference"]["retry_after_s"] == 5
    assert (moments == 0).all()
    settle(path)
    frames, moments = zscore(client, base)
    assert "status" not in frames[-1]["reference"] and (moments[:, 0] > 0).any()


def test_clearing_the_cache_removes_the_reference_files(served):
    base, client, path = served
    settle(path)
    zscore(client, base)
    assert os.path.isdir(mc.dataset_dir(path))
    assert client.post("/api/v1/cache/reset", query_string={"dataset_path": path}).status_code == 200
    assert not os.path.exists(mc.dataset_dir(path))


def test_a_cell_gene_read_of_a_z_scored_gene_is_the_canary_for_a_rewrite_the_listing_cannot_see(served, data, monkeypatch):
    """The file was summed; a chunk is then rewritten and the listing says nothing moved (a remote store that gives no stamp; for a
    local store the change time and inode move too). The
    next Cell-Gene read of a z-scored gene reads the gene's whole column anyway and compares it with the file: they disagree,
    so the file is dropped and the generation moves."""
    base, client, path = served
    settle(path)
    zscore(client, base)
    heard = {os.path.join(path, "layers", "logged", n): mc.list_local_chunks(os.path.join(path, "layers", "logged", n))
             for n in ("data", "indices", "indptr")}
    k = rewrite_a_chunk(path)
    real = mc.list_local_chunks                                   # a listing that has no way to tell (a remote store without stamps)
    monkeypatch.setattr(mc, "list_local_chunks", lambda d: heard.get(d, real(d)))
    folder = os.path.join(path, "layers", "logged", "data")
    old, new = data.logged.astype(np.float64), logged_of(path).astype(np.float64)
    gene = int(np.flatnonzero(np.abs(old.mean(axis=0) - new.mean(axis=0)) > 1e-6)[0])
    token = freshness.token(path)
    body = {"shape": "grouping", "partitionings": [{"source": CELL_TYPE}],
            "features": [{"id": "z", "kind": "gene", "name": data.var_names[gene], "layer": "logged", "transform": "zscore"}]}
    resp = post(client, base, body, name="csr.zarr")
    assert resp.status_code == 200
    frames, _ = parse(resp.get_data())                           # the work runs as the stream is read
    assert frames[-1]["type"] == "result" and frames[-1]["features"] == [{"id": "z", "status": "ok"}], frames[-1]
    assert not [f for f in os.listdir(mc.dataset_dir(path)) if f.endswith(".npz")], f"chunk {k}: the file is dropped"
    assert freshness.token(path) != token
