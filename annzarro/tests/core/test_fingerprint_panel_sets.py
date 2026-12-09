"""A save of panel sets into a dataset does not change its fingerprint (``core/fingerprint.py``): the sets are pruned from the
metadata tier, and the data tier is carried to the store's new cache key without hashing the names again."""
import copy
import json

import pytest

from annzarro.core import dataset_annotate, dataset_panel_sets as ps, fingerprint, get_reader
from annzarro.tests.core.panel_sets_store import KINDS, make_store, open_rw, sample_set, store_copy
from annzarro.tests.zarr_compat import consolidate, has_consolidated


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch):
    from annzarro.core import h5ad_panel_sets as hp
    monkeypatch.setattr(hp, "CLONE_ENABLED", False)
    fingerprint.forget()
    yield
    fingerprint.forget()


@pytest.fixture(params=KINDS)
def kind(request):
    return request.param


def fp(path):
    return fingerprint.compute(get_reader(str(path)), str(path))


def attribute(kind, path, **fields):
    """Attribution in uns/annzarro, as ``annzarro store annotate`` or anndata leaves it (a marker at 1.0)."""
    if kind == "h5ad":
        import h5py
        with h5py.File(path, "r+") as f:
            group = f.require_group("uns/annzarro")
            group.attrs["encoding-type"] = "dict"
            group.attrs["encoding-version"] = "0.1.0"
            for name, value in {"schema": "annzarro.dataset-info", "schema_version": "1.0", **fields}.items():
                ds = group.create_dataset(name, data=value, dtype=h5py.string_dtype())
                ds.attrs["encoding-type"] = "string"
                ds.attrs["encoding-version"] = "0.2.0"
    else:
        root = open_rw(path)
        group = dataset_annotate._dict_group(dataset_annotate._dict_group(root, "uns"), "annzarro")
        for name, value in {"schema": "annzarro.dataset-info", "schema_version": "1.0", **fields}.items():
            dataset_annotate._put_text(group, name, value)


def untouched_tiers(before, after):
    return {k: after[k] for k in ("meta", "groups", "fields")} == {k: before[k] for k in ("meta", "groups", "fields")}


@pytest.mark.parametrize("listing", ["plain", "consolidated"])
@pytest.mark.parametrize("start", ["unannotated", "annotated"])
def test_the_whole_fingerprint_is_the_same_before_and_after_a_save_and_after_deleting_the_set(kind, start, listing, tmp_path):
    path = store_copy(kind, tmp_path)
    if start == "annotated":
        attribute(kind, path, title="Atlas", license="MIT")
    if listing == "consolidated" and kind != "h5ad":
        consolidate(path)
    before = fp(path)
    ps.save_set(path, "Overview", sample_set(), default=True)
    ps.save_set(path, "Second", sample_set("Second"))
    after = fp(path)
    assert after == before, "a save must not make links and sets saved before it say that fields changed"
    ps.delete_set(path, "Overview")
    ps.delete_set(path, "Second")
    assert fp(path) == before


def test_attribution_alone_still_counts_and_so_do_other_members(kind, tmp_path):
    path = store_copy(kind, tmp_path)
    plain = fp(path)
    attribute(kind, path, title="Atlas")
    annotated = fp(path)
    assert annotated["meta"] != plain["meta"] and "annzarro" in annotated["fields"]["uns"]
    ps.save_set(path, "A", sample_set())
    assert fp(path) == annotated
    if kind == "h5ad":
        import h5py
        with h5py.File(path, "r+") as f:
            f["uns"].create_dataset("extra", data="x", dtype=h5py.string_dtype())
    else:
        dataset_annotate._put_text(open_rw(path)["uns"], "extra", "x")
        if has_consolidated(path):
            consolidate(path)
    changed = fp(path)
    assert changed["meta"] != annotated["meta"] and "extra" in changed["fields"]["uns"]


def test_sets_made_by_another_tool_are_pruned_too(kind, tmp_path):
    path = store_copy(kind, tmp_path)
    plain = fp(path)
    made = make_store(kind, tmp_path, {"A": sample_set(), "B": sample_set("B")}, default="A", name="made")
    assert fp(made)["meta"] == plain["meta"] and "annzarro" not in fp(made)["fields"].get("uns", [])
    assert fp(made)["groups"] == plain["groups"]


def test_a_save_in_progress_is_not_part_of_the_fingerprint(tmp_path):
    path = make_store("v2", tmp_path, {"A": sample_set()})
    before = fp(path)
    import os
    for where in (("uns", "annzarro", "panel_sets", "sets"), ("uns", "annzarro"), ("uns",), ()):
        os.makedirs(os.path.join(path, *where, ".az-new-deadbeef", "k"))
        open(os.path.join(path, *where, ".az-new-deadbeef", ".zgroup"), "w").write('{"zarr_format": 2}')
    assert fp(path) == before


def test_staged_links_of_an_h5ad_overwrite_are_not_part_of_it(tmp_path):
    import h5py
    path = make_store("h5ad", tmp_path, {"A": sample_set()})
    before = fp(path)
    with h5py.File(path, "r+") as f:
        f["uns/annzarro/panel_sets/sets"].create_dataset(".az-new-deadbeef", data="x", dtype=h5py.string_dtype())
    assert fp(path)["meta"] == before["meta"]


def test_prune_rules_on_the_documents():
    prune = fingerprint._prune_panel_sets
    z2 = {".zgroup": 1, "uns/.zgroup": 2, "uns/annzarro/.zgroup": 3, "uns/annzarro/schema/.zarray": 4,
          "uns/annzarro/schema_version/.zattrs": 5, "uns/annzarro/panel_sets/.zgroup": 6,
          "uns/annzarro/panel_sets/sets/A/.zarray": 7, "obs/.zgroup": 8}
    assert set(prune(z2, False)) == {".zgroup", "uns/.zgroup", "obs/.zgroup"}
    with_title = dict(z2, **{"uns/annzarro/title/.zarray": 9})
    assert set(prune(with_title, False)) == {".zgroup", "uns/.zgroup", "obs/.zgroup", "uns/annzarro/.zgroup", "uns/annzarro/schema/.zarray",
                                             "uns/annzarro/schema_version/.zattrs", "uns/annzarro/title/.zarray"}
    z3 = {"uns": 1, "uns/annzarro": 2, "uns/annzarro/schema": 3, "uns/annzarro/schema_version": 4, "uns/annzarro/panel_sets": 5,
          "uns/annzarro/panel_sets/sets/A": 6}
    assert set(prune(z3, False)) == {"uns"}
    assert set(prune(dict(z3, **{"uns/annzarro/title": 7}), False)) == {"uns", "uns/annzarro", "uns/annzarro/schema", "uns/annzarro/schema_version",
                                                                         "uns/annzarro/title"}
    assert set(prune(z3, True)) == {"uns"}
    only_markers = {"uns": 1, "uns/annzarro": 2, "uns/annzarro/schema": 3}
    assert set(prune(only_markers, True)) == {"uns"}
    assert prune({"uns/annzarro/panel_sets_other": 1, "uns/annzarro/title": 2, "uns/annzarro": 3}, True).keys() == {
        "uns/annzarro/panel_sets_other", "uns/annzarro/title", "uns/annzarro"}, "a name that only starts like panel_sets is not pruned"


# ---- the data tier -------------------------------------------------------------------------------------------------

def test_the_data_tier_is_carried_to_the_new_key_without_hashing_the_names_again(kind, tmp_path, monkeypatch):
    path = store_copy(kind, tmp_path)
    known = fingerprint.get(get_reader(path), path, wait=60)["fingerprint"]
    assert known["cells"] and fingerprint.cached(path) == known
    monkeypatch.setattr(fingerprint, "index_digest", lambda *a, **k: pytest.fail("the names were hashed again"))
    ps.save_set(path, "Overview", sample_set(), default=True)
    got = fingerprint.cached(path)
    assert got is not None and got == known, "the fingerprint is known under the key the save moved"
    reply = fingerprint.get(get_reader(path), path, wait=60)
    assert reply["status"] == "ready" and reply["fingerprint"] == known
    fingerprint.forget()                                     # another process: it comes from the persisted file
    assert fingerprint.cached(path) == known


def test_the_carried_tier_is_the_old_data_with_the_new_metadata_tier(kind, tmp_path, monkeypatch):
    path = store_copy(kind, tmp_path)
    known = fingerprint.get(get_reader(path), path, wait=60)["fingerprint"]
    monkeypatch.setattr(fingerprint, "index_digest", lambda *a, **k: pytest.fail("the names were hashed again"))
    attribute_after = copy.deepcopy(known)
    ps.save_set(path, "A", sample_set())
    carried = fingerprint.cached(path)
    for name in ("n_obs", "n_var", "cells", "genes", "data"):
        assert carried[name] == attribute_after[name]
    assert carried["meta"] == fingerprint.metadata_part(path)["meta"]


def test_nothing_is_carried_when_no_fingerprint_was_known(kind, tmp_path):
    path = store_copy(kind, tmp_path)
    assert fingerprint.cached(path) is None
    ps.save_set(path, "A", sample_set())
    assert fingerprint.cached(path) is None                  # the save does not start a hash


def test_a_failed_save_carries_nothing_and_changes_nothing(kind, tmp_path):
    path = store_copy(kind, tmp_path)
    known = fingerprint.get(get_reader(path), path, wait=60)["fingerprint"]
    with pytest.raises(ps.PanelSetError):
        ps.save_set(path, "A", {"not": "a set"})
    assert fingerprint.cached(path) == known


def test_carry_over_never_raises(tmp_path):
    assert fingerprint.carry_over(str(tmp_path / "missing.zarr"), {"cells": "x"}) is False
    assert fingerprint.carry_over(str(tmp_path), None) is False
    assert fingerprint.carry_over("https://example.org/x.zarr", {"cells": "x"}) is False
