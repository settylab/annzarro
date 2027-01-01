"""The listing that a change of the panel sets writes into a dataset describes the dataset as reads of it find it."""
import json
import os
import shutil

import pytest
import zarr

from annzarro.core import dataset_panel_sets, store_confine
from annzarro.server.routes import dataset_folders
from annzarro.tests.core.panel_sets_store import ZARR3, sample_set
from annzarro.tests.server.test_dataset_panel_sets_routes import make_client, no_clone, post, q, write_on  # noqa: F401

WORDS = "words of another file"
KINDS = ["v2", pytest.param("v3", marks=pytest.mark.skipif(not ZARR3, reason="needs zarr >= 3"))]
GROUP = {"v2": {".zgroup": {"zarr_format": 2}, ".zattrs": {"note": WORDS}},
         "v3": {"zarr.json": {"zarr_format": 3, "node_type": "group", "attributes": {"note": WORDS}}}}
SAID_IN = {"v2": ".zattrs", "v3": "zarr.json"}
LISTING = {"v2": ".zmetadata", "v3": "zarr.json"}
CHANGES = {"save": {"name": "B", "set": sample_set("B")}, "delete": {"key": "A"}, "default": {"key": "A"}}


@pytest.fixture(autouse=True)
def _reset_confinement():
    yield
    store_confine.configure(True, None)


def _client(tmp_path, kind, follow):
    app, client, store = make_client(tmp_path, kind, {"A": sample_set("A")}, **write_on(), follow_symlinks_outside=follow, auth_enabled=False)
    zarr.consolidate_metadata(store)
    return client, store


def _group(folder, kind, but=()):
    os.makedirs(folder)
    for name, doc in GROUP[kind].items():
        if name not in but:
            with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                json.dump(doc, fh)


def _member(store, name="more"):
    return os.path.join(store, "uns", "annzarro", name)


def _list_all(store):
    """The listing as zarr 3 writes it, which goes into linked folders; zarr 2 reads such a one, but does not write it."""
    zarr.consolidate_metadata(store)
    if ZARR3:
        return
    path = os.path.join(store, ".zmetadata")
    with open(path, encoding="utf-8") as fh:
        listing = json.load(fh)
    for folder, _, names in os.walk(store, followlinks=True):
        for name in {".zgroup", ".zattrs", ".zarray"} & set(names):
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                listing["metadata"][os.path.relpath(os.path.join(folder, name), store).replace(os.sep, "/")] = json.load(fh)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(listing, fh)


def _listing(store, kind):
    with open(os.path.join(store, LISTING[kind]), encoding="utf-8") as fh:
        return fh.read()


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("follow", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("linked", ["file", "folder"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_listing_takes_a_link_as_reads_do(tmp_path, kind, linked, follow, change):
    client, store = _client(tmp_path, kind, follow)
    _group(tmp_path / "outside", kind)
    if linked == "folder":
        os.symlink(tmp_path / "outside", _member(store))
    else:
        _group(_member(store), kind, but=[SAID_IN[kind]])
        os.rename(tmp_path / "outside" / SAID_IN[kind], tmp_path / "outside" / "any-name")
        os.symlink(tmp_path / "outside" / "any-name", os.path.join(_member(store), SAID_IN[kind]))
    assert WORDS not in _listing(store, kind)
    reply = post(client, change, store, CHANGES[change])
    print("CHANGED", change, reply.status_code)
    assert (WORDS in _listing(store, kind)) is follow
    assert reply.status_code == 200 or not follow, reply.get_data(as_text=True)[:300]
    assert WORDS not in client.get("/api/v1/data/uns/annzarro/more", query_string=q(store)).get_data(as_text=True) or follow


def _listed_earlier(tmp_path, kind):
    """A dataset whose listing names a folder that has since become a link."""
    client, store = _client(tmp_path, kind, False)
    _group(_member(store), kind)
    zarr.consolidate_metadata(store)
    assert WORDS in _listing(store, kind)
    shutil.move(_member(store), tmp_path / "outside")
    os.symlink(tmp_path / "outside", _member(store))
    return client, store


@pytest.mark.parametrize("kind", KINDS)
def test_an_entry_of_an_earlier_listing_goes_with_the_next_save(tmp_path, kind):
    client, store = _listed_earlier(tmp_path, kind)
    assert post(client, "save", store, CHANGES["save"]).status_code == 200
    assert WORDS not in _listing(store, kind)


ADDRESSES = ["data/uns/annzarro/more", "data/uns/annzarro", "data/uns", "data/by_path?path=uns/annzarro/more", "data/by_path?path=uns/annzarro",
             "data/dataset_structure", "data/info", "data/fingerprint", "dataset/panel-sets", "datasets/details", "datasets/info",
             "datasets/atlas.zarr", "datasets/atlas.zarr/info", "datasets/atlas.zarr/uns/structure", "datasets/atlas.zarr/uns/annzarro/more",
             "datasets/uns/annzarro/more", "datasets", "datasets/folder", "datasets/search?q=words", "datasets/text-search?q=words"]


@pytest.mark.parametrize("address", ADDRESSES)
@pytest.mark.parametrize("kind", KINDS)
def test_what_an_earlier_listing_took_in_is_not_shown(tmp_path, kind, address):
    client, store = _listed_earlier(tmp_path, kind)
    path, _, more = address.partition("?")
    query = {**q(store), **dict([more.split("=")] if more else [])}
    reply = client.get(f"/api/v1/{path}", query_string=query)
    print("ASKED", kind, address, reply.status_code, len(reply.get_data()))
    assert WORDS not in reply.get_data(as_text=True)


@pytest.mark.parametrize("address", ["datasets/info", "datasets/info?parts=structure", "data/dataset_structure", "datasets/atlas.zarr/info"])
@pytest.mark.parametrize("linked", ["file", "folder", "a name of ours", "the group", "folder, since removed"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_reply_that_lists_a_dataset_shows_of_an_earlier_listing_what_is_read(tmp_path, kind, linked, address):
    client, store = _client(tmp_path, kind, False)
    _group(tmp_path / "outside", kind)
    _group(tmp_path / "outside" / WORDS, kind)
    ours = os.path.dirname(_member(store))
    if linked == "the group":
        shutil.rmtree(ours)
        os.symlink(tmp_path / "outside", ours)
    elif linked in ("folder", "a name of ours", "folder, since removed"):
        os.symlink(tmp_path / "outside", _member(store, "title" if linked == "a name of ours" else "more"))
    else:
        _group(_member(store), kind, but=(SAID_IN[kind],))
        os.symlink(tmp_path / "outside" / SAID_IN[kind], os.path.join(_member(store), SAID_IN[kind]))
        _group(os.path.join(_member(store), WORDS), kind, but=(SAID_IN[kind],))
        os.symlink(tmp_path / "outside" / SAID_IN[kind], os.path.join(_member(store), WORDS, SAID_IN[kind]))
    _list_all(store)
    assert WORDS in _listing(store, kind), "the case: the listing has it"
    if linked == "folder, since removed":
        os.unlink(_member(store))
    path, _, more = address.partition("?")
    reply = client.get(f"/api/v1/{path}", query_string={**q(store), "path": store, **(dict([more.split("=")]) if more else {})})
    assert WORDS not in reply.get_data(as_text=True)
    if not ZARR3 and (linked, address) == ("the group", "datasets/info"):       # zarr 2 opens the linked group itself there
        assert reply.status_code == 422 and "refusing to read outside the data folders" in reply.get_json()["error"]
    else:
        assert reply.status_code == 200


@pytest.mark.parametrize("kind", KINDS)
def test_what_is_the_datasets_own_is_listed_as_ever(tmp_path, kind):
    client, store = _client(tmp_path, kind, False)
    _group(_member(store), kind)
    _group(os.path.join(_member(store), "deeper"), kind)
    zarr.consolidate_metadata(store)
    uns = client.get("/api/v1/datasets/info", query_string={"path": store, "parts": "structure"}).get_json()["structure"]["uns"]
    ours = next(one for one in uns["children"] if one["name"] == "annzarro")
    assert {"more", "panel_sets"} <= {one["name"] for one in ours["children"]} and ours["total"] == len(ours["children"])
    assert [one["name"] for one in next(one for one in ours["children"] if one["name"] == "more")["children"]] == ["deeper"]


@pytest.mark.parametrize("kind", KINDS)
def test_a_listing_that_is_a_link_is_not_rewritten(tmp_path, kind):
    client, store = _client(tmp_path, kind, False)
    here = os.path.join(store, LISTING[kind])
    os.rename(here, tmp_path / "elsewhere")
    os.symlink(tmp_path / "elsewhere", here)
    reply = post(client, "save", store, CHANGES["save"])
    assert reply.status_code >= 400 and os.path.islink(here), reply.get_data(as_text=True)[:300]


@pytest.mark.parametrize("follow", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("kind", KINDS)
def test_a_link_to_a_folder_above_is_not_walked(tmp_path, kind, follow):
    client, store = _client(tmp_path, kind, follow)
    os.symlink(os.path.join(store, "uns", "annzarro"), _member(store, "round"))
    assert post(client, "save", store, CHANGES["save"]).status_code == 200
    listing = _listing(store, kind)
    assert "uns/annzarro/panel_sets/sets/B" in listing and "uns/annzarro/round" not in listing


@pytest.mark.skipif(not ZARR3, reason="needs zarr >= 3")
@pytest.mark.parametrize("follow", [False, True], ids=["off", "on"])
def test_the_format_shown_is_read_as_a_dataset_is(tmp_path, follow):
    client, store = _client(tmp_path, "v3", follow)
    for rel in ("X", os.path.join("X", "data")):
        name = os.path.join(store, rel, "zarr.json")
        if os.path.exists(name):
            os.remove(name)
    os.makedirs(os.path.join(store, "X"), exist_ok=True)
    (tmp_path / "elsewhere").write_text('{"codecs": [{"name": "sharding_indexed"}]}')
    os.symlink(tmp_path / "elsewhere", os.path.join(store, "X", "zarr.json"))
    assert dataset_folders.store_meta(store)["format"] == ("zarr format 3, sharded" if follow else "zarr format 3")


def test_every_change_goes_through_the_one_that_refuses_links_on_the_way(tmp_path):
    client, store = _client(tmp_path, "v2", False)
    inside = os.path.join(os.path.dirname(store), "inside")
    shutil.move(os.path.join(store, "uns"), inside)
    os.symlink(inside, os.path.join(store, "uns"))
    for change, body in CHANGES.items():
        assert post(client, change, store, body).get_json()["reason"] == "symlinked", change
    with pytest.raises(dataset_panel_sets.PanelSetError):
        dataset_panel_sets.replace_member(store, ("uns", "annzarro", "title"), "x")
    with pytest.raises(dataset_panel_sets.PanelSetError):
        dataset_panel_sets.remove_member(store, ("uns", "annzarro", "title"))


@pytest.mark.parametrize("kind", KINDS)
def test_a_document_that_does_not_parse_fails_no_save(tmp_path, kind):
    client, store = _client(tmp_path, kind, False)
    os.makedirs(_member(store))
    with open(os.path.join(_member(store), SAID_IN[kind]), "w", encoding="utf-8") as fh:
        fh.write("{")
    assert post(client, "save", store, CHANGES["save"]).status_code == 200
    assert "uns/annzarro/panel_sets/sets/B" in _listing(store, kind) and "uns/annzarro/more" not in _listing(store, kind)


@pytest.mark.parametrize("follow", [False, True], ids=["off", "on"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_date_shown_is_of_the_datasets_own_file(tmp_path, kind, follow):
    client, store = _client(tmp_path, kind, follow)
    name = os.path.join(store, "zarr.json" if kind == "v3" else ".zgroup")
    os.rename(name, tmp_path / "elsewhere")
    os.utime(tmp_path / "elsewhere", (1_000_000, 1_000_000))
    os.symlink(tmp_path / "elsewhere", name)
    entry = {"path": store, "kind": "store"}
    assert (dataset_folders.store_meta(store)["modified"] == 1_000_000) is follow
    assert (dataset_folders._mtime(entry) == 1_000_000) is follow


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a folder whose names this account may not list")
@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("kind", KINDS)
def test_a_folder_that_cannot_be_listed_fails_no_save(tmp_path, kind, change):
    client, store = _client(tmp_path, kind, False)
    _group(_member(store), kind)
    os.chmod(_member(store), 0o311)
    try:
        reply = post(client, change, store, CHANGES[change])
    finally:
        os.chmod(_member(store), 0o700)
    assert reply.status_code == 200, reply.get_data(as_text=True)[:300]
