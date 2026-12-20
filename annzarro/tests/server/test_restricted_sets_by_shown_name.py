"""A restricted user keeps panel sets on every dataset they are shown, and every reader opens the same dataset by it."""
import json
import os

import pytest

from annzarro.server import access
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_no_server_paths import PASSWORD, hosted, login  # noqa: F401
from annzarro.tests.server.test_restricted_names_shown import API, document
from annzarro.tests.server.test_restricted_own_texts import S, clear, upload


@pytest.fixture
def granted(hosted, tmp_path):  # noqa: F811
    """bob is granted a folder two levels down in the data directory, and a dataset in another data directory."""
    make_rich_store(os.path.join(hosted.data, "team", "pub", "d.zarr"))
    make_rich_store(tmp_path / "second" / "x.zarr")
    hosted.config["allowed_dirs"] = [str(tmp_path / "second")]
    access.add_grant(hosted.config, "bob", "dir", os.path.join(hosted.data, "team", "pub"), actor="alice")
    access.add_grant(hosted.config, "bob", "store", str(tmp_path / "second" / "x.zarr"), actor="alice")
    hosted.folder = clear(hosted)
    return hosted


#: The name bob is shown, and the one the set lists after he saved it: from the data directory down, where it lies there.
LISTED = {"in.zarr": "in.zarr", "pub/d.zarr": "team/pub/d.zarr", "x.zarr": "x.zarr"}


@pytest.mark.parametrize("name", sorted(LISTED))
def test_a_set_is_saved_renamed_and_copied_with_the_name_its_dataset_is_shown_by(granted, name):
    bob = login(granted, "bob")
    assert bob.get(API + "data/info", query_string={"dataset_path": name}).status_code == 200
    sent = document(dataset=name, view={"store": {"path": name}}, panels=[{"dataset_path": name}])
    assert bob.post(S + "save", json=sent).status_code == 200
    assert bob.post(S + "rename", json={"old_name": "mine", "new_name": "two"}).status_code == 200
    assert bob.post(S + "duplicate", json={"source_name": "two", "new_name": "three"}).status_code == 200
    assert upload(bob, document(name="four", dataset=name)).status_code == 200
    listed = {one["name"]: (one["dataset"], one["dataset_available"]) for one in bob.get(S + "list").get_json()}
    assert listed == dict.fromkeys(("two", "three", "four"), (LISTED[name], True))
    assert not any(needle in bob.get(S + "load", query_string={"name": "four"}).get_data(as_text=True) for needle in granted.needles)
    assert bob.get(API + "data/info", query_string={"dataset_path": LISTED[name]}).status_code == 200


@pytest.mark.parametrize("name", ["pub/nope.zarr", "other/d.zarr", "out.zarr", "pub2/d.zarr", "team/in.zarr"])
def test_a_set_on_anything_else_is_refused_as_before(granted, name):
    reply = login(granted, "bob").post(S + "save", json=document(dataset=name))
    assert reply.status_code == (200 if name == "pub/nope.zarr" else 404)      # what may come to a granted folder is theirs


def test_the_set_keeps_each_dataset_by_its_path_below_the_data_directory(granted):
    sent = document(dataset="pub/d.zarr", view={"store": {"path": "pub/d.zarr"}},
                    panels=[{"dataset_path": "x.zarr"}, {"datasetPath": "in.zarr"}, {"dataset_path": "pub/nope.zarr"}])
    bob = login(granted, "bob")
    assert bob.post(S + "save", json=sent).status_code == 200
    assert upload(bob, document(name="two", dataset="pub/d.zarr", panels=[{"dataset_path": "x.zarr"}])).status_code == 200
    with open(os.path.join(granted.folder, "mine.json")) as f:
        kept = json.load(f)
    with open(os.path.join(granted.folder, "two.json")) as f:
        imported = json.load(f)
    x = "x.zarr"        # outside the data directory: as sent, for they are shown it as they wrote it
    assert (kept["dataset"], kept["view"]["store"]["path"], kept["panels"]) == (
        "team/pub/d.zarr", "team/pub/d.zarr",
        [{"dataset_path": x}, {"datasetPath": "in.zarr"}, {"dataset_path": "team/pub/nope.zarr"}])
    assert (imported["dataset"], imported["panels"]) == ("team/pub/d.zarr", [{"dataset_path": x}])


@pytest.mark.parametrize("twin", [False, True])
def test_a_set_saved_by_a_restricted_user_opens_the_same_dataset_for_every_reader(hosted, twin):  # noqa: F811
    """carol is shown team/pub as pub; dave reads the whole data directory; bob is granted a folder that is also called pub."""
    for folder in ("team/pub",) + (("pub",) if twin else ()):
        make_rich_store(os.path.join(hosted.data, folder, "d.zarr"))
    hosted.auth_manager.add_user("dave", PASSWORD)
    access.add_grant(hosted.config, "carol", "dir", os.path.join(hosted.data, "team", "pub"), actor="alice")
    access.set_restricted(hosted.config, "carol", True)
    if twin:
        access.add_grant(hosted.config, "bob", "dir", os.path.join(hosted.data, "pub"), actor="alice")
    clear(hosted)
    carol, dave, bob = (login(hosted, who) for who in ("carol", "dave", "bob"))
    assert carol.post(S + "save", json={"name": "hers", "dataset": "pub/d.zarr", "panels": []}).status_code == 200
    for reader in (carol, dave):
        shown = reader.get(S + "load", query_string={"name": "hers"}).get_json()["dataset"]
        assert reader.get(API + "data/info", query_string={"dataset_path": shown}).status_code == 200
    assert bob.get(S + "load", query_string={"name": "hers"}).status_code == 404      # not his dataset, whatever its name
