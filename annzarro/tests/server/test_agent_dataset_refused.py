"""A dataset of an agent's grant that the agent can no longer use: every tool, every ending and every page reply says which of the three
it is (not given, not to be opened for the user, a name two datasets bear), in the same words (``datasets.refusal``)."""
import json

import pytest

from annzarro.server import access
from annzarro.server.agent import datasets, limits, proposals, renders, store
from annzarro.tests.server.test_agent_mcp import call, rpc
from annzarro.tests.server.test_agent_page_text import NAME, namesakes, strict
from annzarro.tests.server.test_agent_proposals import doc

ADMIN = "More than one of the user's datasets has this name, so none of them is used. Tell the user: an administrator can rename one of the granted folders."
PAGE_ADMIN = "More than one of your datasets has this name, so none of them can be given to an agent. Ask an administrator to rename one of the granted folders."
#: reason -> (what the agent is told, its ``next``, why a proposal and a drawing ended, the start of the Activity record, the page's ``next``)
WORDS = {
    "not given": ("That dataset is not one this agent was given. whoami lists the datasets it may use.", None, "The agent's access ended.",
                  "An agent no longer has a dataset", None),
    "unreadable": ("AnnZarro cannot open that dataset for the user now, so this agent cannot use it.", None,
                   "AnnZarro cannot open the dataset for the user now.", "AnnZarro cannot open a dataset for you now", None),
    "namesake": ("Another of the user's datasets has the same name as that one, so this agent cannot use it.", ADMIN,
                 "Another of the user's datasets has the same name, so no agent can use either. An administrator can rename one of the granted folders.",
                 "Two of your datasets have the same name", PAGE_ADMIN),
}
PROPOSE = {"set": doc(), "mode": "add", "description": "D", "reason": "R"}


@pytest.fixture(autouse=True)
def _unmetered(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "take", lambda *a, **k: None)
    yield
    limits.reset()


class Lane:
    """bob's agent with ``a/pub/d.zarr``, a proposal and a drawing of it waiting; :meth:`lose` takes the dataset out of its reach."""

    def __init__(self, tmp_path):
        self.data = tmp_path / "data"
        self.app, self.page, (self.x, self.y) = namesakes(tmp_path, "y1/a/pub", "z1/b/pub")
        self.token, self.gid = self.page.pair()
        self.client = self.app.test_client()
        assert self.page.post(f"grants/{self.gid}/allow", {"datasets": [NAME], "see_view": True}).status_code == 200
        assert self.page.post(f"grants/{self.gid}/scope", {"dataset": NAME, "images": "on"}).status_code == 200
        self.proposal = self.ok("propose_view", dataset=NAME, **PROPOSE)["proposal"]
        self.drawing = self.ok("render", dataset=NAME, set=doc())["id"]

    def tool(self, name, **args):
        return call(self.client, self.token, name, args)

    def ok(self, name, **args):
        payload, is_error = self.tool(name, **args)
        assert not is_error, payload
        return payload

    def lose(self, reason):
        config = self.app.config
        if reason == "namesake":
            access.add_grant(config, "bob", "dir", str(self.data / "x1" / "a"), actor="root")
        elif reason == "unreadable":
            access.remove_grant(config, "bob", str(self.data / "y1" / "a" / "pub"))
        else:
            other = str(self.data / "z1" / "b" / "pub" / "d.zarr")
            store.update(config, lambda data: data["grants"][self.gid].update(datasets=[other], scopes={other: {"images": "on", "values": False}}))

    def row(self):
        return proposals._load(self.app.config)["proposals"][self.proposal]

    def ended(self):
        return [r for r in strict(self.page.get("activity"))["records"] if "ended" in r["text"]]


@pytest.fixture
def lane(tmp_path):
    return Lane(tmp_path)


TOOLS = {"describe_dataset": lambda lane: {"dataset": NAME}, "list_panel_sets": lambda lane: {"dataset": NAME},
         "check_panel_set": lambda lane: {"dataset": NAME, "set": doc()}, "render": lambda lane: {"dataset": NAME, "set": doc()},
         "propose_view": lambda lane: {"dataset": NAME, **PROPOSE},
         "get_proposal": lambda lane: {"proposal": lane.proposal}, "wait_for_decision": lambda lane: {"proposal": lane.proposal},
         "withdraw_proposal": lambda lane: {"proposal": lane.proposal},
         "get_render": lambda lane: {"id": lane.drawing}, "wait_for_render": lambda lane: {"id": lane.drawing},
         "cancel_render": lambda lane: {"id": lane.drawing}}


@pytest.mark.parametrize("reason", WORDS)
def test_every_tool_says_the_same_of_a_dataset_the_agent_cannot_use(lane, reason):
    """Before any page has asked, and again after one has."""
    said, what_next, *_ = WORDS[reason]
    lane.lose(reason)
    want = {"error": "not_in_scope", "message": said, **({"next": what_next} if what_next else {})}
    for when in ("the agent asks first", "a page has asked"):
        got = {name: lane.tool(name, **args(lane)) for name, args in TOOLS.items()}
        wrong = {name: payload for name, (payload, is_error) in got.items() if not is_error or payload != want}
        assert not wrong, f"{when}: {json.dumps(wrong, indent=1)}"
        assert lane.page.get("state").status_code == 200
    answer = rpc(lane.client, "resources/read", {"uri": f"annzarro-render://{lane.drawing}/cell-plot-a.png"}, lane.token).get_json()["error"]
    assert (answer["message"], answer.get("data")) == ("not_in_scope", {"next": what_next} if what_next else None)


@pytest.mark.parametrize("reason", WORDS)
@pytest.mark.parametrize("first", ["page", *(name for name in TOOLS if "proposal" in name or "decision" in name)])
def test_a_proposal_ends_with_its_reason_and_one_record_whoever_asks_first(lane, reason, first):
    _, _, why, record, _ = WORDS[reason]
    lane.lose(reason)
    if first == "page":
        state = strict(lane.page.get("state"))
        assert state["proposals"] == [] and any(r["text"].startswith(record) for r in state["activity_tail"]), state["activity_tail"]
    else:
        lane.tool(first, **TOOLS[first](lane))
    assert (lane.row()["status"], lane.row()["why"]) == ("withdrawn", why)
    shown = strict(lane.page.get(f"proposals/{lane.proposal}"))
    assert (shown["status"], shown["why"]) == ("withdrawn", why)
    strict(lane.page.get("state"))
    records = lane.ended()
    assert len(records) == 1, records
    only = records[0]
    assert only["text"].startswith(f'{record}, so a proposal of "Test agent" for ') and only["agent"] == "Test agent" and only["dataset"], only


@pytest.mark.parametrize("reason", WORDS)
@pytest.mark.parametrize("first", ["page", "get_render", "wait_for_render", "cancel_render"])
def test_a_drawing_ends_with_its_reason_whoever_asks_first(lane, reason, first):
    _, _, why, _, page_next = WORDS[reason]
    lane.lose(reason)
    if first != "page":
        lane.tool(first, **TOOLS[first](lane))
    [row] = strict(lane.page.get("state"))["renders"]
    assert (row["status"], row["status_why"]) == ("declined", why)
    reply = lane.page.get(f"renders/{lane.drawing}")
    if reason == "not given":
        assert reply.status_code == 200 and strict(reply)["status_why"] == why, "the user may still read it themselves"
    else:
        assert (reply.status_code, strict(reply)) == (403, {"error": "not_in_scope", **({"next": page_next} if page_next else {})})


@pytest.mark.parametrize("reason", WORDS)
def test_an_accept_after_the_dataset_is_lost_says_why_and_leaves_a_record(lane, reason):
    _, _, why, record, page_next = WORDS[reason]
    sha256 = strict(lane.page.get(f"proposals/{lane.proposal}"))["sha256"]
    lane.lose(reason)
    reply = lane.page.post(f"proposals/{lane.proposal}/accept", {"sha256": sha256, "page": "0123456789abcdef"})
    assert (reply.status_code, strict(reply)) == (409, {"error": "not_in_scope", **({"next": page_next} if page_next else {})})
    assert lane.row()["why"] == why and [r["text"].startswith(record) for r in lane.ended()] == [True]


@pytest.mark.parametrize("reason", WORDS)
def test_whoami_says_which_dataset_cannot_be_used_and_why(lane, reason):
    said, what_next, *_ = WORDS[reason]
    assert "unusable" not in lane.ok("whoami")
    lane.lose(reason)
    told = lane.ok("whoami")
    if reason == "not given":
        assert told["datasets"] == ["b/pub/d.zarr"] and "unusable" not in told, "it is not in the grant: nothing is said of it"
        return
    [name] = told["datasets"]
    assert told.get("unusable") == {name: {"why": said, **({"next": what_next} if what_next else {})}}
    assert str(lane.data) not in json.dumps(told)


@pytest.mark.parametrize("reason", WORDS)
def test_activity_says_why_a_dataset_the_agent_asked_for_was_refused(lane, reason):
    asked = {"not given": "a dataset it was not given.", "unreadable": "a dataset that AnnZarro cannot open for you now.",
             "namesake": "a dataset that has the same name as another of yours."}[reason]
    lane.lose(reason)
    lane.tool("describe_dataset", dataset=NAME)
    assert [r["text"] for r in strict(lane.page.get("activity"))["records"] if "asked for" in r["text"]] == [f'"Test agent" asked for {asked}']


def test_a_dataset_that_is_gone_is_told_as_one_that_cannot_be_opened(lane):
    import shutil
    shutil.rmtree(lane.y)
    payload, is_error = lane.tool("describe_dataset", dataset=NAME)
    assert is_error and payload == {"error": "not_in_scope", "message": WORDS["unreadable"][0]}


@pytest.mark.parametrize("reason", ["unreadable", "namesake"])
def test_nothing_is_said_of_a_dataset_the_agent_was_not_given(lane, reason):
    """bob has b/pub/d.zarr too, and folders above his grants; the agent was given neither."""
    lane.lose(reason)
    for name in ("b/pub/d.zarr", "y1/a/pub/d.zarr", "x1/a/pub/d.zarr", "pub/d.zarr", "none.zarr", lane.x, f"{lane.y}x"):
        payload, is_error = lane.tool("describe_dataset", dataset=name)
        assert is_error and payload == {"error": "not_in_scope", "message": WORDS["not given"][0]}, name


def test_a_dataset_that_can_be_used_again_is_used_again(lane):
    lane.lose("namesake")
    assert lane.tool("get_render", id=lane.drawing)[1]
    access.remove_grant(lane.app.config, "bob", str(lane.data / "x1" / "a"))
    assert lane.ok("describe_dataset", dataset=NAME)["dataset"] and "unusable" not in lane.ok("whoami")
    assert lane.ok("get_render", id=lane.drawing)["status_why"] == WORDS["namesake"][2], "what ended stays ended, with its reason"


def test_the_names_an_agent_was_told_stay_out_of_the_page(lane):
    assert store.read(lane.app.config)["grants"][lane.gid].get("called") == {lane.y: NAME}
    assert "called" not in strict(lane.page.get("state"))["grants"][0] and "called" not in lane.ok("whoami")
    with lane.app.app_context():
        assert datasets.refusal(lane.app.config, "bob", None, lane.y) is None
        assert renders.closed(lane.app.config, {"user": "user:bob", "dataset": lane.x}) is not None
