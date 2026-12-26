"""M3 contract 8.6, rule by rule: what raises what an agent may do needs the version of the state the user saw; what lowers it, or changes
nothing, always applies and moves the version. Random orders of all of them are in ``test_agent_decision_order.py``."""
import threading

import pytest

from annzarro.server import atomic_store
from annzarro.server.agent import grants, levels, owner, renders, store
from annzarro.server.policy import agents as settings
from annzarro.tests.server.agent_helpers import Page, make_world, kept
from annzarro.tests.server.test_agent_renders import Env

A, B = "a" * 16, "b" * 16
OLD = "0.0"                          # what a page read before the first decision


@pytest.fixture
def world(tmp_path):
    app = make_world(tmp_path, agent={"connections": True, "images": "on", "values": True, "max_level": "change"})
    page = Page(app)
    gid = page.pair()[1]
    return app, page, gid


def level(name, page=A, **more):
    return "level", {"level": name, "page": page, **more}


def images(value):
    return "scope", {"dataset": "a.zarr", "images": value}


def values(value):
    return "scope", {"dataset": "a.zarr", "values": value}


ALLOW, VIEW_ON, VIEW_OFF = ("allow", {"datasets": ["a.zarr"]}), ("scope", {"see_view": True}), ("scope", {"see_view": False})
ADD = ("scope", {"dataset": "b.zarr", "add": True})


def send(page, gid, step, **more):
    op, body = step
    return page.post(f"grants/{gid}/{op}", {**body, **more})


def shown(page, gid):
    """The row of the state, as an answer to a decision has it: without what only the state says, of the open dataset."""
    return next(g for g in as_answered(page.get("state").get_json())["grants"] if g["id"] == gid)


def as_answered(state):
    return {**state, "grants": [{k: v for k, v in row.items() if k != "is_open"} for row in state["grants"]]}


def without_version(grant):
    return {k: v for k, v in grant.items() if k != "version"}


RAISES = {"allow": ([], ALLOW), "resume": ([ALLOW, ("pause", {})], ("resume", {})), "level": ([ALLOW], level("add")),
          "higher level": ([ALLOW, level("add")], level("change")), "level of another page": ([ALLOW, level("add", B)], level("add")),
          "images": ([ALLOW, images("off")], images("ask")), "images always": ([ALLOW], images("on")), "values": ([ALLOW], values(True)),
          "view": ([ALLOW], VIEW_ON), "dataset": ([ALLOW], ADD)}
LOWERS = {"deny": ([], ("deny", {})), "deny after allow": ([ALLOW], ("deny", {})), "revoke": ([ALLOW], ("revoke", {})), "pause": ([ALLOW], ("pause", {})),
          "pause again": ([ALLOW, ("pause", {})], ("pause", {})), "resume of one that runs": ([ALLOW], ("resume", {})), "ask": ([ALLOW, level("change")], level("ask")),
          "ask at ask": ([ALLOW], level("ask")), "lower level": ([ALLOW, level("change")], level("add")), "same level": ([ALLOW, level("add")], level("add")),
          "images off": ([ALLOW], images("off")), "same images": ([ALLOW], images("ask")), "values off": ([ALLOW, values(True)], values(False)),
          "values off at off": ([ALLOW], values(False)), "view off": ([ALLOW, VIEW_ON], VIEW_OFF), "view off at off": ([ALLOW], VIEW_OFF),
          "dataset it has": ([ALLOW], ("scope", {"dataset": "a.zarr", "add": True}))}


def names(page):
    """What the state calls the datasets of the user's agents."""
    state = page.get("state").get_json()
    return {dataset: state["dataset_names"][dataset] for row in state["grants"] for dataset in row["datasets"]}


@pytest.mark.parametrize("name", RAISES)
@pytest.mark.parametrize("old", [OLD + ".0", None, 7], ids=["old", "null", "number"])
def test_a_raise_on_an_older_state_is_refused_gives_nothing_and_moves_the_version(world, name, old):
    """It is the user's last word all the same: an older and wider choice still on its way is then refused too."""
    app, page, gid = world
    before, raising = RAISES[name]
    for step in before:
        assert send(page, gid, step).status_code == 200
    held = shown(page, gid)
    reply = send(page, gid, raising, version=old)
    now = shown(page, gid)
    assert (reply.status_code, reply.get_json()) == (409, {"error": "state_moved", "grant": now, "dataset_names": names(page)}), "the state as it is now"
    assert without_version(now) == without_version(held) and now["version"] != held["version"]
    assert send(page, gid, raising, version=held["version"]).status_code == 409, "what was on its way before the refused choice"
    now = shown(page, gid)
    reply = send(page, gid, raising, version=now["version"])
    assert reply.status_code == 200 and reply.get_json()["version"] != now["version"]
    assert without_version(reply.get_json()) != without_version(held)
    assert send(page, gid, ("pause", {})).status_code == 200


@pytest.mark.parametrize("name", LOWERS)
def test_what_lowers_or_changes_nothing_applies_on_any_state_and_moves_the_version(world, name):
    app, page, gid = world
    before, lowering = LOWERS[name]
    for step in before:
        assert send(page, gid, step).status_code == 200
    held = shown(page, gid)["version"]
    reply = send(page, gid, lowering, version="old")
    assert reply.status_code == 200 and reply.get_json()["version"] != held


@pytest.mark.parametrize("by", ["pause-all", "revoke-all", "owner"])
def test_a_decision_on_all_agents_overtakes_what_is_on_its_way_for_one(world, by):
    app, page, gid = world
    send(page, gid, ALLOW)
    held = shown(page, gid)["version"]
    assert (page.delete("owner") if by == "owner" else page.post(by)).status_code == 200
    page = Page(app)                 # Lock ended the first page's unlock
    if by == "pause-all":
        assert page.post("pause-all", {"paused": False}).status_code == 200
    reply = send(page, gid, images("on"), version=held)
    assert (reply.status_code, reply.get_json()["error"]) == (409, "state_moved")


def test_resume_all_needs_the_users_version_and_answers_with_every_grant(world):
    app, page, gid = world
    send(page, gid, ALLOW)
    reply = page.post("pause-all").get_json()
    state = as_answered(page.get("state").get_json())
    assert reply == {"paused": True, "version": state["version"], "grants": state["grants"], "dataset_names": names(page)}
    assert page.post("pause-all", {"paused": True}).status_code == 200          # pressed in another tab as well
    refused = page.post("pause-all", {"paused": False, "version": reply["version"]})
    state = as_answered(page.get("state").get_json())
    assert (refused.status_code, refused.get_json()) == (409, {"error": "state_moved", "paused": True, "version": state["version"], "grants": state["grants"], "dataset_names": names(page)})
    assert page.post("pause-all", {"paused": False, "version": state["version"]}).get_json()["paused"] is False


def test_a_lower_level_than_another_page_holds_lowers_that_one_also_on_an_older_state(world):
    app, page, gid = world
    send(page, gid, ALLOW)
    send(page, gid, level("change", B))
    reply = send(page, gid, level("add"), version="old")
    assert (reply.status_code, reply.get_json()["error"]) == (409, "state_moved")
    assert (reply.get_json()["grant"]["level"], reply.get_json()["grant"]["level_page"]) == ("add", B)
    held = send(page, gid, level("add")).get_json()
    assert (held["level"], held["level_page"]) == ("add", A)


def test_of_two_choices_in_one_body_the_lowering_one_applies_on_an_older_state(world):
    app, page, gid = world
    send(page, gid, ALLOW)
    held = shown(page, gid)["version"]
    reply = send(page, gid, ("scope", {"dataset": "a.zarr", "images": "off", "values": True}), version="old")
    assert (reply.status_code, reply.get_json()["error"]) == (409, "state_moved")
    assert reply.get_json()["grant"]["scopes"][kept(page, "a.zarr")] == {"images": "off", "values": False} and reply.get_json()["grant"]["version"] != held


def test_a_renewal_a_lapse_and_a_use_by_the_agent_move_no_version(world, monkeypatch):
    app, page, _ = world
    token, gid = page.pair("Another agent")
    send(page, gid, ALLOW)
    held = send(page, gid, level("change")).get_json()["version"]
    assert send(page, gid, level("change", renew=True)).get_json()["version"] == held
    from annzarro.tests.server.test_agent_mcp import call
    assert not call(app.test_client(), token, "whoami")[1]
    now = grants.clock()
    monkeypatch.setattr(grants, "clock", lambda: now + levels.LEASE_S + 1)
    assert (shown(page, gid)["level"], shown(page, gid)["version"]) == ("ask", held)


def test_a_grant_stored_without_a_count_has_a_version(world):
    app, page, gid = world
    assert "decided" not in store.read(app.config)["grants"][gid] and shown(page, gid)["version"]
    assert send(page, gid, ALLOW, version=shown(page, gid)["version"]).status_code == 200


def test_deny_takes_back_an_allow_that_was_there_first(world):
    app, page, gid = world
    send(page, gid, ALLOW)
    assert send(page, gid, ("deny", {})).get_json()["status"] == "revoked"
    texts = [r["text"] for r in page.get("activity").get_json()["records"]]
    assert "revoked" in texts[0] and send(page, gid, ("deny", {})).get_json() == {"error": "not_pending"}


def test_lock_ends_the_unlock_keys_made_before_it_and_none_made_after(world):
    app, page, _ = world
    before = owner.make_unlock_key(app.config)[0]
    page.delete("owner")
    client = app.test_client()
    reply = client.post("/api/v1/agent/owner", json={"key": before})
    assert (reply.status_code, reply.get_json()) == (403, {"error": "invalid_key"})
    assert client.post("/api/v1/agent/owner", json={"key": owner.make_unlock_key(app.config)[0]}).status_code == 200


def test_an_unlock_that_has_spent_its_key_is_over_before_a_lock_begins(world, monkeypatch):
    """The key goes and the token is made in one step: a Lock in between would end the one and not the other."""
    app, page, _ = world
    key, real, ended = owner.make_unlock_key(app.config)[0], owner.issue_token, []

    def issue(config):
        lock = threading.Thread(target=lambda: ended.append(owner.lock(config)))
        lock.start()
        lock.join(0.3)
        assert not ended, "Lock waits"
        token = real(config)
        issue.lock = lock
        return token
    monkeypatch.setattr(owner, "issue_token", issue)
    token = owner.exchange_key(app.config, key)[1]
    issue.lock.join(10)
    assert ended and not owner.token_valid(app.config, token)


@pytest.mark.parametrize("by", ["pause", "lock", "ask"])
def test_a_level_is_judged_and_written_in_one_step_against_another_decision(world, monkeypatch, by):
    """While a level is being written the other decision waits; it then ends that level."""
    app, page, gid = world
    send(page, gid, ALLOW)
    user, seen, ended = grants.OWNER, shown(page, gid)["version"], []
    other = {"pause": lambda: store.update(app.config, lambda data: grants.set_paused(data, user, gid, True)),
             "lock": lambda: levels.lock(app.config, user), "ask": lambda: levels.choose(app.config, user, gid, "ask", B)}[by]
    real, threads = atomic_store.write_json, []

    def write(path, data, **kw):
        if str(path).endswith(levels.FILE) and not threads:
            threads.append(threading.Thread(target=lambda: ended.append(other())))
            threads[0].start()
            threads[0].join(0.3)
            assert not ended, "the other decision waits"
        return real(path, data, **kw)
    monkeypatch.setattr(atomic_store, "write_json", write)
    levels.choose(app.config, user, gid, "change", A, seen)
    threads[0].join(10)
    assert ended and levels.of(app.config, store.read(app.config)["grants"][gid])["level"] == "ask"


def test_always_on_a_drawing_is_a_raise_and_draw_alone_is_not(world):
    from annzarro.server.agent import renders
    from annzarro.tests.server.test_agent_renders import Env
    app, page, _ = world
    with app.app_context():
        env = Env(app, page)
        gid = env.agent()
        one = env.make(gid)["id"]
        reply = page.post(f"renders/{one}/consent", {"always": True, "version": "old"})
        assert (reply.status_code, reply.get_json()) == (409, {"error": "state_moved"})
        assert not renders.read(app.config)["requests"][one]["consent"] and shown(page, gid)["scopes"][kept(page, "a.zarr")]["images"] == "ask"
        assert page.post(f"renders/{one}/consent", {"always": False, "version": "old"}).status_code == 200
        env.end(one)
        two = env.make(gid)["id"]
        assert page.post(f"renders/{two}/consent", {"always": True}).get_json()["always"] is True
        assert shown(page, gid)["scopes"][kept(page, "a.zarr")]["images"] == "on"


@pytest.mark.parametrize("op, wide, narrow", [("level", "change", "add"), ("images", "on", "ask"), ("view", True, False)])
def test_a_refused_choice_holds_back_an_older_and_wider_one(world, op, wide, narrow):
    """Pressed first and heard last: the wide one, on the state of now. Pressed last and heard first: the narrow one, on an older state."""
    app, page, gid = world
    step = {"level": level, "images": images, "view": lambda on: ("allow", {"datasets": ["a.zarr"], "see_view": on})}[op]
    if op != "view":
        assert send(page, gid, ALLOW).status_code == send(page, gid, images("off")).status_code == 200
    fresh = shown(page, gid)["version"]
    assert send(page, gid, step(narrow), version="old").status_code == 409
    assert send(page, gid, step(wide), version=fresh).status_code == 409
    now = shown(page, gid)
    assert {"level": now["level"], "images": (now["scopes"].get(kept(page, "a.zarr")) or {}).get("images"), "view": now["see_view"]}[op] != wide


def test_an_allow_without_the_view_takes_back_the_view_of_an_earlier_allow(world):
    app, page, gid = world
    seen = shown(page, gid)["version"]
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True, "version": seen}).status_code == 200
    reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False, "version": seen})
    assert (reply.status_code, reply.get_json()["error"]) == (409, "state_moved")
    now = shown(page, gid)
    assert now["status"] == "allowed" and now["see_view"] is False and reply.get_json()["grant"] == now


def test_images_below_the_stored_choice_are_kept_also_under_a_lower_cap(world, monkeypatch):
    """The cap holds back more for now; when it rises again, the user's last choice is what applies. A choice above what applies still raises."""
    app, page, gid = world
    assert send(page, gid, ALLOW).status_code == send(page, gid, images("on")).status_code == 200
    real, caps = settings.setting, {"agent.images": "ask"}
    monkeypatch.setattr(settings, "setting", lambda config, key: caps.get(key, real(config, key)))
    assert send(page, gid, images("on"), version="old").get_json()["error"] == "state_moved", "above what applies, the cap counted"
    caps["agent.images"] = "off"
    assert send(page, gid, images("ask"), version="old").status_code == 200
    caps.clear()
    assert shown(page, gid)["scopes"][kept(page, "a.zarr")]["images"] == "ask"


@pytest.mark.parametrize("claimed", [False, True], ids=["waiting", "being drawn"])
def test_a_decline_after_draw_ends_the_drawing(world, claimed):
    """Draw was heard first; a page may have the drawing in hand already. What was uploaded: ``test_agent_decision_cases.py``."""
    app, page, _ = world
    env = Env(app, page)
    rid = env.make(env.agent())["id"]
    assert page.post(f"renders/{rid}/consent", {"always": False}).status_code == 200
    if claimed:
        assert env.claim(rid)[1]
    assert page.post(f"renders/{rid}/decline").status_code == 200
    record = env.record(rid)
    assert record["status"] in renders.FINAL and record["status"] != "done", record["status"]
    assert page.post(f"renders/{rid}/decline").get_json()["error"] == "not_waiting", "it has ended"
