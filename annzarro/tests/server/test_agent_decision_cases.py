"""The order of the user's decisions (M3 contract 8.6), case by case: what a refusal costs, every choice of a level, a late Allow, a Decline
while a drawing is made, and every choice of Images and Values under every cap."""
import itertools

import pytest

from annzarro.server.agent import activity, grants, levels, render_tools, renders, store, views
from annzarro.server.policy import agents as settings
from annzarro.tests.server.agent_helpers import Page, keep_view, make_world, view_of, kept
from annzarro.tests.server.test_agent_renders import Env, png
from annzarro.tests.server.test_agent_state_moved import A, ALLOW, B, VIEW_ON, images, level, send, shown, world  # noqa: F401


def rows(page):
    return page.get("activity").get_json()["records"]


def moved(reply):
    return reply.status_code == 409 and reply.get_json()["error"] == "state_moved"


# ---- a refusal costs one press, never more ----

@pytest.mark.parametrize("step", [images("on"), level("add"), VIEW_ON, ("scope", {"dataset": "b.zarr", "add": True})], ids=["images", "level", "view", "add"])
def test_two_tabs_that_refuse_each_other_both_get_through(world, step):
    app, page, gid = world
    assert send(page, gid, ALLOW).status_code == 200
    one = two = shown(page, gid)["version"]
    for _ in range(30):                                     # each presses on what the last answer to itself said, the other always between
        a = send(page, gid, step, version=one + "x")
        assert moved(a)
        b = send(page, gid, step, version=two + "x")
        assert moved(b)
        one, two = a.get_json()["grant"]["version"], b.get_json()["grant"]["version"]
    assert moved(send(page, gid, step, version=one)), "the other tab pressed since"
    now = shown(page, gid)
    assert send(page, gid, step, version=now["version"]).status_code == 200


def test_the_second_press_on_the_version_of_the_refusal_is_taken(world):
    app, page, gid = world
    assert send(page, gid, ALLOW).status_code == 200
    for step in (images("on"), level("add"), level("change"), VIEW_ON):
        reply = send(page, gid, step, version="idle tab")
        assert moved(reply)
        assert send(page, gid, step, version=reply.get_json()["grant"]["version"]).status_code == 200


def test_a_refused_always_tells_nothing_and_the_state_after_it_lets_the_second_through(world):
    app, page, _ = world
    env = Env(app, page)
    gid = env.agent()
    rid = env.make(gid)["id"]
    etag = page.get("state").headers["ETag"]
    assert page.post(f"renders/{rid}/consent", {"always": True, "version": "old"}).get_json() == {"error": "state_moved"}
    state = page.get("state", headers={"If-None-Match": etag})
    assert state.status_code == 200, "the version moved, so a conditional poll is answered in full"
    assert env.record(rid)["consent"] is False and shown(page, gid)["scopes"][kept(page, "a.zarr")]["images"] == "ask"
    assert page.post(f"renders/{rid}/consent", {"always": True, "version": shown(page, gid)["version"]}).get_json()["always"] is True


# ---- levels ----

@pytest.mark.parametrize("held, asked, page_id, fresh", list(itertools.product([None, ("add", A), ("change", A), ("add", B), ("change", B)],
                                                                              ["ask", "add", "change"], [A], [True, False])))
def test_every_choice_of_a_level(world, held, asked, page_id, fresh):
    app, page, gid = world
    rank = {"ask": 0, "add": 1, "change": 2}
    send(page, gid, ALLOW)
    if held:
        assert send(page, gid, level(*held)).status_code == 200
    now, count = shown(page, gid), len(rows(page))
    have, holder = held or ("ask", None)
    raising = asked != "ask" and (rank[asked] > rank[have] or (holder not in (None, page_id)))
    reply = send(page, gid, level(asked, page_id), version=now["version"] if fresh else "old")
    after, written = shown(page, gid), rows(page)[:len(rows(page)) - count]
    assert after["version"] != now["version"]
    if raising and not fresh:
        assert moved(reply) and reply.get_json()["grant"] == after
        if rank[asked] < rank[have]:
            assert (after["level"], after["level_page"]) == (asked, holder) and len(written) == 1
        else:
            assert (after["level"], after["level_page"]) == (have, holder) and written == []
    else:
        assert reply.status_code == 200
        assert (after["level"], after["level_page"]) == (asked, None if asked == "ask" else page_id)
        assert len(written) == (0 if (asked, None if asked == "ask" else page_id) == (have, holder) else 1), written
    count = len(rows(page))
    again = send(page, gid, level("change", B, renew=True), version="old")
    assert again.status_code == 200 and shown(page, gid) == after and len(rows(page)) == count, "a renewal of what is not held"


# ---- allow on an allowed grant ----

@pytest.mark.parametrize("then", [None, "pause", "pause all", "revoke", "expire"])
def test_a_late_allow_without_the_view(world, monkeypatch, then):
    app, page, gid = world
    old = shown(page, gid)["version"]
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True, "version": old}).status_code == 200
    if then == "pause":
        send(page, gid, ("pause", {}))
    elif then == "pause all":
        page.post("pause-all", {"paused": True})
    elif then == "revoke":
        send(page, gid, ("revoke", {}))
    with app.app_context():
        user = grants.OWNER
        assert keep_view(app.config, user)
        if then == "expire":
            store.update(app.config, lambda data: data["grants"][gid].update(expires_ts=grants.clock() - 1))
        before, count = store.read(app.config)["grants"][gid], len(rows(page))
        before = dict(before)
        reply = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False, "version": old})
        after = store.read(app.config)["grants"][gid]
        assert moved(reply)
        assert after["see_view"] is (then == "revoke") and view_of(app.config, user) is None
        assert {k: v for k, v in after.items() if k not in ("see_view", "decided")} == {k: v for k, v in before.items() if k not in ("see_view", "decided")}
        new = rows(page)[:len(rows(page)) - count]
        assert len(new) == (0 if then == "revoke" else 1)
        assert all("may receive" in r["text"] for r in new), new


def test_a_late_allow_with_the_view_or_another_dataset_gives_and_takes_nothing(world):
    app, page, gid = world
    old = shown(page, gid)["version"]
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True, "version": old}).status_code == 200
    count = len(rows(page))
    for body in ({"datasets": ["a.zarr", "b.zarr"], "see_view": True}, {"datasets": ["b.zarr"], "see_view": True}):
        assert moved(page.post(f"grants/{gid}/allow", {**body, "version": old}))
        now = shown(page, gid)
        assert list(now["scopes"]) == [kept(page, "a.zarr")] and now["see_view"] is True
    assert len(rows(page)) == count


def test_another_users_late_allow_changes_nothing(tmp_path):
    app = make_world(tmp_path, auth=True)
    alice, bob = Page(app, "alice"), Page(app, "bob")
    gid = alice.pair()[1]
    alice.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": True})
    with app.app_context():
        keep_view(app.config, "user:alice")
        before = dict(store.read(app.config)["grants"][gid])
        assert bob.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False, "version": "old"}).status_code == 404
        assert store.read(app.config)["grants"][gid] == before and view_of(app.config, "user:alice") is not None


# ---- decline while it is being drawn ----

@pytest.fixture
def drawing(world, monkeypatch):
    app, page, _ = world
    env = Env(app, page)
    monkeypatch.setattr(renders, "clock", lambda: env.now)
    gid = env.agent()
    rid = env.make(gid)["id"]
    assert page.post(f"renders/{rid}/consent", {"always": False}).status_code == 200
    token = env.claim(rid)[1]
    assert env.put(rid, token, "cell-plot-a", env.ok(png())).status_code == 200
    with app.test_request_context():
        yield env, gid, rid, token


def agent_gets(env, gid, rid):
    """What the agent reads after it: the images it is told of, and whether the bytes come."""
    grant = env.grant(gid)
    told = render_tools.get_render(env.app.config, env.user, grant, rid)
    uris = [i["uri"] for r in told.get("results", []) for i in r["images"]]
    got = []
    for uri in uris or [f"{render_tools.URI_PREFIX}{rid}/cell-plot-a.png"]:
        try:
            got.append(len(render_tools.read_resource(env.app.config, env.user, grant, uri)[1]))
        except render_tools.ToolRefusal as refusal:
            assert refusal.code == "not_found", refusal.code
    return told["status"], told["status_why"], uris, got


def test_the_drawing_page_is_refused_quietly(drawing):
    env, gid, rid, token = drawing
    assert env.page.post(f"renders/{rid}/decline").status_code == 200
    beat = env.page.post(f"renders/{rid}/heartbeat", {"phase": "drawing"}, headers={"X-AnnZarro-Claim": token})
    assert beat.status_code == 200 and beat.get_json()["stop"] is True
    assert env.put(rid, token, "cell-plot-b", env.ok(png())).get_json()["error"] == "not_claimed"
    assert env.page.post(f"renders/{rid}/done", {}, headers={"X-AnnZarro-Claim": token}).get_json()["error"] == "not_claimed"
    assert env.record(rid)["status"] == "cancelled" and env.cancel_count(gid) == 0 and env.grant(gid)["paused"] is False
    other = env.make(gid)["id"]
    env.page.post(f"renders/{other}/consent", {"always": False})
    assert env.claim(other)[1], "the lane is free at once"


def test_an_agent_gets_nothing_of_a_drawing_declined_while_it_is_made(drawing):
    env, gid, rid, _ = drawing
    assert env.page.post(f"renders/{rid}/decline").status_code == 200
    status, why, uris, got = agent_gets(env, gid, rid)
    assert (status, why) == ("cancelled", "The user declined.")
    assert (uris, got) == ([], []), f"after Decline the agent reads {got} bytes of {uris}"
    assert not list((renders.root_dir(env.app.config) / rid).glob("*.png"))


def test_an_agent_gets_nothing_of_a_drawing_declined_after_the_first_page_went_away(drawing):
    env, gid, rid, _ = drawing
    env.now += renders.LEASE_S + 1
    renders.update(env.app.config, lambda data: None)                    # the sweep: back in the queue, with what was uploaded
    assert env.record(rid)["status"] == "queued" and env.record(rid)["results"]
    assert env.page.post(f"renders/{rid}/decline").status_code == 200
    status, why, uris, got = agent_gets(env, gid, rid)
    assert (uris, got) == ([], []), f"after Decline ({status}) the agent reads {got} bytes of {uris}"


# ---- the cap ----

RANK = {"off": 0, "ask": 1, "on": 2}


def test_scope_never_gives_more_than_chosen_or_than_the_cap(world, monkeypatch):
    app, page, gid = world
    send(page, gid, ALLOW)
    real, caps = settings.setting, {}
    monkeypatch.setattr(settings, "setting", lambda config, key: caps.get(key, real(config, key)))
    wrong = []
    for stored, cap, asked, had, offered, wants, fresh in itertools.product(RANK, RANK, (None, *RANK), (False, True), (False, True), (None, False, True), (True, False)):
        if asked is None and wants is None:
            continue
        store.update(app.config, lambda data: data["grants"][gid]["scopes"].update({kept(page, "a.zarr"): {"images": stored, "values": had}}))
        caps.update({"agent.images": cap, "agent.values": offered})
        body = {"dataset": "a.zarr", **({} if asked is None else {"images": asked}), **({} if wants is None else {"values": wants})}
        before = store.read(app.config)["grants"][gid]
        reply = send(page, gid, ("scope", body), version=grants.version(store.read(app.config), before) if fresh else "old")
        after = store.read(app.config)["grants"][gid]["scopes"][kept(page, "a.zarr")]
        case = (stored, cap, asked, had, offered, wants, fresh, reply.status_code, (reply.get_json() or {}).get("error"), after)
        if RANK[after["images"]] > RANK[stored] and not (fresh and after["images"] == asked and RANK[asked] <= RANK[cap]):
            wrong.append(("raised", case))
        if after["values"] and not had and not (fresh and wants and offered):
            wrong.append(("values raised", case))
        if asked and RANK[asked] < RANK[stored] and after["images"] != asked:
            wrong.append(("lowering lost", case))
        if wants is False and after["values"]:
            wrong.append(("values lowering lost", case))
        if wants is None and after["values"] != had or asked is None and after["images"] != stored:
            wrong.append(("touched", case))
    assert not wrong, f"{len(wrong)} cases, for example {wrong[:4]}"
