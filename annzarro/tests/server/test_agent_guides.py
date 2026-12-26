"""Guides (design 0.10.0, F5): the two tools, the store's states and the page routes."""
import json

import pytest

from annzarro.server import access
from annzarro.server.agent import grants, guides, limits
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call, on_disk

PAGE, OTHER = "0123456789abcdef", "fedcba9876543210"
ON = {"connections": True, "guides": True}


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


class World:
    def __init__(self, tmp_path, auth=False, agent=ON, datasets=("a.zarr",)):
        self.app, self.data = make_world(tmp_path, auth=auth, agent=agent), tmp_path / "data"
        self.page, self.client = Page(self.app, "alice"), self.app.test_client()
        self.token, self.gid = allowed(self.page, datasets=datasets)

    def propose(self, token=None, **args):
        return call(self.client, token or self.token, "propose_guide", {"dataset": "a.zarr", "title": "Colors", "controls": ["plot.options"],
                                                                        "texts": ["Open it."], **args})

    def made(self, token=None, **args):
        payload, is_error = self.propose(token, **args)
        assert not is_error, payload
        return payload["guide"]

    def refused(self, code, **args):
        payload, is_error = self.propose(**args)
        assert is_error and payload["error"] == code, payload

    def status(self, gid, token=None):
        payload, is_error = call(self.client, token or self.token, "get_guide", {"guide": gid})
        assert not is_error, payload
        return payload["status"]

    def shown(self):
        return {g["id"]: g["status"] for g in self.page.get("state").get_json()["guides"]}

    def post(self, gid, op, body=None, page=None):
        return (page or self.page).post(f"guides/{gid}/{op}", body)

    def start(self, gid, page=PAGE, dataset="a.zarr"):
        return self.post(gid, "start", {"page": page, "dataset": dataset})


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_a_guide_waits_is_started_and_ends(world):
    gid = world.made(controls=["points.x", "plot.options"], texts=["One.", "Two."], panels=["cell-plot-a", ""])
    [card] = world.page.get("state").get_json()["guides"]
    assert card["steps"] == [{"control": "points.x", "panel": "cell-plot-a", "text": "One."}, {"control": "plot.options", "panel": None, "text": "Two."}]
    assert world.start(gid).get_json() == {"status": "running"}
    assert world.shown() == {gid: "running"} and world.status(gid) == "running"
    assert world.post(gid, "end", {"page": PAGE, "done": True}).get_json() == {"status": "done"}
    assert world.shown() == {} and world.status(gid) == "done"


def test_a_guide_is_declined_and_not_started_after(world):
    gid = world.made()
    assert world.post(gid, "decline").status_code == 200 and world.status(gid) == "declined"
    late = world.start(gid)
    assert late.status_code == 409 and late.get_json() == {"error": "not_waiting", "status": "declined"}


def test_guides_are_off_unless_switched_on(tmp_path):
    world = World(tmp_path, agent={"connections": True})
    world.refused("guides_off")
    assert world.page.get("state").get_json()["guides"] == []


@pytest.mark.parametrize("name", ["agents.allow", "btn-agents", "", "plot.options ", "PLOT.OPTIONS", "#btn-save-session", 'plot.options"], [id="x',
                                  "view.undo", "add.gene-set", "table.export-csv", "__proto__", "constructor", "plot.options\n"])
def test_no_name_outside_the_list_is_taken(world, name):
    world.refused("bad_arguments", controls=[name])
    assert world.shown() == {}


@pytest.mark.parametrize("more", [{"controls": [], "texts": []}, {"controls": ["plot.3d"] * 6, "texts": ["x"] * 6}, {"texts": ["a", "b"]},
                                  {"panels": ["a", "b"]}, {"panels": ['a"] .x']}, {"texts": [""]}, {"texts": ["\u200b \x07"]}, {"texts": ["x" * 301]},
                                  {"texts": ["a\nb\nc\nd\ne"]}, {"title": "x" * 81}, {"title": " "}, {"controls": ["header.focused-gene"], "panels": ["cell-plot-a"]}])
def test_a_guide_out_of_its_bounds_is_refused_and_nothing_is_kept(world, more):
    world.refused("bad_arguments", **more)
    assert world.shown() == {}


def test_a_text_loses_what_cannot_be_seen_and_keeps_its_lines(world):
    world.made(texts=["Now\u202e press\x07\nthis"])
    [card] = world.page.get("state").get_json()["guides"]
    assert card["steps"][0]["text"] == "Now press\nthis"


def test_a_newer_guide_replaces_a_waiting_one_and_never_a_running_one(world):
    first = world.made()
    second = world.made()
    assert world.shown() == {second: "waiting"} and world.status(first) == "superseded"
    world.start(second)
    world.refused("guide_running")
    assert world.shown() == {second: "running"}


def test_two_agents_guides_run_one_at_a_time_in_a_page(world):
    token, _ = allowed(world.page, name="Second")
    first, second = world.made(), world.made(token)
    assert world.start(first).status_code == 200
    late = world.start(second)
    assert late.status_code == 409 and late.get_json()["error"] == "one_at_a_time"
    assert world.start(second, OTHER).status_code == 200          # another tab


def test_only_the_page_that_runs_a_guide_ends_it(world):
    gid = world.made()
    world.start(gid)
    assert world.post(gid, "end", {"page": OTHER, "done": True}).get_json() == {"status": "running"}
    assert world.shown() == {gid: "running"}


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("how", ["pause", "pause-all", "revoke"])
def test_a_guide_of_a_paused_or_revoked_agent_is_gone_at_the_next_answer(world, started, how):
    gid = world.made()
    if started:
        world.start(gid)
    path, body = ("pause-all", {"paused": True}) if how == "pause-all" else (f"grants/{world.gid}/{how}", None)
    assert world.page.post(path, body).status_code == 200
    assert world.shown() == {}
    assert world.start(gid).status_code == 409


def test_a_pause_changes_the_states_tag(world):
    gid = world.made()
    world.start(gid)
    before = world.page.get("state").headers["ETag"]
    world.post(gid, "end", {"page": PAGE, "done": False})
    assert world.page.get("state").headers["ETag"] != before


def test_a_guide_lapses(world, monkeypatch):
    gid = world.made()
    now = guides.clock()
    monkeypatch.setattr(guides, "clock", lambda: now + guides.EXPIRES_S + 1)
    assert world.shown() == {} and world.status(gid) == "expired"


def test_a_guide_needs_a_dataset_of_the_agents(world):
    world.refused("not_in_scope", dataset="b.zarr")


def test_another_users_guide_is_not_found(tmp_path):
    world = World(tmp_path, auth=True)
    gid, bob = world.made(), Page(world.app, "bob")
    for op, body in (("start", {"page": PAGE}), ("decline", None), ("end", {"page": PAGE, "done": False})):
        assert world.post(gid, op, body, page=bob).status_code == 404
    assert bob.get("state").get_json()["guides"] == [] and world.shown() == {gid: "waiting"}
    theirs, _ = allowed(bob, name="Bobs")
    payload, is_error = call(world.client, theirs, "get_guide", {"guide": gid})
    assert is_error and payload["error"] == "not_found"


def test_an_agent_cannot_reach_the_page_routes(world):
    gid = world.made()
    for op in ("start", "decline", "end"):
        reply = world.client.post(f"/api/v1/agent/guides/{gid}/{op}", json={"page": PAGE, "done": True}, headers={"Authorization": f"Bearer {world.token}"})
        assert reply.status_code in (401, 403), (op, reply.status_code)
    assert world.shown() == {gid: "waiting"}


@pytest.mark.parametrize("op,body", [("start", {}), ("start", {"page": "x"}), ("start", {"page": PAGE, "more": 1}), ("decline", {"why": "no"}),
                                     ("end", {"page": PAGE}), ("end", {"page": PAGE, "done": "yes"})])
def test_a_body_out_of_its_shape_is_refused(world, op, body):
    gid = world.made()
    assert world.post(gid, op, body).status_code == 400 and world.shown() == {gid: "waiting"}


def test_the_agent_is_not_told_which_step_the_user_is_at(world):
    gid = world.made()
    world.start(gid)
    payload, _ = call(world.client, world.token, "get_guide", {"guide": gid})
    assert set(payload) == {"guide", "dataset", "status", "created", "expires", "why", "next"}


def test_the_store_is_closed_to_others_and_forgets_a_user(world):
    world.made()
    path = guides.root_dir(world.app.config) / "index.json"
    assert path.stat().st_mode & 0o077 == 0 and path.parent.stat().st_mode & 0o077 == 0
    guides.forget_user(world.app.config, grants.user_key(None))
    assert json.loads(path.read_text(encoding="utf-8"))["guides"] == {}


def test_ended_guides_do_not_pile_up(world, monkeypatch):
    monkeypatch.setattr(guides, "KEEP_PER_USER", 3)
    for _ in range(6):
        world.post(world.made(), "decline")
    assert len(json.loads((guides.root_dir(world.app.config) / "index.json").read_text(encoding="utf-8"))["guides"]) <= 3


@pytest.mark.parametrize("how", ["done", "ended", "declined", "superseded", "withdrawn", "expired"])
def test_an_ended_guide_keeps_nothing_of_what_the_agent_wrote(world, monkeypatch, how):
    gid = world.made(title="Quokka title", texts=["Quokka text."])
    if how in ("done", "ended"):
        world.start(gid)
        world.post(gid, "end", {"page": PAGE, "done": how == "done"})
    elif how == "declined":
        world.post(gid, "decline")
    elif how == "superseded":
        world.made()
    elif how == "withdrawn":
        world.page.post(f"grants/{world.gid}/pause")
        world.shown()
    else:
        now = guides.clock()
        monkeypatch.setattr(guides, "clock", lambda: now + guides.EXPIRES_S + 1)
        world.shown()
    row = guides._load(world.app.config)["guides"][gid]
    assert row["status"] == how and "Quokka" not in json.dumps(row)


def test_the_dataset_in_the_card_is_the_users_own(world):
    world.made()
    [card] = world.page.get("state").get_json()["guides"]
    assert card["dataset"] == on_disk(world.app, "a.zarr")


@pytest.mark.parametrize("started", [False, True])
def test_a_guide_ends_when_its_datasets_link_is_pointed_at_another_file(tmp_path, started):
    world, data = World(tmp_path), tmp_path / "data"
    (data / "a.zarr").rename(data / "old.zarr")
    (data / "a.zarr").symlink_to(data / "old.zarr", target_is_directory=True)
    gid = world.made()
    if started:
        assert world.start(gid).status_code == 200
    assert world.status(gid) == ("running" if started else "waiting")
    (data / "a.zarr").unlink()
    (data / "a.zarr").symlink_to(data / "b.zarr", target_is_directory=True)
    assert world.shown() == {}
    told, _ = call(world.client, world.token, "get_guide", {"guide": gid})
    assert (told["status"], told["why"]) == ("withdrawn", "Another file lies at the dataset's place now.")
    assert world.status(world.made()) == "waiting", "the agent goes on with what lies there now"


@pytest.mark.parametrize("opened", ["b.zarr", None, "", "gone.zarr", "x" * 900])
def test_a_guide_starts_only_where_its_dataset_is_the_open_one(world, opened):
    gid = world.made()
    reply = world.start(gid, dataset=opened)
    assert reply.status_code == 409 and reply.get_json() == {"error": "other_dataset", "next": "Another dataset is open now. Choose again how to start the guide."}
    assert world.shown() == {gid: "waiting"}
    assert world.post(gid, "start", {"page": PAGE}).status_code == 409, "a page that does not say what is open"
    assert world.start(gid, dataset=str(world.data / "a.zarr")).status_code == 200, "by another spelling it is the same"


def test_start_here_needs_the_word_and_an_open_dataset(world):
    gid = world.made()
    for body in ({"dataset": "b.zarr"}, {"dataset": "b.zarr", "here": False}, {"dataset": None, "here": True}, {"dataset": "", "here": True}, {"here": True}):
        assert world.post(gid, "start", {"page": PAGE, **body}).status_code == 409, body
    assert world.post(gid, "start", {"page": PAGE, "dataset": "b.zarr", "here": "yes"}).status_code == 400
    assert world.shown() == {gid: "waiting"}
    assert world.post(gid, "start", {"page": PAGE, "dataset": "b.zarr", "here": True}).status_code == 200
    assert world.shown() == {gid: "running"}


def test_an_agent_does_not_hear_that_its_guide_was_started_over_another_dataset(world):
    def heard(**started):
        gid = world.made()
        out = []
        for op, body in (("start", {"page": PAGE, **started}), ("end", {"page": PAGE, "done": True})):
            assert world.post(gid, op, body).status_code == 200
            told, _ = call(world.client, world.token, "get_guide", {"guide": gid})
            out.append({k: v for k, v in told.items() if k not in ("guide", "created", "expires")})
        return out
    there, here = heard(dataset="a.zarr"), heard(dataset="b.zarr", here=True)
    assert there == here and [t["status"] for t in here] == ["running", "done"]
    assert "b.zarr" not in json.dumps(here)


def test_a_guide_started_here_ends_when_its_agent_loses_the_guides_own_dataset(world):
    gid = world.made()
    assert world.post(gid, "start", {"page": PAGE, "dataset": "b.zarr", "here": True}).status_code == 200
    (world.data / "a.zarr").rename(world.data / "gone")
    (world.data / "a.zarr").symlink_to(world.data / "b.zarr", target_is_directory=True)
    assert world.shown() == {}


def test_a_guides_row_says_whether_its_dataset_is_the_open_one(world):
    gid = world.made()
    said = {opened: world.page.get("state" + opened).get_json()["guides"][0]["is_open"] for opened in ("", "?open=a.zarr", "?open=b.zarr", f"?open={world.data / 'a.zarr'}")}
    assert said == {"": False, "?open=a.zarr": True, "?open=b.zarr": False, f"?open={world.data / 'a.zarr'}": True}
    assert world.shown() == {gid: "waiting"}


def test_the_state_names_a_guides_dataset_as_the_page_does_and_tells_a_restricted_user_no_whole_path(tmp_path):
    world = World(tmp_path, auth=True)
    world.made()
    state = world.page.get("state").get_json()
    assert state["dataset_names"][state["guides"][0]["dataset"]] == "a.zarr"
    access.set_restricted(world.app.config, "alice", True)
    access.add_grant(world.app.config, "alice", "dir", str(world.data), actor="root")
    reply = world.page.get("state")
    [card] = reply.get_json()["guides"]
    assert str(tmp_path) not in reply.get_data(as_text=True) and card["dataset"] == "data/a.zarr"
