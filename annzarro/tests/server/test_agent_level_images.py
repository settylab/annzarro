"""One choice of the user for what an agent may do without asking: while a level holds whose question named the images, a drawing needs no press.

What ends the level ends that too: what waits asks, what is being drawn stops, and images the agent has not fetched are not given any more, also
not under a later level. ``agents.json`` keeps nothing of it but the user's own word for a dataset (``apart``)."""
import copy
import json
import os

import pytest

from annzarro.agent import wire
from annzarro.server.agent import datasets, every, grants, levels, limits, renders, store
from annzarro.tests.server import agent_keys
from annzarro.tests.server.agent_helpers import kept, make_agent_app
from annzarro.tests.server.agent_keys import Tab, Visitor, connected
from annzarro.tests.server.test_agent_every_dataset import ask, decide, no_kept_walk, let_back, take_away  # noqa: F401
from annzarro.tests.server.test_agent_proposals import doc
from annzarro.tests.server.test_agent_renders import CLAIM, png, uri

DAY = 86400


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


class Site:
    """An app, its clock, two pages of one user, and an agent of the first that may read ``a.zarr``."""

    def __init__(self, tmp_path, monkeypatch, auth, every=False, **agent):
        self.auth = auth
        self.app, self.clock = agent_keys.world(tmp_path, monkeypatch, auth=auth,
                                                agent={"connections": True, "every_dataset": True, "max_level": "change", "values": True, **agent})
        monkeypatch.setattr(renders, "clock", self.clock)
        self.a, self.b = (Tab(self.app, name, "alice" if auth else None) for name in "ab")
        self.b.poll()
        self.agent, self.gid, _ = connected(self.app, self.a, every=every)

    def let(self, level="add", tab=None, images=True, seen=None):
        tab = tab or self.a
        return decide(tab, self.gid, "level", seen, level=level, page=tab.load, images=images)

    def images(self, word, dataset="a.zarr", seen=None, tab=None):
        body = {"every_images": word} if dataset is None else {"dataset": dataset, "images": word}
        return decide(tab or self.a, self.gid, "scope", seen, **body)

    def ask_for(self, dataset="a.zarr", **more):
        limits.reset()
        return ask(self.agent, "render", dataset=dataset, set=doc(), **more)

    def drawing(self, dataset="a.zarr"):
        made = self.ask_for(dataset)
        assert isinstance(made, dict) and "id" in made, made
        return made["id"]

    def row(self, rid):
        self.a.poll()
        return renders.read(self.app.config)["requests"][rid]

    def asks(self, dataset="a.zarr", tab=None):
        """Whether a new drawing waits for the user's press; it is called off again, for an agent has one waiting at a time."""
        rid = self.drawing(dataset)
        waits = next(r for r in (tab or self.a).poll()["renders"] if r["id"] == rid)["consent_needed"]
        assert ask(self.agent, "cancel_render", id=rid)["status"] == "cancelled"
        return waits

    def claim(self, rid, tab=None):
        tab = tab or self.a
        return tab.post(f"renders/{rid}/claim", {"kind": "same", "load": tab.load})

    def put(self, rid, token):
        panel = renders.read(self.app.config)["requests"][rid]["panels"][0]["id"]
        body = {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"}
        return self.a.put(f"renders/{rid}/panels/{panel}", body, headers={CLAIM: token})

    def finish(self, rid):
        reply = self.claim(rid)
        assert reply.status_code == 200, reply.get_json()
        token = reply.get_json()["claim"]
        assert self.put(rid, token).status_code == 200
        assert self.a.post(f"renders/{rid}/done", {}, headers={CLAIM: token}).status_code == 200
        return rid

    def fetch(self, rid):
        """What the agent gets of a drawing, by its two ways: ``served`` or the code of the refusal."""
        limits.reset()
        told = ask(self.agent, "get_render", id=rid)
        reply = self.agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {
            "uri": f"annzarro-render://{rid}/p0.png"}}).get_json()
        return "served" if isinstance(told, dict) else told, "served" if "result" in reply else reply["error"]["message"]

    def files(self, rid):
        return sorted(p.name for p in (renders.root_dir(self.app.config) / rid).iterdir() if "png" in p.name)

    def scope(self, dataset="a.zarr"):
        return store.read(self.app.config)["grants"][self.gid]["scopes"][kept(self.app, dataset, self.a.user)]


@pytest.fixture(params=["signed in", "alone"])
def site(request, tmp_path, monkeypatch):
    return Site(tmp_path, monkeypatch, request.param == "signed in")


@pytest.fixture
def ruled(tmp_path, monkeypatch):
    return Site(tmp_path, monkeypatch, False, every=True)


SERVED, WITHHELD = ("served", "served"), ("needs_consent", "needs_consent")


# ---- what a level lets through ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("level", ["add", "change"])
def test_a_drawing_under_a_level_is_drawn_and_read_with_no_press(site, level):
    assert site.asks() is True
    assert site.let(level).status_code == 200
    rid = site.finish(site.drawing())
    assert site.fetch(rid) == SERVED
    row = site.row(rid)
    assert (row["clicked"], row["by"]) == (False, "level")


def test_a_level_whose_question_did_not_name_the_images_lifts_none(site):
    assert site.let(images=False).status_code == 200 and site.a.row(site.gid)["level"] == "add"
    assert site.asks() is True
    old = site.a.row(site.gid)["version"]
    assert site.images("ask").status_code == 200 and site.images("follow").status_code == 200
    late = site.let(seen=old)
    assert (late.status_code, late.get_json()["error"]) == (409, "state_moved"), "to let it have the images as well is a raise"
    assert site.asks() is True
    assert site.let().status_code == 200 and site.asks() is False


def test_a_row_of_a_level_that_says_nothing_of_images_lifts_none(site):
    assert site.let().status_code == 200
    where = levels.path(site.app.config)
    with open(where, encoding="utf-8") as handle:
        rows = json.load(handle)
    del rows[site.gid]["images"]
    with open(where, "w", encoding="utf-8") as handle:
        json.dump(rows, handle)
    assert site.a.row(site.gid)["level"] == "add" and site.asks() is True


def test_a_request_from_before_the_level_stays_a_question_also_under_a_second_one(site):
    rid = site.drawing()
    for _ in range(2):
        assert site.let().status_code == 200
        assert site.claim(rid).get_json()["error"] == "needs_consent" and site.row(rid)["consent"] is False
        assert site.let("ask").status_code == 200


def test_an_svg_still_needs_the_values_under_a_level(site):
    assert site.let().status_code == 200
    assert site.ask_for(formats=["svg"]) == "values_scope_needed"


def test_choosing_a_level_writes_nothing_of_images_and_always_outlives_it(site):
    before = dict(site.scope())
    assert site.let("change").status_code == 200 and dict(site.scope()) == before == {"images": "ask", "values": False}
    assert site.images("on").status_code == 200 and site.let("ask").status_code == 200
    assert site.asks() is False
    assert site.row(site.finish(site.drawing()))["by"] == "always"


@pytest.mark.parametrize("cap", [{"images": "ask"}, {"images": "off"}, {"max_level": "ask"}])
def test_the_administrators_limits_stand_above_a_level(tmp_path, monkeypatch, cap):
    site = Site(tmp_path, monkeypatch, False, **cap)
    reply = site.let()
    assert reply.status_code == (403 if "max_level" in cap else 200)
    if cap.get("images") == "off":
        assert site.ask_for() == "images_not_offered"
    else:
        assert site.asks() is True


# ---- every way a level ends -----------------------------------------------------------------------------------------------------

def lapse(site):
    site.clock.on(levels.LEASE_S + 1)


def lock(site):
    levels.lock(site.app.config, grants.user_key(site.a.user))


def cap_falls(site):
    site.app.config["agent"]["max_level"] = "ask"


def moved_to_the_other_page(site):
    assert site.b.use_here(site.gid).status_code == 200


ENDS = {
    "the tab is closed": lambda site: site.a.post(f"grants/{site.gid}/level", {"level": "ask", "page": site.a.load}),
    "the tab is closed and only its goodbye arrives": lambda site: site.a.bye(),
    "stop in another tab": lambda site: site.b.post(f"grants/{site.gid}/level", {"level": "ask", "page": site.b.load}),
    "run out": lapse,
    "lock": lock,
    "restart": lambda site: levels.drop_all(site.app.config),
    "pause and resume": lambda site: [site.a.post(f"grants/{site.gid}/pause"), decide(site.a, site.gid, "resume")],
    "the cap falls": cap_falls,
    "moved to another page": moved_to_the_other_page,
    "the user sets it apart": lambda site: site.images("ask"),
}


@pytest.mark.parametrize("end", ENDS)
def test_images_the_agent_has_not_fetched_are_not_given_once_the_level_ended(site, end):
    assert site.let().status_code == 200
    rid = site.finish(site.drawing())
    ENDS[end](site)
    assert site.fetch(rid) == WITHHELD
    assert site.a.get(f"renders/{rid}/panels/{site.row(rid)['panels'][0]['id']}/png").status_code == 200, "the user keeps what was drawn"


def test_a_check_is_the_users_to_see_after_the_level_and_the_agents_no_more(site):
    """Its pictures stand in Activity, the layout of the whole among them: the user's own reading hangs on no level."""
    assert site.let().status_code == 200
    rid = site.ask_for(purpose="check")["id"]
    token = site.claim(rid).get_json()["claim"]
    assert site.put(rid, token).status_code == 200
    body = {"ok": True, "state": "ready", "images": {"png": uri(png())}, "seconds": 1.0, "browser": "Chrome/1"}
    assert site.a.put(f"renders/{rid}/panels/layout", body, headers={CLAIM: token}).status_code == 200
    assert site.a.post(f"renders/{rid}/done", {}, headers={CLAIM: token}).status_code == 200

    def agent():
        limits.reset()
        layout = site.agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {
            "uri": f"annzarro-render://{rid}/layout.png"}}).get_json()
        return *site.fetch(rid), "served" if "result" in layout else layout["error"]["message"]

    def user():
        images = site.a.get(f"renders/{rid}").get_json()["images"]
        assert [site.a.get(image["url"].split("/api/v1/agent/")[1]).status_code for image in images] == [200, 200]
        return [image["panel"] for image in images]
    seen = user()
    assert agent() == (*SERVED, "served") and seen[-1] == "layout"
    assert site.let("ask").status_code == 200
    assert agent() == (*WITHHELD, "needs_consent") and user() == seen


@pytest.mark.parametrize("end", ENDS)
def test_what_waits_when_the_level_ends_asks_and_what_is_drawn_stops(site, end):
    assert site.let().status_code == 200
    claimed = site.drawing()
    token = site.claim(claimed).get_json()["claim"]
    assert site.put(claimed, token).status_code == 200 and site.files(claimed)
    waiting = site.drawing()
    assert site.row(waiting)["consent"] is True
    ENDS[end](site)
    beat = site.a.post(f"renders/{claimed}/heartbeat", {"phase": "drawing"}, headers={CLAIM: token}).get_json()
    if end == "pause and resume":
        assert beat["stop"] is True and {site.row(rid)["status"] for rid in (claimed, waiting)} <= set(renders.FINAL), "a pause ends them, as before"
        return
    assert beat["stop"] is True and site.files(claimed) == []
    for rid in (claimed, waiting):
        row = site.row(rid)
        assert (row["status"], row["consent"], row["results"]) == ("queued", False, {})
        told = ask(site.agent, "get_render", id=rid)
        assert told["status"] == "waiting_for_user" and told["status_why"] == renders.ASKED_AFTER_ALL
    assert site.put(claimed, token).status_code in (403, 409) and site.files(claimed) == []


@pytest.mark.parametrize("which", ["pause", "revoke"])
def test_a_paused_or_revoked_agent_fetches_nothing(site, which):
    assert site.let().status_code == 200
    rid = site.finish(site.drawing())
    assert site.a.post(f"grants/{site.gid}/{which}").status_code == 200
    reply = site.agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                                                       "params": {"uri": f"annzarro-render://{rid}/p0.png"}}).get_json()
    assert "result" not in reply


def test_always_taken_back_ends_the_reading_where_no_level_holds(site):
    assert site.images("on").status_code == 200
    rid = site.finish(site.drawing())
    assert site.fetch(rid) == SERVED
    assert site.images("follow").status_code == 200
    assert site.fetch(rid) == WITHHELD


def test_under_a_level_always_taken_back_leaves_new_drawings_unasked(site):
    """What the line beside the control says: images of that dataset go on until the level ends."""
    assert site.images("on").status_code == 200 and site.let().status_code == 200
    assert site.images("follow").status_code == 200
    assert site.asks() is False
    assert site.let("ask").status_code == 200 and site.asks() is True


def test_a_later_level_gives_nothing_that_was_drawn_under_an_earlier_one(site):
    assert site.let().status_code == 200
    rid = site.finish(site.drawing())
    waiting = site.drawing()
    site.clock.on(levels.LEASE_S + 1)
    rows = levels._rows(site.app.config)          # nobody looked in between: the row that lapsed is still there
    assert site.gid in rows
    assert site.let().status_code == 200
    assert site.fetch(rid) == WITHHELD
    assert site.row(waiting)["consent"] is False and site.claim(waiting).get_json()["error"] == "needs_consent"


def test_a_renewal_and_a_wider_choice_keep_what_was_drawn_readable(site):
    assert site.let().status_code == 200
    rid = site.finish(site.drawing())
    site.clock.on(100)
    assert site.a.post(f"grants/{site.gid}/level", {"level": "add", "page": site.a.load, "renew": True}).status_code == 200
    site.clock.on(100)
    assert site.fetch(rid) == SERVED
    assert site.let("change").status_code == 200 and site.fetch(rid) == SERVED


def test_a_drawing_the_user_pressed_for_is_read_after_the_level_too(site):
    rid = site.drawing()
    assert site.a.post(f"renders/{rid}/consent", {}).status_code == 200
    site.finish(rid)
    assert site.row(rid)["by"] == "press"
    assert site.let().status_code == 200 and site.let("ask").status_code == 200
    assert site.fetch(rid) == SERVED


@pytest.mark.parametrize("how", ["waiting", "declined", "expired", "failed"])
def test_the_status_of_a_drawing_that_asks_is_told_as_ever(site, how):
    rid = site.drawing()
    if how == "declined":
        assert site.a.post(f"renders/{rid}/decline").status_code == 200
    elif how == "expired":
        site.clock.on(renders.WAIT_S + 1)
    elif how == "failed":
        renders.update(site.app.config, lambda data: renders._end(data["requests"][rid], "failed", "The page that was drawing went away.", site.clock()))
    told = ask(site.agent, "get_render", id=rid)
    assert isinstance(told, dict) and told["status"] == {"waiting": "waiting_for_user"}.get(how, how)
    assert told["status_why"] == renders.WAITS_FOR["waiting_for_user"] if how == "waiting" else told["status_why"], "why it stands where it does"


def test_the_press_on_a_drawing_that_came_to_ask_takes_its_reason_away(site):
    assert site.let().status_code == 200
    rid = site.drawing()
    assert site.let("ask").status_code == 200 and site.row(rid)["why"] == renders.ASKED_AFTER_ALL
    assert site.a.post(f"renders/{rid}/consent", {}).status_code == 200
    assert site.row(rid)["why"] == ""


@pytest.mark.parametrize("auth", [True, False], ids=["signed in", "alone"])
def test_two_workers_agree(tmp_path, monkeypatch, auth):
    from annzarro.server.agent import owner
    monkeypatch.setattr(owner, "under_gunicorn", lambda: True)          # one start, two workers: the second keeps what the first holds
    site = Site(tmp_path, monkeypatch, auth)
    assert site.let().status_code == 200
    rid = site.finish(site.drawing())
    second = make_agent_app(tmp_path, auth=auth, state_dir=site.app.config["state_dir"], agent=dict(site.app.config["agent"]))
    for answer in ("on", "ask"):
        row = renders.read(site.app.config)["requests"][rid]
        for app in (site.app, second):
            with app.app_context():
                assert renders.may_go_on(app.config, row).answer == answer
        assert site.let("ask").status_code == 200


def test_the_pages_words_on_a_proposal_are_told_under_always_and_not_under_a_level(site, monkeypatch):
    """The user was asked about images; what the page says of its panels goes with "see my view" or with Always, as before."""
    from annzarro.server.agent import proposal_tools
    seen, public = [], proposal_tools.form.public
    monkeypatch.setattr(proposal_tools.form, "public", lambda *a, **kw: seen.append(kw.get("detail")) or public(*a, **kw))
    store.update(site.app.config, lambda data: data["grants"][site.gid].update(see_view=False))
    pid = ask(site.agent, "propose_view", dataset="a.zarr", set=doc(), mode="add", description="d", reason="r")["proposal"]
    for step, told in ((lambda: site.let(), False), (lambda: site.images("on"), True)):
        assert step().status_code == 200
        seen.clear()
        assert ask(site.agent, "get_proposal", proposal=pid)["status"] == "pending" and seen == [told]


def test_a_level_of_a_page_that_is_not_the_agents_counts_for_nothing(site):
    """Also where the move itself did not end it: the row of the old page is asked for its page each time."""
    assert site.let().status_code == 200 and site.asks() is False
    store.update(site.app.config, lambda data: data["grants"][site.gid].update(page=site.b.page))
    with open(levels.path(site.app.config), encoding="utf-8") as handle:
        assert site.gid in json.load(handle)
    made = site.ask_for()
    assert renders.read(site.app.config)["requests"][made["id"]]["consent"] is False


# ---- the user's own word for a dataset -------------------------------------------------------------------------------------------

def test_a_dataset_the_user_set_apart_asks_under_a_level_and_follow_brings_it_back(site):
    assert site.let().status_code == 200
    assert site.images("ask").status_code == 200 and site.asks() is True
    assert site.scope() == {"images": "ask", "values": False, "apart": True}
    assert site.images("follow").status_code == 200 and site.asks() is False
    assert "apart" not in site.scope()
    assert site.images("off").status_code == 200 and site.ask_for()["status"] == "declined"


@pytest.mark.parametrize("own", ["off", "ask"])
def test_follow_is_a_raise_from_off_and_from_the_users_own_ask(site, own):
    assert site.let().status_code == 200 and site.images(own).status_code == 200
    old = site.a.row(site.gid)["version"]
    assert site.images(own, tab=site.b).status_code == 200
    late = site.images("follow", seen=old)
    assert (late.status_code, late.get_json()["error"]) == (409, "state_moved")
    assert site.scope()["images"] == own and site.scope()["apart"] is True


def test_follow_from_always_lowers_and_needs_no_version(site):
    assert site.images("on").status_code == 200
    assert site.images("follow", seen="0.0").status_code == 200
    assert site.scope() == {"images": "ask", "values": False}


def test_a_choice_of_values_says_nothing_of_images(site):
    assert decide(site.a, site.gid, "scope", dataset="a.zarr", values=True).status_code == 200
    assert not site.scope().get("apart")
    assert site.images("ask").status_code == 200
    assert decide(site.a, site.gid, "scope", dataset="a.zarr", values=False).status_code == 200
    assert site.scope()["apart"] is True


def test_a_raise_on_the_state_before_a_dataset_was_set_apart_is_refused_and_a_lowering_is_not(site):
    old = site.a.row(site.gid)["version"]
    assert site.images("ask", tab=site.b).status_code == 200
    assert site.let(seen=old).get_json()["error"] == "state_moved"
    assert site.let().status_code == 200
    assert site.a.post(f"grants/{site.gid}/level", {"level": "ask", "page": site.a.load, "version": old}).status_code == 200
    assert site.a.row(site.gid)["level"] == "ask"


def test_the_page_learns_what_is_apart_and_the_agent_only_what_holds(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch, False, images="ask")
    entry = kept(site.app, "a.zarr")
    scope = store.update(site.app.config, lambda data: data["grants"][site.gid]["scopes"][entry].update(images="on", apart=True))
    assert scope is None and site.a.row(site.gid)["scopes"][kept(site.app, "a.zarr")]["apart"] is True
    assert ask(site.agent, "whoami")["scopes"] == {"a.zarr": {"images": "ask", "values": False}}


# ---- every dataset the user can open ----------------------------------------------------------------------------------------------

def test_a_level_reaches_a_dataset_under_the_rule_that_came_later(ruled):
    assert ruled.let().status_code == 200
    data = ruled.app.config["data_dir"]
    os.rename(os.path.join(data, "b.zarr"), os.path.join(data, "later.zarr"))
    every._kept.clear()
    assert ruled.asks("later.zarr") is False
    assert ruled.images("ask", dataset=None).status_code == 200
    assert ruled.asks("later.zarr") is True


def test_the_users_ask_for_all_counts_for_one_given_by_name_that_has_no_word_of_its_own(ruled):
    assert ruled.let().status_code == 200 and ruled.asks("a.zarr") is False
    assert ruled.images("ask", dataset=None).status_code == 200
    assert ruled.asks("a.zarr") is True
    assert ruled.images("on").status_code == 200 and ruled.asks("a.zarr") is False, "its own word stands"
    assert ruled.images("on", dataset=None).status_code == 200 and ruled.images("follow").status_code == 200
    assert ruled.asks("a.zarr") is False, "Always for all sets nothing apart"


def rule(site, on):
    assert decide(site.a, site.gid, "every", every=on).status_code == 200


@pytest.mark.parametrize("word", ["ask", "off"])
def test_the_users_word_for_all_outlives_the_rule(ruled, word):
    assert ruled.images(word, dataset=None).status_code == 200
    rule(ruled, False)
    rule(ruled, True)
    assert ruled.let().status_code == 200 and ruled.asks("b.zarr") is True


def test_an_off_for_all_that_lapses_with_the_rule_asks_under_a_level(ruled):
    def before_the_mark(data):
        data["grants"][ruled.gid]["every"].update(images="off")
        data["grants"][ruled.gid]["every"].pop("apart", None)
    store.update(ruled.app.config, before_the_mark)
    ruled.clock.on(6 * DAY)
    ask(ruled.agent, "whoami")
    ruled.clock.on(2 * DAY)
    ruled.a.poll()
    rule(ruled, True)
    assert ruled.let().status_code == 200 and ruled.asks("b.zarr") is True


def test_a_dataset_taken_away_is_not_reached_by_the_rule(ruled):
    assert ruled.images("off").status_code == 200 and ruled.let().status_code == 200
    assert take_away(ruled.a, ruled.gid, "a.zarr").status_code == 200
    assert isinstance(ruled.ask_for("a.zarr"), str)


# ---- which page -------------------------------------------------------------------------------------------------------------------

def test_only_the_agents_own_page_lets_it(site):
    late = site.let(tab=site.b)
    assert (late.status_code, late.get_json()["error"]) == (409, "other_page")
    assert site.a.row(site.gid)["level"] == "ask" and site.asks() is True


def test_a_level_is_of_one_load_of_the_agents_page(site):
    """The page's id stays with its tab and the agent belongs to it; a level carries the id of the load, so that it ends with a reload."""
    assert site.a.page != site.a.load and site.let().status_code == 200
    assert site.a.row(site.gid)["level_page"] == site.a.load
    site.a.post(f"grants/{site.gid}/level", {"level": "ask", "page": site.a.load})
    again = Tab(site.app, "a", "alice" if site.auth else None, load="c")
    unheard = site.let(tab=again, seen=site.a.row(site.gid)["version"])
    assert (unheard.status_code, unheard.get_json()["error"]) == (409, "other_page"), "a load the server never heard of is nobody's"
    again.poll()
    assert site.let(tab=again).status_code == 200 and again.row(site.gid)["level_page"] == again.load
    assert site.asks(tab=again) is False and site.asks() is True, "the load that holds it draws, the one before asks"


def test_another_page_may_lower_what_the_agents_page_holds(site):
    assert site.let("change").status_code == 200
    late = site.let("add", tab=site.b)
    assert (late.status_code, late.get_json()["error"]) == (409, "other_page")
    row = site.a.row(site.gid)
    assert (row["level"], row["level_page"]) == ("add", site.a.load)


def test_a_level_does_not_come_back_when_the_agent_does(site):
    assert site.let().status_code == 200
    moved_to_the_other_page(site)
    assert site.a.use_here(site.gid).status_code == 200
    assert site.a.row(site.gid)["level"] == "ask" and site.asks() is True


# ---- an older AnnZarro ----------------------------------------------------------------------------------------------------------

def test_a_scope_with_no_word_of_the_user_follows(site):
    assert "apart" not in site.scope()
    assert site.let().status_code == 200 and site.asks() is False


def test_the_record_says_that_images_are_part_of_it(site):
    assert site.let("change").status_code == 200
    assert any("draw images and change this view without asking" in r["text"] for r in site.a.get("activity").get_json()["records"])


# ---- what the page is told of it -------------------------------------------------------------------------------------------------

def really(site, dataset):
    """How a real request of ``dataset`` fares: ``off``, ``ask``, or the word of what let it be drawn."""
    made = site.ask_for(dataset)
    if made["status"] == "declined":
        return "off"
    row = renders.read(site.app.config)["requests"][made["id"]]
    assert ask(site.agent, "cancel_render", id=made["id"])["status"] == "cancelled"
    return "ask" if not row["consent"] else "level" if row["mark"] else "always"


def told(site, tab=None):
    return (tab or site.a).row(site.gid)["images"]


STATES = {
    "nothing chosen": lambda s: None,
    "a level": lambda s: s.let(),
    "a level that did not name the images": lambda s: s.let(images=False),
    "always, no level": lambda s: s.images("on"),
    "a level beside always": lambda s: (s.images("on"), s.let("change")),
    "a level, one set apart": lambda s: (s.images("ask"), s.let()),
    "a level, one off": lambda s: (s.images("off"), s.let()),
    "always for all": lambda s: s.images("on", None),
    "a level beside always for all": lambda s: (s.images("on", None), s.let("change")),
    "a level, all others set apart": lambda s: (s.images("ask", None), s.let()),
    "a level, all others off": lambda s: (s.images("off", None), s.let()),
    "a level, one always and the others off": lambda s: (s.images("on"), s.images("off", None), s.let()),
    "a level, all others set apart but not the one": lambda s: (s.images("ask", None), s.images("follow"), s.let()),
    "a level that ran out": lambda s: (s.let(), s.clock.on(levels.LEASE_S + 1)),
}


@pytest.mark.parametrize("cap", ["on", "ask"])
@pytest.mark.parametrize("state", STATES)
def test_the_page_is_told_of_each_dataset_what_a_request_then_meets(tmp_path, monkeypatch, state, cap):
    site = Site(tmp_path, monkeypatch, False, every=True, images=cap)
    STATES[state](site)
    now = told(site)["now"]
    assert (now["datasets"][kept(site.app, "a.zarr", site.a.user)], now["others"]) == (really(site, "a.zarr"), really(site, "b.zarr"))


def _two_names(site):
    """``link.zarr``, a second name of the file of ``a.zarr``: added while it led elsewhere, for two names of one file are not taken. The whole path, as the
    page has it: a short one is taken for the first name of the file."""
    folder = os.path.dirname(kept(site.app, "a.zarr", site.a.user))
    link = os.path.join(folder, "link.zarr")
    os.rename(os.path.join(folder, "b.zarr"), os.path.join(folder, "c.zarr"))
    os.symlink("c.zarr", link)
    assert decide(site.a, site.gid, "scope", dataset="link.zarr", add=True).status_code == 200
    os.remove(link)
    os.symlink("a.zarr", link)
    assert len(site.a.row(site.gid)["datasets"]) == 2
    return link


@pytest.mark.parametrize("word", ["ask", "off", "on"])
def test_two_names_of_one_file_are_told_with_the_stricter_choice_as_a_request_meets_it(tmp_path, monkeypatch, word):
    site = Site(tmp_path, monkeypatch, False)
    _two_names(site)
    assert site.images(word, "link.zarr").status_code == 200
    for let in (lambda: None, site.let):
        let()
        now = {os.path.basename(name): stands for name, stands in told(site)["now"]["datasets"].items()}
        assert now == {name: really(site, name) for name in now}


def test_the_page_is_told_without_a_look_at_every_file(tmp_path, monkeypatch):
    """The page asks every few seconds: a dataset's file is looked up only where two names can be one file."""
    site = Site(tmp_path, monkeypatch, False)
    assert decide(site.a, site.gid, "scope", dataset="b.zarr", add=True).status_code == 200
    data = store.read(site.app.config)
    looked, look = [], datasets.file_of
    monkeypatch.setattr(datasets, "file_of", lambda config, user, entry: looked.append(entry) or look(config, user, entry))
    grants.images_told(site.app.config, data, data["grants"][site.gid])
    assert site.images("ask").status_code == 200
    data = store.read(site.app.config)
    looked.clear()
    assert len(set(grants.images_told(site.app.config, data, data["grants"][site.gid])["by_level"]["datasets"].values())) == 2
    assert looked == []


@pytest.mark.parametrize("state", [state for state in STATES if "ran out" not in state and "did not name" not in state])
def test_the_page_is_told_beforehand_what_a_level_would_reach(tmp_path, monkeypatch, state):
    site = Site(tmp_path, monkeypatch, False, every=True)
    STATES[state](site)
    before = told(site)["by_level"]
    assert site.let().status_code == 200
    assert told(site)["now"] == before


def full_list(site):
    """A dataset is taken away where there is no room for one more: the rule ends by it."""
    before, every.MAX_OUT = every.MAX_OUT, 0
    try:
        assert take_away(site.a, site.gid, "b.zarr").status_code == 200
    finally:
        every.MAX_OUT = before


def lower(site):
    now = site.a.row(site.gid)["level"]
    assert site.let({"change": "add"}.get(now, "ask")).status_code == 200


NARROWING = {
    **ENDS,
    "the rule is switched off": lambda s: rule(s, False),
    "ask for all": lambda s: s.images("ask", None),
    "off for all": lambda s: s.images("off", None),
    "off for the one": lambda s: s.images("off"),
    "always for the one taken back": lambda s: s.scope()["images"] == "on" and s.images("follow"),
    "the one is taken away": lambda s: take_away(s.a, s.gid, "a.zarr"),
    "another is taken away": lambda s: take_away(s.a, s.gid, "b.zarr"),
    "another is taken away and the list is full": full_list,
    "a lower level": lower,
}


def unasked(site, old):
    """What goes to the agent with no press now: new drawings of each dataset, and ``old``, drawn under a level that ended."""
    site.a.poll()          # Lock and a long silence close the page: with none open nothing is drawn at all
    sent = {"old"} if SERVED == site.fetch(old) else set()
    for dataset in ("a.zarr", "b.zarr"):
        made = site.ask_for(dataset)
        if isinstance(made, dict) and made["status"] != "declined":
            if renders.read(site.app.config)["requests"][made["id"]]["consent"]:
                sent.add(dataset)
            assert ask(site.agent, "cancel_render", id=made["id"])["status"] == "cancelled"
    return sent


@pytest.mark.parametrize("act", NARROWING)
@pytest.mark.parametrize("state", STATES)
def test_no_act_that_takes_away_gives_more(ruled, state, act):
    assert ruled.let().status_code == 200
    old = ruled.finish(ruled.drawing())
    assert ruled.let("ask").status_code == 200
    STATES[state](ruled)
    before = unasked(ruled, old)
    NARROWING[act](ruled)
    after = unasked(ruled, old)
    assert after <= before, (before, after)
    now = told(ruled)["now"]
    said = {os.path.basename(name) for name, stands in now["datasets"].items() if stands in ("level", "always")}
    assert said == after & {os.path.basename(name) for name in now["datasets"]}, "and the page says so"


BEFORE_THE_PRESS = {
    **{state: STATES[state] for state in STATES if "ran out" not in state},
    "a level that did not name the images, all others set apart": lambda s: (s.images("ask", None), s.let(images=False)),
    "the rule ended after ask for all": lambda s: (s.images("ask", None), rule(s, False)),
    "the rule ended after ask for all, a level": lambda s: (s.images("ask", None), rule(s, False), s.let()),
    "the rule ended after off for all, a level": lambda s: (s.images("off", None), rule(s, False), s.let()),
    "the rule ended after always for all, a level": lambda s: (s.images("on", None), rule(s, False), s.let()),
    "the rule ended, a level": lambda s: (rule(s, False), s.let()),
    "another tab holds nothing any more": lambda s: (s.let(), s.a.bye()),
}


def _followed(now, word):
    """A word told of what a level reaches, as it is while the level holds, and while none does."""
    return "ask" if word == "level" and not now["lifted"] else word


def _named(site, dataset="a.zarr"):
    return kept(site.app, dataset, site.a.user)


#: each press by which an agent gains a dataset or images: what it does, and what the page is told before it of a.zarr, given by name, and of b.zarr
PRESSES = {
    "a dataset is added": (lambda s: decide(s.a, s.gid, "scope", datasets=["b.zarr"], add=True), lambda a, now: (now["now"]["datasets"][a], now["now"]["added"])),
    "every dataset": (lambda s: decide(s.a, s.gid, "every", every=True), lambda a, now: (now["now"]["datasets"][a], now["now"]["ruled"])),
    "a dataset is let back": (lambda s: let_back(s.a, s.gid, "b.zarr"), lambda a, now: (now["now"]["datasets"][a], now["now"]["others"])),
    "as above, for one": (lambda s: s.images("follow"), lambda a, now: (_followed(now, now["follow_one"].get(a, {}).get(a, now["by_level"]["datasets"][a])), now["now"]["others"])),
    "as above, for all": (lambda s: s.images("follow", None), lambda a, now: (_followed(now, now["follow"]["datasets"][a]), _followed(now, now["follow"]["others"]))),
    "always, for one": (lambda s: s.images("on"), lambda a, now: (now["always_one"].get(a, {}).get(a, now["now"]["datasets"][a]), now["now"]["others"])),
    "always, for all": (lambda s: s.images("on", None), lambda a, now: (now["always"]["datasets"][a], now["always"]["others"])),
}


@pytest.mark.parametrize("press", PRESSES)
@pytest.mark.parametrize("state", BEFORE_THE_PRESS)
def test_what_is_said_before_a_press_is_what_a_request_meets_after_it(ruled, state, press):
    """Of every dataset, not only the one that was pressed for. The words are the page's (tests/js/agents-one-control.test.mjs holds each to what is told here)."""
    BEFORE_THE_PRESS[state](ruled)
    if press == "a dataset is let back":
        assert ruled.a.post(f"grants/{ruled.gid}/scope", {"datasets": ["b.zarr"], "keep_out": True}).status_code == 200
    now = told(ruled)
    if press.endswith("for all") and now["now"]["others"] is None:
        return          # the rule that ended has no menu
    run, words = PRESSES[press]
    one, other = words(_named(ruled), now)
    assert run(ruled).status_code == 200
    ruled.b.poll()
    assert really(ruled, "a.zarr") == one
    if other is None:
        assert isinstance(ruled.ask_for("b.zarr"), str), "the rule does not hold: nothing is gained"
    else:
        assert really(ruled, "b.zarr") == other


@pytest.mark.parametrize("own, names", [("ask", {"a.zarr"}), (None, {"a.zarr", "link.zarr"})], ids=["the other name asks by itself", "the other name has no word"])
def test_as_above_for_one_name_of_a_file_says_what_it_does_to_the_other(tmp_path, monkeypatch, own, names):
    site = Site(tmp_path, monkeypatch, False)
    link = _two_names(site)
    assert site.images("ask", _named(site)).status_code == 200 and site.let().status_code == 200
    if own:
        assert site.images(own, link).status_code == 200
    now = told(site)
    before = {name: really(site, name) for name in ("a.zarr", "link.zarr")}
    assert before == {"a.zarr": "ask", "link.zarr": "ask"}
    said = {os.path.basename(entry): word for entry, word in now["follow_one"].get(_named(site), {}).items()}
    assert site.images("follow", _named(site)).status_code == 200
    after = {name: really(site, name) for name in ("a.zarr", "link.zarr")}
    assert {**before, **said} == after == ({"a.zarr": "ask", "link.zarr": "ask"} if own else dict.fromkeys(names, "level"))


def test_a_level_ends_for_good_with_the_goodbye_of_its_page(site):
    assert site.let().status_code == 200 and site.asks() is False
    seen = site.a.row(site.gid)["version"]
    assert site.a.bye().status_code == 200
    assert site.gid not in json.load(open(levels.path(site.app.config), encoding="utf-8"))
    late = site.let(seen=seen)
    assert (late.status_code, late.get_json()["error"]) == (409, "other_page"), "a choice that arrives after the goodbye"
    site.a.poll()          # the browser's Back brings the same load again
    assert site.a.row(site.gid)["level"] == "ask" and site.asks() is True
    assert site.let().status_code == 200 and site.asks() is False


def test_a_wider_level_whose_question_named_no_images_takes_them_away(site):
    assert site.let("add").status_code == 200 and site.asks() is False
    assert site.let("change", images=False).status_code == 200
    assert site.a.row(site.gid)["level"] == "change" and site.asks() is True


def test_the_page_is_told_whether_the_level_named_the_images(site):
    assert told(site)["lifted"] is False and told(site)["now"]["others"] is None, "without the rule there are no others"
    assert site.let(images=False).status_code == 200 and told(site)["lifted"] is False
    assert site.let().status_code == 200 and told(site)["lifted"] is True and told(site, site.b)["lifted"] is True


@pytest.mark.parametrize("first", ["the level", "the word"])
@pytest.mark.parametrize("word", ["ask", "off"])
def test_the_word_for_all_holds_for_a_named_one_when_the_rule_ends(ruled, word, first):
    if first == "the level":
        assert ruled.let().status_code == 200
    assert ruled.images(word, dataset=None).status_code == 200
    if first == "the word":
        assert ruled.let().status_code == 200
    rule(ruled, False)
    assert ruled.asks("a.zarr")


@pytest.mark.parametrize("word", ["ask", "off"])
@pytest.mark.parametrize("ended", [False, True], ids=["the rule holds", "the rule ended"])
def test_what_the_user_chooses_for_one_dataset_is_their_word_for_it_also_as_above(ruled, word, ended):
    """It goes before their word for all, is a raise, and says nothing of any other dataset."""
    assert decide(ruled.a, ruled.gid, "scope", dataset="b.zarr", add=True).status_code == 200
    assert ruled.images(word, dataset=None).status_code == 200 and ruled.let().status_code == 200
    if ended:
        rule(ruled, False)
    assert ruled.asks("a.zarr") and ruled.asks("b.zarr")
    assert ruled.images("follow", seen="0.0").status_code == 409 and ruled.asks("a.zarr"), "a raise, on the state it was chosen from"
    assert ruled.images("follow").status_code == 200
    assert not ruled.asks("a.zarr") and ruled.asks("b.zarr")
    assert ruled.images("follow", seen="0.0").status_code == 200, "chosen already"


@pytest.mark.parametrize("word", ["ask", "off"])
def test_a_new_word_for_all_counts_for_every_dataset_that_followed(ruled, word):
    assert ruled.images("ask", dataset=None).status_code == 200 and ruled.images("follow").status_code == 200
    assert ruled.let().status_code == 200 and not ruled.asks("a.zarr")
    assert ruled.images(word, dataset=None).status_code == 200
    assert ruled.asks("a.zarr")


def test_always_taken_back_for_one_leaves_it_to_the_word_for_all(ruled):
    """Taking back gives nothing: only a choice made from there on does."""
    assert ruled.images("ask", dataset=None).status_code == 200 and ruled.images("on").status_code == 200
    assert ruled.let().status_code == 200 and ruled.images("follow", seen="0.0").status_code == 200
    assert ruled.asks("a.zarr")


def test_with_no_word_for_all_a_level_reaches_a_named_one_when_the_rule_ends(ruled):
    assert ruled.let().status_code == 200
    rule(ruled, False)
    assert not ruled.asks("a.zarr")


def test_a_level_on_an_old_state_that_names_no_images_takes_none_over(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch, False)
    old = site.a.row(site.gid)["version"]
    assert site.let("add").status_code == 200
    site.let("add", images=False, seen=old)
    assert site.asks()


def test_after_the_level_the_status_is_told_and_no_image(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch, False)
    assert site.let().status_code == 200
    rid = site.finish(site.drawing())
    site.clock.on(levels.LEASE_S + 1)
    assert ask(site.agent, "cancel_render", id=rid)["status"] == "done"
    assert site.fetch(rid) == ("needs_consent", "needs_consent")


OWN = [None, "ask", "off", "follow", "on"]
WORDS = ["follow", "ask", "off", "on"]
DRAWN = ("level", "always")


def _after(now, press, dataset, entry):
    """What the page is told of ``entry`` (None: a dataset under the rule alone) for after ``press`` on the menu of ``dataset`` (None: of all)."""
    one, for_all = {"follow": ("follow_one", "follow"), "on": ("always_one", "always")}[press]
    if dataset is None:
        word = now[for_all]["others"] if entry is None else now[for_all]["datasets"][entry]
    else:
        base = now["by_level" if press == "follow" else "now"]
        word = base["others"] if entry is None else now[one].get(dataset, {}).get(entry, base["datasets"][entry])
    return _followed(now, word) if press == "follow" else word


def _each_press(site, cases, entries):
    """Each of ``cases``, (what is done first, the menu's dataset or None for all, the choice), from one start: every dataset by a real request before and after.
    ``entries``: ``{name: the entry of the grant, or None}``. The same press from a page of any age lets nothing more through."""
    start = store.read(site.app.config)["grants"][site.gid]
    wrong = []
    for before, dataset, press in cases:
        def begin():
            limits.reset(site.app.config)          # neither the drawings of a minute nor those of an hour are asked here
            renders.update(site.app.config, lambda data: (data["hourly"].clear(), data["cancels"].clear()))
            store.update(site.app.config, lambda data: data["grants"].__setitem__(site.gid, copy.deepcopy(start)))
            for word, name in before:
                assert site.images(word, name).status_code == 200
            return told(site)
        now = begin()
        was = {name: really(site, name) for name in entries}
        said = {name: now["now"]["others"] if entry is None else now["now"]["datasets"][entry] for name, entry in entries.items()}
        if said != was:
            wrong.append((before, "the row says", said, "but", was))
        old = site.images(press, dataset, seen="0.0").status_code
        assert old in (200, 409)
        more = {name for name in entries if really(site, name) in DRAWN and was[name] not in DRAWN}
        if more:
            wrong.append((before, dataset, press, "from an old page lets through", more))
        begin()
        assert site.images(press, dataset).status_code == 200
        then = {name: really(site, name) for name in entries}
        if press in ("ask", "off"):
            if any(then[name] in DRAWN and was[name] not in DRAWN for name in entries):
                wrong.append((before, dataset, press, was, "gives more", then))
        elif {name: _after(now, press, dataset, entry) for name, entry in entries.items()} != then:
            wrong.append((before, dataset, press, "said", {name: _after(now, press, dataset, entry) for name, entry in entries.items()}, "but", then))
    assert not wrong, "\n".join(map(str, wrong))


@pytest.mark.parametrize("level", [False, True], ids=["no level", "a level"])
@pytest.mark.parametrize("own", OWN)
def test_every_choice_after_every_other_does_what_the_page_is_told(ruled, own, level):
    if level:
        assert ruled.let().status_code == 200
    a = _named(ruled)
    cases = [([(for_all, None), *([(own, a)] if own else [])], dataset, press) for for_all in WORDS for dataset in (a, None) for press in WORDS]
    _each_press(ruled, cases, {"a.zarr": a, "b.zarr": None})


@pytest.mark.parametrize("level", [False, True], ids=["no level", "a level"])
@pytest.mark.parametrize("own", OWN)
def test_every_choice_for_one_of_two_names_of_a_file_does_what_the_page_is_told(tmp_path, monkeypatch, own, level):
    site = Site(tmp_path, monkeypatch, False)
    a, link = _named(site), _two_names(site)
    if level:
        assert site.let().status_code == 200
    cases = [([(word, name) for word, name in ((own, a), (other, link)) if word], a, press) for other in OWN for press in WORDS]
    _each_press(site, cases, {"a.zarr": a, "link.zarr": link})


def test_as_above_from_always_wants_the_version_where_a_level_began_meanwhile(tmp_path, monkeypatch):
    """The other name of the file held the Always back; under the level both would be drawn."""
    site = Site(tmp_path, monkeypatch, False)
    a, _ = _named(site), _two_names(site)
    assert site.images("on", a).status_code == 200
    seen = site.a.row(site.gid)["version"]
    assert site.let().status_code == 200 and really(site, "a.zarr") == "ask"
    assert site.images("follow", a, seen=seen).status_code == 409 and really(site, "a.zarr") == "ask"
    assert site.images("off", a, seen=seen).status_code == 200, "what only takes away counts from a page of any age"


def test_what_lock_ends_and_what_it_leaves_as_the_page_says(tmp_path, monkeypatch):
    """Every half of the sentence at Lock (static/js/agents/lock.js): every page is locked and every level ends; reading goes on and images set to Always stay so;
    Pause all, and Revoke, stop both."""
    for stop in ("pause-all", "revoke"):
        site = Site(tmp_path / stop, monkeypatch, False)
        assert site.let("change").status_code == 200 and site.images("on").status_code == 200
        always = site.finish(site.drawing())
        pages = site.a, site.b
        assert site.a.delete("owner").status_code == 200
        assert [page.state().status_code for page in pages] == [403, 403], "every page, not this one alone"
        assert site.fetch(always) == SERVED, "drawn before, and not fetched yet"
        assert ask(site.agent, "describe_dataset", dataset="a.zarr")["n_obs"], "it reads on"
        assert site.ask_for() == "no_page", "nothing is drawn while all is locked"
        site.a = Tab(site.app, "a")          # unlocked again
        assert site.a.row(site.gid)["level"] == "ask", "without asking it may change nothing"
        assert site.asks() is False, "but images are drawn unasked, as before the Lock"
        path, body = ("pause-all", {"paused": True, "version": site.a.poll()["version"]}) if stop == "pause-all" else (f"grants/{site.gid}/revoke", {})
        assert site.a.post(path, body).status_code == 200
        for tool, about in (("describe_dataset", {"dataset": "a.zarr"}), ("get_render", {"id": always})):
            reply = site.agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": about}})
            assert reply.status_code != 200 or reply.get_json()["result"].get("isError"), (stop, tool)


def test_no_stop_of_the_owner_reaches_a_visitors_agent(tmp_path, monkeypatch):
    """Lock says "yours", for it is so of Lock, Pause all and Revoke all alike: a visitor's page and agent, and its level, stand as they stood."""
    site = Site(tmp_path, monkeypatch, False, visitors=True)
    visitor = Visitor(site.app, "c")
    agent, gid, _ = connected(site.app, visitor)
    assert decide(visitor, gid, "level", level="change", page=visitor.load, images=True).status_code == 200 and site.let("change").status_code == 200
    stops = {
        "Pause all": lambda: site.a.post("pause-all", {"paused": True, "version": site.a.poll()["version"]}),
        "Revoke all": lambda: site.a.post("revoke-all", {}),
        "Lock": lambda: site.a.delete("owner"),
    }
    for name, stop in stops.items():
        assert stop().status_code == 200, name
        row = visitor.row(gid)
        assert (row["level"], row["status"], row["paused"]) == ("change", "allowed", False), name
        assert ask(agent, "describe_dataset", dataset="a.zarr")["n_obs"], name
    assert site.a.state().status_code == 403 and visitor.state().status_code == 200
