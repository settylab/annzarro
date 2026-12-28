"""Whether what an agent asks for is of the dataset the page has open is judged by the server, by the real files, for each row of the state, at
Accept and at a result. No name and no part of a path decides it."""
import os

import pytest

from annzarro.server import access
from annzarro.server.agent import datasets, store
from annzarro.tests.server import agent_keys
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.agent_keys import connected
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_agent_proposals import RECORD, TILE, doc
from annzarro.tests.server.test_agent_told_names import ask, two  # noqa: F401 (two is a fixture)

SUBSET = {"requested": None, "applied": None, "n": 3, "n_total": 4}


def proposal_of(app, tab, given, which, **more):
    """``(agent, grant id, proposal id, its sha256)``: an agent that has only the one dataset proposes for it."""
    agent, gid, _ = connected(app, tab, datasets=[given[which]], **more)
    [name] = ask(agent, "whoami")["datasets"]
    pid = ask(agent, "propose_view", dataset=name, set=doc(), mode="replace", description="Two.", reason="To see.")["proposal"]
    return agent, gid, pid, tab.get(f"proposals/{pid}").get_json()["sha256"]


def held_against(tab, opened):
    """``{section: [is_open of each row]}`` of the state of a page that has ``opened`` open."""
    asked = {"page": tab.page, "load": tab.load, **({} if opened is None else {"open": opened})}
    state = tab.client.get("/api/v1/agent/state", query_string=asked, headers=tab.headers).get_json()
    return {key: [row["is_open"] for row in state[key]] for key in ("grants", "renders", "proposals")}


@pytest.mark.parametrize("which", [0, 1], ids=["for the first", "for the second"])
def test_each_row_says_whether_its_dataset_is_the_open_one(two, which):  # noqa: F811
    app, tab, given = two
    agent, _, _, _ = proposal_of(app, tab, given, which)
    ask(agent, "render", dataset=ask(agent, "whoami")["datasets"][0], set=doc(), reason="To see.")
    for n, opened in enumerate(given):
        assert held_against(tab, opened) == dict.fromkeys(("grants", "renders", "proposals"), [n == which])
    for nothing in (None, "", "x.zarr", "/lab/x.zarr", "https://example.org/lab/x.zarr", "a\x00b"):
        assert held_against(tab, nothing) == dict.fromkeys(("grants", "renders", "proposals"), [False]), nothing


@pytest.mark.parametrize("auto", [False, True], ids=["by the user", "without asking"])
@pytest.mark.parametrize("which", [0, 1], ids=["for the first", "for the second"])
def test_a_proposal_is_accepted_only_on_its_own_dataset(two, which, auto):  # noqa: F811
    app, tab, given = two
    _, gid, pid, sha256 = proposal_of(app, tab, given, which)
    if auto:
        app.config["agent"] = {**app.config["agent"], "max_level": "change"}
        reply = tab.post(f"grants/{gid}/level", {"level": "change", "page": tab.load, "version": tab.row(gid)["version"]})
        assert reply.status_code == 200, reply.get_data()
    body = {"sha256": sha256, "page": tab.load, "auto": auto, **({"filters": {}, "names_compared": True} if auto else {})}
    for wrong in ({}, {"dataset": None}, {"dataset": given[1 - which]}, {"dataset": "x.zarr"}):
        reply = tab.post(f"proposals/{pid}/accept", {**body, **wrong})
        assert (reply.status_code, reply.get_json()["error"]) == (409, "other_dataset"), wrong
        assert reply.get_json()["next"] == "The open dataset changed, so nothing was done. Choose again on the card."
    assert tab.get(f"proposals/{pid}").get_json()["status"] == "pending"
    status = lambda: tab.get(f"proposals/{pid}").get_json()["status"]  # noqa: E731
    assert tab.post(f"proposals/{pid}/accept", {**body, "dataset": given[which]}).get_json() == ({"status": "pending", "filters": []} if auto else {"status": "accepted"})
    if auto:                # accepted once the page says that it is on screen, and it can say so of the proposal's own dataset only
        said = {"sha256": sha256, "page": tab.load, "phase": "accepted"}
        for wrong in ({}, {"dataset": given[1 - which]}):
            assert tab.post(f"proposals/{pid}/result", {**said, **wrong}).get_json() == {"kept": False} and status() == "pending"
        assert tab.post(f"proposals/{pid}/result", {**said, "dataset": given[which]}).get_json() == {"kept": True}
    assert status() == "accepted"


@pytest.mark.parametrize("which", [0, 1], ids=["for the first", "for the second"])
def test_an_agent_reads_nothing_of_a_dataset_it_was_not_given_in_a_result(two, which):  # noqa: F811
    app, tab, given = two
    agent, _, pid, sha256 = proposal_of(app, tab, given, which)
    body = {"sha256": sha256, "page": tab.load, "panels": {TILE: RECORD}, "subset": SUBSET}
    before = ask(agent, "get_proposal", proposal=pid)
    for phase in ("preview", "accepted"):
        for wrong in ({}, {"dataset": given[1 - which]}):
            assert tab.post(f"proposals/{pid}/result", {**body, "phase": phase, **wrong}).get_json() == {"kept": False}
    assert ask(agent, "get_proposal", proposal=pid) == before
    assert tab.post(f"proposals/{pid}/result", {**body, "phase": "preview", "dataset": given[which]}).get_json() == {"kept": True}
    own = ask(agent, "get_proposal", proposal=pid)
    assert own["reviewing"] and own["result"]["panels"]
    # a Discard says nothing of what is open: it is taken from any page, and without what came with it
    assert tab.post(f"proposals/{pid}/result", {**body, "phase": "discarded", "dataset": given[1 - which]}).get_json() == {"kept": True}
    after = ask(agent, "get_proposal", proposal=pid)
    assert not after["reviewing"] and not (after["result"] or {}).get("subset") and not (after["result"] or {}).get("panels")


def test_one_dataset_has_many_spellings_and_a_link_is_what_it_leads_to(tmp_path, two):  # noqa: F811
    app, tab, given = two
    with app.app_context():
        real = [datasets.resolve(app.config, tab.user, path) for path in given]
        same = lambda stored, opened: datasets.is_open(app.config, tab.user, stored, opened)  # noqa: E731
        if datasets.restricted(tab.user):
            assert same(real[0], given[0]) and not same(real[1], given[0])
            return
        link = tmp_path / "data" / "linked.zarr"
        link.symlink_to(real[0])
        for opened in (real[0], "linked.zarr", str(link), os.path.join(os.path.dirname(real[0]), "..", "lab", "x.zarr")):
            assert same(given[0], opened) and not same(given[1], opened), opened
        link.unlink()
        link.symlink_to(real[1])
        assert same(given[1], "linked.zarr") and not same(given[0], "linked.zarr")


def test_another_open_dataset_is_another_answer(two):  # noqa: F811
    app, tab, given = two
    proposal_of(app, tab, given, 0)
    path = "/api/v1/agent/state"
    tags = {}
    for opened in given:
        asked = {"page": tab.page, "load": tab.load, "open": opened}
        tags[opened] = tab.client.get(path, query_string=asked, headers=tab.headers).headers["ETag"]
        again = tab.client.get(path, query_string=asked, headers={**tab.headers, "If-None-Match": tags[opened]})
        assert again.status_code == 304
    asked = {"page": tab.page, "load": tab.load, "open": given[1]}
    assert tab.client.get(path, query_string=asked, headers={**tab.headers, "If-None-Match": tags[given[0]]}).status_code == 200


def test_a_file_that_could_not_be_reached_once_is_told_as_soon_as_it_can(two):  # noqa: F811
    """The answers are part of the tag: what is said of the open dataset does not stand on because nothing else changed."""
    app, tab, given = two
    proposal_of(app, tab, given, 0)
    with app.app_context():
        path = datasets.resolve(app.config, tab.user, given[0])
    asked = {"page": tab.page, "load": tab.load, "open": given[0]}

    def poll(tag=None):
        return tab.client.get("/api/v1/agent/state", query_string=asked, headers={**tab.headers, **({"If-None-Match": tag} if tag else {})})
    there = poll()
    assert [row["is_open"] for row in there.get_json()["proposals"]] == [True]
    os.rename(path, path + ".away")
    grant = poll(there.headers["ETag"])
    assert grant.status_code == 200 and [row["is_open"] for row in grant.get_json()["grants"]] == [False]
    os.rename(path + ".away", path)
    back = poll(grant.headers["ETag"])
    assert back.status_code == 200 and [row["is_open"] for row in back.get_json()["grants"]] == [True]


def test_a_short_text_an_earlier_version_kept_is_not_the_name_a_restricted_user_is_shown(tmp_path, monkeypatch):
    """A row's text is what AnnZarro kept, and the page's is what the user is shown: the same letters may be two datasets."""
    app, _ = agent_keys.world(tmp_path, monkeypatch, auth=True, agent={"connections": True})
    first, other = (tmp_path / "data" / side / "x.zarr" for side in ("lab", "one/lab"))
    for path in (first, other):
        make_rich_store(path, zarr2=True)
    tab, name = agent_keys.Tab(app, "a", "bob"), "lab/x.zarr"
    _, gid, _ = connected(app, tab, datasets=[name])

    def shorten(data):
        grant = data["grants"][gid]
        grant.update(datasets=[name], called={name: name}, scopes={name: next(iter(grant["scopes"].values()))})
    store.update(app.config, shorten)
    assert held_against(tab, name)["grants"] == [True], "for everybody else a short text goes on from the data directory"
    access.set_restricted(app.config, "bob", True)
    access.add_grant(app.config, "bob", "dir", str(other.parent), actor="root")
    with app.app_context():
        assert datasets.resolve(app.config, "bob", name) == str(other), "what the page has open under this name"
        assert not datasets.is_open(app.config, "bob", name, name) and datasets.is_open(app.config, "bob", str(other), name)
    assert held_against(tab, name)["grants"] == [False]


def test_the_line_of_an_added_dataset_says_which_it_is_so_that_the_page_can_name_it(tmp_path):
    """The sentence holds the whole path; the page shows the name in its place, which it can only where the record says the dataset."""
    app = make_world(tmp_path, agent={"connections": True})
    page = Page(app, "alice")
    _, gid = page.pair()
    assert page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"], "see_view": False}).status_code == 200
    assert page.post(f"grants/{gid}/scope", {"dataset": "b.zarr", "add": True}).status_code == 200
    state = page.get("state").get_json()
    line = next(r for r in state["activity_tail"] if "work with" in r["text"])
    assert line["dataset_text"] in line["text"] and state["dataset_names"][line["dataset"]] == "b.zarr"


def test_the_end_of_a_line_is_not_cut_off_by_long_names(tmp_path):
    from annzarro.server.agent import activity
    app = make_world(tmp_path, agent={"connections": True})
    longest = {"agent": "a" * 40, "name": "a" * 40, "what": "w" * 40, "n": "20"}
    with app.app_context():
        for lost in (datasets.NOT_GIVEN, datasets.UNREADABLE, datasets.MOVED):
            text = activity.about(app.config, "owner", lost.record, "/" + "d" * 400, **longest)["text"]
            assert text.endswith(" ended.") and "a" * 40 in text, text


# ---- a proposal while another dataset is open -----------------------------------------------------------------------------------------

def _closed(app, tab, given, press):
    """What the agent is told, whole but for ids and times, of a proposal ended by ``press(proposal id, sha256)`` after a preview on its own dataset."""
    agent, _, pid, sha256 = proposal_of(app, tab, given, 0, see_view=True)
    body = {"sha256": sha256, "page": tab.load, "panels": {TILE: RECORD}, "subset": SUBSET}
    assert tab.post(f"proposals/{pid}/result", {**body, "phase": "preview", "dataset": given[0]}).get_json() == {"kept": True}
    assert press(pid, sha256) == {"status": "closed"}
    for phase in ("preview", "accepted", "discarded"):
        for opened in given:
            assert tab.post(f"proposals/{pid}/result", {**body, "phase": phase, "dataset": opened}).get_json() == {"kept": False}
    told = [ask(agent, tool, **args) for tool, args in (("get_proposal", {"proposal": pid}), ("wait_for_decision", {"proposal": pid}), ("whoami", {}))]
    ids = {pid: "<id>"}
    for answer in told[:2]:
        assert answer["status"] == "closed" and answer["applied"] is None and answer["why"] is None
        assert answer["next"] == "The user closed this proposal while its dataset was not open. Do not propose the same again unless they ask."
        for key in ("created", "expires", "decided"):
            assert answer.pop(key)
        answer["result"].pop("at")
        answer["proposal"] = ids[answer["proposal"]]
    return told[:2], sorted(told[2])


def test_added_to_the_open_dataset_and_declined_there_are_one_answer_to_the_agent(two):  # noqa: F811
    app, tab, given = two
    here = {"page": tab.load, "dataset": given[1], "here": True}
    added = _closed(app, tab, given, lambda pid, sha256: tab.post(f"proposals/{pid}/accept", {**here, "sha256": sha256}).get_json())
    declined = _closed(app, tab, given, lambda pid, sha256: tab.post(f"proposals/{pid}/decline", {"dataset": given[1]}).get_json())
    assert added == declined


@pytest.mark.parametrize("opened,status", [({"dataset": 0}, "declined"), ({"dataset": 1}, "closed"), ({"dataset": None}, "closed"), ({}, "closed")],
                         ids=["its own", "another", "none", "not said"])
def test_a_plain_no_is_heard_where_the_proposals_dataset_is_open(two, opened, status):  # noqa: F811
    app, tab, given = two
    agent, _, pid, _ = proposal_of(app, tab, given, 0)
    assert tab.post(f"proposals/{pid}/decline", {k: v if v is None else given[v] for k, v in opened.items()}).get_json() == {"status": status}
    assert ask(agent, "get_proposal", proposal=pid)["status"] == status


def test_only_the_users_press_adds_a_proposal_to_another_dataset(two):  # noqa: F811
    app, tab, given = two
    app.config["agent"] = {**app.config["agent"], "max_level": "change"}
    _, gid, pid, sha256 = proposal_of(app, tab, given, 0)
    assert tab.post(f"grants/{gid}/level", {"level": "change", "page": tab.load, "version": tab.row(gid)["version"]}).status_code == 200
    body = {"sha256": sha256, "page": tab.load, "here": True}
    unasked = tab.post(f"proposals/{pid}/accept", {**body, "dataset": given[1], "auto": True})
    assert (unasked.status_code, unasked.get_json()) == (400, {"error": "bad_body"})
    for opened in (given[0], None, ""):          # its own is open by now, or none
        late = tab.post(f"proposals/{pid}/accept", {**body, "dataset": opened})
        assert (late.status_code, late.get_json()) == (409, {"error": "other_dataset", "next": "The open dataset changed, so nothing was done. Choose again on the card."})
    assert tab.get(f"proposals/{pid}").get_json()["status"] == "pending"


def test_a_proposal_whose_agent_was_revoked_is_not_added_anywhere(two):  # noqa: F811
    app, tab, given = two
    _, gid, pid, sha256 = proposal_of(app, tab, given, 0)
    assert tab.post(f"grants/{gid}/revoke", {}).status_code == 200
    late = tab.post(f"proposals/{pid}/accept", {"sha256": sha256, "page": tab.load, "dataset": given[1], "here": True})
    assert (late.status_code, late.get_json()) == (409, {"error": "not_pending", "status": "withdrawn"})


@pytest.mark.parametrize("which", [0, 1], ids=["for the first", "for the second"])
def test_the_open_dataset_and_a_row_of_another_one_never_bear_one_name(two, which):  # noqa: F811
    """The page writes both in one sentence ("Open X and add", "It shows Y now"). A row's name does not depend on what is open: the answer to a
    decision, which knows of no open dataset, would say another one."""
    app, tab, given = two
    _, gid, _, _ = proposal_of(app, tab, given, which)

    def state_with(opened):
        return tab.client.get("/api/v1/agent/state", query_string={"page": tab.page, "load": tab.load, "open": opened}, headers=tab.headers).get_json()

    state = state_with(given[1 - which])
    [row] = state["proposals"]
    assert not row["is_open"] and state["open_name"] and state["open_name"] != state["dataset_names"][row["dataset"]], state["dataset_names"]
    assert state["dataset_names"] == state_with(given[which])["dataset_names"] == state_with("")["dataset_names"]
    answer = tab.post(f"grants/{gid}/pause", {"paused": True, "version": tab.row(gid)["version"]}).get_json()
    assert {path: state["dataset_names"][path] for path in answer["dataset_names"]} == answer["dataset_names"]
