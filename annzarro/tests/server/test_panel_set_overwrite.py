"""A save replaces a stored panel set only when the request says so, for the very state of the set that it was asked about."""
import errno
import io
import json
import multiprocessing
import os

import pytest

from annzarro.server import panel_sets
from annzarro.tests.server.test_access_panelsets import client, save, world  # noqa: F401  (world is a fixture)


def _stored(c, name):
    return c.get(f"/api/v1/sessions/load?name={name}").get_json()


def test_a_name_that_is_taken_is_refused_and_the_set_stays(world):  # noqa: F811
    carol = client(world, "carol")
    assert save(carol, "mine", "in.zarr", description="first").status_code == 200
    for asked in ({}, {"overwrite": False}, {"overwrite": "true"}, {"overwrite": 1}, {"overwrite": ""}, {"overwrite": ["x"]}):
        reply = save(carol, "mine", "in.zarr", description="second", **asked)
        said = reply.get_json()
        assert (reply.status_code, said["reason"], said["taken"]["name"], said["taken"]["owner"]) == (409, "exists", "mine", "carol"), (asked, said)
        assert "'mine' already exists and was not replaced" in said["error"] and '"overwrite"' in said["error"]
        assert _stored(carol, "mine")["description"] == "first", asked


def test_the_version_that_was_named_replaces_that_very_set_only(world):  # noqa: F811
    carol = client(world, "carol")
    save(carol, "mine", "in.zarr", description="first")
    asked_about = save(carol, "mine", "in.zarr").get_json()["taken"]["version"]
    # another window replaces it between the question and the answer
    assert save(carol, "mine", "in.zarr", description="from another window", overwrite=asked_about).status_code == 200
    late = save(carol, "mine", "in.zarr", description="late", overwrite=asked_about)
    assert late.status_code == 409 and late.get_json()["taken"]["version"] != asked_about
    assert _stored(carol, "mine")["description"] == "from another window"
    assert save(carol, "mine", "in.zarr", description="late", overwrite=late.get_json()["taken"]["version"]).status_code == 200
    kept = _stored(carol, "mine")
    assert kept["description"] == "late" and "overwrite" not in kept
    assert save(carol, "mine", "in.zarr", description="by a script", overwrite=True).status_code == 200


def test_the_name_that_counts_is_the_one_the_server_stores_under(world):  # noqa: F811
    carol = client(world, "carol")
    save(carol, "a_b", "in.zarr", description="first")
    reply = save(carol, "a\\b", "in.zarr")
    assert (reply.status_code, reply.get_json()["taken"]["name"]) == (409, "a_b")
    assert _stored(carol, "a_b")["description"] == "first"


def test_an_administrator_is_told_whose_set_it_is(world):  # noqa: F811
    save(client(world, "carol"), "hers", "in.zarr", description="first")
    alice = client(world, "alice")
    taken = save(alice, "hers", "in.zarr").get_json()["taken"]
    assert taken["owner"] == "carol"
    assert save(alice, "hers", "in.zarr", description="second", overwrite=taken["version"]).status_code == 200
    assert _stored(alice, "hers")["owner"] == "carol"


def test_who_may_not_replace_it_hears_that_and_no_version(world):  # noqa: F811
    save(client(world, "alice"), "hers", "out.zarr")
    save(client(world, "alice"), "seen", "in.zarr")
    for name, who, status, reason in (("hers", "carol", 403, "not_owner"), ("hers", "bob", 409, "name_taken"), ("seen", "bob", 403, "not_owner")):
        reply = save(client(world, who), name, "in.zarr", overwrite=True)
        assert (reply.status_code, reply.get_json()["reason"], "taken" in reply.get_json()) == (status, reason, False), (name, who)


def test_a_file_that_holds_no_panel_set_is_not_replaced_unasked_either(world):  # noqa: F811
    alice = client(world, "alice")
    save(alice, "broken", "in.zarr")
    path = os.path.join(panel_sets.directory(world.config), "broken.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write("{")
    taken = save(alice, "broken", "in.zarr").get_json()["taken"]
    with open(path, encoding="utf-8") as f:
        assert f.read() == "{"
    assert save(alice, "broken", "in.zarr", overwrite=taken["version"]).status_code == 200
    with open(path, encoding="utf-8") as f:
        assert json.load(f)["name"] == "broken"


@pytest.mark.parametrize("error", [errno.EIO, errno.ESTALE, errno.EACCES])
def test_a_disk_that_does_not_say_whether_the_name_is_free_gets_nothing_written(world, monkeypatch, error):  # noqa: F811
    carol = client(world, "carol")
    save(carol, "mine", "in.zarr", description="first")
    save(carol, "other", "in.zarr", description="second")
    mine = os.path.join(panel_sets.directory(world.config), "mine.json")
    held = json.dumps({"name": "mine", "dataset": "in.zarr", "description": "third"}).encode()
    ways = {"save": lambda: save(carol, "mine", "in.zarr", description="third"),
            "import": lambda: carol.post("/api/v1/sessions/import", data={"file": (io.BytesIO(held), "set.json")}),
            "rename": lambda: carol.post("/api/v1/sessions/rename", json={"old_name": "other", "new_name": "mine"}),
            "duplicate": lambda: carol.post("/api/v1/sessions/duplicate", json={"source_name": "other", "new_name": "mine"})}
    for way, ask in ways.items():
        failed = []
        with monkeypatch.context() as disk:
            for function in ("stat", "lstat"):
                def fails(path, *rest, _real=getattr(os, function), **named):
                    if path == mine:
                        failed.append(path)
                        raise OSError(error, os.strerror(error), path)
                    return _real(path, *rest, **named)
                disk.setattr(os, function, fails)
            reply = ask()
        assert failed and (reply.status_code, reply.get_json()["reason"]) == (503, "unsure"), (way, reply.get_json())
        assert "nothing was saved" in reply.get_json()["error"]
        assert (_stored(carol, "mine")["description"], _stored(carol, "other")["description"]) == ("first", "second"), way


def _save_all_at_once(config, names, words, start, results):
    """One server process: saves each name as soon as all processes are there."""
    from annzarro.server.core import create_app
    from annzarro.tests.conftest import _BrowsesLikeAPage      # its fixture does not reach another process
    app = create_app(config)
    app.test_client_class = _BrowsesLikeAPage
    c = client(app, "carol")
    for name in names:
        start.wait(60)
        results.put((name, save(c, name, "in.zarr", description=words).status_code, words))


def test_of_processes_that_save_one_new_name_at_once_one_creates_it(world, tmp_path):  # noqa: F811
    config = {"TESTING": True, "host": "127.0.0.1", "data_dir": world.data, "log_file": str(tmp_path / "t.log"),
              "auth_enabled": True, "user_file": str(tmp_path / "users.json"), "secret_key": "test-only-secret"}
    names, n = [f"new{i}" for i in range(20)], 4
    ctx = multiprocessing.get_context("spawn")
    start, results = ctx.Barrier(n), ctx.Queue()
    procs = [ctx.Process(target=_save_all_at_once, args=(config, names, f"process {i}", start, results)) for i in range(n)]
    for proc in procs:
        proc.start()
    said = [results.get(timeout=90) for _ in range(n * len(names))]
    for proc in procs:
        proc.join(30)
    carol = client(world, "carol")
    for name in names:
        assert sorted(code for one, code, _ in said if one == name) == [200] + [409] * (n - 1), name
        assert _stored(carol, name)["description"] == next(words for one, code, words in said if (one, code) == (name, 200))


def test_one_file_under_two_names_is_asked_about_by_the_name_it_was_stored_under(world):  # noqa: F811
    """A Mac's or a Windows disk opens mine.json as MINE.json; here a second name of the same file stands for it."""
    carol = client(world, "carol")
    save(carol, "mine", "in.zarr", description="first")
    folder = panel_sets.directory(world.config)
    os.link(os.path.join(folder, "mine.json"), os.path.join(folder, "MINE.json"))
    reply = save(carol, "MINE", "in.zarr")
    assert (reply.status_code, reply.get_json()["taken"]["name"]) == (409, "mine")
    assert _stored(carol, "mine")["description"] == "first"


WRONG = [5, 1.5, True, None, ["x"], {"a": 1}]


def test_the_list_opens_whatever_the_stored_sets_hold(world):  # noqa: F811
    alice, carol = client(world, "alice"), client(world, "carol")
    save(carol, "good", "in.zarr", timestamp="2026-01-02T03:04:05")
    folder = panel_sets.directory(world.config)
    fields = ("name", "timestamp", "dataset", "datasetName", "owner", "created_at", "modified_at", "texts_by", "view", "panelConfigs", "styleOnly")
    for field in fields:
        for n, value in enumerate(WRONG):
            with open(os.path.join(folder, f"odd_{field}_{n}.json"), "w", encoding="utf-8") as f:
                json.dump({"name": f"odd_{field}_{n}", "dataset": "in.zarr", "timestamp": "2026-01-01T00:00:00", field: value}, f)
    with open(os.path.join(folder, "broken.json"), "w", encoding="utf-8") as f:
        f.write("{")
    for who in ("alice", "bob", "carol"):
        reply = client(world, who).get("/api/v1/sessions/list")
        assert reply.status_code == 200 and "good" in {s["name"] for s in reply.get_json()}, who
    listed = alice.get("/api/v1/sessions/list").get_json()
    assert {s["name"] for s in listed} == {"good"} | {f"odd_{field}_{n}" for field in fields for n in range(len(WRONG))}
    assert all(isinstance(s[field], str) for s in listed for field in ("name", "timestamp", "dataset", "datasetName"))


def test_a_save_and_an_import_refuse_what_the_list_could_not_show(world):  # noqa: F811
    carol = client(world, "carol")
    for field in ("timestamp", "dataset", "datasetName"):
        for value in WRONG:
            sent = {"name": "sent", "dataset": "in.zarr", field: value}
            held = {"file": (io.BytesIO(json.dumps({**sent, "name": "brought"}).encode()), "set.json")}
            for reply in (carol.post("/api/v1/sessions/save", json={**sent, "overwrite": True}),
                          carol.post("/api/v1/sessions/import", data={**held, "overwrite": "true"})):
                if value is None:
                    assert reply.status_code == 200, (field, reply.get_json())
                else:
                    assert reply.status_code == 400 and f"{field} must be text" in reply.get_json()["error"], (field, value)
    assert _stored(carol, "sent")["timestamp"].startswith("20") and _stored(carol, "brought")["timestamp"].startswith("20")
