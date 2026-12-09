"""The read side of panel sets stored in a dataset (``core/dataset_panel_sets.py``): zarr 2 and 3 on disk, h5ad, remote."""
import functools
import http.server
import json
import os
import re
import threading

import pytest

from annzarro.core import dataset_info, dataset_panel_sets as ps, dataset_schema
from annzarro.tests.core.panel_sets_store import KINDS, make_store, open_rw, sample_set

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


@pytest.fixture(params=KINDS)
def kind(request):
    return request.param


def by_key(listing):
    return {s["key"]: s for s in listing["sets"]}


def test_lists_sets_sorted_with_their_details(kind, tmp_path):
    path = make_store(kind, tmp_path, {"Zeta": sample_set("Zeta"), "Overview": sample_set("Overview Name", styleOnly=True)},
                      default="Overview")
    listing = ps.read_listing(path)
    assert listing["present"] and listing["version"] == "1.0" and listing["newer"] is None and listing["note"] is None
    assert [s["key"] for s in listing["sets"]] == ["Overview", "Zeta"]
    first = by_key(listing)["Overview"]
    assert first["name"] == "Overview Name" and first["timestamp"] == "2026-12-09T10:00:00.000Z"
    assert (first["open"], first["total"], first["annzarro"], first["styleOnly"]) == (1, 2, "0.9.1", True)
    assert first["bytes"] > 100 and "problem" not in first
    assert listing["default"] == "Overview" and listing["limits"]["sets"] == ps.MAX_SETS


@pytest.mark.parametrize("sets,marker", [(None, None), (None, "1.1")])
def test_a_dataset_without_sets_lists_none(kind, tmp_path, sets, marker):
    listing = ps.read_listing(make_store(kind, tmp_path, sets, marker=marker))
    assert listing["present"] is False and listing["sets"] == [] and listing["default"] is None and listing["note"] is None


def test_a_dataset_without_uns_annzarro_lists_none(kind, tmp_path):
    from annzarro.tests.core.panel_sets_store import store_copy
    listing = ps.read_listing(store_copy(kind, tmp_path))
    assert listing["present"] is False and listing["sets"] == []


def test_the_name_falls_back_to_the_key_and_is_cleaned(kind, tmp_path):
    doc = sample_set()
    del doc["name"]
    path = make_store(kind, tmp_path, {"Key one": doc, "Dirty": sample_set("\x07Bell\x00 " + "x" * 300)})
    found = by_key(ps.read_listing(path))
    assert found["Key one"]["name"] == "Key one"
    assert found["Dirty"]["name"] == "Bell " + "x" * 95 and len(found["Dirty"]["name"]) == ps.MAX_NAME_CHARS


def test_read_set_drops_every_place_the_set_names(kind, tmp_path):
    path = make_store(kind, tmp_path, {"Overview": sample_set()})
    got = ps.read_set(path, "Overview")
    doc = got["set"]
    assert got["key"] == "Overview" and got["name"] == "Overview" and got["bytes"] > 100
    assert set(doc) == {"name", "timestamp", "constants", "panelConfigs", "view"}
    assert doc["view"]["store"] == {"fp": {"v": 1, "n_obs": 12, "n_var": 5, "cells": "c-digest", "genes": "g-digest",
                                           "data": "d-digest"}}
    assert "pbmc" not in json.dumps(doc) and "someone" not in json.dumps(doc)
    assert doc["view"]["layout"]["hierarchy"] == [{"type": "tile", "id": "cell-plot-1"}]


def test_read_set_gives_back_the_stored_json_unchanged_otherwise(kind, tmp_path):
    original = sample_set()
    path = make_store(kind, tmp_path, {"A": original})
    got = ps.read_set(path, "A")["set"]
    for name in ("constants", "panelConfigs"):
        assert got[name] == original[name]
    assert got["view"]["layout"] == original["view"]["layout"] and got["view"]["v"] == 2


def test_read_set_refusals(kind, tmp_path):
    path = make_store(kind, tmp_path, {"A": sample_set(), ".az-new-1234": sample_set()})
    for key in ("B", "../A", "a", ".az-new-1234", "", None, 5, "uns/annzarro"):
        with pytest.raises(ps.PanelSetError) as err:
            ps.read_set(path, key)
        assert err.value.reason == "not_found"
    with pytest.raises(ps.PanelSetError) as err:
        ps.read_set(make_store(kind, tmp_path, None, name="t"), "A")
    assert err.value.reason == "not_found"


def test_staging_names_and_overlong_keys_are_not_listed(kind, tmp_path):
    path = make_store(kind, tmp_path, {"A": sample_set(), ".az-new-1": sample_set(), ".az-old-1": sample_set(),
                                       "k" * 200: sample_set(), "k" * 201: sample_set()})
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "k" * 200]


HOSTILE = {
    "text": ("not json at all", "not_a_set"),
    "list": ("[1, 2, 3]", "not_a_set"),
    "string": ('"a set"', "not_a_set"),
    "empty object": ("{}", "not_a_set"),
    "no panels": ('{"name": "x", "constants": {}}', "not_a_set"),
    "nan": ('{"view": {"v": 2, "x": NaN}}', "not_a_set"),
    "deep": ("[" * 10000 + "]" * 10000, "not_a_set"),
    "deep valid": ('{"view": ' + "[" * 70 + "]" * 70 + "}", "not_a_set"),
    "newer view": (json.dumps({"view": {"v": 99}}), "newer"),
}


@pytest.mark.parametrize("label", sorted(HOSTILE))
def test_a_hostile_set_is_listed_unusable_and_never_raises(kind, tmp_path, label):
    text, problem = HOSTILE[label]
    path = make_store(kind, tmp_path, {"Bad": text, "Good": sample_set()})
    found = by_key(ps.read_listing(path))
    assert found["Bad"]["problem"] == problem and found["Bad"]["message"] and found["Good"]["name"] == "Overview"
    with pytest.raises(ps.PanelSetError) as err:
        ps.read_set(path, "Bad")
    assert err.value.reason == problem
    assert ps.read_set(path, "Good")["name"] == "Overview"


def test_depth_at_the_limit_is_accepted(kind, tmp_path):
    inner = "[" * (ps.MAX_DEPTH - 2) + "]" * (ps.MAX_DEPTH - 2)
    path = make_store(kind, tmp_path, {"Ok": '{"view": {"x": ' + inner + "}}"})
    assert "problem" not in by_key(ps.read_listing(path))["Ok"]


def test_a_set_over_the_size_limit_is_not_read(kind, tmp_path, monkeypatch):
    big = json.dumps({"view": {"v": 2}, "pad": os.urandom(ps.MAX_SET_BYTES).hex()})
    path = make_store(kind, tmp_path, {"Big": big, "Small": sample_set()})
    read = []
    real = dataset_info._read_strings
    monkeypatch.setattr(dataset_info, "_read_strings", lambda node, *a, **k: (read.append(str(getattr(node, "path", "") or getattr(node, "name", ""))), real(node, *a, **k))[1])
    found = by_key(ps.read_listing(path))
    assert found["Big"]["problem"] == "too_large" and "MB" in found["Big"]["message"] and found["Big"]["bytes"] > ps.MAX_SET_BYTES // 2
    if kind != "h5ad":     # HDF5 does not say how big a variable-length string is: it is read, then refused by its length
        assert not any(p.endswith("/Big") for p in read), "an oversized set must be refused from its stored size, unread"
    assert "problem" not in found["Small"]
    with pytest.raises(ps.PanelSetError) as err:
        ps.read_set(path, "Big")
    assert err.value.reason == "too_large"


def test_a_nine_megabyte_string_is_refused_before_it_is_read(kind, tmp_path, monkeypatch):
    path = make_store(kind, tmp_path, {"Huge": "x" * (9 * 1024 * 1024)})
    monkeypatch.setattr(ps, "clean_set", lambda *a, **k: pytest.fail("the text was parsed"))
    found = by_key(ps.read_listing(path))
    assert found["Huge"]["problem"] == "too_large"


def test_more_sets_than_the_limit_lists_the_first_ones(kind, tmp_path):
    sets = {f"s{i:03d}": sample_set(f"S{i}") for i in range(ps.MAX_SETS + 3)}
    listing = ps.read_listing(make_store(kind, tmp_path, sets))
    assert listing["truncated"] is True and len(listing["sets"]) == ps.MAX_SETS and "first 50 of 53" in listing["note"]
    assert listing["sets"][0]["key"] == "s000" and listing["sets"][-1]["key"] == f"s{ps.MAX_SETS - 1:03d}"


def test_sets_past_the_total_limit_are_not_read(kind, tmp_path, monkeypatch):
    path = make_store(kind, tmp_path, {f"s{i}": sample_set(f"S{i}") for i in range(4)})
    one = by_key(ps.read_listing(path))["s0"]["bytes"]
    monkeypatch.setattr(ps, "MAX_TOTAL_BYTES", 2 * one)
    found = by_key(ps.read_listing(path))
    assert "problem" not in found["s0"] and "problem" not in found["s1"]
    assert found["s2"]["problem"] == "total_limit" and found["s3"]["problem"] == "total_limit"


@pytest.mark.parametrize("pointer,expected", [("Good", "Good"), ("Missing", None), ("Bad", None), ("", None), (" Good ", "Good"),
                                              ("../Good", None)])
def test_the_default_must_name_a_usable_set(kind, tmp_path, pointer, expected):
    path = make_store(kind, tmp_path, {"Good": sample_set(), "Bad": "nope"}, default=pointer)
    assert ps.read_listing(path)["default"] == expected


def test_no_default_pointer_means_no_default(kind, tmp_path):
    assert ps.read_listing(make_store(kind, tmp_path, {"Good": sample_set()}))["default"] is None


def test_version_rules(kind, tmp_path):
    newer_major = make_store(kind, tmp_path, {"A": sample_set()}, default="A", version="2.0", name="m")
    got = ps.read_listing(newer_major)
    assert got["newer"] == "major" and got["sets"] == [] and got["default"] is None and "newer AnnZarro" in got["note"]
    assert got["present"] is True and got["version"] == "2.0"
    with pytest.raises(ps.PanelSetError) as err:
        ps.read_set(newer_major, "A")
    assert err.value.reason == "newer"
    got = ps.read_listing(make_store(kind, tmp_path, {"A": sample_set()}, default="A", version="1.7", name="n"))
    assert got["newer"] == "minor" and got["default"] == "A" and got["note"] is None and len(got["sets"]) == 1
    for version in (None, "garbage", "0.4"):
        got = ps.read_listing(make_store(kind, tmp_path, {"A": sample_set()}, version=version, name=f"v{version}"))
        assert got["version"] == "1.0" and len(got["sets"]) == 1 and got["newer"] is None


def test_other_members_beside_the_sets_are_ignored(kind, tmp_path):
    path = make_store(kind, tmp_path, {"A": sample_set()})
    if kind == "h5ad":
        import h5py
        with h5py.File(path, "r+") as fh:
            fh["uns/annzarro/panel_sets"].create_dataset("future", data="x", dtype=h5py.string_dtype())
            fh["uns/annzarro/panel_sets/sets"].create_group("a-group")
    else:
        from annzarro.core import dataset_annotate
        root = open_rw(path)
        dataset_annotate._put_text(root["uns/annzarro/panel_sets"], "future", "x")
        dataset_annotate._dict_group(root["uns/annzarro/panel_sets/sets"], "a-group")
    found = by_key(ps.read_listing(path))
    assert found["A"]["name"] == "Overview" and found["a-group"]["problem"] == "not_a_set"


def test_a_value_that_is_not_a_group_where_a_group_should_be_lists_nothing(kind, tmp_path):
    path = make_store(kind, tmp_path, None)
    if kind == "h5ad":
        import h5py
        with h5py.File(path, "r+") as fh:
            fh["uns/annzarro"].create_dataset("panel_sets", data=3)
    else:
        from annzarro.core import dataset_annotate
        dataset_annotate._put_text(open_rw(path)["uns/annzarro"], "panel_sets", "text")
    listing = ps.read_listing(path)
    assert listing["present"] is False and listing["sets"] == []


def test_a_store_that_is_not_anndata_raises_the_info_error(tmp_path):
    (tmp_path / "x.h5ad").write_bytes(b"not an hdf5 file")
    with pytest.raises(Exception) as err:
        ps.read_listing(str(tmp_path / "x.h5ad"))
    assert not isinstance(err.value, ps.PanelSetError)


def test_reading_changes_nothing(kind, tmp_path):
    path = make_store(kind, tmp_path, {"A": sample_set()}, default="A")

    def tree(root):
        if os.path.isfile(root):
            with open(root, "rb") as fh:
                return fh.read()
        out = {}
        for here, _dirs, files in os.walk(root):
            for name in files:
                with open(os.path.join(here, name), "rb") as fh:
                    out[os.path.relpath(os.path.join(here, name), root)] = fh.read()
        return out

    before = tree(path)
    ps.read_listing(path)
    ps.read_set(path, "A")
    assert tree(path) == before


def test_a_local_zarr_store_is_read_from_its_files_not_its_listing(tmp_path):
    from annzarro.tests import zarr_compat
    path = make_store("v2", tmp_path, {"A": sample_set()})
    zarr_compat.consolidate(path)
    # a set added after the listing was made is still found
    from annzarro.core import dataset_annotate
    root = open_rw(path)
    dataset_annotate._put_text(root["uns/annzarro/panel_sets/sets"], "B", json.dumps(sample_set("B")))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]


# ---- remote -----------------------------------------------------------------------------------

def test_a_remote_zarr_store_lists_and_reads_its_sets(tmp_path):
    pytest.importorskip("fsspec")
    pytest.importorskip("aiohttp")
    root = tmp_path / "served"
    root.mkdir()
    store = make_store("v2", root, {"Overview": sample_set(), "Bad": "nope"}, default="Overview", name="toy")
    from annzarro.tests import zarr_compat
    zarr_compat.consolidate(store)      # over HTTP a store lists its members through its consolidated metadata only
    quiet = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a, **k: None})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(quiet, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/{os.path.basename(store)}"
        listing = ps.read_listing(url)
        assert [s["key"] for s in listing["sets"]] == ["Bad", "Overview"] and listing["default"] == "Overview"
        assert by_key(listing)["Bad"]["problem"] == "not_a_set"
        got = ps.read_set(url, "Overview")["set"]
        assert got["view"]["layout"]["hierarchy"] == [{"type": "tile", "id": "cell-plot-1"}] and "dataset" not in got
    finally:
        server.shutdown()
        server.server_close()


# ---- the schema and the attribution reader ----------------------------------------------------

def test_the_schema_reserves_panel_sets():
    assert dataset_schema.CURRENT_VERSION == (1, 1) and "panel_sets" in dataset_schema.RESERVED_KEYS
    got = dataset_schema.normalise({"schema_version": "1.1", "title": "T", "panel_sets": {"sets": {"a": "x"}}, "future": "y"})
    assert got["unknown"] == ["future"] and got["ignored"] == [] and got["fields"] == {"title": "T"}
    assert got["schema"]["newer"] is None and got["schema"]["note"] is None


def test_a_schema_1_0_dataset_still_reads(tmp_path):
    got = dataset_schema.normalise({"schema_version": "1.0", "title": "T"})
    assert got["schema"]["newer"] is None and got["fields"]["title"] == "T"


def test_about_neither_lists_panel_sets_as_unknown_nor_reads_them(kind, tmp_path, monkeypatch):
    path = make_store(kind, tmp_path, {"A": sample_set()}, default="A")
    if kind == "h5ad":
        import h5py
        with h5py.File(path, "r+") as fh:
            ds = fh["uns/annzarro"].create_dataset("title", data="T", dtype=h5py.string_dtype())
            ds.attrs["encoding-type"] = "string"
    else:
        from annzarro.core import dataset_annotate
        dataset_annotate._put_text(open_rw(path)["uns/annzarro"], "title", "T")
    touched = []
    real = dataset_info._read_strings
    monkeypatch.setattr(dataset_info, "_read_strings",
                        lambda node, *a, **k: (touched.append(str(getattr(node, "path", "") or getattr(node, "name", ""))), real(node, *a, **k))[1])
    about = dataset_info.read_info(path, ("about",), on_disk=True)["about"]
    assert about["title"] == "T" and about["unknown"] == [] and about["ignored"] == [] and about["schema"]["version"] == "1.1"
    assert touched and not any("panel_sets" in p for p in touched)


def test_the_view_version_this_build_opens_is_the_one_the_browser_writes():
    with open(os.path.join(REPO, "static", "js", "utils", "deeplink.js"), encoding="utf-8") as fh:
        found = re.search(r"export const VIEW_SCHEMA_VERSION = (\d+);", fh.read())
    assert found and int(found.group(1)) == ps.SUPPORTED_VIEW_VERSION
