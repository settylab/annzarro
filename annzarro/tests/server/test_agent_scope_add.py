"""A grant gains a dataset only by the user's "Add this dataset" (M3 contract section 9)."""
import json
import os

import pytest

from annzarro.server.admin import state_dir as admin_dir
from annzarro.server.agent import grants, store
from annzarro.tests.server.agent_helpers import Page, kept, make_world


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
    assert body["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr")] and body["scopes"][kept(page, "b.zarr")] == {"images": "ask", "values": False}
    assert body["scopes"][kept(page, "a.zarr")] == {"images": "ask", "values": False}
    assert not described(app, token, "b.zarr")[1]


def test_add_under_the_images_cap_off_starts_off(tmp_path):
    app = make_world(tmp_path, agent={"connections": True, "images": "off"})
    page = Page(app)
    _, gid = allowed(page)
    assert add(page, gid).get_json()["scopes"][kept(page, "b.zarr")]["images"] == "off"


def test_without_add_an_unknown_dataset_is_still_refused(world):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "b.zarr", "images": "off"})
    assert reply.status_code == 404 and reply.get_json() == {"error": "dataset_not_in_grant"}
    for body in ({"dataset": "b.zarr"}, {"dataset": "b.zarr", "add": False}):
        assert page.post(f"grants/{gid}/scope", body).status_code == 400
    assert store.read(app.config)["grants"][gid]["datasets"] == [kept(page, "a.zarr")]


@pytest.mark.parametrize("extra", [{"images": "on"}, {"values": True}, {"see_view": True}])
def test_an_add_sets_nothing_else(world, extra):
    app, page = world
    _, gid = allowed(page)
    assert add(page, gid, **extra).status_code == 400
    assert store.read(app.config)["grants"][gid]["datasets"] == [kept(page, "a.zarr")]


def test_add_refuses_what_the_user_cannot_open(world, tmp_path):
    app, page = world
    _, gid = allowed(page)
    for name in (7, None):                                       # not a name at all: the body is malformed
        reply = add(page, gid, name)
        assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope"), name
    for name in ("nothing.zarr", str(tmp_path), "../state", "s3://x/y.zarr", ""):
        reply = add(page, gid, name)
        assert reply.status_code in (400, 404) and reply.get_json()["error"] in ("not_found", "bad_dataset"), name
    assert store.read(app.config)["grants"][gid]["datasets"] == [kept(page, "a.zarr")]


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
    assert body["datasets"] == [kept(page, "a.zarr")] and body["scopes"][kept(page, "a.zarr")]["images"] == "off"


def test_add_writes_one_activity_and_one_audit_record(world):
    app, page = world
    _, gid = allowed(page)
    add(page, gid)
    with open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8") as fh:
        got = [r for r in map(json.loads, fh) if r["action"] == "agent.scope_add"]
    assert len(got) == 1 and got[0]["target"] == gid and got[0]["detail"] == {"dataset": kept(page, "b.zarr")}
    [line] = [r for r in page.get("activity").get_json()["records"] if r.get("dataset") == kept(page, "b.zarr")]
    assert line["text"].endswith(f'let "Test agent" work with {line["dataset_text"]}.'), "the page puts the name in the place of the path"


def test_no_other_way_adds_a_dataset(world):
    """Allow of a pending grant, not a second Allow, and no tool."""
    app, page = world
    _, gid = allowed(page)
    assert page.post(f"grants/{gid}/allow", {"datasets": ["b.zarr"], "see_view": False}).status_code == 409
    assert store.read(app.config)["grants"][gid]["datasets"] == [kept(page, "a.zarr")]


@pytest.mark.parametrize("flag", [None, "no", "true", 0, 1, False, []])
def test_only_add_true_adds_a_dataset_and_no_other_value_is_read_as_anything(world, flag):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"dataset": "b.zarr", "add": flag})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope")
    assert store.read(app.config)["grants"][gid]["datasets"] == [kept(page, "a.zarr")]


def test_an_add_that_names_no_dataset_is_refused(world):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {"add": True})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope")


# ---- several at once ("Choose datasets..."): one change, all or nothing --------------------------------------------------------

def add_all(page, gid, *names, **extra):
    return page.post(f"grants/{gid}/scope", {"datasets": list(names), "add": True, **extra})


@pytest.fixture
def more(world, tmp_path):
    from annzarro.tests.server.rich_store import make_rich_store
    for name in ("c.zarr", "d.zarr"):
        make_rich_store(tmp_path / "data" / name, zarr2=True)
    return world


def held(app, gid):
    return store.read(app.config)["grants"][gid]


def test_a_list_is_added_in_one_change_at_what_one_dataset_starts_with(more):
    app, page = more
    token, gid = allowed(page)
    reply = add_all(page, gid, "b.zarr", "c.zarr", "d.zarr")
    assert reply.status_code == 200
    body = reply.get_json()
    assert body["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr"), kept(page, "c.zarr"), kept(page, "d.zarr")]
    assert all(body["scopes"][name] == {"images": "ask", "values": False} for name in body["datasets"])
    assert not described(app, token, "d.zarr")[1]
    with open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8") as fh:
        got = [r for r in map(json.loads, fh) if r["action"] == "agent.scope_add"]
    assert [r["detail"] for r in got] == [{"datasets": [kept(page, "b.zarr"), kept(page, "c.zarr"), kept(page, "d.zarr")]}]
    texts = [r["text"] for r in page.get("activity").get_json()["records"]]        # without sign-in: 'You (page 59a5) let ...'
    assert sum(t.startswith("You") and t.endswith('let "Test agent" work with 3 more datasets.') for t in texts) == 1


def test_one_that_cannot_be_opened_is_named_and_none_is_added(more, tmp_path):
    app, page = more
    _, gid = allowed(page)
    (tmp_path / "elsewhere.zarr").mkdir()
    outside = str(tmp_path / "elsewhere.zarr")
    reply = add_all(page, gid, "b.zarr", "nothing.zarr", "c.zarr", outside, "s3://x/y.zarr")
    assert reply.status_code == 404
    assert reply.get_json() == {"error": "not_found", "refused": ["nothing.zarr", outside, "s3://x/y.zarr"]}, "one word for all of them, whatever the reason"
    assert held(app, gid)["datasets"] == [kept(page, "a.zarr")]
    assert add_all(page, gid, "b.zarr", "c.zarr").status_code == 200


def test_a_dataset_the_account_lost_since_the_tick_gets_the_words_of_one_that_never_was(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=True)
    page = Page(app, "bob")
    _, gid = allowed(page)
    from annzarro.server import access
    real = access.may_read
    monkeypatch.setattr(access, "may_read", lambda user, path: real(user, path) and not str(path).endswith("b.zarr"))
    lost, never = add_all(page, gid, "b.zarr"), add_all(page, gid, "never.zarr")
    assert (lost.status_code, lost.get_json()) == (404, {"error": "not_found", "refused": ["b.zarr"]})
    assert (never.status_code, never.get_json()) == (404, {"error": "not_found", "refused": ["never.zarr"]})


def test_a_second_press_of_the_same_choice_changes_nothing_more(more):
    app, page = more
    _, gid = allowed(page)
    seen = page.seen(f"grants/{gid}/scope")
    assert add_all(page, gid, "b.zarr", "c.zarr", version=seen).status_code == 200
    after = held(app, gid)
    assert add_all(page, gid, "b.zarr", "c.zarr", version=seen).status_code == 200
    assert held(app, gid)["datasets"] == after["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr"), kept(page, "c.zarr")]
    with open(os.path.join(admin_dir(app.config), "audit.jsonl"), encoding="utf-8") as fh:
        assert sum(json.loads(line)["action"] == "agent.scope_add" for line in fh) == 1


def test_a_list_chosen_on_an_older_state_is_refused_whole(more):
    app, page = more
    _, gid = allowed(page)
    seen = page.seen(f"grants/{gid}/scope")
    assert add(page, gid, "b.zarr").status_code == 200
    reply = add_all(page, gid, "c.zarr", "d.zarr", version=seen)
    assert reply.status_code == 409 and reply.get_json()["error"] == grants.MOVED
    assert held(app, gid)["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr")]


def test_the_limit_counts_what_the_agent_has_and_two_pages_cannot_pass_it_together(more, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from annzarro.server.agent import page_routes
    monkeypatch.setattr(page_routes, "MAX_DATASETS", 3)
    app, page = more
    _, gid = allowed(page)
    reply = add_all(page, gid, "b.zarr", "c.zarr", "d.zarr")
    assert (reply.status_code, reply.get_json()) == (403, {"error": "too_many_datasets"}) and held(app, gid)["datasets"] == [kept(page, "a.zarr")]
    other, seen = Page(app, "alice"), page.seen(f"grants/{gid}/scope")
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(add_all, page, gid, "b.zarr", "c.zarr", version=seen)
        second = pool.submit(add_all, other, gid, "c.zarr", "d.zarr", version=seen)
        codes = sorted([first.result().status_code, second.result().status_code])
    assert codes == [200, 409] and len(held(app, gid)["datasets"]) == 3
    assert add_all(page, gid, "a.zarr", "b.zarr", "c.zarr", "d.zarr").status_code == 403


def test_two_spellings_of_one_dataset_and_one_it_has_count_once(more, tmp_path, monkeypatch):
    from annzarro.server.agent import page_routes
    monkeypatch.setattr(page_routes, "MAX_DATASETS", 2)
    app, page = more
    _, gid = allowed(page)
    assert add_all(page, gid, "a.zarr", "b.zarr", str(tmp_path / "data" / "b.zarr"), "./b.zarr").status_code == 200
    assert held(app, gid)["datasets"] == [kept(page, "a.zarr"), kept(page, "b.zarr")]


@pytest.mark.parametrize("body", [{"datasets": []}, {"datasets": "b.zarr"}, {"datasets": [7]}, {"datasets": ["b.zarr"] * 51},
                                  {"datasets": ["b.zarr"], "dataset": "b.zarr"}, {"datasets": ["b.zarr"], "values": True},
                                  {"datasets": ["b.zarr"], "images": "on"}], ids=str)
def test_a_list_that_is_none_or_that_sets_something_else_is_refused(world, body):
    app, page = world
    _, gid = allowed(page)
    reply = page.post(f"grants/{gid}/scope", {**body, "add": True})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_scope")
    assert held(app, gid)["datasets"] == [kept(page, "a.zarr")]


def test_a_list_is_for_an_allowed_grant_of_this_user(more):
    app, page = more
    _, pending = page.pair(name="pending")
    assert add_all(page, pending, "b.zarr").status_code == 409
    assert add_all(page, "f" * 16, "b.zarr").status_code == 404


@pytest.mark.parametrize("way", ["allow", "add"])
def test_one_that_is_not_there_and_one_that_is_not_the_users_are_refused_alike_after_the_same_work(tmp_path, monkeypatch, way):
    app = make_world(tmp_path, auth=True)
    page = Page(app, "bob")
    from annzarro.server import access
    real, asked = access.may_read, []
    monkeypatch.setattr(access, "may_read", lambda user, path: asked.append(os.path.basename(str(path))) or (real(user, path) and not str(path).endswith("b.zarr")))
    gid = page.pair()[1] if way == "allow" else allowed(page)[1]
    told, work = [], []
    for name in ("b.zarr", "none.zarr"):
        asked.clear()
        body = {"datasets": ["a.zarr", name], **({"add": True} if way == "add" else {})}
        reply = page.post(f"grants/{gid}/{'allow' if way == 'allow' else 'scope'}", body)
        told.append((reply.status_code, reply.get_data(as_text=True).replace(name, "X")))
        work.append([a.replace(name, "X") for a in asked])
    assert told[0] == told[1] and work[0] == work[1] and "X" in work[0]
    held_now = next(g for g in page.get("state").get_json()["grants"] if g["id"] == gid)
    assert held_now["status"] == ("pending" if way == "allow" else "allowed") and "b.zarr" not in held_now["datasets"]
