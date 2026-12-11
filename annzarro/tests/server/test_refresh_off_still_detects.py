"""``dataset.refresh: off`` turns off the button and the route, and nothing that detects a change by itself
(design-091-refresh-policy.md section 4a): a rewritten store is served on the next request, a start reads everything
again, and an element added without consolidating is NOT seen (the documented limit, case 3)."""
import h5py
import pytest

from annzarro.tests.core.h5ad_twin import h5ad_twin
from annzarro.tests.server.rich_store import make_rich_store


@pytest.fixture
def off(tmp_path):
    from annzarro.server.core import create_app
    import annzarro.core as core
    core.zarr_reader.clear_cache()
    core.h5ad_reader_obj.clear_cache()
    app = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "l.log"),
                      "refresh_min_interval_s": 0, "server": {"dataset_refresh": "off"}})
    yield app.test_client()
    core.zarr_reader.clear_cache()
    core.h5ad_reader_obj.clear_cache()


def _read(client, path, etag=None):
    headers = {"If-None-Match": etag} if etag else {}
    return client.get("/api/v1/data/obs", query_string={"dataset_path": path, "columns": "total_counts"}, headers=headers)


@pytest.mark.parametrize("kind", ["h5ad", "zarr"])
def test_a_rewrite_is_served_on_the_next_request_with_refresh_off(off, tmp_path, kind):
    import zarr
    zpath = make_rich_store(tmp_path / "r.zarr")
    path = h5ad_twin(zpath, tmp_path / "r.h5ad") if kind == "h5ad" else zpath
    assert off.post("/api/v1/data/refresh", query_string={"dataset_path": path}).status_code == 403
    first = _read(off, path)
    old, tag = first.get_json()["data"]["total_counts"][0], first.headers["ETag"]
    assert _read(off, path, tag).status_code == 304
    if kind == "h5ad":
        with h5py.File(path, "r+") as f:
            f["obs/total_counts"][0] = old + 1000
    else:
        root = zarr.open_group(path, mode="r+", use_consolidated=False)
        values = root["obs/total_counts"][:]
        values[0] = old + 1000
        attrs = dict(root["obs/total_counts"].attrs)
        del root["obs/total_counts"]
        root["obs"].create_array("total_counts", data=values).attrs.update(attrs)
        zarr.consolidate_metadata(path)
    again = _read(off, path, tag)
    assert again.status_code == 200 and again.headers["ETag"] != tag
    assert again.get_json()["data"]["total_counts"][0] == old + 1000


def test_a_restart_revalidates_every_dataset_under_off(off, tmp_path):
    from annzarro.server.core import create_app
    import zarr
    path = make_rich_store(tmp_path / "r.zarr")
    first = _read(off, path)
    old, tag = first.get_json()["data"]["total_counts"][0], first.headers["ETag"]
    zarr.open_group(path, mode="r+", use_consolidated=False)["obs/total_counts"][0] = old + 1000
    restarted = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "r.log"),
                            "server": {"dataset_refresh": "off"}}).test_client()
    again = _read(restarted, path, tag)
    assert again.status_code == 200 and again.get_json()["data"]["total_counts"][0] == old + 1000


def test_an_element_added_without_consolidating_is_not_seen_under_off(off, tmp_path):
    """Design case 3, confirmed: only a walk records ``consolidated_stale``, and under ``off`` nobody walks, so the
    consolidated listing is kept until a restart or an admin's cache reset."""
    import numpy as np
    import zarr
    path = make_rich_store(tmp_path / "r.zarr")
    assert _read(off, path).status_code == 200
    root = zarr.open_group(path, mode="r+", use_consolidated=False)
    new = root["obs"].create_array("new_score", data=np.arange(200, dtype="float64"))
    new.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    root["obs"].attrs["column-order"] = list(root["obs"].attrs["column-order"]) + ["new_score"]
    reply = off.get("/api/v1/data/obs", query_string={"dataset_path": path, "columns": "new_score"})
    assert reply.status_code == 404


# ---- the gene statistics checks (scenario of test_moments_live_rewrite.py), run with dataset_refresh: off ----------------

from annzarro.tests.server import test_moments_live_rewrite as live  # noqa: E402
from annzarro.tests.server.test_moments_live_rewrite import data, zscore  # noqa: E402,F401  (the module fixture and the request)


@pytest.fixture
def served_off(tmp_path, data, monkeypatch):
    """``live.served`` with ``server.dataset_refresh: off``."""
    from annzarro.server import core as server_core
    real = server_core.create_app
    monkeypatch.setattr(live, "create_app", lambda cfg: real({**cfg, "server": {"dataset_refresh": "off"}}))
    yield from live.served.__wrapped__(tmp_path, data)


@pytest.mark.skipif(live.zarr_compat.SHARDED, reason="one shard is one chunk: nothing to rewrite part way")
def test_an_in_place_chunk_rewrite_still_bumps_the_generation_under_off(served_off):
    from annzarro.core import freshness
    base, client, path = served_off
    live.settle(path)
    zscore(client, base)
    assert client.post("/api/v1/data/refresh", query_string={"dataset_path": path}).status_code == 403
    before = freshness.generation(path)
    live.rewrite_a_chunk(path)
    frames, _ = zscore(client, base)
    assert frames[-1]["reference"]["state"] == "updated"
    assert freshness.generation(path) != before
