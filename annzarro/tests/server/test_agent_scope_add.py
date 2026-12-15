"""A grant gains a dataset only by the user's "Add this dataset" (M3 contract section 9)."""
import json
import os

import pytest

from annzarro.server.admin import state_dir as admin_dir
from annzarro.server.agent import grants, store
from annzarro.tests.server.agent_helpers import Page, make_world


@pytest.fixture(autouse=True)
def _fresh_limits():
    from annzarro.server.agent import limits
    limits.reset()
    yield
    limits.reset()


@pytest.fixture(params=["login", "owner"])
def world(request, tmp_path):
    app = make_world(tmp_path, auth=request.param == "login")
    return app, Page(app, "alice")


def allowed(page, datasets=("a.zarr",)):
    token, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": list(datasets), "see_view": False}).status_code == 200
    return token, gid


def add(page, gid, dataset="b.zarr", **extra):
    return page.post(f"grants/{gid}/scope", {"dataset": dataset, "add": True, **extra})


def described(app, token, name):
    from annzarro.tests.server.test_agent_mcp import call
    return call(app.test_client(), token, "describe_dataset", {"dataset": name})


def test_add_gives_the_dataset_with_images_ask_and_values_off(world):
    app, page = world
    token, gid = allowed(page)
    told, failed = described(app, token, "b.zarr")
    assert failed and told["error"] == "not_in_scope"
    reply = add(page, gid)
    assert reply.status_code == 200
    body = reply.get_json()
    assert body["datasets"] == ["a.zarr", "b.zarr"] and body["scopes"]["b.zarr"] == {"images": "ask", "values": False}
    assert body["scopes"]["a.zarr"] == {"images": "ask", "values": False}
    assert not described(app, token, "b.zarr")[1]


def test_add_under_the_images_cap_off_starts_off(tmp_path):
    app = make_world(tmp_path, agent={"connections": True, "images": "off"})
    page = Page(app)
    _, gid = allowed(page)
    assert add(page, gid).get_json()["scopes"]["b.zarr"]["images"] == "off"


def test_without_add_an_unknown_dataset_is_still_refused(world):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "b.zarr", "images": "off"})
    assert reply.status_code == 404 and reply.get_json() == {"error": "dataset_not_in_grant"}
    for body in ({"dataset": "b.zarr"}, {"dataset": "b.zarr", "add": False}):
        assert page.post(f"grants/{gid}/scope", body).status_code == 400
    assert store.read(app.config)["grants"][gid]["datasets"] == ["a.zarr"]


@pytest.mark.parametrize("extra", [{"images": "on"}, {"values": True}, {"see_view": True}])
def test_an_add_sets_nothing_else(world, extra):
    app, page = world
    _, gid = allowed(page)
    assert add(page, gid, **extra).status_code == 400
    assert store.read(app.config)["grants"][gid]["datasets"] == ["a.zarr"]


def test_add_refuses_what_the_user_cannot_open(world, tmp_path):
    app, page = world
    _, gid = allowed(page)
    for name in (7, None):                                       # not a name at all: the body is malformed
        reply = add(page, gid, name)
        assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope"), name
    for name in ("nothing.zarr", str(tmp_path), "../state", "s3://x/y.zarr", ""):
        reply = add(page, gid, name)
        assert reply.status_code in (400, 404) and reply.get_json()["error"] in ("not_found", "bad_dataset"), name
    assert store.read(app.config)["grants"][gid]["datasets"] == ["a.zarr"]


def test_a_restricted_users_ungranted_dataset_is_not_found(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=True)
    page = Page(app, "bob")
    _, gid = allowed(page)
    from annzarro.server import access
    real = access.may_read
    monkeypatch.setattr(access, "may_read", lambda user, path: real(user, path) and not str(path).endswith("b.zarr"))
    reply = add(page, gid)
    assert reply.status_code == 404 and reply.get_json() == {"error": "not_found"}


def test_add_is_for_an_allowed_grant_of_this_user(world):
    app, page = world
    _, pending = page.pair(name="pending")
    assert add(page, pending).status_code == 409
    assert add(page, "f" * 16).status_code == 404
    if app.config["auth_enabled"]:
        _, mine = allowed(page)
        assert add(Page(app, "bob"), mine).status_code == 404


def test_add_of_a_dataset_it_has_changes_nothing(world):
    app, page = world
    _, gid = allowed(page)
    page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "off"})
    body = add(page, gid, "a.zarr").get_json()
    assert body["datasets"] == ["a.zarr"] and body["scopes"]["a.zarr"]["images"] == "off"


def test_add_writes_one_activity_and_one_audit_record(world):
    app, page = world
    _, gid = allowed(page)
    add(page, gid)
    with open(os.path.join(admin_dir(app.config), "audit.jsonl")) as fh:
        got = [r for r in map(json.loads, fh) if r["action"] == "agent.scope_add"]
    assert len(got) == 1 and got[0]["target"] == gid and got[0]["detail"] == {"dataset": "b.zarr"}
    texts = [r["text"] for r in page.get("activity").get_json()["records"]]
    assert [t for t in texts if "b.zarr" in t]


def test_no_other_way_adds_a_dataset(world):
    """Allow of a pending grant, not a second Allow, and no tool."""
    app, page = world
    _, gid = allowed(page)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["b.zarr"], "see_view": False}).status_code == 409
    assert store.read(app.config)["grants"][gid]["datasets"] == ["a.zarr"]


@pytest.mark.parametrize("flag", [None, "no", "true", 0, 1, False, []])
def test_only_add_true_adds_a_dataset_and_no_other_value_is_read_as_anything(world, flag):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "b.zarr", "add": flag})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope")
    assert store.read(app.config)["grants"][gid]["datasets"] == ["a.zarr"]


def test_an_add_that_names_no_dataset_is_refused(world):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"add": True})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope")
