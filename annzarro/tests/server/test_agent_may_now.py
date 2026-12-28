"""What an agent is told of what it may do without the user's press: one sentence made at each call, true of what holds then."""
import pytest

from annzarro.server.agent import levels, may_now, proposal_tools
from annzarro.tests.server.test_agent_every_dataset import ask, no_kept_walk  # noqa: F401
from annzarro.tests.server.test_agent_level_images import Site, _fresh_limits  # noqa: F401
from annzarro.tests.server.test_agent_proposals import doc

FEW = ("cell-plot-a",)
MANY = tuple(f"cell-plot-{i}" for i in range(levels.MAX_UNASKED_PANELS + 1))


@pytest.fixture
def site(tmp_path, monkeypatch):
    return Site(tmp_path, monkeypatch, False)


def told(site):
    return ask(site.agent, "whoami")["may_now"]


def proposed(site, mode, ids=FEW, **view):
    made = ask(site.agent, "propose_view", dataset="a.zarr", set=doc(*ids, **view), mode=mode, description="d", reason="r")
    assert ask(site.agent, "withdraw_proposal", proposal=made["proposal"])["status"] == "withdrawn"
    said, end = made["next"], f" {proposal_tools.NEXT_CANNOT_WAIT}"
    if said.endswith(end):
        return said[:-len(end)]
    assert said.endswith(f" {may_now.LATER}") and said in {f"{arrives} {may_now.LATER}" for arrives in may_now.ARRIVES.values()}, "one of the two ends every answer"
    return said[:-len(may_now.LATER) - 1]


def test_whoami_says_what_holds_at_this_call(site):
    assert told(site) == f"{may_now.PROPOSALS['ask']} {may_now.IMAGES_ASK}"
    for level in ("add", "change"):
        assert site.let(level).status_code == 200
        assert told(site) == f"{may_now.PROPOSALS[level]} {may_now.IMAGES_LET}"
    assert site.let("change", images=False).status_code == 200
    assert told(site) == f"{may_now.PROPOSALS['change']} {may_now.IMAGES_ASK}", "a level that was not asked about images"
    site.clock.on(levels.LEASE_S + 1)
    assert told(site) == f"{may_now.PROPOSALS['ask']} {may_now.IMAGES_ASK}", "nobody told it; the next call says so"


@pytest.mark.parametrize("cap,words", [({"max_level": "ask"}, f"{may_now.NEVER} {may_now.IMAGES_ASK}"),
                                       ({"images": "off"}, f"{may_now.PROPOSALS['ask']} {may_now.NO_IMAGES}")])
def test_whoami_says_the_administrators_limits(tmp_path, monkeypatch, cap, words):
    assert told(Site(tmp_path, monkeypatch, False, **cap)) == words


def test_the_answer_to_a_proposal_says_whether_it_waits(site):
    assert proposed(site, "add") == proposed(site, "replace") == may_now.ASKS
    assert site.let("add").status_code == 200
    assert proposed(site, "add") == may_now.ARRIVES["add"] and proposed(site, "replace") == may_now.WAITS["mode"]
    made = ask(site.agent, "propose_view", dataset="a.zarr", set=doc(*FEW), mode="add", description="d", reason="r")
    assert "For you" not in made["next"] and made["next"].endswith(may_now.LATER), "it does not send the user to a card that may not be there"
    assert ask(site.agent, "withdraw_proposal", proposal=made["proposal"])["status"] == "withdrawn"
    assert site.let("change").status_code == 200
    assert proposed(site, "replace") == may_now.ARRIVES["replace"]


def test_a_proposal_that_always_waits_says_why(site):
    assert site.let("change").status_code == 200
    subset = {"subset": {"where": []}}
    assert proposed(site, "replace", **subset) == may_now.WAITS["subset"]
    assert proposed(site, "add", **subset) == may_now.ARRIVES["add"], "an addition does not change the cells shown"
    assert proposed(site, "add", MANY) == may_now.WAITS["too_many_panels"]


def test_the_answer_to_a_drawing_says_whether_the_user_is_asked(site):
    def drawn():
        made = site.ask_for()
        assert ask(site.agent, "cancel_render", id=made["id"])["status"] == "cancelled"
        return made["next"].split(" Call wait_for_render")[0]
    assert drawn() == may_now.DRAWN_ASKED
    assert site.let().status_code == 200 and drawn() == may_now.DRAWN_FOR_NOW
    assert site.images("on").status_code == 200 and drawn() == may_now.DRAWN_ALWAYS
    assert site.images("off").status_code == 200
    assert site.ask_for()["next"].startswith("Call wait_for_render"), "declined at once: nobody is asked"


def test_three_replacements_in_a_row_are_three_proposals_and_the_last_is_the_view(site):
    assert site.let("change").status_code == 200
    for n in range(3):
        pid = ask(site.agent, "propose_view", dataset="a.zarr", set=doc(f"cell-plot-{n}"), mode="replace", description="d", reason="r")["proposal"]
        body = {"sha256": site.a.get(f"proposals/{pid}").get_json()["sha256"], "page": site.a.load, "auto": True, "names_compared": True, "filters": {}, "dataset": "a.zarr"}
        assert site.a.post(f"proposals/{pid}/accept", body).status_code == 200
        assert site.a.post(f"proposals/{pid}/result", {"page": site.a.load, "sha256": body["sha256"], "phase": "accepted", "dataset": "a.zarr"}).get_json() == {"kept": True}
        assert ask(site.agent, "get_proposal", proposal=pid)["status"] == "accepted"


def test_the_agent_learns_nothing_of_tabs_or_of_who_chose(site):
    assert site.let().status_code == 200 and site.images("ask").status_code == 200
    answer = ask(site.agent, "whoami")
    assert "level_page" not in answer and answer["scopes"] == {"a.zarr": {"images": "ask", "values": False}}
    assert not {"tab", "tabs", "page", "apart"} & set(answer["may_now"].lower().replace(",", " ").replace(".", " ").split())
