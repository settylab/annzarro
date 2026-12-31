"""The rule "every dataset I can open here": which datasets it reaches, what they are called, and what ends it. The walk behind it has its own
tests in ``test_store_walk.py``."""
import hashlib
import os
import threading

import pytest

from annzarro.server import access, store_walk
from annzarro.server.admin import overlay
from annzarro.server.agent import activity, datasets, every, grants, proposal_tools, store, tools  # noqa: F401  (proposal_tools registers its tools)
from annzarro.server.auth import AuthManager
from annzarro.server.core import create_app
from annzarro.agent import wire
from annzarro.tests.server import agent_keys
from annzarro.tests.server.agent_helpers import Page, kept, upload
from annzarro.tests.server.agent_keys import Agent, Tab, connected
from annzarro.tests.server.test_agent_proposals import doc

NOW = 1_800_000_000.0
DAY = 86400


def make(path):
    path.mkdir(parents=True, exist_ok=True)
    (path / ".zgroup").write_text('{"zarr_format": 2}', encoding="utf-8")          # every zarr opens it; one of format 3 only zarr 3
    return path


def below(path, folder):
    """The whole ``path`` as a test writes it: from ``folder``, with "/" on every system."""
    return os.path.relpath(path, folder).replace(os.sep, "/")


class World:
    def __init__(self, tmp, auth=False):
        self.tmp, self.data = tmp, tmp / "data"
        for name in ("a.zarr", "pub/x.zarr", "pub/deep/y.zarr", ".hidden/no.zarr"):
            make(self.data / name)
        make(self.data / "a.zarr" / "obs")
        (self.data / "plain").mkdir()
        (self.data / "notes.txt").write_text("x", encoding="utf-8")
        for name in ("one/lab", "two/lab"):
            (tmp / "more" / name).mkdir(parents=True)
        if auth:
            manager = AuthManager(user_file=str(tmp / "users.json"))
            for name, admin in (("alice", True), ("bob", False)):
                manager.add_user(name, "pw-for-tests", is_admin=admin)
        self.app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(self.data), "log_file": str(tmp / "t.log"),
                               "user_file": str(tmp / "users.json"), "secret_key": "test-only-secret", "auth_enabled": auth,
                               "admin_data_roots": [str(tmp / "more")], "agent": {"every_dataset": True}})
        self.config, self.user = self.app.config, None
        self.grant = {"user": "owner", "key": "k", "datasets": [], "every": {"from": NOW, "until": NOW + 7 * DAY, "out": []}}

    def called(self, text, now=NOW):
        with self.app.test_request_context("/"):
            path = every.called(self.config, self.user, self.grant, text, now)
        return path and below(path, self.data)

    def holds(self, path, now=NOW):
        with self.app.test_request_context("/"):
            return every.holds(self.config, self.user, self.grant, str(path), now)

    def page(self, after=None, most=100):
        with self.app.test_request_context("/"):
            return every.page_of(self.config, self.user, self.grant, after, most)

    def names(self):
        return self.page()["names"]

    def take_away(self, path):
        with self.app.test_request_context("/"):
            self.grant["every"]["out"].append(every.identity(self.config, os.path.realpath(path)))

    def add_root(self, path):
        overlay.update(self.config, lambda o: o.setdefault("data_roots", []).append(
            {"path": str(path), "added_by": "alice", "added_at": "2026-10-11T00:00:00+00:00"}))


@pytest.fixture(autouse=True)
def no_kept_walk():
    every._kept.clear()
    yield
    every._kept.clear()


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def signed_in(tmp_path):
    return World(tmp_path, auth=True)


def look_again():
    every._kept.clear()


# ---- what it reaches ---------------------------------------------------------------------------------------------------------

def test_it_reaches_what_the_pages_search_finds_under_the_whole_path(world):
    assert world.page() == {"names": ["a.zarr", "pub/deep/y.zarr", "pub/x.zarr"], "more": False, "complete": True}
    assert [world.called(name) for name in world.names()] == world.names()


@pytest.mark.parametrize("text", ["plain", "notes.txt", ".", "", "a.zarr/obs", "x.zarr", ".hidden/no.zarr", "pub/../a.zarr", "./a.zarr", "~", "A.ZARR", None, 7])
def test_what_is_no_name_of_the_list_leads_nowhere_and_touches_no_file(world, monkeypatch, text):
    world.names()
    touched = []
    monkeypatch.setattr(every, "_open_now", lambda *a: touched.append(a))
    assert world.called(text) is None and not touched


def test_the_path_of_a_dataset_is_not_its_name(world):
    assert world.called(str(world.data / "a.zarr")) is None
    assert world.holds(world.data / "a.zarr"), "AnnZarro's own record of it is"


@pytest.mark.parametrize("path", ["plain", "notes.txt", ".hidden/no.zarr", "a.zarr/obs", "gone.zarr"])
def test_a_kept_path_is_judged_as_the_search_judges_it(world, path):
    assert not world.holds(world.data / path)


def test_a_new_dataset_is_reached_once_the_kept_walk_is_too_old(world, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(every, "clock", lambda: now[0])
    assert "new.zarr" not in world.names()
    make(world.data / "new.zarr")
    now[0] += every.KEPT_S - 1
    assert "new.zarr" not in world.names()
    now[0] += 1
    assert world.called("new.zarr") == "new.zarr"


def test_a_link_that_leads_out_and_one_turned_round_since_the_walk(world):
    make(world.tmp / "outside" / "z.zarr")
    (world.data / "link.zarr").symlink_to(world.data / "a.zarr" / "..", target_is_directory=True)
    (world.data / "link.zarr").unlink()
    (world.data / "out.zarr").symlink_to(world.tmp / "outside" / "z.zarr", target_is_directory=True)
    assert world.called("out.zarr") is None and "out.zarr" not in world.names()
    moved = world.data / "pub" / "x.zarr"
    moved.rename(world.tmp / "x.zarr")
    moved.symlink_to(world.data / "a.zarr", target_is_directory=True)
    assert world.called("pub/x.zarr") is None, "it is another dataset now, and the walk is still kept"


def test_a_folder_hidden_since_the_walk_hides_what_is_in_it(world):
    assert "pub/x.zarr" in world.names()
    (world.data / "pub").rename(world.data / ".pub")
    (world.data / "pub").symlink_to(world.data / ".pub", target_is_directory=True)
    assert world.called("pub/x.zarr") is None


# ---- names -------------------------------------------------------------------------------------------------------------------

def test_an_added_folder_is_named_and_two_of_one_name_are_both_left_out(world):
    make(world.tmp / "more" / "one" / "lab" / "x.zarr")
    world.add_root(world.tmp / "more" / "one" / "lab")
    assert "lab/x.zarr" in world.names() and world.called("lab/x.zarr") == "../more/one/lab/x.zarr"
    world.add_root(world.tmp / "more" / "two" / "lab")
    assert not [n for n in world.names() if n.startswith("lab")], "also while the second holds no dataset"
    assert world.called("lab/x.zarr") is None


def test_an_added_folder_at_the_top_of_the_file_system_is_left_out(world, monkeypatch):
    make(world.tmp / "more" / "one" / "lab" / "x.zarr")
    world.add_root(world.tmp / "more" / "one" / "lab")
    monkeypatch.setattr(datasets, "_top", lambda root: root.endswith("lab"))
    assert "lab/x.zarr" not in world.names(), "its name would be the server's own path"
    with world.app.test_request_context("/"):
        assert every.found(world.config, None).left_out


def test_an_added_folder_with_the_name_of_an_entry_of_the_data_folder(world):
    make(world.tmp / "more" / "one" / "lab" / "x.zarr")
    world.add_root(world.tmp / "more" / "one" / "lab")
    make(world.data / "Lab" / "x.zarr")
    look_again()
    assert world.names() == ["a.zarr", "pub/deep/y.zarr", "pub/x.zarr"], "case does not tell them apart everywhere"


def test_the_names_come_in_pages_and_an_unknown_one_is_as_good_as_any(world):
    assert world.page(most=2) == {"names": ["a.zarr", "pub/deep/y.zarr"], "more": True, "complete": True}
    assert world.page("pub/deep/y.zarr", 2) == {"names": ["pub/x.zarr"], "more": False, "complete": True}
    assert world.page("b, which is nobody's", 2)["names"] == ["pub/deep/y.zarr", "pub/x.zarr"]


def test_a_walk_that_stopped_at_its_limit_says_so(world):
    world.config["dataset_search_max_depth"] = 1
    assert world.page() == {"names": ["a.zarr"], "more": False, "complete": False}


# ---- the user's right --------------------------------------------------------------------------------------------------------

def restrict(world, *paths):
    for path in paths:
        access.add_grant(world.config, "bob", "auto", str(path), actor="alice")
    access.set_restricted(world.config, "bob", True)
    world.user, world.grant["user"] = "bob", "user:bob"


def test_a_restricted_user_reaches_what_they_were_granted(signed_in):
    restrict(signed_in, signed_in.data / "pub" / "deep", signed_in.data / ".hidden" / "no.zarr")
    assert signed_in.names() == ["deep/y.zarr", "no.zarr"], "a granted name may lie below a hidden one"
    assert signed_in.called("no.zarr") == ".hidden/no.zarr" and signed_in.called("a.zarr") is None


def test_two_grants_of_one_name_are_both_left_out(signed_in):
    make(signed_in.data / "other" / "deep" / "z.zarr")
    restrict(signed_in, signed_in.data / "pub" / "deep", signed_in.data / "other" / "deep", signed_in.data / "a.zarr")
    assert signed_in.names() == ["a.zarr"]


def test_a_right_taken_away_counts_while_the_walk_is_kept(signed_in):
    signed_in.user, signed_in.grant["user"] = "bob", "user:bob"
    assert signed_in.called("a.zarr") == "a.zarr"
    first = signed_in.page(most=1)
    restrict(signed_in, signed_in.data / "pub")
    assert first["names"] == ["a.zarr"] and signed_in.page("a.zarr")["names"] == ["pub/deep/y.zarr", "pub/x.zarr"]
    assert signed_in.called("a.zarr") is None and not signed_in.holds(signed_in.data / "a.zarr")
    assert signed_in.holds(signed_in.data / "pub" / "x.zarr")


# ---- taken away ---------------------------------------------------------------------------------------------------------------

def test_what_was_taken_away_stays_out_under_every_path_and_with_all_below_it(world):
    world.take_away(world.data / "pub")
    assert world.names() == ["a.zarr"] and not world.holds(world.data / "pub" / "deep" / "y.zarr")
    (world.data / "again.zarr").symlink_to(world.data / "pub" / "x.zarr", target_is_directory=True)
    look_again()
    assert world.called("again.zarr") is None


def test_a_renamed_one_stays_out_also_when_the_device_has_another_number(world, monkeypatch):
    world.take_away(world.data / "a.zarr")
    (world.data / "a.zarr").rename(world.data / "b.zarr")
    assert world.called("b.zarr") is None
    real = every._number
    monkeypatch.setattr(every, "_number", lambda path: (real(path)[0], 4711))
    look_again()
    assert world.called("b.zarr") is None and world.called("pub/x.zarr") == "pub/x.zarr"


def test_a_file_system_without_file_numbers_keeps_out_by_the_path_alone(world, monkeypatch):
    monkeypatch.setattr(every, "_number", lambda path: (0, 1))
    world.take_away(world.data / "a.zarr")
    assert world.names() == ["pub/deep/y.zarr", "pub/x.zarr"], "the others have number 0 as well"


# ---- its end ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", [
    lambda w: w.grant.pop("every"), lambda w: w.grant.pop("key"), lambda w: w.grant.update(user="visitor:0123456789abcdef"),
    lambda w: w.grant["every"].update(until=None), lambda w: w.config["agent"].update(every_dataset=False)],
    ids=["no rule", "no key of its own", "a visitor", "switched off", "off for the site"])
def test_what_ends_it_at_the_next_call(world, change):
    assert world.called("a.zarr") and world.holds(world.data / "a.zarr")
    change(world)
    assert world.called("a.zarr") is None and not world.holds(world.data / "a.zarr")


@pytest.mark.parametrize("now,there", [(NOW - 1, False), (NOW, True), (NOW + 7 * DAY - 1, True), (NOW + 7 * DAY, False)])
def test_it_holds_from_its_start_to_its_end_and_not_when_the_clock_was_set_back(world, now, there):
    assert bool(world.called("a.zarr", now)) is world.holds(world.data / "a.zarr", now) is there


# ---- the walk's cost ----------------------------------------------------------------------------------------------------------

def test_a_search_that_could_not_start_is_begun_anew_by_the_next_call(world, monkeypatch):
    real = threading.Thread.start

    def refused(thread):
        if thread.name == "agent-datasets":
            raise RuntimeError("can't start new thread")
        real(thread)
    monkeypatch.setattr(every, "WAIT_S", 5)
    with monkeypatch.context() as full:
        full.setattr(threading.Thread, "start", refused)
        with pytest.raises(every.Busy):
            world.names()
    assert world.names()


def test_two_calls_at_once_share_one_walk_and_a_slow_one_is_not_waited_for_without_end(world, monkeypatch):
    walks, go, real = [], threading.Event(), store_walk.iter_stores

    def slow(config, *a, **k):
        if config is not world.config:          # a TESTING app starts no text index of its own (text_index.start_keeper), so a crawl counted
            return real(config, *a, **k)          # here is another server's, left running in this worker by an earlier test: not this test's walk
        walks.append(1)
        go.wait(10)
        return real(config, *a, **k)
    monkeypatch.setattr(store_walk, "iter_stores", slow)
    monkeypatch.setattr(every, "WAIT_S", 0.2)
    for _ in range(2):
        with pytest.raises(every.Busy):
            world.names()
    go.set()
    list(store_walk.iter_stores({**world.config, "data_dir": "/nowhere"}))   # a crawl of another server left in this worker (text_index): not this walk
    monkeypatch.setattr(every, "WAIT_S", 10)
    assert world.names() and len(walks) == 1


def test_a_walk_that_fails_is_not_kept(world, monkeypatch):
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    monkeypatch.setattr(store_walk, "iter_stores", lambda *a, **k: 1 / 0)
    with pytest.raises(every.Busy):
        world.names()
    monkeypatch.undo()
    assert world.names()


# ---- beside the datasets given by name ------------------------------------------------------------------------------------------

def given(world, *names, called=None):
    world.grant.update(datasets=[str(world.data / n) for n in names], scopes={}, called=called or {})


def named(world, text, kept=False):
    with world.app.test_request_context("/"):
        path = datasets.named_in_grant(world.config, world.user, world.grant, text, kept)
        refused = datasets.refusal(world.config, world.user, world.grant, text, kept)
        assert (refused is None) is (path is not None), "one place decides"
    return path and below(path, world.data)


@pytest.fixture
def at_now(monkeypatch):
    monkeypatch.setattr(datasets, "grants_clock", lambda: NOW)


def test_an_agent_uses_names_and_annzarro_its_paths(world, at_now):
    given(world)
    path = str(world.data / "a.zarr")
    assert named(world, "a.zarr") == "a.zarr" and named(world, path) is None and named(world, path, kept=True) == "a.zarr"
    assert named(world, "plain") is named(world, "plain", kept=True) is None


def test_a_name_told_of_a_given_dataset_stays_that_ones_and_the_rule_gives_no_other_by_it(world, at_now):
    given(world, "pub/x.zarr", called={str(world.data / "pub" / "x.zarr"): "a.zarr"})
    assert named(world, "a.zarr") == "pub/x.zarr" and "a.zarr" not in world.names()
    (world.data / "pub" / "x.zarr").rename(world.data / "gone")
    assert named(world, "a.zarr") is None, "and not the other one, where that cannot be read"
    (world.data / "gone").rename(world.data / "pub" / "x.zarr")
    world.grant.pop("every")
    assert named(world, "a.zarr") == "pub/x.zarr"


def test_what_annzarro_keeps_is_judged_without_a_walk(world, at_now, monkeypatch):
    given(world, "pub/x.zarr", called={str(world.data / "pub" / "x.zarr"): "old"})
    monkeypatch.setattr(every, "found", lambda *a: pytest.fail("a walk was asked for"))
    for text in ("a.zarr", str(world.data / "a.zarr"), "pub/x.zarr"):
        assert named(world, text, kept=True)
    assert named(world, "old", kept=True) is None, "a name an agent was told is none of AnnZarro's own"


# ---- the user's decisions, on the real routes ------------------------------------------------------------------------------------

@pytest.fixture(params=["owner", "signed in"])
def site(request, tmp_path, monkeypatch):
    auth = request.param == "signed in"
    app, clock = agent_keys.world(tmp_path, monkeypatch, auth=auth, agent={"connections": True, "every_dataset": True})
    return app, clock, Tab(app, "a", "alice" if auth else None)


def ask(agent, tool, **arguments):
    """What a tool answers: its content, or the code of the refusal."""
    reply = agent.ask("POST", wire.MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
    assert reply.status_code == 200, reply.get_data()
    result = reply.get_json()["result"]
    return result["structuredContent"]["error"] if result.get("isError") else result["structuredContent"]


def decide(tab, gid, action, seen=None, **body):
    return tab.post(f"grants/{gid}/{action}", {**body, "version": seen or tab.row(gid)["version"]})


def mark_of(tab, gid, marks, dataset) -> str:
    """The mark among ``marks``, which the page was told, of ``dataset``: what its row says, or the dataset at that place, whatever the row calls it."""
    if dataset in marks:
        return marks[dataset]
    grant, real = store.read(tab.app.config)["grants"][gid], os.path.realpath(kept(tab, dataset, tab.user))
    its = {grants.mark(grant, path) for paths in ([*grant["datasets"]], *every.lists(grant).values()) for path in paths if os.path.realpath(path) == real}
    return next((mark for mark in marks.values() if mark in its), "0" * 16)


def take_away(tab, gid, dataset, seen=None):
    return decide(tab, gid, "scope", seen, mark=mark_of(tab, gid, tab.row(gid)["marks"], dataset), remove=True)


def let_back(tab, gid, dataset, seen=None):
    return decide(tab, gid, "scope", seen, let_back=[mark_of(tab, gid, tab.get(f"grants/{gid}/every").get_json()["marks"], dataset)])


def reads(agent, dataset):
    told = ask(agent, "describe_dataset", dataset=dataset)
    return told if isinstance(told, str) else True


def test_the_rule_alone_is_enough_at_the_paste_and_nothing_is_not(site):
    app, _, tab = site
    refused = tab.paste(Agent(app).code(tab.prompt()), datasets=[])
    assert (refused.status_code, refused.get_json()["error"]) == (400, "bad_datasets")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    row = tab.row(gid)
    assert row["datasets"] == [] and row["every"]["until"] and row["every"]["out"] == 0 and tab.poll()["policy"]["every_dataset"] is True
    assert ask(agent, "whoami")["datasets"] == ["a.zarr", "b.zarr"] and ask(agent, "whoami", after="a.zarr")["datasets"] == ["b.zarr"]
    assert reads(agent, "b.zarr") is True and reads(agent, "c.zarr") == "not_in_scope"


def test_an_agent_without_the_rule_is_told_nothing_of_it(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab)
    told = ask(agent, "whoami")
    assert told["datasets"] == ["a.zarr"] and not {"more", "complete", "note"} & set(told) and "every" not in str(told)
    assert ask(agent, "whoami", after="a.zarr")["datasets"] == [] and tab.row(gid)["every"] is None
    assert reads(agent, "b.zarr") == reads(agent, "nobodys.zarr") == "not_in_scope"


def test_it_is_set_renewed_and_switched_off_in_the_row_and_ends_after_seven_days(site):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab)
    old = tab.row(gid)["version"]
    assert decide(tab, gid, "every", every=True).status_code == 200 and reads(agent, "b.zarr") is True
    late = decide(tab, gid, "every", seen=old, every=True)
    assert (late.status_code, late.get_json()["error"]) == (409, "state_moved"), "it raises, so it needs what the user saw"
    first = tab.row(gid)["every"]["until"]
    clock.on(6 * DAY)
    assert reads(agent, "b.zarr") is True
    decide(tab, gid, "every", every=True)
    assert tab.row(gid)["every"]["until"] > first
    clock.on(6 * DAY)
    assert reads(agent, "b.zarr") is True
    clock.on(DAY)
    assert reads(agent, "b.zarr") == "not_in_scope" and reads(agent, "a.zarr") is True and tab.row(gid)["every"]["until"] is None
    decide(tab, gid, "every", every=True)
    assert decide(tab, gid, "every", seen="old", every=False).status_code == 200, "it lowers, so it always applies"
    assert reads(agent, "b.zarr") == "not_in_scope" and tab.row(gid)["every"] is None


def test_a_dataset_taken_away_stays_out_until_the_user_says_otherwise(site):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    for name in ("a.zarr", "b.zarr"):          # one given by name, one under the rule
        assert reads(agent, name) is True
        assert take_away(tab, gid, name, seen="old").status_code == 200
        assert reads(agent, name) == "not_in_scope"
    row = tab.row(gid)
    assert row["datasets"] == [] and row["scopes"] == {} and row["every"]["out"] == 2 and ask(agent, "whoami")["datasets"] == []
    clock.on(7 * DAY - 1)
    reads(agent, "a.zarr")          # it is used, so it does not end itself
    clock.on(1)
    decide(tab, gid, "every", every=True)
    assert reads(agent, "b.zarr") == "not_in_scope", "also after the rule ran out and was set again"
    assert decide(tab, gid, "scope", dataset="b.zarr", add=True).status_code == 200
    assert reads(agent, "b.zarr") is True and tab.row(gid)["every"]["out"] == 1
    decide(tab, gid, "every", every=False)
    decide(tab, gid, "every", every=True)
    assert reads(agent, "a.zarr") == "not_in_scope" and reads(agent, "b.zarr") is True, "nor does switching it off lose what the user keeps out"


def test_take_away_without_the_rule_and_of_what_the_agent_does_not_have(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=["a.zarr", "b.zarr"])
    before = tab.row(gid)["version"]
    assert take_away(tab, gid, "a.zarr").status_code == 200
    assert tab.row(gid)["datasets"] == [kept(app, "b.zarr", tab.user)] and reads(agent, "a.zarr") == "not_in_scope"
    assert decide(tab, gid, "scope", seen=before, dataset="a.zarr", add=True).status_code == 409, "an add pressed before it"
    assert take_away(tab, gid, "a.zarr").get_json()["error"] == "dataset_not_in_grant"


def test_the_501st_taken_away_ends_the_rule(site, monkeypatch):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    monkeypatch.setattr(every, "MAX_OUT", 1)
    assert reads(agent, "b.zarr") is True
    take_away(tab, gid, "b.zarr")
    assert tab.row(gid)["every"]["until"]
    take_away(tab, gid, "a.zarr")
    assert tab.row(gid)["every"] == {"until": None, "begun": True, "out": 1, "read": [], "used": 0, "images": "ask"} and ask(agent, "whoami")["datasets"] == []


def test_the_view_follows_the_rule_and_not_a_dataset_taken_away(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    sent = upload("b.zarr", page=tab.load)
    assert tab.put("view", sent).status_code == 200 and ask(agent, "get_view")["dataset"] == "b.zarr"
    assert reads(agent, "b.zarr") is True
    take_away(tab, gid, "b.zarr")
    assert ask(agent, "get_view")["dataset"] is None and tab.put("view", sent).status_code == 409


def test_the_first_use_of_each_dataset_is_noted_once(site, monkeypatch):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    for _ in range(2):
        reads(agent, "a.zarr"), reads(agent, "b.zarr")
    told = tab.get("activity").get_json()
    notes = [r for r in told["records"] if "for the first time" in r["text"]]
    assert [told["dataset_names"][r["dataset"]] for r in notes] == ["b.zarr"], "a.zarr was given by name"
    assert notes[0]["dataset_text"] in notes[0]["text"], "the page puts the name in its place"
    assert [os.path.basename(path) for path in tab.row(gid)["every"]["read"]] == ["b.zarr"]


def test_a_code_and_a_site_that_does_not_offer_it_give_no_rule(site):
    app, _, tab = site
    page = Page(app, tab.user or "alice")
    _, gid = page.pair()
    row = next(g for g in page.get("state").get_json()["grants"] if g["id"] == gid)
    refused = page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "every": True, "version": row["version"]})
    assert (refused.status_code, refused.get_json()["error"]) == (403, "every_not_offered")
    agent, gid, _ = connected(app, tab, every=True)
    app.config["agent"]["every_dataset"] = False
    assert reads(agent, "b.zarr") == "not_in_scope" and tab.poll()["policy"]["every_dataset"] is False
    for reply in (decide(tab, gid, "every", every=True), tab.get("every"), tab.paste(Agent(app).code(tab.prompt()), every=True)):
        assert (reply.status_code, reply.get_json()["error"]) == (403, "every_not_offered")
    assert decide(tab, gid, "every", every=False).status_code == 200


def test_how_many_the_page_says_there_are(site):
    _, _, tab = site
    assert tab.get("every").get_json() == {"count": 2, "complete": True, "left_out": False}


def test_a_walk_that_takes_long_is_told_as_such(site, monkeypatch):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)

    def busy(*a):
        raise every.Busy()
    monkeypatch.setattr(every, "found", busy)
    assert reads(agent, "a.zarr") == ask(agent, "whoami") == "datasets_not_ready"
    assert (tab.get("every").status_code, tab.row(gid)["id"]) == (503, gid)


def test_under_the_rule_every_drawing_asks_and_values_are_not_to_be_had(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert reads(agent, "b.zarr") is True
    path = tab.row(gid)["every"]["read"][0]
    for more in ({"images": "on"}, {"values": True}):
        assert decide(tab, gid, "scope", dataset=path, **more).get_json()["error"] == "dataset_not_in_grant"


def test_a_long_list_comes_in_pages_and_says_what_is_missing(site, monkeypatch):
    """Nothing is passed over between two pages, also where a name on the way is that of a dataset given by name."""
    app, _, tab = site
    agent, _, _ = connected(app, tab, datasets=["a.zarr"], every=True)
    names = [f"n{i}.zarr" for i in (0, 2, 3, 4, 5)]
    monkeypatch.setattr(every, "PAGE", 2)

    def page_of(config, user_name, grant, after, most, without=()):
        left = sorted(name for name in names if name > (after or ""))
        return {"names": left[:most], "more": len(left) > most, "complete": False}
    monkeypatch.setattr(every, "page_of", page_of)
    monkeypatch.setattr(datasets, "names", lambda *a: {"one": "n1.zarr", "other": "n5a.zarr"})
    seen, after = [], ""
    for _ in range(9):
        told = ask(agent, "whoami", after=after)
        assert len(told["datasets"]) <= 2 and told["complete"] is False and "give one by name" in told["note"]
        seen += told["datasets"]
        if "more" not in told:
            break
        after = told["datasets"][-1]
    assert seen == ["n0.zarr", "n1.zarr", "n2.zarr", "n3.zarr", "n4.zarr", "n5.zarr", "n5a.zarr"]


def test_the_page_of_a_restricted_user_is_told_no_path_of_what_was_read(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True, "every_dataset": True})
    access.set_restricted(app.config, "bob", True)
    (tmp_path / "data" / "lab").mkdir()
    make(tmp_path / "data" / "lab" / "x.zarr")
    access.add_grant(app.config, "bob", "dir", str(tmp_path / "data" / "lab"), actor="root")
    tab = Tab(app, "a", "bob")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert ask(agent, "whoami")["datasets"] == ["lab/x.zarr"]
    assert reads(agent, "lab/x.zarr") is True and reads(agent, "a.zarr") == "not_in_scope"
    answer = tab.poll()
    assert tab.row(gid)["every"]["read"] == ["lab/x.zarr"] and str(tmp_path) not in str(answer)
    assert take_away(tab, gid, "lab/x.zarr").status_code == 200
    assert reads(agent, "lab/x.zarr") == "not_in_scope" and tab.row(gid)["every"]["read"] == []


def test_an_administrator_is_told_that_it_is_everybody_s(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True, "every_dataset": True})
    assert [Tab(app, "a", who).poll()["policy"].get("every_of_all_users") for who in ("root", "alice")] == [True, None]


#: What each tool is asked with; a new tool fails below until it stands here or among those that name no dataset.
WITH_A_DATASET = {"describe_dataset": {}, "list_panel_sets": {}, "check_panel_set": {"set": doc()}, "plot_spec": {"set": doc()},
                  "render": {"set": doc(), "reason": "To see."},
                  "propose_view": {"set": doc(), "mode": "replace", "description": "Two.", "reason": "To see."},
                  "propose_guide": {"title": "Colors", "controls": ["plot.options"], "texts": ["Open it."]}}
WITH_A_DRAWING = ("get_render", "wait_for_render", "cancel_render")
WITH_A_GUIDE = ("get_guide",)
WITH_A_PROPOSAL = ("get_proposal", "wait_for_decision", "withdraw_proposal")
WITHOUT = ("pair", "whoami", "panel_schema", "get_view")          # whoami and get_view have tests of their own above


@pytest.mark.parametrize("end", ["taken away", "switched off", "ran out", "not offered any more"])
def test_every_tool_and_what_waits_end_with_the_rule(site, end):
    app, clock, tab = site
    app.config["agent"]["guides"] = True
    assert set(tools.TOOLS) == {*WITH_A_DATASET, *WITH_A_DRAWING, *WITH_A_PROPOSAL, *WITH_A_GUIDE, *WITHOUT}
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    drawing = ask(agent, "render", dataset="b.zarr", **WITH_A_DATASET["render"])["id"]
    proposal = ask(agent, "propose_view", dataset="b.zarr", **WITH_A_DATASET["propose_view"])["proposal"]
    guide = ask(agent, "propose_guide", dataset="b.zarr", **WITH_A_DATASET["propose_guide"])["guide"]
    waits = tab.poll()
    assert len(waits["guides"]) == 1 and [r["id"] for r in waits["renders"]] == [drawing] and waits["renders"][0]["consent_needed"] is True and len(waits["proposals"]) == 1
    if end == "taken away":
        assert take_away(tab, gid, tab.row(gid)["every"]["read"][0]).status_code == 200
    elif end == "switched off":
        assert decide(tab, gid, "every", every=False).status_code == 200
    elif end == "ran out":
        with app.app_context():
            store.update(app.config, lambda data: data["grants"][gid]["every"].update(until=clock()))
    else:
        app.config["agent"]["every_dataset"] = False
    got = {name: ask(agent, name, dataset="b.zarr", **more) for name, more in WITH_A_DATASET.items()}
    got.update({name: ask(agent, name, id=drawing) for name in WITH_A_DRAWING})
    got.update({name: ask(agent, name, proposal=proposal) for name in WITH_A_PROPOSAL})
    got.update({name: ask(agent, name, guide=guide) for name in WITH_A_GUIDE})
    assert {name: said for name, said in got.items() if said != "not_in_scope"} == {}
    after = tab.poll()
    assert after["proposals"] == after["guides"] == [] and [r["status"] for r in after["renders"]] == ["declined"]


def test_the_page_goes_on_while_a_code_pasted_with_the_tick_waits(site):
    app, _, tab = site
    assert tab.paste(Agent(app).code(tab.prompt()), datasets=[], every=True).status_code == 200
    [waits] = tab.poll()["requests"]
    assert (waits["status"], waits["datasets"]) == ("waiting", [])


# ---- kept out before the agent has used it -------------------------------------------------------------------------------------------

def keep_out(tab, gid, *names, **more):
    return decide(tab, gid, "scope", datasets=list(names), keep_out=True, **more)


def test_a_dataset_kept_out_before_the_rule_begins_is_never_reached(site, tmp_path):
    app, _, tab = site
    agent, gid, _ = connected(app, tab)
    data = tmp_path / "data"
    assert keep_out(tab, gid, "b.zarr", seen="old").status_code == 200, "it lowers, so it always applies"
    row = tab.row(gid)["every"]
    assert (row["until"], row["begun"], row["out"]) == (None, False, 1)
    assert reads(agent, "b.zarr") == "not_in_scope" and "every" not in str(ask(agent, "whoami")), "nothing began"
    assert decide(tab, gid, "every", every=True).status_code == 200
    (data / "sub").mkdir()
    (data / "sub" / "second.zarr").symlink_to(data / "b.zarr")
    for moved in (None, "renamed.zarr"):
        if moved:
            (data / "b.zarr").rename(data / moved)
            (data / "sub" / "second.zarr").unlink()
            (data / "sub" / "second.zarr").symlink_to(data / moved)
        every._kept.clear()
        assert ask(agent, "whoami")["datasets"] == ["a.zarr"]
        assert {reads(agent, name) for name in ("b.zarr", "renamed.zarr", "sub/second.zarr")} == {"not_in_scope"}
    assert reads(agent, "a.zarr") is True


def test_the_list_of_those_kept_out_has_a_way_back_for_each(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert keep_out(tab, gid, "a.zarr", "b.zarr").status_code == 200 and ask(agent, "whoami")["datasets"] == []
    told = tab.get(f"grants/{gid}/every").get_json()
    assert sorted(told["dataset_names"][path] for path in told["out"]) == ["a.zarr", "b.zarr"] and told["used"] == []
    back = next(path for path in told["out"] if told["dataset_names"][path] == "b.zarr")
    late = let_back(tab, gid, back, seen="old")
    assert (late.status_code, late.get_json()["error"]) == (409, "state_moved"), "it raises"
    assert let_back(tab, gid, back).status_code == 200
    assert ask(agent, "whoami")["datasets"] == ["b.zarr"] and tab.row(gid)["every"]["out"] == 1
    assert let_back(tab, gid, back).get_json()["error"] == "dataset_not_in_grant"


def test_kept_out_takes_away_what_was_given_by_name_and_a_later_name_wins(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab)
    assert keep_out(tab, gid, "a.zarr").status_code == 200
    assert tab.row(gid)["datasets"] == [] and reads(agent, "a.zarr") == "not_in_scope"
    assert decide(tab, gid, "scope", dataset="a.zarr", add=True).status_code == 200
    assert reads(agent, "a.zarr") is True and tab.row(gid)["every"]["out"] == 0


def test_only_what_the_account_may_open_can_be_kept_out_and_all_or_none(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True, "every_dataset": True})
    access.set_restricted(app.config, "bob", True)
    make(tmp_path / "data" / "lab" / "x.zarr")
    access.add_grant(app.config, "bob", "dir", str(tmp_path / "data" / "lab"), actor="root")
    tab = Tab(app, "a", "bob")
    _, gid, _ = connected(app, tab, datasets=[], every=True)
    theirs, nobodys = (keep_out(tab, gid, "lab/x.zarr", name) for name in (str(tmp_path / "data" / "a.zarr"), str(tmp_path / "data" / "none.zarr")))
    for reply in (theirs, nobodys):
        assert (reply.status_code, reply.get_json()["error"]) == (400, "bad_datasets") and len(reply.get_json()["refused"]) == 1
    assert tab.row(gid)["every"]["out"] == 0
    assert keep_out(tab, gid, "lab/x.zarr").status_code == 200
    told = tab.get(f"grants/{gid}/every").get_json()
    assert told["out"] == ["lab/x.zarr"] and str(tmp_path) not in str(told)
    assert let_back(tab, gid, "lab/x.zarr").status_code == 200 and tab.row(gid)["every"]["out"] == 0


def test_more_than_the_list_holds_is_refused_and_nothing_is_kept_out(site, monkeypatch):
    app, _, tab = site
    _, gid, _ = connected(app, tab, every=True)
    monkeypatch.setattr(every, "MAX_OUT", 1)
    reply = keep_out(tab, gid, "a.zarr", "b.zarr")
    assert (reply.status_code, reply.get_json()["error"]) == (409, "too_many_kept_out")
    assert tab.row(gid)["every"]["out"] == 0 and tab.row(gid)["datasets"] == [kept(app, "a.zarr", tab.user)]


def test_the_row_names_the_last_used_first_and_the_list_all_of_them(site, monkeypatch, tmp_path):
    app, clock, tab = site
    make(tmp_path / "data" / "c.zarr")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    monkeypatch.setattr(every, "READ_SHOWN", 2)
    monkeypatch.setattr(every, "READ_NAMED", 1)
    for name in ("a.zarr", "b.zarr", "c.zarr", "a.zarr"):
        assert reads(agent, name) is True
        clock.on(61)
    row, told = tab.row(gid)["every"], tab.get(f"grants/{gid}/every").get_json()
    last = lambda paths: [os.path.basename(path) for path in paths]          # noqa: E731
    assert last(row["read"]) == ["a.zarr", "c.zarr"] and row["used"] == 3 and last(told["used"]) == ["a.zarr", "c.zarr", "b.zarr"]
    assert len([r for r in tab.get("activity").get_json()["records"] if "for the first time" in r["text"]]) == 1


# ---- a name an agent was told, once its dataset was taken away -----------------------------------------------------------------------

EVERYTHING = {"connections": True, "every_dataset": True, "guides": True}

@pytest.fixture(params=["two added folders", "two granted folders", "the data folder first", "the data folder second"])
def two_of_one_name(request, tmp_path, monkeypatch):
    """``(app, tab, [the first path, the second])``: an agent is told of two datasets that have one name."""
    if request.param == "two granted folders":
        app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent=EVERYTHING)
        access.set_restricted(app.config, "bob", True)
        paths = [make(tmp_path / "data" / side / "lab" / "x.zarr") for side in ("one", "two")]
        for path in paths:
            access.add_grant(app.config, "bob", "dir", str(path.parent), actor="root")
        return app, Tab(app, "a", "bob"), [str(path) for path in paths]
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent=EVERYTHING, admin_data_roots=[str(tmp_path / "more")])
    paths = [make(tmp_path / "more" / side / "lab" / "x.zarr") for side in ("one", "two")]
    for path in paths:
        overlay.update(app.config, lambda o, path=path: o.setdefault("data_roots", []).append(
            {"path": str(path.parent), "added_by": "root", "added_at": "2026-10-11T00:00:00+00:00"}))
    given = [str(path) for path in paths]
    if request.param.startswith("the data folder"):
        make(tmp_path / "data" / "lab" / "x.zarr")
        given[request.param.endswith("second")] = "lab/x.zarr"          # as the page calls it, which is a name of the other one too
    return app, Tab(app, "a"), given


def meaning(app, tab, gid):
    def meant(name):
        with app.app_context():
            return datasets.in_grant(app.config, tab.user, store.read(app.config)["grants"][gid], name)
    return meant


@pytest.mark.parametrize("at_once", [True, False])
def test_a_name_whose_dataset_was_taken_away_never_means_another_one(two_of_one_name, at_once):
    app, tab, (first, second) = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=[first, second] if at_once else [first])
    if not at_once:
        assert decide(tab, gid, "scope", dataset=second, add=True).status_code == 200
    meant, real = meaning(app, tab, gid), {path: datasets.real_of(app.config, path) for path in (first, second)}
    told = ask(agent, "whoami")["datasets"]
    names = {meant(name): name for name in told}
    assert set(names) == set(real.values()), "each name leads to its own dataset"
    first_name, second_name = names[real[first]], names[real[second]]
    assert take_away(tab, gid, first).status_code == 200
    assert reads(agent, first_name) == "not_in_scope", "it was the other one's"
    assert ask(agent, "whoami")["datasets"] == [second_name] and meant(second_name) == real[second]
    assert decide(tab, gid, "scope", dataset=first, add=True).status_code == 200
    assert (meant(first_name), meant(second_name)) == (real[first], real[second]) and sorted(ask(agent, "whoami")["datasets"]) == sorted(told)


def test_a_dataset_given_later_does_not_take_the_name_of_one_taken_away(two_of_one_name):
    app, tab, (first, second) = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=[first])
    [name] = ask(agent, "whoami")["datasets"]
    assert take_away(tab, gid, first).status_code == 200
    assert decide(tab, gid, "scope", dataset=second, add=True).status_code == 200
    [other] = ask(agent, "whoami")["datasets"]
    assert other != name and reads(agent, name) == "not_in_scope" and reads(agent, other) is True


@pytest.mark.parametrize("how", ["taken away", "kept out"])
def test_what_waits_for_a_dataset_ends_with_it_and_passes_to_no_other(two_of_one_name, how):
    app, tab, given = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=given)
    meant, real = meaning(app, tab, gid), [datasets.real_of(app.config, path) for path in given]
    names = {meant(name): name for name in ask(agent, "whoami")["datasets"]}
    first, second = (names[path] for path in real)
    guide = ask(agent, "propose_guide", dataset=first, **WITH_A_DATASET["propose_guide"])
    proposal = ask(agent, "propose_view", dataset=first, **WITH_A_DATASET["propose_view"])
    drawing = ask(agent, "render", dataset=first, **WITH_A_DATASET["render"])
    assert guide["dataset"] == first, "told by the name the agent knows"
    state = tab.poll()
    assert [len(state[what]) for what in ("guides", "proposals", "renders")] == [1, 1, 1]
    done = take_away(tab, gid, given[0]) if how == "taken away" else keep_out(tab, gid, given[0])
    assert done.status_code == 200, done.get_json()
    state = tab.poll()
    assert state["guides"] == state["proposals"] == [] and [r["status"] for r in state["renders"]] == ["declined"]
    assert {ask(agent, "get_guide", guide=guide["guide"]), ask(agent, "get_proposal", proposal=proposal["proposal"]),
            ask(agent, "get_render", id=drawing["id"]), reads(agent, first)} == {"not_in_scope"}
    assert reads(agent, second) is True and meant(second) == real[1]


@pytest.mark.parametrize("spelled", ["as before", "as a path"])
@pytest.mark.parametrize("how", ["taken away", "kept out"])
def test_what_ended_with_a_dataset_stays_ended_when_it_is_given_back_at_once(two_of_one_name, how, spelled):
    app, tab, given = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=given)
    meant, real = meaning(app, tab, gid), datasets.real_of(app.config, given[0])
    [first] = [name for name in ask(agent, "whoami")["datasets"] if meant(name) == real]
    guide = ask(agent, "propose_guide", dataset=first, **WITH_A_DATASET["propose_guide"])["guide"]
    proposal = ask(agent, "propose_view", dataset=first, **WITH_A_DATASET["propose_view"])["proposal"]
    drawing = ask(agent, "render", dataset=first, **WITH_A_DATASET["render"])["id"]
    done = take_away(tab, gid, given[0]) if how == "taken away" else keep_out(tab, gid, given[0])
    assert done.status_code == 200
    assert decide(tab, gid, "scope", dataset=given[0] if spelled == "as before" else real, add=True).status_code == 200
    assert meant(first) == real
    state = tab.poll()
    assert state["guides"] == state["proposals"] == [] and [r["status"] for r in state["renders"]] == ["declined"]
    assert ask(agent, "get_guide", guide=guide)["status"] == ask(agent, "get_proposal", proposal=proposal)["status"] == "withdrawn"
    assert ask(agent, "get_render", id=drawing)["status"] == "declined"


def test_the_rule_gives_no_other_dataset_the_name_of_one_taken_away(two_of_one_name):
    app, tab, (first, second) = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=[first])
    [name] = ask(agent, "whoami")["datasets"]
    assert take_away(tab, gid, first).status_code == 200
    assert decide(tab, gid, "every", every=True).status_code == 200
    assert name not in ask(agent, "whoami")["datasets"] and reads(agent, name) == "not_in_scope"


@pytest.mark.parametrize("told_first", [True, False], ids=["it has asked", "it has not asked"])
def test_an_agent_whose_names_were_never_written_down_keeps_them_when_one_is_taken_away(two_of_one_name, told_first):
    app, tab, (first, second) = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=[first, second])
    store.update(app.config, lambda data: data["grants"][gid].pop("called"))
    meant, real = meaning(app, tab, gid), {path: datasets.real_of(app.config, path) for path in (first, second)}
    with app.app_context():
        told = datasets.names(app.config, tab.user, store.read(app.config)["grants"][gid])
    if told_first:
        assert sorted(ask(agent, "whoami")["datasets"]) == sorted(told.values())
    names = {datasets.real_of(app.config, stored): name for stored, name in told.items()}
    assert take_away(tab, gid, first).status_code == 200
    assert ask(agent, "whoami")["datasets"] == [names[real[second]]] and meant(names[real[second]]) == real[second]
    assert reads(agent, names[real[first]]) == "not_in_scope"


def test_the_page_says_two_datasets_apart_after_one_was_taken_away(two_of_one_name):
    """Activity still names the one that is gone; the row of the other keeps its name, and another agent's row of the first has its own."""
    app, tab, (first, second) = two_of_one_name
    agent, gid, _ = connected(app, tab, datasets=[first, second])
    other, other_gid, _ = connected(app, tab, name="Agent B", datasets=[first])

    def said():
        state = tab.get("state").get_json()
        return state, {row["id"]: [state["dataset_names"][d] for d in row["datasets"]] for row in state["grants"]}
    _, before = said()
    assert len(set(before[gid])) == 2 and before[other_gid] == before[gid][:1]
    assert take_away(tab, gid, first).status_code == 200
    state, after = said()
    assert after == {gid: before[gid][1:], other_gid: before[other_gid]}
    line = next(row for row in state["activity_tail"] if " took " in row["text"])
    said_so = activity.of(app.config, grants.user_key(tab.user), limit=50)[0]
    assert line["dataset_text"] in line["text"]
    if tab.user:
        assert app.config["data_dir"] not in str([row["text"] for row in said_so] + [row.get("dataset") for row in said_so]), "not even in what is kept"
    assert state["dataset_names"][line["dataset"]] == before[gid][0], "the sentence says which one"


def test_a_name_used_under_the_rule_does_not_pass_to_a_dataset_given_later(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent=EVERYTHING, admin_data_roots=[str(tmp_path / "more")])
    mine, later = make(tmp_path / "data" / "lab" / "x.zarr"), make(tmp_path / "more" / "lab" / "x.zarr")
    tab = Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert reads(agent, "lab/x.zarr") is True
    overlay.update(app.config, lambda o: o.setdefault("data_roots", []).append(
        {"path": str(later.parent), "added_by": "root", "added_at": "2026-10-11T00:00:00+00:00"}))
    assert decide(tab, gid, "scope", dataset=str(later), add=True).status_code == 200
    assert meaning(app, tab, gid)("lab/x.zarr") in (None, str(mine)), "never the other one"
    assert meaning(app, tab, gid)("lab/x.zarr (2)") == str(later)
    state, row = tab.poll(), tab.row(gid)
    assert (row["datasets"], row["every"]["read"]) == ([str(later)], [str(mine)])
    assert len({state["dataset_names"][str(path)] for path in (mine, later)}) == 2, "the page says the two apart"
    assert row["agent_calls"] == {str(mine): "lab/x.zarr", str(later): "lab/x.zarr (2)"}, "and what the agent calls each"


def test_an_answer_brings_the_names_of_what_the_row_shows_as_used_however_many_there_are(site, tmp_path):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    for n in range(every.READ_SHOWN + 1):
        make(tmp_path / "data" / f"s{n}" / "x.zarr")
    look_again()
    for n in range(every.READ_SHOWN + 1):
        assert reads(agent, f"s{n}/x.zarr") is True
    reply = decide(tab, gid, "every", every=True)
    assert reply.status_code == 200, reply.get_json()
    row = reply.get_json()
    assert len(row["every"]["read"]) == every.READ_SHOWN < row["every"]["used"]
    state = tab.poll()
    told = {path: row["dataset_names"][path] for path in row["every"]["read"]}
    assert len(set(told.values())) == every.READ_SHOWN and told == {path: state["dataset_names"][path] for path in told}


@pytest.mark.parametrize("off", [False, True], ids=["the rule on", "switched off since"])
@pytest.mark.parametrize("listed", [True, False], ids=["listed", "never listed"])
def test_a_name_the_agent_was_only_shown_under_the_rule_does_not_pass_to_a_dataset_given_later(tmp_path, monkeypatch, listed, off):
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent=EVERYTHING, admin_data_roots=[str(tmp_path / "more")])
    mine, later = make(tmp_path / "data" / "lab" / "x.zarr"), make(tmp_path / "more" / "lab" / "x.zarr")
    tab = Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    if listed:
        assert "lab/x.zarr" in ask(agent, "whoami")["datasets"]
    if off:
        assert decide(tab, gid, "every", every=False).status_code == 200
    overlay.update(app.config, lambda o: o.setdefault("data_roots", []).append(
        {"path": str(later.parent), "added_by": "root", "added_at": "2026-10-11T00:00:00+00:00"}))
    assert decide(tab, gid, "scope", dataset=str(later), add=True).status_code == 200
    name = "lab/x.zarr (2)" if listed else "lab/x.zarr"
    assert name in ask(agent, "whoami")["datasets"] and meaning(app, tab, gid)(name) == str(later)
    if listed:
        assert meaning(app, tab, gid)("lab/x.zarr") in (None, str(mine)), "never the other one"


def test_a_dataset_of_the_rules_own_list_keeps_its_name_when_it_is_given(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent=EVERYTHING)
    mine, tab = make(tmp_path / "data" / "lab" / "x.zarr"), Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert "lab/x.zarr" in ask(agent, "whoami")["datasets"]
    assert decide(tab, gid, "scope", dataset=str(mine), add=True).status_code == 200
    assert meaning(app, tab, gid)("lab/x.zarr") == str(mine)


def test_the_rule_does_not_list_a_folder_granted_later_by_the_names_of_one_taken_back(tmp_path, monkeypatch):
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent=EVERYTHING)
    access.set_restricted(app.config, "bob", True)
    first, second = (make(tmp_path / "data" / side / "lab" / "x.zarr") for side in ("one", "two"))
    access.add_grant(app.config, "bob", "dir", str(first.parent), actor="root")
    tab = Tab(app, "a", "bob")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert ask(agent, "whoami")["datasets"] == ["lab/x.zarr"]
    assert access.remove_grant(app.config, "bob", str(first.parent))
    look_again()
    access.add_grant(app.config, "bob", "dir", str(second.parent), actor="root")
    assert ask(agent, "whoami")["datasets"] == [] and reads(agent, "lab/x.zarr") == "not_in_scope"
    assert decide(tab, gid, "scope", dataset="lab/x.zarr", add=True).status_code == 200, "the page's own name"
    assert ask(agent, "whoami")["datasets"] == ["lab/x.zarr (2)"]
    assert meaning(app, tab, gid)("lab/x.zarr (2)") == str(second) and meaning(app, tab, gid)("lab/x.zarr") is None


@pytest.mark.parametrize("given", ["data", "./data", "../HERE/data"])
def test_the_rule_reaches_the_datasets_of_a_relative_data_folder(tmp_path, monkeypatch, given):
    monkeypatch.chdir(tmp_path)
    app, _ = agent_keys.world(tmp_path, monkeypatch, agent=EVERYTHING)
    app.config["data_dir"] = given.replace("HERE", tmp_path.name)
    path = make(tmp_path / "data" / "lab" / "x.zarr")
    tab = Tab(app, "a")
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert "lab/x.zarr" in ask(agent, "whoami")["datasets"] and reads(agent, "lab/x.zarr") is True
    opened = f"{app.config['data_dir']}/lab/x.zarr"
    row = next(row for row in tab.get(f"state?open={opened}").get_json()["grants"] if row["id"] == gid)
    assert row["is_open"], "as the page's own list spells it"
    assert take_away(tab, gid, opened).status_code == 200
    assert reads(agent, "lab/x.zarr") == "not_in_scope"
    assert str(path) not in str(ask(agent, "whoami"))


def test_the_row_says_whether_an_agent_under_the_rule_may_read_the_open_dataset(site):
    app, clock, tab = site
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    _, plain, _ = connected(app, tab, name="Agent B", datasets=["b.zarr"])

    def is_open(opened):
        return {row["id"]: row["is_open"] for row in tab.get(f"state?open={opened}").get_json()["grants"]}
    assert is_open("a.zarr") == {gid: True, plain: False} and is_open("b.zarr") == {gid: True, plain: True}
    assert is_open("none.zarr") == {gid: False, plain: False}
    assert reads(agent, "a.zarr") is True
    assert take_away(tab, gid, "a.zarr").status_code == 200
    assert is_open("a.zarr") == {gid: False, plain: False}, "taken away"
    assert decide(tab, gid, "every", every=False).status_code == 200
    assert is_open("b.zarr") == {gid: False, plain: True}, "the rule is off"


# ---- "Take away" of what the row shows, whether or not the user can still open it ----------------------------------------------------

@pytest.fixture
def granted_folders(tmp_path, monkeypatch):
    """``(app, tab, paths, grant, take_back)``: bob is restricted and has the folders "one" and "two", each with a dataset of the same name."""
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent=EVERYTHING)
    access.set_restricted(app.config, "bob", True)
    paths = [str(make(tmp_path / "data" / "top" / side / "lab" / "x.zarr")) for side in ("one", "two")]

    def grant(path):
        access.add_grant(app.config, "bob", "dir", os.path.dirname(path), actor="root")
        look_again()

    def take_back(path):
        assert access.remove_grant(app.config, "bob", os.path.dirname(path))
        look_again()
    for path in paths:
        grant(path)
    return app, Tab(app, "a", "bob"), paths, grant, take_back


def told_done(app, tab):
    return [row["text"] for row in activity.of(app.config, grants.user_key(tab.user), limit=50)[0] if " took " in row["text"]]


@pytest.mark.parametrize("rule", [False, True], ids=["by name alone", "with the rule"])
@pytest.mark.parametrize("lost", [[1], [0, 1]], ids=["one of two taken back", "both taken back"])
def test_a_dataset_the_user_can_no_longer_open_is_taken_away_for_good(granted_folders, rule, lost):
    app, tab, paths, grant, take_back = granted_folders
    agent, gid, _ = connected(app, tab, datasets=paths, **({"every": True} if rule else {}))
    called = ask(agent, "whoami")["datasets"]
    for n in lost:
        take_back(paths[n])
    row = tab.row(gid)["datasets"]
    assert len(set(row)) == 2
    assert take_away(tab, gid, row[1]).status_code == 200
    assert store.read(app.config)["grants"][gid]["datasets"] == [paths[0]] and len(told_done(app, tab)) == 1
    for n in lost:
        grant(paths[n])
    assert [name for name in called if reads(agent, name) is True] == ["one/lab/x.zarr"], "nor when the folder is granted again"


def test_one_used_under_the_rule_is_kept_out_though_the_user_can_no_longer_open_it(granted_folders):
    app, tab, paths, grant, take_back = granted_folders
    take_back(paths[1])
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert reads(agent, "lab/x.zarr") is True
    take_back(paths[0])
    [name] = tab.row(gid)["every"]["read"]
    assert take_away(tab, gid, name).status_code == 200
    assert [row["path"] for row in store.read(app.config)["grants"][gid]["every"]["out"]] == [paths[0]]
    grant(paths[0])
    assert reads(agent, "lab/x.zarr") != True and ask(agent, "whoami")["datasets"] == []          # noqa: E712


@pytest.mark.parametrize("rule", [False, True], ids=["by name alone", "with the rule"])
def test_take_away_of_what_the_agent_does_not_have_is_refused_and_not_told_as_done(site, rule):
    app, _, tab = site
    _, gid, _ = connected(app, tab, **({"every": True} if rule else {}))
    reply = take_away(tab, gid, "b.zarr")          # it was neither given by name nor used
    assert (reply.status_code, reply.get_json()["error"]) == (404, "dataset_not_in_grant")
    kept_now = store.read(app.config)["grants"][gid]
    assert not (kept_now.get("every") or {}).get("out") and told_done(app, tab) == []
    for again in (False, True):          # pressed in two tabs
        reply = take_away(tab, gid, "a.zarr")
        assert reply.status_code == (404 if again else 200)


def stored(app, gid):
    return store.read(app.config)["grants"][gid]


def test_a_mark_is_one_dataset_of_one_agent(granted_folders):
    app, tab, paths, _, take_back = granted_folders
    _, gid, _ = connected(app, tab, datasets=paths)
    _, other, _ = connected(app, tab, name="second", datasets=paths)
    for path in paths:
        take_back(path)
    marks, theirs = tab.row(gid)["marks"], tab.row(other)["marks"]
    assert list(marks) == tab.row(gid)["datasets"] and len({*marks.values(), *theirs.values()}) == 4, "another agent's marks are others"
    refused = [decide(tab, gid, "scope", mark=mark, remove=True) for mark in (theirs["x.zarr"], "0" * 16)]
    assert [(r.status_code, r.get_json()) for r in refused] == [(404, {"error": "dataset_not_in_grant"})] * 2, "the same words for both"
    assert stored(app, gid)["datasets"] == paths == stored(app, other)["datasets"]
    assert decide(tab, gid, "scope", mark=marks["x.zarr"], remove=True).status_code == 200
    assert tab.row(gid)["datasets"] == ["x.zarr (2)"], "the other agent has both still"
    late = decide(tab, gid, "scope", "old", mark=marks["x.zarr"], remove=True)
    assert late.status_code == 404 and stored(app, gid)["datasets"] == [paths[1]], "an old page's press does not reach the other one"


def test_an_old_mark_means_the_same_dataset_after_it_was_given_back(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, datasets=["a.zarr", "b.zarr"])
    row = tab.row(gid)
    assert take_away(tab, gid, "a.zarr").status_code == 200
    assert decide(tab, gid, "scope", dataset="a.zarr", add=True).status_code == 200
    assert decide(tab, gid, "scope", "old", mark=row["marks"][kept(app, "a.zarr", tab.user)], remove=True).status_code == 200
    assert reads(agent, "a.zarr") == "not_in_scope" and reads(agent, "b.zarr") is True


def test_the_way_back_is_the_one_pressed_though_the_user_can_no_longer_open_them(granted_folders):
    app, tab, paths, grant, take_back = granted_folders
    agent, gid, _ = connected(app, tab, datasets=[], every=True)
    assert keep_out(tab, gid, "one/lab/x.zarr", "two/lab/x.zarr").status_code == 200
    for path in paths:
        take_back(path)
    told = tab.get(f"grants/{gid}/every").get_json()
    assert told["out"] == ["x.zarr", "x.zarr (2)"] == list(told["marks"])
    assert let_back(tab, gid, "x.zarr (2)").status_code == 200
    assert [row["path"] for row in stored(app, gid)["every"]["out"]] == [paths[0]]
    grant(paths[1])
    assert ask(agent, "whoami")["datasets"] == ["lab/x.zarr"] and reads(agent, "lab/x.zarr") is True
    take_back(paths[1])
    grant(paths[0])
    assert ask(agent, "whoami")["datasets"] == [], "the other one stays out"


def test_neither_mark_nor_key_is_told_to_the_agent_and_the_key_to_nobody(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab, every=True)
    assert reads(agent, "b.zarr") is True
    row, key = tab.row(gid), stored(app, gid)["mark_key"]
    assert len(row["marks"]) == 2 and all(hashlib.sha256(path.encode()).hexdigest()[:16] != mark for path, mark in row["marks"].items())
    told = "".join(str(ask(agent, tool, **args)) for tool, args in (("whoami", {}), ("get_view", {}), ("describe_dataset", {"dataset": "a.zarr"})))
    assert not [mark for mark in row["marks"].values() if mark in told] and key not in told
    assert take_away(tab, gid, "a.zarr").status_code == 200
    page = tab.get("state").get_data(as_text=True) + tab.get(f"grants/{gid}/every").get_data(as_text=True) + tab.get("activity").get_data(as_text=True)
    assert key not in page and key not in str(activity.of(app.config, grants.user_key(tab.user), limit=50))


def test_a_grant_of_an_earlier_version_gets_its_marks(site):
    app, _, tab = site
    agent, gid, _ = connected(app, tab)
    store.update(app.config, lambda data: data["grants"][gid].pop("mark_key") and None)
    assert take_away(tab, gid, "a.zarr").status_code == 200 and reads(agent, "a.zarr") == "not_in_scope"


@pytest.mark.parametrize("lost", [[0], [1], [0, 1]], ids=["first", "second", "both"])
def test_images_and_keep_out_of_one_the_user_can_no_longer_open_are_refused_or_reach_that_one(granted_folders, lost):
    app, tab, paths, _, take_back = granted_folders
    _, gid, _ = connected(app, tab, datasets=paths, every=True)
    for n in lost:
        take_back(paths[n])
    for n, name in enumerate(tab.row(gid)["datasets"]):
        before = {path: dict(scope) for path, scope in stored(app, gid)["scopes"].items()}
        reply = decide(tab, gid, "scope", dataset=name, images="off")
        changed = [path for path, scope in stored(app, gid)["scopes"].items() if scope != before[path]]
        assert (reply.status_code, changed) == ((404, []) if n in lost else (200, [paths[n]]))
        if n in lost:
            assert keep_out(tab, gid, name).status_code == 400 and stored(app, gid)["every"]["out"] == [] and stored(app, gid)["datasets"] == paths
