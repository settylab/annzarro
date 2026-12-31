"""Proposals (M3 contract sections 3, 3a and 4): the four tools, the store's states, the page routes of a proposal.

Every rule here has a test that fails without it; the mutants and the test that each one fails are in the lane report.
"""
import hashlib
import json
import os
import shutil
import threading
import time

import pytest

from annzarro.server.agent import activity, grants, limits, may_now, proposal_form as form, proposal_tools, proposals, renders, store
from annzarro.tests.server.agent_helpers import Page, kept, make_world, owner_headers
from annzarro.tests.server.test_agent_mcp import allowed, call, new_session, on_disk, rpc
from annzarro.tests.server.test_agent_renders import CLAIM, Env, document, png

TILE = "cell-plot-a"
PAGE = "0123456789abcdef"


def doc(*ids, name="t", **view):
    ids = ids or (TILE,)
    tiles = [{"type": "tile", "id": i} for i in ids]
    hierarchy = tiles if len(tiles) == 1 else [{"type": "split", "direction": "horizontal",
                                                "panes": [{"percentage": 100 / len(ids)}] * len(ids), "children": tiles}]
    return {"name": name, "view": {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "controlState": {},
                                                     "panelConfigs": {i: {"id": i} for i in ids}}, **view}}


WARNING_DOC = doc(subset={"where": [{"col": "nothing_of_that_name", "op": "==", "value": 1}]})


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch, request):
    """A grant has 6 proposals a minute; every test but those of the limit itself makes more calls than that."""
    limits.reset()
    if "metered" not in request.keywords:
        monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


class World:
    def __init__(self, tmp_path, auth=False, datasets=("a.zarr",), **config):
        self.tmp_path = tmp_path
        self.app = make_world(tmp_path, auth=auth, **config)
        self.page = Page(self.app, "alice")
        self.client = self.app.test_client()
        self.token, self.gid = allowed(self.page, datasets=datasets)
        self.user = grants.user_key("alice" if auth else None)

    def propose(self, token=None, **args):
        args = {"dataset": "a.zarr", "set": doc(), "mode": "replace", "description": "Two plots.", "reason": "To compare.", **args}
        return call(self.client, token or self.token, "propose_view", args)

    def ok(self, token=None, **args):
        payload, is_error = self.propose(token, **args)
        assert not is_error, payload
        return payload

    def refused(self, code, token=None, **args):
        payload, is_error = self.propose(token, **args)
        assert is_error and payload["error"] == code, payload
        return payload

    def tool(self, name, pid, token=None):
        return call(self.client, token or self.token, name, {"proposal": pid})

    def get(self, pid):
        payload, is_error = self.tool("get_proposal", pid)
        assert not is_error, payload
        return payload

    def body(self, pid, **extra):
        return {"sha256": self.page.get(f"proposals/{pid}").get_json()["sha256"], "page": PAGE, "dataset": "a.zarr", **({"names_compared": True} if extra.get("auto") else {}), **extra}

    def accept(self, pid, **extra):
        return self.page.post(f"proposals/{pid}/accept", self.body(pid, **extra))

    def result(self, pid, phase, panels=None, subset=None):
        return self.page.post(f"proposals/{pid}/result", self.body(pid, phase=phase, panels=panels, subset=subset))

    def rows(self):
        return json.loads((proposals.root_dir(self.app.config) / proposals.INDEX).read_text(encoding="utf-8"))["proposals"]

    def stored_text(self):
        return "".join(p.read_text(encoding="utf-8") for p in proposals.root_dir(self.app.config).glob("*.json"))


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def at(monkeypatch):
    """A clock for the store: ``at.now`` moves it."""
    class Clock:
        now = time.time()
    monkeypatch.setattr(proposals, "clock", lambda: Clock.now)
    return Clock


# ---- the tool -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["replace", "add"])
def test_a_valid_proposal_is_pending_and_its_hash_is_of_the_document_the_page_fetches(world, mode):
    made = world.ok(mode=mode, description="One\ntwo")
    assert made["status"] == "pending" and made["waiting"] == [] and made["next"] == f"{may_now.ASKS} {proposal_tools.NEXT_CANNOT_WAIT}"
    assert "get_proposal" in proposal_tools.NEXT_CANNOT_WAIT and "Agents at the top, For you" in proposal_tools.NEXT_CANNOT_WAIT
    fetched = world.page.get(f"proposals/{made['proposal']}")
    assert fetched.headers["Cache-Control"] == "no-store"
    page = fetched.get_json()
    assert hashlib.sha256(page["document"].encode("utf-8")).hexdigest() == made["sha256"] == page["sha256"]
    assert page["document"] == form.canonical(json.loads(page["document"])), "canonical: sorted keys, no insignificant space"
    assert json.loads(page["document"])["description"] == "One\ntwo" and page["mode"] == mode
    [card] = world.page.get("state").get_json()["proposals"]
    assert card["id"] == made["proposal"] and card["panels"] == [{"id": TILE, "type": "cell-plot", "title": ""}] and "document" not in card


def test_the_argument_description_replaces_the_documents_in_one_place(world):
    wanted = doc(description="in the view")
    wanted["description"] = "the set's own"
    made = world.ok(set=wanted, description="What the user reads.")
    text = world.page.get(f"proposals/{made['proposal']}").get_json()["document"]
    assert "the set's own" not in text and "in the view" not in text
    assert json.loads(text)["description"] == "What the user reads."


def test_a_check_error_refuses_and_stores_nothing(world):
    refused = world.refused("check_failed", set=doc("zzz-plot-a"))
    assert refused["findings"] and all(f["level"] == "error" for f in refused["findings"])
    assert world.page.get("state").get_json()["proposals"] == []
    assert not proposals.root_dir(world.app.config).exists() or not list(proposals.root_dir(world.app.config).glob("*.json"))
    assert any("did not pass the check" in r["text"] for r in activity.of(world.app.config, world.user)[0])


def test_a_panel_id_of_250_characters_is_a_check_error(world):
    world.refused("check_failed", set=doc("cell-plot-" + "a" * 240))


def test_warnings_are_returned_kept_and_counted(world):
    made = world.ok(set=WARNING_DOC)
    assert [f for f in made["findings"] if f["level"] == "warning"]
    page = world.page.get(f"proposals/{made['proposal']}").get_json()
    assert page["findings"] == made["findings"] and page["warnings"] >= 1


@pytest.mark.parametrize("mode", ["replace", "add"])
def test_a_subset_that_cannot_be_read_is_refused(world, mode):
    refused = world.refused("check_failed", mode=mode, set=doc(subset={"n": None, "where": [{"type": "obs", "key": "A", "op": "in", "values": ["x"]}]}))
    assert [(f["level"], f["code"], f["path"]) for f in refused["findings"]] == [("error", "bad_subset", "/view/subset")]
    assert world.page.get("state").get_json()["proposals"] == []


def test_a_proposal_says_that_a_subset_put_elsewhere_is_not_read(world):
    made = world.ok(set=doc(constants={"subset": {"where": []}}))
    assert [f["path"] for f in made["findings"] if f["code"] == "key_ignored"] == ["/view/constants/subset"]


def test_add_with_a_subset_says_it_is_ignored(world):
    made = world.ok(mode="add", set=doc(subset=None))
    assert "subset_ignored_in_add" in [f["code"] for f in made["findings"]]
    assert "subset_ignored_in_add" not in [f["code"] for f in world.ok(mode="replace", set=doc(subset=None))["findings"]]


@pytest.mark.parametrize("args,code", [
    ({"description": None}, "bad_arguments"), ({"reason": ""}, "text_required"), ({"description": "\x07‮ \n "}, "text_required"),
    ({"description": "x" * 2001}, "text_too_long"), ({"reason": "x" * 501}, "text_too_long"), ({"description": "a\n" * 21 + "a"}, "text_too_long"),
    ({"mode": "merge"}, "bad_arguments"), ({"set": None}, "bad_arguments"), ({"accept": True}, "bad_arguments"),
    ({"set": "/etc/passwd"}, "source_refused"), ({"set": "https://evil.example/s.json"}, "source_refused"),
    ({"set": "nothing-of-that-name"}, "set_not_found"), ({"dataset": "b.zarr"}, "not_in_scope")])
def test_an_argument_that_is_not_acceptable(world, args, code):
    world.refused(code, **args)


def test_2000_characters_and_20_lines_are_the_most_that_is_taken_whole(world):
    made = world.ok(description="a\n" * 19 + "b" * (2000 - 38), reason="r" * 500)
    text = json.loads(world.page.get(f"proposals/{made['proposal']}").get_json()["document"])["description"]
    assert len(text) == 2000 and text.count("\n") == 19


def test_text_is_cleaned_and_the_reason_is_one_line(world):
    made = world.ok(description="a‮b\tc\nd e", reason="f\ng")
    card = world.page.get(f"proposals/{made['proposal']}").get_json()
    assert card["description"] == "a b c\nd e" and card["reason"] == "f g"


def test_a_pending_or_paused_grant_may_not_propose(world):
    token, _ = world.page.pair(name="Second")
    assert world.propose(token)[0]["error"] == "not_allowed"
    world.page.post(f"grants/{world.gid}/pause")
    world.refused("paused")


@pytest.mark.metered
def test_the_seventh_proposal_of_a_minute_is_refused_before_anything_is_looked_at_while_reads_pass(world):
    for _ in range(6):
        world.refused("not_in_scope", dataset="not-given.zarr")          # refused by the tool, so it spent the propose budget (a malformed call is refused by the shape gate and costs a read)
    arguments = {"dataset": "not-given.zarr", "set": "x", "mode": "replace", "description": "d", "reason": "r"}
    reply = rpc(world.client, "tools/call", {"name": "propose_view", "arguments": arguments}, world.token)
    assert reply.status_code == 429 and reply.get_json()["result"]["structuredContent"]["budget"] == "propose"
    assert call(world.client, world.token, "whoami")[1] is False


def test_neither_the_users_consent_nor_a_path_is_stored(world):
    wanted = doc("gene-set-a")
    wanted["view"]["layout"]["panelConfigs"]["gene-set-a"].update(consent={"enrichr": True}, autoUpdate=True)
    wanted["view"]["store"] = {"path": "/data/proj-x/a.zarr", "abs": "/data/proj-x/a.zarr", "name": "a.zarr"}
    wanted["dataset"] = wanted["datasetAbs"] = "/data/proj-x/a.zarr"
    world.ok(set=wanted)
    text = world.stored_text().replace(on_disk(world.app, "a.zarr"), "")     # the grant's own entry of the dataset is kept
    assert "gene-set-a" in text and "consent" not in text and "autoUpdate" not in text and "proj-x" not in text


def test_a_document_that_names_a_server_path_reaches_a_restricted_user_as_it_was_hashed(tmp_path):
    """No reply shows a restricted user a server path, the document of a proposal included: it is cut before it is hashed, or the
    page would refuse what it fetched as another document than the card's."""
    from annzarro.server import access
    world = World(tmp_path, auth=True)
    access.set_restricted(world.app.config, "alice", True)
    access.add_grant(world.app.config, "alice", "store", on_disk(world.app, "a.zarr"), actor="root")
    titled = doc()
    titled["view"]["layout"]["panelConfigs"][TILE]["title"] = f"from {on_disk(world.app, 'a.zarr')}"
    made = world.ok(set=titled)
    body = world.page.get(f"proposals/{made['proposal']}").get_json()
    assert hashlib.sha256(body["document"].encode("utf-8")).hexdigest() == made["sha256"]
    assert str(tmp_path) not in body["document"] and "from a.zarr" in body["document"]


def test_no_record_holds_the_document_or_a_filter(world):
    secret = doc(name="SECRETNAME", subset={"where": [{"col": "nothing_SECRETCOL", "op": "contains", "value": "SECRETVALUE"}]})
    pid = world.ok(set=secret)["proposal"]
    world.accept(pid)
    from annzarro.server.admin import state_dir as admin_dir
    audit = open(os.path.join(admin_dir(world.app.config), "audit.jsonl"), encoding="utf-8").read()
    records = json.dumps(activity.of(world.app.config, world.user, limit=50)[0])
    for text in (audit, records):
        assert "SECRET" not in text
    rows = [json.loads(line) for line in audit.splitlines()]
    mine = {r["action"]: r for r in rows if r["action"].startswith("agent.proposal")}
    assert set(mine) == {"agent.proposal", "agent.proposal_accept"}
    assert mine["agent.proposal"]["via"] == f"agent:{world.gid}" and mine["agent.proposal_accept"]["via"] == "web"
    assert mine["agent.proposal"]["detail"]["description"] == "Two plots." and mine["agent.proposal"]["detail"]["panels"] == 1


def test_tools_list_names_the_four_and_none_that_decides(world):
    names = [t["name"] for t in rpc(world.client, "tools/list").get_json()["result"]["tools"]]
    assert {"propose_view", "get_proposal", "wait_for_decision", "withdraw_proposal"} <= set(names)
    assert not [n for n in names if any(w in n for w in ("accept", "decline", "level", "result", "preview"))]


def test_whoami_gives_the_level_and_the_cap(world):
    who = call(world.client, world.token, "whoami")[0]
    # no sign-in here, so the cap's default is "change" (M3 contract section 8); the grant itself is at ask
    assert who["level"] == "ask" and who["max_level"] == "change" and "level_page" not in who


# ---- several side by side, and review ----------------------------------------------------------------------------------------------

def test_proposals_wait_side_by_side_oldest_first_and_none_replaces_another(world, at):
    made = []
    for _ in range(proposals.MAX_WAITING):
        answer = world.ok()
        assert answer["waiting"] == made and "replaces" not in answer
        assert ("wait_for_decision waits for one of them" in answer["next"]) == bool(made)
        made.append(answer["proposal"])
        at.now += 1
    assert [p["id"] for p in world.page.get("state").get_json()["proposals"]] == made
    assert world.accept(made[1]).get_json() == {"status": "accepted"}
    assert [world.get(pid)["status"] for pid in made] == ["pending", "accepted", "pending"]


def test_a_full_list_refuses_the_next_and_names_what_waits(world, at):
    made = [world.ok(mode=mode)["proposal"] for mode in ("replace", "add", "replace")]
    before = world.stored_text()
    refused = world.refused("proposals_waiting")
    assert sorted(refused["waiting"]) == sorted(made) and refused["next"] == proposal_tools.FULL_NEXT
    assert world.stored_text() == before, "nothing is pushed out, and nothing else is kept"
    world.tool("withdraw_proposal", made[0])
    assert len(world.ok()["waiting"]) == 2


def test_the_list_is_full_for_each_agent_by_itself_with_all_its_datasets_together(tmp_path):
    world = World(tmp_path, datasets=("a.zarr", "b.zarr"))
    other, _ = allowed(world.page, datasets=("a.zarr",))
    for dataset in ("a.zarr", "b.zarr", "a.zarr"):
        world.ok(dataset=dataset)
    world.refused("proposals_waiting", dataset="b.zarr")
    assert world.ok(token=other)["waiting"] == []


def test_a_proposal_whose_dataset_was_taken_away_takes_no_place(tmp_path):
    world = World(tmp_path, datasets=("a.zarr", "b.zarr"))
    for _ in range(3):
        world.ok(dataset="b.zarr")
    shutil.rmtree(tmp_path / "data" / "b.zarr")
    assert world.ok()["waiting"] == []


def test_a_new_proposal_leaves_the_one_the_user_looks_at_alone(world):
    first = world.ok()["proposal"]
    assert world.result(first, "preview").get_json() == {"kept": True}
    assert world.ok()["waiting"] == [first]
    assert world.get(first)["reviewing"] is True and world.get(first)["status"] == "pending"
    world.result(first, "discarded")
    assert world.get(first)["reviewing"] is False


def test_a_reviewed_proposal_does_not_expire_under_the_users_eyes(world, at):
    pid = world.ok()["proposal"]
    at.now += 20 * 60
    world.result(pid, "preview")
    at.now += 20 * 60                 # 40 minutes after it was made, 20 after the look
    assert world.get(pid)["status"] == "pending"
    at.now += 11 * 60                 # 31 after the look
    assert world.get(pid)["status"] == "expired"


def test_an_expiry_nobody_wrote_yet_changes_the_etag_of_the_state(world, at):
    world.ok()
    tag = world.page.get("state").headers["ETag"]
    assert world.page.get("state", headers={"If-None-Match": tag}).status_code == 304
    at.now += 31 * 60
    reply = world.page.get("state", headers={"If-None-Match": tag})
    assert reply.status_code == 200 and reply.get_json()["proposals"] == []


# ---- the render ------------------------------------------------------------------------------------------------------------------

def drawn(world, document_, *, gid=None, dataset="a.zarr", finish=True):
    """A drawing of ``document_`` made through the drawing lane, checked (so it has a layout image), finished unless not."""
    env = Env(world.app, world.page)
    with world.app.app_context():
        made = env.make(gid or world.gid, document=document_, dataset=on_disk(world.app, dataset), purpose="check", formats=None)
        if not finish:
            return made["id"]
        world.page.post(f"renders/{made['id']}/consent", {"always": False})
        _, token = env.claim(made["id"])
        for panel in made["panels"]:
            assert env.put(made["id"], token, panel["id"], env.ok(png())).status_code == 200
        assert env.put(made["id"], token, "layout", env.ok(png())).status_code == 200
        assert world.page.post(f"renders/{made['id']}/done", headers={CLAIM: token}).status_code == 200
    return made["id"]


def test_a_drawing_of_the_same_document_is_attached_whatever_its_description_and_its_picture_served(world):
    wanted = doc(name="Zürich ü")
    wanted["description"] = "What the drawing said."
    rid = drawn(world, wanted)
    made = world.ok(set=wanted, render=rid, description="Something else.")
    assert world.page.get(f"proposals/{made['proposal']}").get_json()["render"] == rid
    image = world.page.get(f"proposals/{made['proposal']}/image")
    assert image.status_code == 200 and image.mimetype == "image/png" and image.data == png()


def test_no_drawing_is_a_404_for_the_picture(world):
    assert world.page.get(f"proposals/{world.ok()['proposal']}/image").status_code == 404


@pytest.mark.parametrize("failed", ["request", "dataset", "unfinished", "document", "images_off"])
def test_a_drawing_that_does_not_show_the_proposal_is_refused_by_the_word_that_fails(tmp_path, failed):
    world = World(tmp_path, datasets=("a.zarr", "b.zarr"))
    wanted = doc()
    if failed == "request":
        other, gid = allowed(world.page, name="Other")
        rid = drawn(world, wanted, gid=gid)
    elif failed == "dataset":
        rid = drawn(world, wanted, dataset="b.zarr")
    elif failed == "unfinished":
        rid = drawn(world, wanted, finish=False)
    else:
        rid = drawn(world, wanted)
    if failed == "document":
        wanted["view"]["layout"]["panelConfigs"][TILE]["title"] = "Changed"
    if failed == "images_off":
        assert world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "images": "off"}).status_code == 200
    assert world.refused("render_mismatch", set=wanted, render=rid)["failed"] == failed
    assert world.page.get("state").get_json()["proposals"] == []


def test_a_render_id_that_was_never_made_is_refused(world):
    assert world.refused("render_mismatch", render="0" * 16)["failed"] == "request"


# ---- the decisions ---------------------------------------------------------------------------------------------------------------

def test_twelve_racing_accepts_give_one_success_and_eleven_the_true_state(world, monkeypatch):
    pid = world.ok()["proposal"]
    sha = world.body(pid)["sha256"]
    slow = proposals._lost

    def _lost(config, row):
        time.sleep(0.05)              # widens the step between reading the state and writing it
        return slow(config, row)
    monkeypatch.setattr(proposals, "_lost", _lost)
    out = []

    def one():
        try:
            out.append(proposals.accept(world.app.config, world.user, pid, sha, PAGE, opened="a.zarr")["status"])
        except proposals.ProposalError as error:
            out.append((error.code, error.status, error.data.get("status")))
    threads = [threading.Thread(target=one) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert out.count("accepted") == 1 and out.count(("not_pending", 409, "accepted")) == 11


@pytest.mark.parametrize("first,state", [("accept", "accepted"), ("decline", "declined"), ("withdraw", "withdrawn"),
                                         ("expire", "expired")])
def test_after_the_first_decision_every_later_one_is_told_it(world, at, first, state):
    pid = world.ok()["proposal"]
    body = world.body(pid)
    if first == "accept":
        assert world.page.post(f"proposals/{pid}/accept", body).get_json() == {"status": "accepted"}
    elif first == "decline":
        assert world.page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}).get_json() == {"status": "declined"}
    elif first == "withdraw":
        assert world.tool("withdraw_proposal", pid)[0] == {"proposal": pid, "status": "withdrawn"}
    else:
        at.now += 31 * 60
    for op, sent in (("accept", body), ("decline", {})):
        reply = world.page.post(f"proposals/{pid}/{op}", sent)
        assert (reply.status_code, reply.get_json()) == (409, {"error": "not_pending", "status": state}), op
    assert world.tool("withdraw_proposal", pid)[0] == {"proposal": pid, "status": state}


def test_an_accept_of_another_document_changes_nothing(world):
    pid = world.ok()["proposal"]
    reply = world.page.post(f"proposals/{pid}/accept", {"sha256": "0" * 64, "page": PAGE})
    assert (reply.status_code, reply.get_json()) == (409, {"error": "hash_mismatch"})
    assert world.get(pid)["status"] == "pending"


@pytest.mark.parametrize("body", [{}, {"sha256": "x", "page": PAGE}, {"sha256": "0" * 64}, {"sha256": "0" * 64, "page": PAGE, "auto": 1},
                                  {"sha256": "0" * 64, "page": PAGE, "by": "agent"}])
def test_a_body_that_is_not_the_shape_is_refused(world, body):
    pid = world.ok()["proposal"]
    assert world.page.post(f"proposals/{pid}/accept", body).status_code == 400
    assert world.page.post(f"proposals/{pid}/decline", {"why": "no"}).status_code == 400


def test_unasked_is_refused_while_every_level_is_ask_and_the_users_accept_needs_none(world):
    pid = world.ok()["proposal"]
    reply = world.accept(pid, auto=True)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "level", "why": "level_ask"})
    assert world.get(pid)["status"] == "pending"
    assert world.accept(pid).status_code == 200
    told = world.get(pid)
    assert told["status"] == "accepted" and told["applied"] == "by_user" and told["decided"] and "document" not in told


def _accepted_unasked(world, monkeypatch):
    """``(pid, what levels.may_apply was asked)`` of a proposal that a page applied unasked and reported as accepted."""
    from annzarro.server.agent import levels
    asked = []
    monkeypatch.setattr(levels, "may_apply", lambda config, grant, row, page: asked.append((grant["id"], row["id"], page)) or (True, None))
    pid = world.ok()["proposal"]
    assert world.accept(pid, auto=True, filters={}).status_code == 200
    world.result(pid, "accepted")
    return pid, asked


@pytest.mark.steps_once("it counts the calls: a step that runs twice asks twice, a page that asked twice would look the same")
def test_accept_asks_the_levels_and_records_unasked(world, monkeypatch):
    pid, asked = _accepted_unasked(world, monkeypatch)
    assert asked == [(world.gid, pid, PAGE)] and world.get(pid)["applied"] == "unasked"


def test_a_step_that_runs_twice_asks_the_levels_the_same_question(world, monkeypatch):
    pid, asked = _accepted_unasked(world, monkeypatch)
    assert set(asked) == {(world.gid, pid, PAGE)} and world.get(pid)["applied"] == "unasked"


@pytest.fixture
def opening(world, monkeypatch):
    """``(world, pid)``: a page was allowed to apply the proposal unasked and has not said yet what became of it."""
    from annzarro.server.agent import levels
    monkeypatch.setattr(levels, "may_apply", lambda *given: (True, None))
    pid = world.ok()["proposal"]
    assert world.accept(pid, auto=True, filters={}).get_json() == {"status": "pending", "filters": []}
    return world, pid


def _lines(world):
    return [r["text"] for r in activity.of(world.app.config, world.user)[0] if "without asking" in r["text"]]


def test_a_proposal_applied_unasked_is_accepted_once_the_page_says_it_is_on_screen(opening):
    world, pid = opening
    for tool in ("get_proposal", "wait_for_decision"):
        told = world.tool(tool, pid)[0]
        assert (told["status"], told["applied"], told["decided"], told["result"]) == ("pending", None, None, None), tool
    assert not _lines(world)
    assert world.result(pid, "accepted").get_json() == {"kept": True}
    told = world.get(pid)
    assert (told["status"], told["applied"], told["result"]) == ("accepted", "unasked", None) and told["decided"]
    world.result(pid, "accepted", panels={"cell-plot-1": {"panel": "cell-plot-1", "state": "ready"}})
    assert len(_lines(world)) == 1, "the panels' states come later, and are no second change"


def test_a_proposal_the_page_did_not_open_waits_for_the_user_and_the_agent_hears_nothing_of_it(opening):
    world, pid = opening
    before = world.get(pid)
    assert world.result(pid, "discarded").get_json() == {"kept": False}
    assert world.get(pid) == before and before["status"] == "pending" and not _lines(world)
    assert world.accept(pid).get_json() == {"status": "accepted"} and world.get(pid)["applied"] == "by_user"


def test_while_a_page_opens_a_proposal_nobody_else_takes_it_and_a_page_that_is_gone_leaves_a_card(opening, monkeypatch):
    world, pid = opening
    other = {"page": "f" * 16}
    for reply in (world.accept(pid), world.accept(pid, auto=True, filters={}, **other)):
        assert reply.status_code == 409 and reply.get_json() == {"error": "not_pending", "status": "pending", "next": proposals.OPENING}
    assert world.tool("withdraw_proposal", pid)[0]["status"] == "pending"
    world.page.post(f"proposals/{pid}/result", world.body(pid, phase="accepted", **other))
    assert world.get(pid)["status"] == "pending", "only the page that opens it says so"
    real = proposals.clock
    monkeypatch.setattr(proposals, "clock", lambda: real() + proposals.OPENING_S + 1)
    assert world.get(pid)["status"] == "pending"
    assert world.accept(pid).status_code == 200 and world.get(pid)["applied"] == "by_user"


@pytest.mark.parametrize("phase, status", [("accepted", "accepted"), ("discarded", "declined")])
def test_the_users_no_counts_at_once_while_a_page_opens_the_proposal(opening, phase, status):
    world, pid = opening
    assert world.page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"}).status_code == 200
    assert world.get(pid)["status"] == "declined"
    world.page.post(f"proposals/{pid}/result", world.body(pid, phase=phase))
    assert world.get(pid)["status"] == status and len(_lines(world)) == (phase == "accepted"), "what is on screen is not called declined"


@pytest.mark.parametrize("phase, status", [("accepted", "accepted"), ("discarded", "withdrawn")])
def test_an_agent_revoked_while_a_page_opens_its_proposal(opening, phase, status):
    world, pid = opening
    body = world.body(pid, phase=phase)
    assert world.page.post(f"grants/{world.gid}/revoke", {}).status_code == 200
    world.page.post(f"proposals/{pid}/result", body)
    assert world.rows()[pid]["status"] == status and len(_lines(world)) == (phase == "accepted")


def test_a_page_that_does_not_say_it_looked_at_the_names_leaves_it_to_the_user(world, monkeypatch):
    from annzarro.server.agent import levels
    monkeypatch.setattr(levels, "may_apply", lambda *given: (True, None))
    for mode in ("replace", "add"):
        pid = world.ok(mode=mode)["proposal"]
        reply = world.accept(pid, auto=True, filters={}, names_compared=False)
        assert (reply.status_code, reply.get_json()) == (403, {"error": "level", "why": "names_not_compared"})
        assert world.get(pid)["status"] == "pending"
        assert world.accept(pid, auto=True, filters={}).status_code == 200


def test_a_page_that_does_not_say_what_its_tables_filter_leaves_it_to_the_user_and_the_agent_is_told(world, monkeypatch):
    from annzarro.server.agent import levels
    monkeypatch.setattr(levels, "may_apply", lambda *given: (True, None))
    pid = world.ok()["proposal"]
    reply = world.accept(pid, auto=True)
    assert (reply.status_code, reply.get_json()) == (403, {"error": "level", "why": "filter_unseen"})
    told = world.get(pid)
    assert told["status"] == "pending" and told["applied"] is None and "filter or search" in told["why"] and "get_view" in told["why"]
    assert world.accept(pid).status_code == 200
    told = world.get(pid)
    assert (told["status"], told["applied"], told["why"]) == ("accepted", "by_user", None)


def test_another_users_proposal_is_not_found(tmp_path):
    world = World(tmp_path, auth=True)
    pid = world.ok()["proposal"]
    body = world.body(pid)
    bob = Page(world.app, "bob")
    for reply in (bob.get(f"proposals/{pid}"), bob.get(f"proposals/{pid}/image"), bob.post(f"proposals/{pid}/accept", body),
                  bob.post(f"proposals/{pid}/decline", {}), bob.post(f"proposals/{pid}/result", {**body, "phase": "preview"})):
        assert (reply.status_code, reply.get_json()) == (404, {"error": "not_found"})
    assert bob.get("state").get_json()["proposals"] == []


def test_another_agents_proposal_is_as_an_id_that_never_was(world):
    pid = world.ok()["proposal"]
    other, _ = allowed(world.page, name="Other")
    answers = [world.tool(name, which, token=other)[0] for name in ("get_proposal", "wait_for_decision", "withdraw_proposal")
               for which in (pid, "0" * 32)]
    assert {a["error"] for a in answers} == {"not_found"} and world.get(pid)["status"] == "pending"


# ---- what ends an agent's access (invariant 8) ----------------------------------------------------------------------------------

def _withdrawn(world, pid):
    """Read from the file, before anything that would sweep: the event itself wrote it."""
    row = world.rows()[pid]
    assert (row["status"], row["why"]) == ("withdrawn", form.WHY_ACCESS), row["status"]


@pytest.mark.parametrize("event", ["revoke", "revoke-all", "deny"])
def test_revoke_and_deny_withdraw_at_once(world, event):
    pid = world.ok()["proposal"]
    if event == "deny":               # only a pending grant can be denied
        store.update(world.app.config, lambda data: data["grants"][world.gid].update(status="pending"))
    path = "revoke-all" if event == "revoke-all" else f"grants/{world.gid}/{event}"
    assert world.page.post(path).status_code == 200
    _withdrawn(world, pid)


def test_delete_mcp_withdraws_at_once(tmp_path):
    world = World(tmp_path)
    code = world.page.post("pairing").get_json()["code"]
    session = new_session(world.client)
    gid = call(world.client, None, "pair", {"code": code, "name": "S"}, session=session)[0]["grant"]
    world.page.post(f"grants/{gid}/allow", {"datasets": ["a.zarr"]})
    payload, is_error = call(world.client, None, "propose_view",
                             {"dataset": "a.zarr", "set": doc(), "mode": "replace", "description": "d", "reason": "r"}, session=session)
    assert not is_error, payload
    assert world.client.delete("/mcp", headers={"Mcp-Session-Id": session}).status_code == 204
    _withdrawn(world, payload["proposal"])


def test_the_administrators_revoke_withdraws_at_once(tmp_path):
    from annzarro.tests.server.admin_helpers import unsafe_headers
    world = World(tmp_path, auth=True)
    pid = world.ok()["proposal"]
    root = Page(world.app, "root")
    reply = root.client.post(f"/api/v1/admin/agents/{world.gid}/revoke", headers=unsafe_headers(root.client), data="{}")
    assert reply.status_code == 200
    _withdrawn(world, pid)


def test_an_expired_grant_leaves_no_card(world, monkeypatch):
    pid = world.ok()["proposal"]
    later = time.time() + 31 * 86400
    monkeypatch.setattr(grants, "clock", lambda: later)
    assert world.page.get("state").get_json()["proposals"] == []
    _withdrawn(world, pid)


def test_a_dataset_taken_from_the_user_refuses_the_accept_and_withdraws(world):
    pid = world.ok()["proposal"]
    body = world.body(pid)
    store.update(world.app.config, lambda data: data["grants"][world.gid].update(datasets=["b.zarr"]))
    reply = world.page.post(f"proposals/{pid}/accept", body)
    assert (reply.status_code, reply.get_json()) == (409, {"error": "not_in_scope"})
    _withdrawn(world, pid)


def test_a_pause_leaves_the_card_the_user_can_still_decide(world):
    pid = world.ok()["proposal"]
    world.page.post(f"grants/{world.gid}/pause")
    assert [p["id"] for p in world.page.get("state").get_json()["proposals"]] == [pid]
    for name in ("get_proposal", "wait_for_decision"):
        assert world.tool(name, pid)[0]["error"] == "paused"
    world.refused("paused")
    assert world.accept(pid).status_code == 200
    world.page.post(f"grants/{world.gid}/resume")
    second = world.ok()["proposal"]
    world.page.post("pause-all", {"paused": True})
    assert world.tool("withdraw_proposal", second)[0] == {"proposal": second, "status": "withdrawn"}


# ---- the result -------------------------------------------------------------------------------------------------------------------

RECORD = {"state": "error", "message": "M" * 400, "coverage": {"shown": 1, "total": 2, "headline": "h", "zzz": 1},
          "notices": [{"kind": "refused", "text": "n‮x", "secret": 1}], "drawn": {"points": 3}, "title": "T"}


def test_a_result_is_kept_in_its_normal_form_and_only_for_the_proposals_panels(world):
    pid = world.ok()["proposal"]
    reply = world.page.post(f"proposals/{pid}/result", {**world.body(pid), "phase": "preview", "intent": {"where": []},
                                                        "panels": {TILE: RECORD, "cell-plot-z": RECORD}, "subset": None})
    assert reply.get_json() == {"kept": True}
    held = world.rows()[pid]["results"]["preview"]["panels"]
    assert list(held) == [TILE] and set(held[TILE]) == {"state", "message", "coverage", "notices"}
    assert len(held[TILE]["message"]) == 300 and "zzz" not in held[TILE]["coverage"]
    assert held[TILE]["notices"] == [{"kind": "refused", "text": "n x"}]
    assert "intent" not in world.stored_text()


def test_a_result_holds_no_condition_the_proposal_did_not_name(world):
    world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "values": True})      # else no part of a filter is told
    mine = {"col": "a_column", "op": "in", "values": ["x", "y"]}
    pid = world.ok(set=doc(subset={"where": [mine]}))["proposal"]
    applied = {"where": [{**mine, "values": ["x", "USERS_OWN"]}, {"col": "USERS_COLUMN", "op": "==", "value": 1},
                         {"any": [{"col": "a_column", "op": ">", "value": 7}]}], "balance": "USERS_BALANCE"}
    assert world.result(pid, "preview", subset={"requested": applied, "applied": applied, "n": 5, "n_total": 9}).status_code == 200
    subset = world.get(pid)["result"]["subset"]
    assert subset["n"] == 5 and subset["n_total"] == 9 and subset["applied"] == {"where": [{**mine, "values": ["x"]}]}
    assert "USERS" not in world.stored_text()
    world.page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"})
    plain = world.ok()["proposal"]
    world.result(plain, "preview", subset={"requested": None, "applied": applied, "n": 5, "n_total": 9})
    assert world.get(plain)["result"]["subset"] is None, "a proposal without a subset has none to report"


def test_the_agent_gets_the_state_and_the_rest_only_where_it_may_see(world):
    pid = world.ok()["proposal"]
    world.result(pid, "preview", panels={TILE: RECORD})
    assert world.get(pid)["result"]["panels"] == {TILE: {"state": "error"}}, "Images is ask and the view is not shared"
    scope = lambda images: world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "images": images})   # noqa: E731
    assert scope("on").status_code == 200
    assert set(world.get(pid)["result"]["panels"][TILE]) == {"state", "message", "coverage", "notices"}
    assert scope("off").status_code == 200
    assert world.get(pid)["result"]["panels"] == {TILE: {"state": "error"}}, "decided at the hand-out, not when it was stored"
    world.page.post(f"grants/{world.gid}/scope", {"see_view": True})
    assert "message" in world.get(pid)["result"]["panels"][TILE]


@pytest.mark.parametrize("phase,state,kept", [("preview", "pending", True), ("discarded", "pending", True), ("accepted", "pending", False),
                                              ("accepted", "accepted", True), ("preview", "accepted", False), ("preview", "declined", False),
                                              ("accepted", "declined", False)])
def test_which_result_a_state_takes(world, phase, state, kept):
    pid = world.ok()["proposal"]
    if state == "accepted":
        world.accept(pid)
    if state == "declined":
        world.page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"})
    reply = world.result(pid, phase)
    assert (reply.status_code, reply.get_json()) == (200, {"kept": kept})


def test_a_result_of_another_document_is_refused(world):
    pid = world.ok()["proposal"]
    reply = world.page.post(f"proposals/{pid}/result", {"sha256": "0" * 64, "page": PAGE, "phase": "preview"})
    assert reply.status_code == 409 and reply.get_json() == {"error": "hash_mismatch"}


# ---- waits ------------------------------------------------------------------------------------------------------------------------

def _wait(world, pid, out):
    began = time.monotonic()
    out.append((world.tool("wait_for_decision", pid)[0], time.monotonic() - began))


@pytest.mark.parametrize("event", ["accept", "preview"])
def test_a_wait_returns_within_a_second_of_what_another_worker_did(world, event):
    pid = world.ok()["proposal"]
    body = world.body(pid)
    out = []
    thread = threading.Thread(target=_wait, args=(world, pid, out))
    thread.start()
    time.sleep(1.2)
    began = time.monotonic()
    if event == "accept":       # straight to the store: nothing of this process's memory tells the waiter
        proposals.accept(world.app.config, world.user, pid, body["sha256"], PAGE, opened="a.zarr")
    else:
        proposals.result(world.app.config, world.user, pid, form.result_body({**body, "phase": "preview"}))
    thread.join(10)
    assert time.monotonic() - began < 1.5
    told = out[0][0]
    assert told["status"] == ("accepted" if event == "accept" else "pending") and told["reviewing"] is (event == "preview")


def test_a_wait_on_an_ended_proposal_takes_no_mark_and_one_wait_at_a_time(world, monkeypatch):
    first = world.ok()["proposal"]
    assert limits.begin_wait(world.app.config, world.gid, world.user) == "given", "as a wait on a drawing would"
    refused = world.tool("wait_for_decision", first)
    assert refused.status_code == 429 and refused.get_json()["result"]["structuredContent"]["error"] == "rate_limited"
    world.page.post(f"proposals/{first}/decline", {"dataset": "a.zarr"})
    assert world.tool("wait_for_decision", first)[0]["status"] == "declined"


def test_a_wait_without_room_answers_at_once(world, monkeypatch):
    pid = world.ok()["proposal"]
    monkeypatch.setattr(limits, "begin_wait", lambda *a: "busy")
    began = time.monotonic()
    told = world.tool("wait_for_decision", pid)[0]
    assert time.monotonic() - began < 2 and told["status"] == "pending" and told["next"] == proposal_tools.NEXT_UNWAITED


def test_a_wait_ends_after_25_seconds_and_a_pause_ends_it_sooner(world, monkeypatch):
    pid = world.ok()["proposal"]
    ticks = iter(range(0, 1000, 10))
    with world.app.test_request_context():
        from annzarro.server.agent import tools
        ctx = tools.Context(world.app.config, dict(store.read(world.app.config)["grants"][world.gid]), False, "x")
        looks = []
        told = proposal_tools.wait_for_decision(ctx, {"proposal": pid}, clock=lambda: next(ticks), sleep=looks.append)
        assert told["status"] == "pending" and 1 <= len(looks) <= 3
        with pytest.raises(tools.ToolError) as refused:
            proposal_tools.wait_for_decision(ctx, {"proposal": pid}, sleep=lambda s: world.page.post(f"grants/{world.gid}/pause"))
        assert refused.value.code == "paused"
    assert limits.begin_wait(world.app.config, world.gid, world.user) == "given", "the mark is gone after both"


# ---- bounds ------------------------------------------------------------------------------------------------------------------------

def _plant(world, n, *, gid="g", dataset="a.zarr", status="pending", size=None):
    """Rows put straight into the store, one grant each so that no agent's list is full."""
    made = []
    for i in range(n):
        row, text = form.row(pid=os.urandom(16).hex(), user=world.user, grant=f"{gid}{i}", agent="A", dataset=dataset, mode="replace",
                             description="d", reason="r", document=form.prepare(doc(), "d"), findings=[], now=proposals.clock())
        if size:
            row["bytes"] = size
        proposals.create(world.app.config, row, text, [])
        if status != "pending":
            proposals.update(world.app.config, lambda data: data["proposals"][row["id"]].update(status=status))
        made.append(row["id"])
    return made


def test_the_51st_drops_the_oldest_ended_one_and_50_pending_refuse(world):
    with world.app.app_context():
        old = _plant(world, 1, status="declined", gid="old")[0]
        _plant(world, 49)
        assert len(world.rows()) == 50
        _plant(world, 1, gid="new")
        assert len(world.rows()) == 50 and old not in world.rows()
        assert not (proposals.root_dir(world.app.config) / f"{old}.json").exists()
        with pytest.raises(proposals.ProposalError) as refused:
            _plant(world, 1, gid="one-more")
    assert refused.value.code == "too_many_pending" and len(list(proposals.root_dir(world.app.config).glob("?" * 32 + ".json"))) == 50


def test_the_documents_of_a_user_hold_at_most_16_mib(world):
    mib = 1024 * 1024
    with world.app.app_context():
        old = _plant(world, 1, status="declined", gid="old", size=10 * mib)[0]
        _plant(world, 1, size=10 * mib, gid="second")
        assert world.rows()[old]["bytes"] == 0 and old in world.rows(), "the document goes, the row stays"
        assert not (proposals.root_dir(world.app.config) / f"{old}.json").exists()
        with pytest.raises(proposals.ProposalError) as refused:
            _plant(world, 1, size=10 * mib, gid="third")
    assert refused.value.code == "store_full"


def test_the_document_goes_after_a_day_and_the_row_after_seven(world, at):
    pid = world.ok()["proposal"]
    at.now += 25 * 3600
    told = world.page.get(f"proposals/{pid}").get_json()
    assert told["status"] == "expired" and told["document"] is None and told["why"] == form.WHY_EXPIRED
    assert not (proposals.root_dir(world.app.config) / f"{pid}.json").exists() and world.get(pid)["status"] == "expired"
    at.now += 7 * 86400
    assert world.tool("get_proposal", pid)[0]["error"] == "not_found" and world.rows() == {}


def test_the_store_is_private(world):
    pid = world.ok()["proposal"]
    directory = proposals.root_dir(world.app.config)
    assert directory.stat().st_mode & 0o777 == 0o700
    for name in (proposals.INDEX, f"{pid}.json"):
        assert (directory / name).stat().st_mode & 0o777 == 0o600


def test_looking_creates_nothing(world):
    world.page.get("state")
    assert not proposals.root_dir(world.app.config).exists()


# ---- two worlds -------------------------------------------------------------------------------------------------------------------

ROUTES = [("get", ""), ("get", "/image"), ("post", "/accept"), ("post", "/decline"), ("post", "/result")]


@pytest.mark.parametrize("auth", [True, False])
def test_the_agent_cannot_reach_a_route_of_a_proposal(tmp_path, auth):
    world = World(tmp_path, auth=auth)
    pid = world.ok()["proposal"]
    bearer = {"Authorization": f"Bearer {world.token}"}
    for method, tail in ROUTES:
        reply = getattr(world.client, method)(f"/api/v1/agent/proposals/{pid}{tail}", headers=bearer)
        assert (reply.status_code, reply.get_json()) == (403, {"error": "bearer_not_accepted"}), tail
        bare = getattr(world.client, method)(f"/api/v1/agent/proposals/{pid}{tail}", json=None if method == "get" else {})
        assert (bare.status_code, bare.get_json()["error"]) == ((401, "login_required") if auth else (403, "locked")), tail
    assert world.get(pid)["status"] == "pending"


def test_an_owner_header_changes_nothing_at_mcp(world):
    pid = world.ok()["proposal"]
    reply = rpc(world.app.test_client(), "tools/call", {"name": "get_proposal", "arguments": {"proposal": pid}},
                headers=owner_headers(world.app))
    assert reply.status_code == 401


# ---- no foreign text (M2-CONTRACT 3h item 6) -------------------------------------------------------------------------------------

def test_the_four_tools_hand_out_no_name_inside_a_sentence(world, monkeypatch):
    from annzarro.tests.server.test_agent_poisoned import HOSTILE, _check, _poison
    _poison(str(world.tmp_path / "data" / "a.zarr"))
    answers = []

    def take(name, arguments):
        payload, is_error = call(world.client, world.token, name, arguments)
        answers.append(payload)
        _check(payload, (name, payload.get("error")))
        return payload
    base = {"dataset": "a.zarr", "mode": "replace", "description": "d", "reason": "r"}
    missing = take("propose_view", {**base, "set": "nothing-of-that-name"})
    assert missing["error"] == "set_not_found" and len(missing["sets"]) == 1
    take("propose_view", {**base, "set": doc(subset={"where": [{"col": HOSTILE, "op": "==", "value": HOSTILE}]})})
    assert "proposal" in take("propose_view", {**base, "set": doc(subset={"where": [{"col": HOSTILE, "op": "contains", "value": HOSTILE}]})})
    take("propose_view", {**base, "set": "main"})
    take("propose_view", {**base, "dataset": HOSTILE, "set": doc()})
    take("propose_view", {**base, "set": doc(), HOSTILE: 1})
    pid = take("propose_view", {**base, "set": doc()})["proposal"]
    world.result(pid, "preview", panels={TILE: {"state": "error", "message": HOSTILE}})
    for name in ("get_proposal", "wait_for_decision", "withdraw_proposal", "get_proposal"):
        take(name, {"proposal": pid})
    assert any(HOSTILE[:6] in json.dumps(a) for a in answers), "the walk met a name"
    records = activity.of(world.app.config, world.user, limit=50)[0]
    _check(records, "activity")
    assert all(HOSTILE[:6] not in r["text"] for r in records)


# ---- review of 8daf9bc6: H1 and L1 to L4 --------------------------------------------------------------------------------------

THEIRS = {"consent": {"selection": "x", "hosts": ["h"]}, "autoUpdate": True, "namesOf": {"kept": {"MADE UP#2": {"groups": []}}}}


def _shaped(shape):
    """A set with the user's own keys in one of the places the page reads panel settings from."""
    entry = {"type": "gene-set", "config": {**THEIRS, "title": "kept"}}
    if shape == "view.panels":
        return {"name": "t", "view": {"v": 1, "panels": [entry, {**entry, "type": "gene_set"}]}}
    if shape == "view.panels beside a layout":
        made = doc()
        made["view"]["panels"] = [{**entry, **THEIRS}]
        return made
    if shape == "layout.panelConfigs":
        made = doc("gene-set-a")
        made["view"]["layout"]["panelConfigs"]["gene-set-a"].update(THEIRS, title="kept")
        return made
    return {"name": "t", "panelConfigs": {"gene-set-a": {**entry, **THEIRS}}, "view": {"v": 1}}


FLAT = ["view.panels", "view.panels beside a layout"]


@pytest.mark.parametrize("mode", ["replace", "add"])
@pytest.mark.parametrize("shape", FLAT)
def test_the_flat_panel_list_is_refused_and_nothing_is_stored(world, shape, mode):
    """The card, the result and the tile limits read the layout only: a flat list would open panels nobody was shown."""
    refused = world.refused("legacy_panels_refused", set=_shaped(shape), mode=mode)
    assert "view.layout" in refused["message"]
    assert world.page.get("state").get_json()["proposals"] == []
    assert not proposals.root_dir(world.app.config).exists() or not list(proposals.root_dir(world.app.config).glob("*.json"))


@pytest.mark.parametrize("shape", FLAT)
def test_a_flat_panel_list_is_cleaned_all_the_same(shape):
    text = form.canonical(form.prepare(_shaped(shape), "d"))
    assert "consent" not in text and "autoUpdate" not in text and "gene" in text


@pytest.mark.parametrize("mode", ["replace", "add"])
@pytest.mark.parametrize("shape", ["layout.panelConfigs", "panelConfigs"])
def test_no_shape_of_panel_settings_keeps_the_users_own_keys_in_a_proposal(world, shape, mode):
    pid = world.ok(set=_shaped(shape), mode=mode)["proposal"]
    text = world.page.get(f"proposals/{pid}").get_json()["document"]
    assert "consent" not in text and "autoUpdate" not in text and "namesOf" not in text
    assert ("gene" in text) is (shape == "layout.panelConfigs"), "a top-level copy beside a view is not kept at all"


def test_a_result_holds_the_users_n_and_seed_no_more_than_their_filter(world):
    world.page.post(f"grants/{world.gid}/scope", {"dataset": on_disk(world.app, "a.zarr"), "values": True})      # else no part of a filter is told
    mine = {"col": "a_column", "op": "contains", "value": "x"}
    for spec, kept in (({"where": [mine]}, {"where": [mine]}), ({"where": [mine], "n": 100, "seed": 1}, {"where": [mine], "n": 100, "seed": 1})):
        pid = world.ok(set=doc(subset=spec))["proposal"]
        applied = {"where": [mine], "n": 100, "seed": 1}
        requested = {"where": [mine], "n": 4321, "seed": 99}
        world.result(pid, "preview", subset={"requested": requested, "applied": applied, "n": 5, "n_total": 9})
        told = world.get(pid)["result"]["subset"]
        assert told["requested"] == {"where": [mine]} and told["applied"] == kept
        world.page.post(f"proposals/{pid}/decline", {"dataset": "a.zarr"})


@pytest.mark.parametrize("auth", [True, False])
def test_an_unasked_accept_is_recorded_with_the_pages_name_and_id(tmp_path, monkeypatch, auth):
    from annzarro.server.admin import state_dir as admin_dir
    from annzarro.server.agent import levels
    monkeypatch.setattr(levels, "may_apply", lambda *a: (True, None))
    world = World(tmp_path, auth=auth)
    pid = world.ok()["proposal"]
    assert world.accept(pid, auto=True, filters={}).status_code == 200
    world.result(pid, "accepted")
    rows = [json.loads(line) for line in open(os.path.join(admin_dir(world.app.config), "audit.jsonl"), encoding="utf-8")]
    [made] = [r for r in rows if r["action"] == "agent.proposal_accept"]
    assert made["detail"]["page"] == PAGE and made["detail"]["applied"] == "unasked"
    [said] = [r["text"] for r in activity.of(world.app.config, world.user)[0] if "without asking" in r["text"]]
    second = world.ok()["proposal"]
    world.accept(second)
    [byhand] = [r["text"] for r in activity.of(world.app.config, world.user, limit=50)[0] if r["text"].startswith("You ")
                and "accepted" in r["text"]]
    if auth:
        assert "(page " not in said
    else:
        name = byhand[byhand.index("(page "):byhand.index(")") + 1]
        assert said.endswith(f"{name}."), said


def _result_row(world, pid):
    world.page.post(f"proposals/{pid}/result", {**world.body(pid), "phase": "preview", "panels": {TILE: RECORD}})
    return world.rows()[pid]


def test_the_rows_count_in_the_16_mib_as_the_documents_do(world, monkeypatch):
    size = len(form.canonical(form.prepare(doc(), "Two plots.")))
    monkeypatch.setattr(proposals, "USER_BYTES", size + 50)        # the document fits, its row does not
    world.refused("store_full")
    assert not list(proposals.root_dir(world.app.config).glob("?" * 32 + ".json"))


def test_a_result_that_does_not_fit_is_not_kept_and_the_review_still_stands(world, monkeypatch):
    pid = world.ok()["proposal"]
    row = world.rows()[pid]
    monkeypatch.setattr(proposals, "USER_BYTES", proposals._size(row) + 200)
    reply = world.result(pid, "preview", panels={TILE: RECORD})
    assert (reply.status_code, reply.get_json()) == (200, {"kept": False})
    row = world.rows()[pid]
    assert row["reviewing_until"] and row["results"]["preview"]["panels"] is None
    assert proposals._size(row) <= proposals.USER_BYTES


def test_an_ended_proposal_gives_up_its_document_and_result_for_a_newer_result(world, monkeypatch):
    old = world.ok()["proposal"]
    _result_row(world, old)
    world.page.post(f"proposals/{old}/decline", {"dataset": "a.zarr"})
    pid = world.ok()["proposal"]
    monkeypatch.setattr(proposals, "USER_BYTES", sum(proposals._size(r) for r in world.rows().values()) + 200)
    assert world.result(pid, "preview", panels={TILE: RECORD}).get_json() == {"kept": True}
    rows = world.rows()
    assert rows[old]["results"] == {} and rows[old]["bytes"] == 0 and rows[pid]["results"]["preview"]["panels"]
    assert not (proposals.root_dir(world.app.config) / f"{old}.json").exists()


def test_withdraw_checks_the_dataset_again(world):
    pid = world.ok()["proposal"]
    store.update(world.app.config, lambda data: data["grants"][world.gid].update(datasets=["b.zarr"]))
    payload, is_error = world.tool("withdraw_proposal", pid)
    assert is_error and payload["error"] == "not_in_scope", payload


@pytest.mark.parametrize("mode", ["replace", "add"])
@pytest.mark.parametrize("key", ["panelConfigs", "panels"])
def test_a_set_without_a_view_that_names_panels_at_its_top_is_refused(world, key, mode):
    """The page opens those panels and the card, which reads ``view.layout``, would show none."""
    entry = {"type": "gene-set", "config": {}}
    refused = world.refused("legacy_panels_refused", set={"name": "t", key: {"gene-set-a": entry} if key == "panelConfigs" else [entry]}, mode=mode)
    assert "view.layout" in refused["message"]
    assert world.page.get("state").get_json()["proposals"] == []
    assert not proposals.root_dir(world.app.config).exists() or not list(proposals.root_dir(world.app.config).glob("*.json"))


def test_a_set_as_the_app_saves_it_is_proposed_without_its_old_top_level_copy(world):
    """``Save in dataset`` writes ``panelConfigs`` beside ``view``; with a view the page reads the view's own, so the copy goes and
    what is stored is what the card counts."""
    saved = doc()
    saved["panelConfigs"] = {"gene-set-z": {"type": "gene-set", "config": {}}}
    pid = world.ok(set=saved)["proposal"]
    held = json.loads(world.page.get(f"proposals/{pid}").get_json()["document"])
    assert "panelConfigs" not in held and world.rows()[pid]["counted"] is True
    assert [p["id"] for p in world.rows()[pid]["panels"]] == [TILE]
