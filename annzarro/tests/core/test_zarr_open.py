"""A store whose consolidated listing zarr 3.0 to 3.3 mis-reads still opens and lists (issue #220).

``.zmetadata`` of a format 2 store names the children of one group in two separate runs (a child of ``a``, a child of ``b``,
another child of ``a``). zarr 3.0 to 3.3 sorts the node paths by depth only and groups them by parent into a dict, so the
later run replaces the earlier one: ``zarr.open_group`` raises ``GroupNotFoundError`` or opens a group that has lost members.
The store is valid. ``annzarro.core.zarr_open`` hands zarr the same listing with its nodes in an order that reads right (logged
once for each store, and only for such a listing), so the store keeps its consolidated listing.

The reader-level tests are real on zarr 3.0 to 3.3 (they fail without the fix there) and plain checks on zarr 3.4 and zarr 2;
the others force the check on, so they run under any zarr. Run the file in a Python 3.11 venv with zarr 3.1.6 to see the bug.
"""
import json
import logging
import os
import shutil

import pytest
import zarr

from annzarro.core import unconsolidated, zarr_open
from annzarro.core.zarr_reader import zarr_reader

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fixture_small.zarr")
FIXTURE_3 = FIXTURE.replace("small.zarr", "small_v3.zarr")
ZARR3 = int(zarr.__version__.split(".")[0]) >= 3
BUGGY = zarr_open.listing_bug_possible()

# the issue's repro: "a/z" follows "b/y" and "a/x/p" is a grandchild under the dropped child "a/x"
REPRO = {".zgroup": {"zarr_format": 2}, "a/.zgroup": {"zarr_format": 2}, "b/.zgroup": {"zarr_format": 2},
         "a/x/.zgroup": {"zarr_format": 2}, "b/y/.zgroup": {"zarr_format": 2}, "a/z/.zgroup": {"zarr_format": 2},
         "a/x/p/.zgroup": {"zarr_format": 2}}


def _write_repro(path, meta=REPRO):
    for key, value in meta.items():
        os.makedirs(os.path.join(path, os.path.dirname(key)), exist_ok=True)
        with open(os.path.join(path, key), "w") as fh:
            json.dump(value, fh)
    with open(os.path.join(path, ".zmetadata"), "w") as fh:
        json.dump({"metadata": meta, "zarr_consolidated_format": 1}, fh)
    return str(path)


def _scrambled_anndata(path, fixture=FIXTURE):
    """The committed fixture with its listing in an order that interleaves the parents (sorted by the last path component)."""
    shutil.copytree(fixture, path)
    listing = os.path.join(path, ".zmetadata" if fixture == FIXTURE else "zarr.json")
    if fixture == FIXTURE_3:                                # committed without a listing
        zarr.consolidate_metadata(str(path), zarr_format=3)
    with open(listing) as fh:
        doc = json.load(fh)
    at = doc if fixture == FIXTURE else doc["consolidated_metadata"]
    at["metadata"] = {k: at["metadata"][k] for k in sorted(at["metadata"], key=lambda k: k.rsplit("/", 1)[-1])}
    assert zarr_open.listing_scrambled(at["metadata"])
    with open(listing, "w") as fh:
        json.dump(doc, fh)
    return str(path)


@pytest.fixture(autouse=True)
def _fresh():
    zarr_open._reset_for_tests()
    yield
    zarr_open._reset_for_tests()


@pytest.fixture
def force_bug(monkeypatch):
    monkeypatch.setattr(zarr_open, "listing_bug_possible", lambda: True)


# ---- the check -------------------------------------------------------------------------------------------------------

def test_the_listing_check_names_exactly_the_interleaved_parents():
    assert zarr_open.listing_scrambled(REPRO) is True
    contiguous = {k: REPRO[k] for k in sorted(REPRO, key=lambda k: (k.count("/"), k))}
    assert zarr_open.listing_scrambled(contiguous) is False
    with open(os.path.join(FIXTURE, ".zmetadata")) as fh:
        assert zarr_open.listing_scrambled(json.load(fh)["metadata"]) is False, "the committed fixture is fine"
    assert zarr_open.listing_scrambled({}) is False and zarr_open.listing_scrambled(None) is False
    # a top-level node is its own parent key in zarr's grouping and loses nothing: not a reason
    assert zarr_open.listing_scrambled({"a/.zgroup": {}, "b/.zgroup": {}, "a/x/.zgroup": {}}) is False


# ---- the reader and the listing (real on zarr 3.0 to 3.3) --------------------------------------------------------------

def test_the_reader_opens_a_store_with_an_interleaved_listing_and_reads_obs_var_and_x(tmp_path):
    bad = _scrambled_anndata(tmp_path / "bad.zarr")
    root, _ = zarr_reader.open_dataset_by_path(bad, use_cache=False)
    good, _ = zarr_reader.open_dataset_by_path(FIXTURE, use_cache=False)
    assert zarr_reader.get_basic_counts(bad) == {"cell_count": 200, "gene_count": 20}

    def arrays(group, prefix=""):
        out = {}
        for name in group.keys():
            node = group[name]
            if isinstance(node, zarr.Group):
                out.update(arrays(node, prefix + name + "/"))
            else:
                out[prefix + name] = node[...]
        return out

    got, want = arrays(root), arrays(good)
    assert sorted(got) == sorted(want) and any(k.startswith("obs/") for k in got) and any(k.startswith("var/") for k in got)
    assert any(k.startswith("X/") for k in got)
    import numpy as np
    for key in want:
        assert np.array_equal(got[key], want[key], equal_nan=got[key].dtype.kind == "f"), key

def test_the_directory_listing_lists_such_a_store_with_its_counts(tmp_path):
    from annzarro.server.core import create_app
    from annzarro.server.routes import data_routes
    data = tmp_path / "data"
    data.mkdir()
    _scrambled_anndata(data / "scrambled.zarr")
    shutil.copytree(FIXTURE, data / "plain.zarr")
    getattr(data_routes, "_LISTING_PROBE_CACHE", {}).clear()
    client = create_app({"TESTING": True, "DEBUG": False, "data_dir": str(data)}).test_client()
    resp = client.get("/api/v1/datasets")
    assert resp.status_code == 200
    stores = {d["name"]: d for d in resp.get_json()}
    assert sorted(stores) == ["plain.zarr", "scrambled.zarr"], sorted(stores)
    assert (stores["scrambled.zarr"]["cells"], stores["scrambled.zarr"]["genes"]) == (200, 20)
    getattr(data_routes, "_LISTING_PROBE_CACHE", {}).clear()


# ---- the helper, with the check forced on ------------------------------------------------------------------------------

@pytest.mark.skipif(not ZARR3, reason="zarr 3 only")
def test_a_scrambled_listing_is_repaired_keeps_its_consolidated_listing_and_is_logged_once(tmp_path, force_bug, caplog, monkeypatch):
    path = _write_repro(tmp_path / "repro.zarr")
    caplog.set_level(logging.WARNING, logger="annzarro.core.zarr_open")
    used = []
    monkeypatch.setattr(unconsolidated, "open_group", lambda p: used.append(p))
    group = zarr_open.open_group(path)
    assert sorted(group.group_keys()) == ["a", "b"] and sorted(group["a"].group_keys()) == ["x", "z"]
    assert sorted(group["a"]["x"].group_keys()) == ["p"], "the grandchild under the child the listing lost"
    assert group.metadata.consolidated_metadata is not None, "still read from the consolidated listing"
    zarr_open.open_group(path)
    zarr_open.open_group(path)
    said = [r for r in caplog.records if r.name == "annzarro.core.zarr_open"]
    assert len(said) == 1 and "in order" in said[0].getMessage() and path in said[0].getMessage(), [r.getMessage() for r in said]
    assert not used


@pytest.mark.skipif(not ZARR3, reason="zarr 3 only")
def test_a_fine_listing_is_read_as_before_and_nothing_is_logged(tmp_path, force_bug, caplog):
    path = str(tmp_path / "plain.zarr")
    shutil.copytree(FIXTURE, path)
    caplog.set_level(logging.WARNING, logger="annzarro.core.zarr_open")
    group = zarr_open.open_group(path)
    assert "obs" in group and "var" in group and not caplog.records


def test_the_repair_keeps_every_entry_and_only_reorders_them():
    raw = json.dumps({"metadata": REPRO, "zarr_consolidated_format": 1}).encode()
    fixed = zarr_open.repair_listing(raw)
    assert fixed is not None
    doc = json.loads(fixed)
    assert doc["zarr_consolidated_format"] == 1 and doc["metadata"] == REPRO and list(doc["metadata"]) != list(REPRO)
    assert zarr_open.listing_scrambled(doc["metadata"]) is False
    assert zarr_open.repair_listing(fixed) is None, "a repaired listing needs no repair"
    with open(os.path.join(FIXTURE, ".zmetadata"), "rb") as fh:
        assert zarr_open.repair_listing(fh.read()) is None
    assert zarr_open.repair_listing(b"{not json") is None and zarr_open.repair_listing(b"[]") is None


@pytest.mark.skipif(not ZARR3, reason="zarr 3 only")
def test_a_failure_of_the_listing_is_tried_once_from_the_nodes_and_the_original_error_stands_if_that_fails(tmp_path, force_bug, monkeypatch):
    path = _write_repro(tmp_path / "repro.zarr")
    monkeypatch.setattr(zarr_open, "repair_listing", lambda raw: None)        # the repair misses it: the open fails
    calls = []
    def broken(p):
        calls.append(p)
        raise RuntimeError("still broken")
    monkeypatch.setattr(unconsolidated, "open_group", broken)
    if not BUGGY:
        pytest.skip("needs the real bug to fail the first open")
    with pytest.raises(Exception) as err:
        zarr_open.open_group(path)
    assert type(err.value).__name__ == "GroupNotFoundError" and calls == [path], (type(err.value).__name__, calls)


@pytest.mark.skipif(not ZARR3, reason="zarr 3 only")
def test_a_store_that_is_really_broken_still_fails_and_costs_no_second_open(tmp_path, force_bug, monkeypatch):
    calls = []
    real = unconsolidated.open_group
    monkeypatch.setattr(unconsolidated, "open_group", lambda p: calls.append(p) or real(p))
    # no .zgroup: nothing to fall back to
    empty = tmp_path / "empty.zarr"
    empty.mkdir()
    with pytest.raises(Exception):
        zarr_open.open_group(str(empty))
    # a listing that is not JSON: not the listing bug, no second attempt
    junk = _write_repro(tmp_path / "junk.zarr", {".zgroup": {"zarr_format": 2}, "a/.zgroup": {"zarr_format": 2}})
    with open(os.path.join(junk, ".zmetadata"), "w") as fh:
        fh.write("{not json")
    with pytest.raises(Exception):
        zarr_open.open_group(junk)
    assert calls == [], "a broken store must not be opened a second way"


@pytest.mark.skipif(not ZARR3, reason="zarr 3 only")
def test_a_scrambled_store_without_obs_and_var_is_still_refused_by_the_reader(tmp_path, force_bug):
    bad = _scrambled_anndata(tmp_path / "noobs.zarr")
    for name in ("obs", "var"):
        shutil.rmtree(os.path.join(bad, name))
    with open(os.path.join(bad, ".zmetadata")) as fh:
        doc = json.load(fh)
    doc["metadata"] = {k: v for k, v in doc["metadata"].items() if k.split("/")[0] not in ("obs", "var")}
    with open(os.path.join(bad, ".zmetadata"), "w") as fh:
        json.dump(doc, fh)
    with pytest.raises(ValueError, match="No cell or gene counts"):
        zarr_reader.get_basic_counts(bad)


def test_zarr_2_and_zarr_3_4_are_read_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(zarr_open, "listing_bug_possible", lambda: False)
    path = _write_repro(tmp_path / "repro.zarr") if not ZARR3 else str(tmp_path / "plain.zarr")
    if ZARR3:
        shutil.copytree(FIXTURE, path)
    seen = []
    monkeypatch.setattr(zarr_open, "repairing", lambda base: seen.append(base) or base)
    assert zarr_open.open_group(path) is not None and not seen, "no repairing store on a zarr that reads the listing right"


# ---- a remote store (over HTTP) ----------------------------------------------------------------------------------------

@pytest.mark.skipif(not ZARR3, reason="zarr 3 only")
@pytest.mark.parametrize("fixture", [FIXTURE, FIXTURE_3], ids=["format2", "format3"])
def test_a_remote_store_with_an_interleaved_listing_opens_listed_and_a_missing_one_costs_no_extra_request(tmp_path, monkeypatch, caplog, fixture):
    pytest.importorskip("aiohttp")
    import functools
    import http.server
    import threading
    from annzarro.core import remote
    for var in (remote.ENV_MODE, remote.ENV_ALLOWLIST, remote.ENV_CREDENTIALS):
        monkeypatch.delenv(var, raising=False)
    # not the settings of an app that an earlier test of this process made
    monkeypatch.setattr(remote, "_engine", None)
    monkeypatch.setattr(remote, "_policy", remote.RemotePolicy())
    served = tmp_path / "served"
    served.mkdir()
    _scrambled_anndata(served / "bad.zarr", fixture)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        requests = []

        def log_message(self, fmt, *args):
            self.requests.append(self.path)

    handler = type("Handler", (Quiet,), {"requests": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(served)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        caplog.set_level(logging.WARNING, logger="annzarro.core.zarr_open")
        group = remote.open_remote_group(f"{base}/bad.zarr")
        assert "total_counts" in group["obs"] and "cell_type" in group["obs"] and "gene_name" in group["var"]
        if BUGGY:
            assert any("in order" in r.getMessage() for r in caplog.records)
        # a store that is not there fails as before, with no request of its own for the listing
        handler.requests.clear()
        with pytest.raises(Exception):
            remote.open_remote_group(f"{base}/none.zarr")
        assert sum(1 for p in handler.requests if p.endswith(".zmetadata")) <= 2, handler.requests
    finally:
        server.shutdown()
        server.server_close()
