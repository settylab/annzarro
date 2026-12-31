"""An agent cannot be called AnnZarro: its words stand under its name, and that name is the page's own. A new one is told to choose another
name; one that has the name already goes on and is shown as "agent"."""
import pytest

from annzarro.agent import messages
from annzarro.server.agent import activity, grants, store
from annzarro.tests.server.agent_helpers import make_world, Page
from annzarro.tests.server.agent_keys import Agent, Tab, connected, world
from annzarro.tests.server.test_agent_key_pairing import local
from annzarro.tests.server.test_agent_mcp import call, new_session

TAKEN = ["AnnZarro", "annzarro", "Ann-Zarro", "Ann Zarro", "A.n.n Z a r r o", "AnnZarr0", "4nnZarro", "Ann2arro", "@nnZarro", "The AnnZarro assistant",
         "AnnZarr\u043e", "\u0410nnZarro", "Ann\u00b7Zarro", "\uff21nnZarro",
         # one letter from it
         "AnnZaro", "AnnZarrro", "Annzarr", "AnnZarr6", "AnZarro", "AnnZorro", "AnnZaror", "My Ann-Zaro",
         # an office
         "administrator", "Admin", "security", "System", "Support", "Your administrator", "the admin", "The System Administrator", "Security Support", "A.d.m.i.n", "adm1n",
         "Admins", "\u0410dministrator"]
FREE = ["Claude Code", "Agent", "Local agent", "zarr reader", "Codex 2", "\u4e2d\u6587\u4e2d\u6587\u4e2d\u6587\u4e2d\u6587", "Ann", "a", "\u4e2d\u6587\u4e2d\u6587\u4e2d", "the", "Your agent",
        "security reviewer", "support vector helper", "Systems biology", "Anna Z", "Hannah", "Ann's zebra", "Bizarro", "Joann 2"]


@pytest.fixture
def made(tmp_path, monkeypatch):
    app, clock = world(tmp_path, monkeypatch)
    return app, clock, Tab(app, "a")


@pytest.mark.parametrize("name", TAKEN)
def test_a_name_that_reads_as_annzarros_is_not_an_agents_own(name):
    assert not messages.own_name(messages.clean_name(name))


@pytest.mark.parametrize("name", FREE)
def test_any_other_name_is(name):
    assert messages.own_name(messages.clean_name(name))


def test_a_code_is_not_spent_on_such_a_name(tmp_path):
    app = make_world(tmp_path)
    page = Page(app)
    code = page.post("pairing").get_json()["code"]
    reply = app.test_client().post("/api/v1/agent/pair", json={"code": code, "name": "Ann-Zarro"})
    assert (reply.status_code, reply.get_json()["error"]) == (400, "name_refused")
    client = app.test_client()
    session = new_session(client)
    told = call(client, None, "pair", {"code": code, "name": "AnnZarr0"}, session=session)[0]
    assert told["error"] == "name_refused" and "the code still works" in told["message"]
    assert not call(client, None, "pair", {"code": code, "name": "Claude"}, session=session)[1]


def test_an_agent_with_a_key_is_refused_by_a_pasted_code_and_on_this_computer(made):
    app, clock, tab = made
    agent, invite = Agent(app, "AnnZarro"), tab.prompt()
    assert tab.paste(agent.code(invite)).status_code == 200
    assert agent.collect(invite) == {"error": "name_refused"}
    assert tab.poll()["grants"] == [] and [(r["status"], r["ended"]) for r in tab.poll()["requests"]] == [("ended", "name_refused")]
    agent.name = "Claude"
    assert agent.collect(invite) == {"status": "ended", "why": "name_refused"}, "the request ended at the refusal"
    assert tab.paste(agent.code(invite)).status_code == 200
    assert agent.collect(invite)["status"] == "allowed", "with a name of its own, once the user has pasted the same code again"
    status, told = local(app, Agent(app, "annzarro"))
    assert (status, told["error"]) == (400, "name_refused") and len(tab.poll()["grants"]) == 1


def test_refused_names_take_no_place_from_the_agents_that_wait(made):
    app, clock, tab = made
    invite = tab.prompt()
    for _ in range(grants.MAX_AGENTS):
        agent = Agent(app, "Your administrator")
        assert tab.paste(agent.code(invite)).status_code == 200 and agent.collect(invite) == {"error": "name_refused"}
    other = Agent(app, "Claude")
    assert tab.paste(other.code(invite)).status_code == 200 and other.collect(invite)["status"] == "allowed"


def test_a_name_that_was_not_pasted_ends_nobodys_request(made):
    app, clock, tab = made
    agent, invite = Agent(app, "Claude"), tab.prompt()
    assert tab.paste(agent.code(invite)).status_code == 200
    assert Agent(app, "admin").collect(invite) == {"error": "name_refused"}
    assert agent.collect(invite)["status"] == "allowed"


def test_one_that_has_the_name_goes_on_and_is_shown_as_agent(made):
    app, clock, tab = made
    agent, gid, invite = connected(app, tab, "Claude")

    def called(data):
        data["grants"][gid]["name"] = "AnnZarro"
    store.update(app.config, called)
    activity.record(app.config, user=grants.OWNER, text='"AnnZarro" asked to connect.', action="agent.pair", grant=gid, agent="AnnZarro", via="agent")
    agent.name = "AnnZarro"
    assert agent.collect(invite)["status"] == "allowed" and agent.tool("whoami") == (200, None)
    assert [g["name"] for g in tab.poll()["grants"]] == ["agent"]
    rows, _ = activity.of(app.config, grants.OWNER)
    assert (rows[0]["agent"], rows[0]["text"]) == ("agent", '"agent" asked to connect.')
