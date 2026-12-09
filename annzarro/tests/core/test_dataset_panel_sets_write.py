"""Writing panel sets into a zarr store (``core/dataset_panel_sets.py``): create, overwrite, delete, default, crash
safety, the consolidated listing, refusals. Every store here is a copy under ``tmp_path``; the committed fixtures are
never written (a module check at the end compares their file trees with those at the start)."""
import hashlib
import json
import os
import shutil
import threading

import pytest
import zarr

from annzarro.core import dataset_annotate, dataset_info, dataset_panel_sets as ps
from annzarro.core.zarr_reader import consolidated_staleness
from annzarro.tests import zarr_compat
from annzarro.tests.core.panel_sets_store import DATA, ZARR3, make_store, sample_set, store_copy

KINDS_Z = ["v2", pytest.param("v3", marks=pytest.mark.skipif(not ZARR3, reason="needs zarr >= 3"))]
LISTING = ["plain", "consolidated"]


def tree_hash(root):
    digest = hashlib.sha256()
    for here, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(here, name)
            digest.update(os.path.relpath(full, root).encode())
            with open(full, "rb") as fh:
                digest.update(fh.read())
    return digest.hexdigest()


@pytest.fixture(scope="module", autouse=True)
def committed_fixtures_untouched():
    names = [os.path.join(DATA, n) for n in ("fixture_small.zarr", "fixture_small_v3.zarr")]
    before = [tree_hash(n) for n in names]
    yield
    assert [tree_hash(n) for n in names] == before, "a test wrote into a committed fixture"


@pytest.fixture(params=KINDS_Z)
def kind(request):
    return request.param


@pytest.fixture(params=LISTING)
def listing(request):
    return request.param


def build(kind, tmp_path, listing="plain", sets=None, default=None, **kw):
    path = make_store(kind, tmp_path, sets, default=default, **kw)
    if listing == "consolidated":
        zarr_compat.consolidate(path)
    return path


def leftovers(path):
    return [os.path.join(h, n) for h, d, f in os.walk(path) for n in d + f if n.startswith((".az-new-", ".az-old-")) or ".az-tmp-" in n]


def stored(path, key):
    return ps.read_set(path, key)["set"]


class Crash(BaseException):
    """Stands for a process that dies: not an Exception, so the writer's own clean-up does not run."""


def crash_at(monkeypatch, which, n, only=lambda src, dst: ".az-" in src or ".az-" in dst):
    """Make the ``n``-th call of ``os.<which>`` that ``only`` selects raise Crash (zarr itself renames files as it writes)."""
    real = getattr(os, which)
    calls = {"n": 0}

    def fake(src, dst, *args, **kwargs):
        if only(str(src), str(dst)):
            calls["n"] += 1
            if calls["n"] == n:
                raise Crash()
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(os, which, fake)


def check_listing_is_the_truth(path):
    """The patched consolidated listing equals what ``zarr.consolidate_metadata`` writes on a copy of the store now."""
    fmt = zarr_compat.store_format(path)
    twin = path + ".twin"
    shutil.copytree(path, twin)
    try:
        zarr_compat.consolidate(twin)
        name = ".zmetadata" if fmt == 2 else "zarr.json"
        ours, theirs = (json.load(open(os.path.join(p, name))) for p in (path, twin))
        if fmt == 3:
            assert ours["consolidated_metadata"] == theirs["consolidated_metadata"]
        else:
            assert ours == theirs
    finally:
        shutil.rmtree(twin)


# ---- the operations --------------------------------------------------------------------------

def test_create_overwrite_delete_and_default_round_trip(kind, listing, tmp_path):
    path = build(kind, tmp_path, listing)
    out = ps.save_set(path, "Overview", sample_set(), default=True)
    assert out["key"] == "Overview" and out["created"] is True and out["default"] == "Overview"
    got = ps.read_listing(path)
    assert [s["key"] for s in got["sets"]] == ["Overview"] and got["default"] == "Overview" and got["version"] == "1.0"
    assert set(stored(path, "Overview")) == {"name", "timestamp", "constants", "panelConfigs", "view"}
    ps.save_set(path, "Second", sample_set("Second"))
    out = ps.save_set(path, "Overview", sample_set("Overview", constants={"focusedGene": "G2"}), overwrite=True)
    assert out["created"] is False and out["default"] == "Overview"
    assert stored(path, "Overview")["constants"] == {"focusedGene": "G2"}
    ps.set_default(path, "Second")
    assert ps.read_listing(path)["default"] == "Second"
    ps.set_default(path, None)
    assert ps.read_listing(path)["default"] is None
    ps.set_default(path, "Overview")
    out = ps.delete_set(path, "Overview")
    got = ps.read_listing(path)
    assert out["default"] is None and [s["key"] for s in got["sets"]] == ["Second"] and got["default"] is None
    assert leftovers(path) == []
    if listing == "consolidated":
        check_listing_is_the_truth(path)


def test_the_stored_bytes_are_the_cleaned_json(kind, tmp_path):
    path = build(kind, tmp_path)
    ps.save_set(path, "My set", sample_set("ignored name"))
    root = zarr_compat.open_group(path, mode="r")
    text = root["uns/annzarro/panel_sets/sets/My set"][()]
    doc = json.loads(text)
    assert doc["name"] == "My set" and "dataset" not in doc and "owner" not in doc and "someone" not in text
    assert doc["view"]["store"] == {"fp": {"v": 1, "n_obs": 12, "n_var": 5, "cells": "c-digest", "genes": "g-digest", "data": "d-digest"}}
    assert dict(root["uns/annzarro/panel_sets/sets/My set"].attrs) == {"encoding-type": "string", "encoding-version": "0.2.0"}
    assert dict(root["uns/annzarro/panel_sets"].attrs)["encoding-type"] == "dict"
    assert root["uns/annzarro/panel_sets/version"][()] == "1.0"


def test_default_flag_rules(kind, tmp_path):
    path = build(kind, tmp_path)
    ps.save_set(path, "A", sample_set("A"), default=True)
    ps.save_set(path, "B", sample_set("B"), default=None)
    assert ps.read_listing(path)["default"] == "A"
    ps.save_set(path, "B", sample_set("B"), overwrite=True, default=False)       # not the default: unchanged
    assert ps.read_listing(path)["default"] == "A"
    ps.save_set(path, "A", sample_set("A"), overwrite=True, default=False)       # the default: cleared
    assert ps.read_listing(path)["default"] is None
    ps.save_set(path, "B", sample_set("B"), overwrite=True, default=True)
    assert ps.read_listing(path)["default"] == "B"
    with pytest.raises(ps.PanelSetError) as err:
        ps.set_default(path, "Nope")
    assert err.value.reason == "not_found"
    with pytest.raises(ps.PanelSetError) as err:
        ps.delete_set(path, "Nope")
    assert err.value.reason == "not_found"


def test_a_set_is_never_replaced_without_overwrite(kind, tmp_path):
    path = build(kind, tmp_path)
    ps.save_set(path, "UMAP", sample_set("UMAP"))
    before = tree_hash(path)
    for name in ("UMAP", "umap", "Umap"):          # a case-folding file system sees one set
        with pytest.raises(ps.PanelSetError) as err:
            ps.save_set(path, name, sample_set(name))
        assert err.value.reason == "exists"
    assert tree_hash(path) == before
    out = ps.save_set(path, "umap", sample_set("umap"), overwrite=True)
    assert out["key"] == "UMAP" and [s["key"] for s in ps.read_listing(path)["sets"]] == ["UMAP"]


@pytest.mark.parametrize("name", ["", "   ", "...", "CON", "nul", "../..", "///", None, 5])
def test_unusable_names_are_refused(kind, tmp_path, name):
    path = build(kind, tmp_path)
    before = tree_hash(path)
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, name, sample_set())
    assert err.value.reason == "bad_name" and tree_hash(path) == before


def test_key_rules():
    assert ps.key_for("My set - 1_a") == "My set - 1_a"
    assert ps.key_for("a/b\\c") == "a_b_c"
    assert ps.key_for(".hidden") == "hidden"          # the name rule leaves no dot, so no key can look like a staging name
    assert ps.key_for("x" * 200) == "x" * ps.MAX_KEY_WRITE
    assert ps.key_for("umap", ["UMAP", "other"]) == "UMAP"
    from annzarro.server.session_store import sanitize_name
    for name in ("Plain", "with space", "tab\there", "ünï", "a.b", "a..b", "<script>alert(1)</script>"):
        assert ps.key_for(name) == sanitize_name(name).strip()[:80].strip()
        assert not any(c in ps.key_for(name) for c in "/\\.<>")


# ---- the three starting points -----------------------------------------------------------------

@pytest.mark.parametrize("start", ["no uns", "uns only", "attribution only", "attribution v1.0", "empty panel_sets"])
def test_the_first_write_creates_what_is_missing(kind, listing, tmp_path, start):
    path = store_copy(kind, tmp_path)
    if start == "no uns":
        shutil.rmtree(os.path.join(path, "uns"))
        if kind == "v2":
            pass
    if start in ("attribution only", "attribution v1.0"):
        dataset_annotate.annotate_store(path, {"title": "T", "license": "MIT", "authors": ["A"]})
        if start == "attribution v1.0":
            zarr_compat.drop_consolidated(path) if zarr_compat.has_consolidated(path) else None
            dataset_annotate._put_text(open_rw(path)["uns/annzarro"], "schema_version", "1.0")
    if start == "empty panel_sets":
        make_store_inplace(path)
    if listing == "consolidated":
        zarr_compat.consolidate(path)
    ps.save_set(path, "First", sample_set("First"), default=True)
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["First"]
    about = dataset_info.read_info(path, ("about",), on_disk=True)["about"]
    assert about["schema"]["version"] == "1.1" and about["unknown"] == [] and about["ignored"] == []
    if start.startswith("attribution"):
        assert about["title"] == "T" and about["license"] == "MIT" and about["authors"] == ["A"]
    root = open_rw(path)
    assert root["uns/annzarro/schema"][()] == "annzarro.dataset-info" and root["uns/annzarro/schema_version"][()] == "1.1"
    assert dict(root["uns"].attrs)["encoding-type"] == "dict"
    assert leftovers(path) == []
    if listing == "consolidated":
        check_listing_is_the_truth(path)


def open_rw(path):
    from annzarro.tests.core.panel_sets_store import open_rw as opener
    return opener(path)


def make_store_inplace(path):
    root = open_rw(path)
    uns = dataset_annotate._dict_group(root, "uns")
    group = dataset_annotate._dict_group(uns, "annzarro")
    dataset_annotate._dict_group(group, "panel_sets")


def test_a_write_beside_unknown_members_keeps_them(kind, tmp_path):
    path = build(kind, tmp_path, sets={"A": sample_set()})
    root = open_rw(path)
    dataset_annotate._put_text(root["uns/annzarro/panel_sets"], "future", "keep me")
    dataset_annotate._put_text(root["uns/annzarro"], "telemetry", "x")
    ps.save_set(path, "B", sample_set("B"), default=True)
    ps.delete_set(path, "A")
    root = open_rw(path)
    assert root["uns/annzarro/panel_sets/future"][()] == "keep me" and root["uns/annzarro/telemetry"][()] == "x"


def test_only_uns_annzarro_is_ever_written(kind, tmp_path):
    path = build(kind, tmp_path, sets={"A": sample_set()})
    before = {rel: open(os.path.join(path, rel), "rb").read() for rel in
              [os.path.relpath(os.path.join(h, n), path) for h, _d, f in os.walk(path) for n in f]
              if not rel.startswith(os.path.join("uns", "annzarro"))}
    ps.save_set(path, "B", sample_set("B"), default=True)
    ps.delete_set(path, "A")
    after = {rel: open(os.path.join(path, rel), "rb").read() for rel in before}
    assert after == before
    for parts in [("X",), ("uns", "README"), ("uns", "annzarro"), ("uns", "annzarro", ".hidden"), ("uns", "annzarro", "a/b")]:
        with pytest.raises(ValueError):
            ps.replace_member(path, parts, "x")
        with pytest.raises(ValueError):
            ps.remove_member(path, parts)


def test_the_primitives(kind, listing, tmp_path):
    path = build(kind, tmp_path, listing, sets={"A": sample_set()})
    ps.replace_member(path, ("uns", "annzarro", "panel_sets", "note"), "hello")
    assert open_rw(path)["uns/annzarro/panel_sets/note"][()] == "hello"
    ps.replace_member(path, ("uns", "annzarro", "extra"), {"a": "1", "b": {"c": "2"}})
    assert open_rw(path)["uns/annzarro/extra/b/c"][()] == "2"
    assert ps.remove_member(path, ("uns", "annzarro", "extra")) is True
    assert ps.remove_member(path, ("uns", "annzarro", "extra")) is False
    assert "extra" not in open_rw(path)["uns/annzarro"]
    if listing == "consolidated":
        check_listing_is_the_truth(path)


# ---- limits ------------------------------------------------------------------------------------

def test_limits_are_enforced_on_write(kind, tmp_path, monkeypatch):
    path = build(kind, tmp_path)
    big = sample_set(constants={"pad": "x" * ps.MAX_SET_BYTES})
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "Big", big)
    assert err.value.reason == "set_too_large" and "MB" in err.value.message
    monkeypatch.setattr(ps, "MAX_SETS", 2)
    ps.save_set(path, "a", sample_set())
    ps.save_set(path, "b", sample_set())
    before = tree_hash(path)
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "c", sample_set())
    assert err.value.reason == "too_many" and tree_hash(path) == before
    ps.save_set(path, "a", sample_set(), overwrite=True)                  # overwriting is not a new set
    one = ps.read_listing(path)["sets"][0]["bytes"]
    monkeypatch.setattr(ps, "MAX_TOTAL_BYTES", one + one // 2)
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "a", sample_set(), overwrite=True)
    assert err.value.reason == "total_too_large" and tree_hash(path) == before


def test_not_a_set_is_refused(kind, tmp_path):
    path = build(kind, tmp_path)
    before = tree_hash(path)
    for bad in ([1, 2], "nope", {}, {"name": "x"}, 5, None):
        with pytest.raises(ps.PanelSetError) as err:
            ps.save_set(path, "X", bad)
        assert err.value.reason == "not_a_set"
    assert tree_hash(path) == before


def test_a_json_text_is_accepted_like_a_document(kind, tmp_path):
    path = build(kind, tmp_path)
    ps.save_set(path, "T", json.dumps(sample_set()))
    assert stored(path, "T")["view"]["layout"]["hierarchy"] == [{"type": "tile", "id": "cell-plot-1"}]


# ---- refusals ----------------------------------------------------------------------------------

def refused(path, reason, **kw):
    ok, got, message = ps.can_write(path, **kw)
    assert ok is False and got == reason and message
    before = tree_hash(path) if os.path.isdir(path) else None
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "X", sample_set(), **{k: v for k, v in kw.items() if k == "roots"})
    assert err.value.reason == reason
    if before is not None:
        assert tree_hash(path) == before


def test_can_write_says_yes(kind, listing, tmp_path):
    path = build(kind, tmp_path, listing)
    assert ps.can_write(path) == (True, None, None)
    assert ps.can_write(path, roots=[str(tmp_path)]) == (True, None, None)
    assert tree_hash(path) == tree_hash(path)


def test_refusal_remote():
    ok, reason, message = ps.can_write("https://example.org/x.zarr")
    assert (ok, reason) == (False, "remote") and "remote" in message
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set("s3://bucket/x.zarr", "X", sample_set())
    assert err.value.reason == "remote"


def test_refusal_not_a_zarr_directory(tmp_path):
    (tmp_path / "plain").mkdir()
    (tmp_path / "x.zip").write_bytes(b"PK")
    (tmp_path / "x.h5ad").write_bytes(b"x")
    for name in ("plain", "x.zip", "x.h5ad", "missing"):
        assert ps.can_write(str(tmp_path / name))[1] == "unsupported_store"


def test_refusal_outside_the_roots(kind, tmp_path):
    path = build(kind, tmp_path)
    other = tmp_path / "elsewhere"
    other.mkdir()
    refused(path, "outside_roots", roots=[str(other)])
    shutil.copytree(path, str(other / "inside.zarr"))
    assert ps.can_write(str(other / "inside.zarr"), roots=[str(other)])[0] is True
    assert ps.can_write(path, roots=[str(tmp_path / "s.zar")])[0] is False       # a prefix of the name is not the directory


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs a user the mode applies to")
def test_refusal_read_only(kind, listing, tmp_path):
    path = build(kind, tmp_path, listing, sets={"A": sample_set()})
    target = os.path.join(path, "uns", "annzarro", "panel_sets", "sets")
    os.chmod(target, 0o555)
    try:
        ok, reason, message = ps.can_write(path)
        assert (ok, reason) == (False, "read_only") and "read-only" in message and "uns" in message
        before = tree_hash(path)
        with pytest.raises(ps.PanelSetError):
            ps.save_set(path, "B", sample_set())
        with pytest.raises(ps.PanelSetError):
            ps.delete_set(path, "A")
        assert tree_hash(path) == before and leftovers(path) == []
    finally:
        os.chmod(target, 0o755)


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs a user the mode applies to")
def test_refusal_read_only_root(kind, tmp_path):
    path = build(kind, tmp_path)
    os.chmod(path, 0o555)
    try:
        assert ps.can_write(path)[1] == "read_only"
    finally:
        os.chmod(path, 0o755)


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need privileges on Windows")
@pytest.mark.parametrize("where", ["uns", "uns/annzarro", "uns/annzarro/panel_sets", "uns/annzarro/panel_sets/sets"])
def test_refusal_symlinked(kind, tmp_path, where):
    path = build(kind, tmp_path, sets={"A": sample_set()})
    elsewhere = tmp_path / "elsewhere"
    shutil.copytree(os.path.join(path, where), elsewhere)
    shutil.rmtree(os.path.join(path, where))
    os.symlink(elsewhere, os.path.join(path, where))
    before = tree_hash(str(elsewhere))
    ok, reason, message = ps.can_write(path)
    assert (ok, reason) == (False, "symlinked") and where in message
    with pytest.raises(ps.PanelSetError):
        ps.save_set(path, "B", sample_set())
    assert tree_hash(str(elsewhere)) == before


@pytest.mark.parametrize("damage", ["garbage", "not an object", "no metadata"])
def test_refusal_unparsable_listing(kind, tmp_path, damage):
    path = build(kind, tmp_path, "consolidated", sets={"A": sample_set()})
    name = os.path.join(path, ".zmetadata" if kind == "v2" else "zarr.json")
    text = {"garbage": "{not json", "not an object": "[1]", "no metadata": "{}" if kind == "v2" else None}[damage]
    if kind == "v3":
        doc = json.load(open(name))
        doc["consolidated_metadata"] = {"kind": "inline"} if damage == "no metadata" else doc["consolidated_metadata"]
        text = json.dumps(doc) if damage == "no metadata" else text
    open(name, "w").write(text)
    refused(path, "listing_unreadable")


def test_refusal_newer_major(kind, tmp_path):
    path = build(kind, tmp_path, sets={"A": sample_set()}, version="2.0")
    ok, reason, message = ps.can_write(path)
    assert (ok, reason) == (False, "newer_format") and "2.0" in message
    refused(path, "newer_format")
    assert ps.read_listing(path)["newer"] == "major"


def test_a_newer_minor_is_written_and_its_unknown_members_kept(kind, tmp_path):
    path = build(kind, tmp_path, sets={"A": sample_set()}, version="1.7")
    dataset_annotate._put_text(open_rw(path)["uns/annzarro/panel_sets"], "future", "x")
    ps.save_set(path, "B", sample_set("B"))
    got = ps.read_listing(path)
    assert [s["key"] for s in got["sets"]] == ["A", "B"] and got["version"] == "1.7"
    assert open_rw(path)["uns/annzarro/panel_sets/future"][()] == "x"


def test_refusal_no_space(kind, tmp_path, monkeypatch):
    path = build(kind, tmp_path)
    import collections
    usage = collections.namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: usage(10, 10, 100))
    refused(path, "no_space")


# ---- failures after the check, and crashes ---------------------------------------------------------

@pytest.mark.parametrize("fail_on", [1, 2])
def test_a_failed_swap_changes_nothing_and_leaves_no_stage(kind, listing, tmp_path, monkeypatch, fail_on):
    path = build(kind, tmp_path, listing, sets={"A": sample_set()}, default="A")
    before = tree_hash(path)
    real = os.rename
    calls = {"n": 0}

    def flaky(src, dst, *a, **k):
        if ".az-" in str(src) + str(dst):
            calls["n"] += 1
            if calls["n"] == fail_on:
                raise OSError(28, "No space left on device")
        return real(src, dst, *a, **k)
    monkeypatch.setattr(os, "rename", flaky)
    with pytest.raises(ps.PanelSetError) as err:
        ps.save_set(path, "A", sample_set("A", constants={"x": 1}), overwrite=True)
    assert err.value.reason == "write_failed" and "No space" in err.value.message
    monkeypatch.undo()
    assert tree_hash(path) == before and leftovers(path) == []
    assert stored(path, "A")["constants"] == {"focusedGene": "GENE000"}


@pytest.mark.parametrize("step", [1, 2])
def test_a_crash_while_replacing_leaves_the_old_set_or_none_never_a_mix(kind, listing, tmp_path, monkeypatch, step):
    path = build(kind, tmp_path, listing, sets={"A": sample_set()}, default="A")
    with monkeypatch.context() as m:
        crash_at(m, "rename", step)
        with pytest.raises(Crash):
            ps.save_set(path, "A", sample_set("A", constants={"focusedGene": "NEW"}), overwrite=True)
    keys = [s["key"] for s in ps.read_listing(path)["sets"]]
    if step == 1:
        assert keys == ["A"] and stored(path, "A")["constants"] == {"focusedGene": "GENE000"}
    else:
        assert keys == []                                   # the window: parked old node, new node not yet in place
    assert leftovers(path), "the crash left its stage behind"
    ps.save_set(path, "B", sample_set("B"))                 # the next write sweeps first
    assert leftovers(path) == []
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]
    assert stored(path, "A")["constants"] == {"focusedGene": "GENE000"}
    if listing == "consolidated":
        check_listing_is_the_truth(path)


def test_a_crash_after_the_second_rename_leaves_the_new_set_and_a_parked_old_one(kind, tmp_path, monkeypatch):
    path = build(kind, tmp_path, sets={"A": sample_set()})
    with monkeypatch.context() as m:
        real = shutil.rmtree
        m.setattr(ps, "_rmtree", lambda *a, **k: (_ for _ in ()).throw(Crash()))
        with pytest.raises(Crash):
            ps.save_set(path, "A", sample_set("A", constants={"focusedGene": "NEW"}), overwrite=True)
    assert stored(path, "A")["constants"] == {"focusedGene": "NEW"} and leftovers(path)
    ps.sweep(path)
    assert leftovers(path) == [] and stored(path, "A")["constants"] == {"focusedGene": "NEW"}


@pytest.mark.parametrize("missing", ["nothing", "annzarro"])
def test_a_crash_while_creating_leaves_nothing_visible(kind, tmp_path, monkeypatch, missing):
    path = store_copy(kind, tmp_path)
    if missing == "nothing":
        make_store_inplace(path)
    with monkeypatch.context() as m:
        crash_at(m, "rename", 1)
        with pytest.raises(Crash):
            ps.save_set(path, "A", sample_set())
    assert ps.read_listing(path)["sets"] == []
    ps.save_set(path, "A", sample_set())
    assert leftovers(path) == [] and [s["key"] for s in ps.read_listing(path)["sets"]] == ["A"]


def test_a_crash_while_removing_completes_the_removal(kind, tmp_path, monkeypatch):
    path = build(kind, tmp_path, sets={"A": sample_set(), "B": sample_set("B")}, default="B")
    with monkeypatch.context() as m:
        m.setattr(ps, "_rmtree", lambda *a, **k: (_ for _ in ()).throw(Crash()))
        with pytest.raises(Crash):
            ps.delete_set(path, "A")
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["B"]
    ps.sweep(path)
    assert leftovers(path) == [] and [s["key"] for s in ps.read_listing(path)["sets"]] == ["B"]


def test_a_crash_between_the_set_and_its_default_leaves_a_consistent_store(kind, tmp_path, monkeypatch):
    path = build(kind, tmp_path, sets={"A": sample_set()}, default="A")
    with monkeypatch.context() as m:
        crash_at(m, "rename", 3)             # the set lands (two renames), the default's first rename dies
        with pytest.raises(Crash):
            ps.save_set(path, "B", sample_set("B"), default=True)
    got = ps.read_listing(path)
    assert [s["key"] for s in got["sets"]] == ["A", "B"] and got["default"] in (None, "A", "B")


def test_a_crash_before_the_listing_is_replaced_leaves_a_stale_listing_the_next_write_repairs(kind, tmp_path, monkeypatch):
    path = build(kind, tmp_path, "consolidated", sets={"A": sample_set()})
    with monkeypatch.context() as m:
        crash_at(m, "replace", 1, only=lambda src, dst: ".az-tmp-" in src)
        with pytest.raises(Crash):
            ps.save_set(path, "B", sample_set("B"))
    assert [s["key"] for s in ps.read_listing(path)["sets"]] == ["A", "B"]       # our reads never use the listing
    assert consolidated_staleness(path)                                           # the existing check reports it
    ps.save_set(path, "C", sample_set("C"))
    assert consolidated_staleness(path) is None and leftovers(path) == []
    check_listing_is_the_truth(path)


# ---- the consolidated listing -----------------------------------------------------------------

def test_a_consolidated_open_lists_the_new_set_and_staleness_is_none(kind, tmp_path):
    path = build(kind, tmp_path, "consolidated")
    assert consolidated_staleness(path) is None
    ps.save_set(path, "Overview", sample_set(), default=True)
    assert consolidated_staleness(path) is None
    root = zarr.open_group(path, mode="r", **({"zarr_format": zarr_compat.store_format(path)} if ZARR3 else {}))
    assert "Overview" in root["uns/annzarro/panel_sets/sets"] and "default" in root["uns/annzarro/panel_sets"]
    ps.delete_set(path, "Overview")
    assert consolidated_staleness(path) is None
    check_listing_is_the_truth(path)


def test_the_listing_patch_touches_only_uns_annzarro(kind, tmp_path):
    path = build(kind, tmp_path, "consolidated")
    name = os.path.join(path, ".zmetadata" if kind == "v2" else "zarr.json")

    def entries():
        doc = json.load(open(name))
        return doc["metadata"] if kind == "v2" else doc["consolidated_metadata"]["metadata"]
    before = entries()
    ps.save_set(path, "A", sample_set())
    after = entries()
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    assert changed and all(k == "uns" or k.startswith("uns/annzarro") or k.startswith("uns/.z") for k in changed), changed
    if kind == "v3":
        top = json.load(open(name))
        assert top["node_type"] == "group" and top["consolidated_metadata"]["kind"] == "inline"


def test_a_listing_written_by_the_other_zarr_library_is_patched_in_its_own_shape(tmp_path):
    """Format 2 listings from zarr 2 carry no ``consolidated_metadata`` in group entries, from zarr 3 they do."""
    path = build("v2", tmp_path, "consolidated")
    doc = json.load(open(os.path.join(path, ".zmetadata")))
    for key, value in doc["metadata"].items():
        if key.endswith(".zgroup"):
            value.pop("consolidated_metadata", None)
    json.dump(doc, open(os.path.join(path, ".zmetadata"), "w"))
    ps.save_set(path, "A", sample_set())
    groups = [v for k, v in json.load(open(os.path.join(path, ".zmetadata")))["metadata"].items() if k.endswith(".zgroup")]
    assert groups and not any("consolidated_metadata" in g for g in groups)


def test_a_listing_written_by_zarr_3_gets_the_same_shape_for_new_groups(tmp_path):
    """A format 2 store consolidated by the zarr 3 library has ``consolidated_metadata`` in the listing's group entries
    (its files on disk do not); a write by this process, whichever zarr library it runs, keeps that form."""
    path = build("v2", tmp_path, "consolidated")
    name = os.path.join(path, ".zmetadata")
    doc = json.load(open(name))
    for key, value in doc["metadata"].items():
        if key.endswith(".zgroup") and "/" in key:
            value["consolidated_metadata"] = {"kind": "inline", "must_understand": False, "metadata": {}}
    json.dump(doc, open(name, "w"))
    ps.save_set(path, "A", sample_set())
    entries = json.load(open(name))["metadata"]
    for key in ("uns/annzarro/.zgroup", "uns/annzarro/panel_sets/.zgroup", "uns/annzarro/panel_sets/sets/.zgroup"):
        assert entries[key]["consolidated_metadata"] == {"kind": "inline", "must_understand": False, "metadata": {}}


# ---- concurrency ---------------------------------------------------------------------------------

@pytest.mark.parametrize("with_state_dir", [False, True])
def test_parallel_saves_of_different_keys_all_land(kind, listing, tmp_path, with_state_dir):
    path = build(kind, tmp_path, listing)
    state = str(tmp_path / "state") if with_state_dir else None
    errors = []

    def save(i):
        try:
            ps.save_set(path, f"set {i}", sample_set(f"set {i}"), state_dir=state)
        except Exception as exc:       # pragma: no cover - reported below
            errors.append(exc)
    threads = [threading.Thread(target=save, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and [s["key"] for s in ps.read_listing(path)["sets"]] == [f"set {i}" for i in range(6)]
    assert leftovers(path) == []
    if listing == "consolidated":
        check_listing_is_the_truth(path)
    if with_state_dir:
        assert os.listdir(os.path.join(state, "dataset-locks"))


def test_a_held_lock_times_out_instead_of_waiting_forever(kind, tmp_path):
    from annzarro.server import atomic_store
    path = build(kind, tmp_path)
    state = str(tmp_path / "state")
    holder = {}
    ready, release = threading.Event(), threading.Event()

    def hold():
        with ps.dataset_lock(path, state):
            ready.set()
            release.wait(10)
    thread = threading.Thread(target=hold)
    thread.start()
    ready.wait(5)
    old = atomic_store.DEFAULT_LOCK_TIMEOUT
    atomic_store.set_default_lock_timeout(0.2)
    try:
        with pytest.raises(atomic_store.LockTimeout):
            ps.save_set(path, "A", sample_set(), state_dir=state)
    finally:
        atomic_store.set_default_lock_timeout(old)
        release.set()
        thread.join()


def test_a_reader_never_sees_a_partial_set_while_it_is_overwritten(kind, tmp_path):
    path = build(kind, tmp_path, "consolidated", sets={"A": sample_set()})
    stop = threading.Event()
    seen, bad = set(), []

    def read():
        while not stop.is_set():
            try:
                doc = ps.read_set(path, "A")["set"]
            except ps.PanelSetError:
                continue                         # the instant the member is absent
            except Exception as exc:
                bad.append(repr(exc))
                continue
            seen.add(json.dumps(doc["constants"], sort_keys=True))
    thread = threading.Thread(target=read)
    thread.start()
    try:
        for i in range(25):
            ps.save_set(path, "A", sample_set("A", constants={"n": i}), overwrite=True)
    finally:
        stop.set()
        thread.join()
    assert bad == [] and all(json.loads(s) in [{"focusedGene": "GENE000"}] + [{"n": i} for i in range(25)] for s in seen)


# ---- other tools ---------------------------------------------------------------------------------

def _anndata_store(anndata, kind, path):
    """A small store written by anndata itself, in the zarr format of ``kind``."""
    import numpy as np
    adata = anndata.AnnData(np.zeros((3, 2), dtype="float32"))
    adata.uns["annzarro"] = {"title": "T"}
    _write(anndata, adata, path, int(kind[1]))
    return adata


def _write(anndata, adata, path, fmt):
    if hasattr(anndata.settings, "zarr_write_format"):      # anndata 0.11 and later write the format asked for
        with anndata.settings.override(zarr_write_format=fmt):
            adata.write_zarr(path)
    elif fmt == 2:
        adata.write_zarr(path)
    else:
        raise ValueError("this anndata writes zarr format 2 only")


def test_anndata_can_read_what_we_wrote_and_we_can_overwrite_what_anndata_wrote(kind, tmp_path):
    anndata = pytest.importorskip("anndata")
    path = str(tmp_path / "ad.zarr")
    try:
        adata = _anndata_store(anndata, kind, path)
    except (AttributeError, TypeError, ValueError) as exc:
        pytest.skip(f"this anndata cannot write zarr format {kind[1]}: {exc}")
    assert zarr_compat.store_format(path) == int(kind[1])
    ps.save_set(path, "Mine", sample_set("Mine"), default=True)
    sets = anndata.read_zarr(path).uns["annzarro"]["panel_sets"]
    assert json.loads(sets["sets"]["Mine"])["name"] == "Mine" and sets["default"] == "Mine"
    assert anndata.read_zarr(path).uns["annzarro"]["title"] == "T"
    # the author's recipe: sets installed by anndata, then replaced and removed by us
    adata.uns["annzarro"]["schema"] = "annzarro.dataset-info"
    adata.uns["annzarro"]["schema_version"] = "1.0"
    adata.uns["annzarro"]["panel_sets"] = {"version": "1.0", "sets": {"Theirs": json.dumps(sample_set("Theirs"))},
                                           "default": "Theirs"}
    other = str(tmp_path / "recipe.zarr")
    _anndata_store(anndata, kind, other)
    _write(anndata, adata, other, int(kind[1]))
    assert ps.read_listing(other)["default"] == "Theirs"
    ps.save_set(other, "Theirs", sample_set("Theirs", constants={"focusedGene": "G9"}), overwrite=True)
    ps.save_set(other, "Mine", sample_set("Mine"))
    assert stored(other, "Theirs")["constants"] == {"focusedGene": "G9"}
    ps.delete_set(other, "Theirs")
    assert [s["key"] for s in ps.read_listing(other)["sets"]] == ["Mine"]
    back = anndata.read_zarr(other).uns["annzarro"]
    assert back["title"] == "T" and list(back["panel_sets"]["sets"]) == ["Mine"] and back["schema_version"] == "1.1"
