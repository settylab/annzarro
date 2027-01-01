"""
A panel set a restricted user wrote comes back as they wrote it; the texts of others are cut, whoever the set belongs to
(server/path_display.py, ``set_shown``; the note ``texts_by`` of server/permissions.py).
"""
import json
import os
import time

import pytest

from annzarro.server import access, permissions
from annzarro.tests.server.test_no_server_paths import hosted, leaks, login  # noqa: F401  (hosted is a fixture)
from annzarro.tests.server.test_restricted_own_texts import S, clear, folders, same_but_for, upload


def document(name, path):
    return {"name": name, "dataset": "in.zarr", "datasetName": f"see {path}", "timestamp": path, path: "a key",
            "panels": [{"title": path, "json": json.dumps({"a": path})}], "ü": f"ü {path}"}


def saved(client, path, name="mine", **more):
    assert client.post(S + "save", json={**document(name, path), **more}).status_code == 200


def after_save(*steps):
    def run(client, path):
        saved(client, path)
        for step in steps:
            reply = step(client)
        return reply
    return run


def get(route, **query):
    return lambda client: client.get(S + route, query_string=query)


def post(route, **body):
    return lambda client: client.post(S + route, json=body)


#: the reply to a request that holds the set, or to the last of some steps after it is saved
ASKED = {
    "import": lambda c, p: upload(c, document("mine", p)),
    "load": after_save(get("load", name="mine")),
    "export": after_save(get("export", name="mine")),
    "list": after_save(get("list")),
    "duplicate": after_save(post("duplicate", source_name="mine", new_name="copy")),
    "load the copy": after_save(post("duplicate", source_name="mine", new_name="copy"), get("load", name="copy")),
    "rename": after_save(post("rename", old_name="mine", new_name="other")),
    "load the renamed": after_save(post("rename", old_name="mine", new_name="other"), get("load", name="other")),
}


@pytest.mark.parametrize("asked", ASKED)
def test_a_text_of_the_readers_own_set_comes_back_alike_whatever_folder_it_names(hosted, asked):  # noqa: F811
    bob = login(hosted, "bob")
    for own, other in folders(hosted):
        replies = []
        for path in (own, other):
            clear(hosted)
            replies.append(same_but_for(path, ASKED[asked](bob, path)))
        assert replies[0] == replies[1]
        assert replies[0][0] == 200, replies[0]


def written(doc):
    """What the requester wrote of a set: without the server's own fields."""
    return {k: v for k, v in doc.items() if k not in permissions.SERVER_FIELDS}


def test_an_own_set_is_given_back_as_it_was_written_through_every_copy(hosted):  # noqa: F811
    bob, path = login(hosted, "bob"), hosted.data + "/q"
    sent = document("mine", path)
    assert bob.post(S + "save", json=sent).status_code == 200
    loaded = bob.get(S + "load", query_string={"name": "mine"})
    assert written(loaded.get_json()) == sent
    exported = bob.get(S + "export", query_string={"name": "mine"})
    assert written(json.loads(exported.data)) == sent and exported.get_data(as_text=True).startswith('{\n  "')
    again = upload(bob, json.loads(exported.data), overwrite="true")
    assert again.status_code == 200 and written(again.get_json()["session"]) == sent
    assert bob.post(S + "rename", json={"old_name": "mine", "new_name": "other"}).status_code == 200
    copy = bob.post(S + "duplicate", json={"source_name": "other", "new_name": "copy"}).get_json()["session"]
    assert {**written(copy), "name": "mine", "timestamp": path} == sent       # a copy has a time of its own
    item = next(s for s in bob.get(S + "list").get_json() if s["name"] == "other")
    assert (item["datasetName"], item["timestamp"]) == (sent["datasetName"], path)


# ---- the texts of others, and the server's own ---------------------------------------------------------------

def replies_about(client, name):
    copy = client.post(S + "duplicate", json={"source_name": name, "new_name": f"{name} copy"})
    assert copy.status_code == 200
    out = [copy, client.get(S + "list")]
    for one in (name, f"{name} copy"):
        out += [client.get(S + "load", query_string={"name": one}), client.get(S + "export", query_string={"name": one})]
    out.append(client.post(S + "rename", json={"old_name": f"{name} copy", "new_name": f"{name} moved"}))
    out.append(client.get(S + "load", query_string={"name": f"{name} moved"}))
    assert {reply.status_code for reply in out} == {200}
    return out


def none_names_a_folder(app, replies):
    found = [line for number, reply in enumerate(replies) for line in leaks(app, str(number), reply)]
    assert not found, "\n".join(found)


def others_text(app, name):
    data = app.data
    return {**document(name, data + "/q"), "dataset": data + "/in.zarr", "owner": "bob", "texts_by": "bob", "modified_by": "bob"}


def test_a_text_of_another_user_is_cut_whatever_the_set_says_of_itself(hosted):  # noqa: F811
    carol, bob = login(hosted, "carol"), login(hosted, "bob")
    assert carol.post(S + "save", json=others_text(hosted, "saved")).status_code == 200
    assert upload(carol, others_text(hosted, "uploaded")).status_code == 200
    for name in ("saved", "uploaded"):
        none_names_a_folder(hosted, replies_about(bob, name))


def test_a_text_of_another_user_is_cut_where_the_reader_wrote_the_same_one(hosted):  # noqa: F811
    carol, bob, text = login(hosted, "carol"), login(hosted, "bob"), hosted.data + "/q"
    assert carol.post(S + "save", json=document("hers", text)).status_code == 200
    saved(bob, text, "mine")
    listed = {s["name"]: s["datasetName"] for s in bob.get(S + "list").get_json()}
    assert listed == {"hers": "see q", "mine": f"see {text}"}
    # also in the reply to a request that holds it
    reply = bob.post(S + "duplicate", json={"source_name": "hers", "new_name": text}).get_json()
    assert text in reply["message"] and text not in json.dumps(reply["session"])


def test_a_set_an_administrator_wrote_over_is_cut_and_a_renamed_one_is_not(hosted):  # noqa: F811
    alice, bob, text = login(hosted, "alice"), login(hosted, "bob"), hosted.data + "/q"
    for name in ("edited", "renamed"):
        saved(bob, text, name)
    doc = alice.get(S + "load", query_string={"name": "edited"}).get_json()
    assert alice.post(S + "save", json={**doc, "note": text, "overwrite": True}).status_code == 200
    assert alice.post(S + "rename", json={"old_name": "renamed", "new_name": "new name"}).status_code == 200
    got = bob.get(S + "load", query_string={"name": "edited"}).get_json()
    assert got["owner"] == "bob" and got["note"] == "q" and got["panels"][0]["title"] == "q"
    none_names_a_folder(hosted, replies_about(bob, "edited")[2:])
    assert bob.get(S + "load", query_string={"name": "new name"}).get_json()["panels"][0]["title"] == text


def test_a_set_handed_to_another_user_is_cut_for_them(hosted):  # noqa: F811
    alice, bob, carol = login(hosted, "alice"), login(hosted, "bob"), login(hosted, "carol")
    assert carol.post(S + "save", json=others_text(hosted, "hers")).status_code == 200
    assert alice.post(S + "owner", json={"name": "hers", "owner": "bob"}).status_code == 200
    none_names_a_folder(hosted, replies_about(bob, "hers"))
    # and a set of his own stays his text with the new owner's name on it
    saved(bob, hosted.data + "/q")
    assert alice.post(S + "owner", json={"name": "mine", "owner": "carol"}).status_code == 200
    assert bob.get(S + "load", query_string={"name": "mine"}).get_json()["panels"][0]["title"] == hosted.data + "/q"


def test_a_set_from_before_stays_cut_until_it_is_saved_again(hosted):  # noqa: F811
    bob, text = login(hosted, "bob"), hosted.data + "/q"
    folder = clear(hosted)
    with open(os.path.join(folder, "old.json"), "w") as f:
        json.dump({**document("old", text), "owner": "bob"}, f)
    none_names_a_folder(hosted, replies_about(bob, "old"))
    saved(bob, text, "old", overwrite=True)
    assert bob.get(S + "load", query_string={"name": "old"}).get_json()["panels"][0]["title"] == text


def as_before(monkeypatch, write):
    """``write()`` as a version that does not know ``texts_by`` does it: the field stays as it came, and is not renewed."""
    stamp = permissions.stamp_session
    with monkeypatch.context() as older:
        older.setattr(permissions, "SERVER_FIELDS", tuple(f for f in permissions.SERVER_FIELDS if f != "texts_by"))
        older.setattr(permissions, "stamp_session", lambda session_data, existing=None, texts_by=None: stamp(session_data, existing))
        reply = write()
    assert reply.status_code == 200
    return reply


@pytest.mark.parametrize("how", ["save", "import", "in place"])
def test_a_set_changed_by_a_version_that_knows_no_writer_is_cut(hosted, monkeypatch, how):  # noqa: F811
    alice, bob = login(hosted, "alice"), login(hosted, "bob")
    folder = clear(hosted)
    saved(bob, "plain words")
    exported = json.loads(alice.get(S + "export", query_string={"name": "mine"}).data)
    note = exported["texts_by"]
    changed = {**exported, "note": f"kept in {hosted.data}/q"}
    if how == "in place":           # an edit of the file: not even its times move
        with open(os.path.join(folder, "mine.json"), "w") as f:
            json.dump(changed, f)
    else:
        as_before(monkeypatch, lambda: alice.post(S + "save", json={**changed, "overwrite": True}) if how == "save" else upload(alice, changed, overwrite="true"))
    with open(os.path.join(folder, "mine.json")) as f:
        stored = json.load(f)
    assert stored["texts_by"] == note and hosted.data in stored["note"]       # the note is still there, and no longer counts
    assert bob.get(S + "load", query_string={"name": "mine"}).get_json()["note"] == "kept in q"
    none_names_a_folder(hosted, replies_about(bob, "mine"))


@pytest.mark.parametrize("field", ["dataset", "timestamp", "datasetName"])
def test_the_list_cuts_a_field_that_another_changed_in_the_file(hosted, field):  # noqa: F811
    bob, folder = login(hosted, "bob"), clear(hosted)
    saved(bob, hosted.data + "/q")
    assert hosted.data in bob.get(S + "list").get_json()[0]["datasetName"]
    with open(os.path.join(folder, "mine.json")) as f:
        stored = json.load(f)
    with open(os.path.join(folder, "mine.json"), "w") as f:
        json.dump({**stored, field: f"{hosted.data}/another"}, f)
    none_names_a_folder(hosted, [bob.get(S + "list")])


def test_a_note_that_is_no_note_counts_for_nothing(hosted):  # noqa: F811
    bob, folder = login(hosted, "bob"), clear(hosted)
    saved(bob, "plain words")
    with open(os.path.join(folder, "mine.json")) as f:
        stored = json.load(f)
    for note in ("bob", ["bob"], ["bob", None], ["bob", ""], ["bob", stored["modified_at"]], {"bob": 1}, [["bob"], stored["texts_by"][1]], None, 7):
        with open(os.path.join(folder, "mine.json"), "w") as f:
            json.dump({**stored, "note": hosted.data + "/q", "texts_by": note}, f)
        assert bob.get(S + "load", query_string={"name": "mine"}).get_json()["note"] == "q", note


@pytest.mark.parametrize("who", ["bob", "alice"])
def test_a_rename_keeps_the_texts_whoever_does_it_and_however_often(hosted, who):  # noqa: F811
    bob, path = login(hosted, "bob"), hosted.data + "/q"
    saved(bob, path)
    renames = login(hosted, who)
    for old, new in (("mine", "two"), ("two", "two"), ("two", "three")):
        assert renames.post(S + "rename", json={"old_name": old, "new_name": new}).status_code == 200
    assert written(bob.get(S + "load", query_string={"name": "three"}).get_json()) == document("three", path)


def test_a_set_keeps_its_texts_whatever_they_hold_and_where_the_file_is_put(hosted):  # noqa: F811
    bob, folder, path = login(hosted, "bob"), clear(hosted), hosted.data + "/q"
    sent = {"name": "mine", "dataset": "in.zarr", "b": path, "a": [1.0, 1e300, -0.0, 12345678901234567890, 0.1, None, True, "\ud800 \u2028 ü"], "é": {"z": {}, "y": []}}
    assert upload(bob, sent).status_code == 200              # without a time of its own: the server gives it one
    got = bob.get(S + "load", query_string={"name": "mine"}).get_json()
    assert got["b"] == path and got["a"] == sent["a"]
    # the same texts in a file written anew, without its line breaks
    with open(os.path.join(folder, "mine.json")) as f:
        stored = json.load(f)
    with open(os.path.join(folder, "restored.json"), "w") as f:
        json.dump(stored, f)
    assert bob.get(S + "load", query_string={"name": "restored"}).get_json()["b"] == path


def test_a_set_written_before_the_user_was_restricted_is_cut(hosted):  # noqa: F811
    bob, text = login(hosted, "bob"), hosted.data + "/q"
    access.set_restricted(hosted.config, "bob", False)
    assert bob.post(S + "save", json=others_text(hosted, "before")).status_code == 200
    access.set_restricted(hosted.config, "bob", True)
    none_names_a_folder(hosted, replies_about(bob, "before"))
    # nor does a time the server took over from it come back as a text of his
    with open(os.path.join(clear(hosted), "mine.json"), "w") as f:
        json.dump({"name": "mine", "dataset": "in.zarr", "owner": "bob", "timestamp": text}, f)
    saved(bob, "plain", overwrite=True)
    assert bob.get(S + "load", query_string={"name": "mine"}).get_json()["created_at"] == "q"


def test_an_unrestricted_user_gets_every_text_as_it_is_stored(hosted):  # noqa: F811
    carol, bob, text = login(hosted, "carol"), login(hosted, "bob"), hosted.data + "/q"
    saved(bob, text)
    assert written(carol.get(S + "load", query_string={"name": "mine"}).get_json()) == document("mine", text)


def test_a_set_of_one_megabyte_is_given_back_quickly(hosted):  # noqa: F811
    bob = login(hosted, "bob")
    title = f"see {hosted.data}/q and \"more\""
    doc = {"name": "large", "dataset": "in.zarr", "panels": [{"title": title, "n": n} for n in range(2 ** 20 // (len(title) + 25))]}
    assert bob.post(S + "save", json=doc).status_code == 200
    start = time.process_time()
    got = bob.get(S + "load", query_string={"name": "large"}).get_json()
    assert got["panels"] == doc["panels"]
    assert time.process_time() - start < 5      # chosen: far above what it takes, far below what a pass for each mark would
