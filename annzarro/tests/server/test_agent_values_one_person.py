"""Where ``agent.values`` is not set: with sign-in, Values are offered only where AnnZarro can tell that one person alone reaches it, and in
doubt they are not. What the page is told, what a tick may do and what an agent receives come from that one answer, at every call."""
import os

import pytest

from annzarro.server import one_person
from annzarro.server.auth import AuthManager
from annzarro.server.agent import datasets, errors, render_tools, renders, store
from annzarro.server.agent.grants import user_key
from annzarro.server.policy import agents as settings
from annzarro.tests.server.admin_helpers import PASSWORD, USER, _once, unsafe_headers
from annzarro.tests.server.agent_helpers import Page, SiteClient, kept, make_token, state_dir_of
from annzarro.tests.server.rich_store import make_rich_store

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><path d="M0 0L1 1"/></svg>'
PROXY = {"X-Forwarded-For": "198.51.100.7"}


def one_account(tmp_path, accounts=1, **config):
    """An app with sign-in and ``accounts`` accounts, on this computer's own address, and nothing said about a proxy."""
    users = tmp_path / "users" / "users.json"
    users.parent.mkdir(parents=True)
    manager = AuthManager(user_file=str(users))
    manager._new_hash = _once.__get__(manager)
    for name in (USER, "bob")[:accounts]:
        manager.create_user(name, PASSWORD, is_admin=name == USER)
    if not accounts:
        users.write_text("{}", encoding="utf-8")
    (tmp_path / "data").mkdir()
    make_rich_store(tmp_path / "data" / "a.zarr", zarr2=True)
    return again(tmp_path, **config)


def again(tmp_path, **config):
    """The server started (once more) over the same files. ``admin_helpers.make_app`` would add accounts of its own."""
    from annzarro.server.core import create_app
    app = create_app({"TESTING": True, "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "app.log"), "auth_enabled": True,
                      "user_file": str(tmp_path / "users" / "users.json"), "state_dir": str(state_dir_of(tmp_path)),
                      "agent": {"connections": True}, **config})
    app.test_client_class = SiteClient
    return app


def offered(app):
    """The answer, asked everywhere it is given: the setting, the page's state and what a tick does."""
    page = Page(app, USER)
    _, gid = make_token(app, USER, datasets=["a.zarr"], name="Asks")
    answer = settings.setting(app.config, "agent.values")
    assert page.get("state").get_json()["policy"]["values"] is answer
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": True}).status_code == (200 if answer else 403)
    return answer


def visit(app, headers):
    """A signed-in request with ``headers``. The user signs in under the same ``Host``: the cookie belongs to that name."""
    client = app.test_client()
    host = {"Host": headers["Host"]} if "Host" in headers else {}
    assert client.post("/login", data={"username": USER, "password": PASSWORD}, headers=host).status_code == 302
    assert client.get("/api/v1/agent/state", headers=headers).status_code == 200


def test_one_account_on_this_computer_without_a_proxy_is_offered_values_and_the_tick_starts_off(tmp_path):
    app = one_account(tmp_path)
    _, gid = make_token(app, USER, datasets=["a.zarr"])
    row = next(g for g in Page(app, USER).get("state").get_json()["grants"] if g["id"] == gid)
    assert row["scopes"][kept(app, "a.zarr", USER)]["values"] is False
    assert offered(app) is True


@pytest.mark.parametrize("config", [{"proxy_count": 1}, {"host": "0.0.0.0"}, {"hosted": True}, {"hosted": False, "proxy_count": 1},
                                    {"agent": {"connections": True, "public_url": "https://lab.example.org"}}], ids=str)
def test_each_word_of_the_configuration_that_says_others_reach_it_is_enough(tmp_path, config):
    assert settings.setting(one_account(tmp_path, **config).config, "agent.values") is False


def test_hosted_false_stands_for_the_address_alone(tmp_path):
    (tmp_path / "one").mkdir(), (tmp_path / "two").mkdir()
    assert offered(one_account(tmp_path / "one", host="0.0.0.0", hosted=False)) is True
    assert offered(one_account(tmp_path / "two", hosted=False, accounts=2)) is False


@pytest.mark.parametrize("accounts", [0, 2])
def test_any_number_of_accounts_but_one_is_a_doubt(tmp_path, accounts):
    assert settings.setting(one_account(tmp_path, accounts=accounts).config, "agent.values") is False


def test_an_accounts_file_that_cannot_be_read_is_a_doubt(tmp_path):
    app = one_account(tmp_path)
    assert settings.setting(app.config, "agent.values") is True
    (tmp_path / "users" / "users.json").write_text("{", encoding="utf-8")
    assert settings.setting(app.config, "agent.values") is False


def test_a_second_account_made_while_it_runs_ends_it_at_the_next_call(tmp_path):
    app = one_account(tmp_path)
    assert offered(app) is True
    AuthManager(user_file=str(tmp_path / "users" / "users.json")).create_user("bob", PASSWORD)      # another process: ``annzarro user add``
    assert offered(app) is False


@pytest.mark.parametrize("accounts,config", [(2, {"proxy_count": 1, "hosted": True}), (1, {})], ids=["others", "one"])
@pytest.mark.parametrize("chosen", [True, False])
def test_the_setting_written_by_hand_wins_over_every_sign(tmp_path, accounts, config, chosen):
    app = one_account(tmp_path, accounts=accounts, agent={"connections": True, "values": chosen}, **config)
    Page(app, USER).get("state", headers=PROXY)
    assert offered(app) is chosen


def test_the_administrators_page_says_the_answer_of_now(tmp_path):
    app = one_account(tmp_path)
    client = Page(app, USER).client
    from annzarro.server.policy import REGISTRY
    from annzarro.server.policy.routes import engine
    with app.app_context():
        assert engine().default(REGISTRY.get("agent.values")) is True
        client.get("/api/v1/agent/state", headers=PROXY)
        assert engine().default(REGISTRY.get("agent.values")) is False


# ---- a proxy nobody declared ---------------------------------------------------------------------------------------------------

THROUGH = [PROXY, {"Forwarded": "for=198.51.100.7"}, {"X-Real-IP": "198.51.100.7"}, {"Via": "1.1 front"},
           {"Host": "lab.example.org"}, {"Host": "192.0.2.4:8000"},
           {"Origin": "https://lab.example.org", "Sec-Fetch-Site": "same-origin"},
           {"Referer": "https://lab.example.org/x", "Sec-Fetch-Site": "same-origin"}]


@pytest.mark.parametrize("headers", THROUGH, ids=str)
def test_a_proxy_nobody_declared_is_seen_and_remembered_for_page_and_agent_alike(tmp_path, headers):
    app = one_account(tmp_path)
    assert offered(app) is True
    visit(app, headers)
    assert offered(app) is False, "the next request came without the sign, and the answer stays"
    assert settings.setting(again(tmp_path).config, "agent.values") is False, "after a restart, and in every worker"
    mark = state_dir_of(tmp_path) / one_person.MARK
    assert mark.read_bytes() == b"", "one mark, and nothing of who came or from where"
    if os.name == "posix":
        assert mark.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("headers", [{"Host": "localhost:5000"}, {"Host": "127.0.0.1:18766"}, {"Host": "[::1]:8000"},
                                     {"Origin": "http://localhost:5000", "Host": "localhost:5000", "Sec-Fetch-Site": "same-origin"},
                                     {"Referer": "https://example.org/a-link", "Sec-Fetch-Site": "cross-site"},
                                     {"Referer": "https://example.org/a-link"}, {"Origin": "null"}], ids=str)
def test_this_computer_a_tunnel_to_it_and_a_link_on_another_site_are_no_proxy(tmp_path, headers):
    app = one_account(tmp_path)
    visit(app, headers)
    assert offered(app) is True


def test_a_page_that_proves_itself_by_its_token_shows_the_proxy_without_sec_fetch(tmp_path):
    app = one_account(tmp_path)
    client = Page(app, USER).client
    client.post("/api/v1/agent/pause-all", json={"paused": False}, headers=unsafe_headers(client, Origin="http://lab.example.org"))
    assert offered(app) is False


def test_a_stranger_cannot_set_the_mark(tmp_path):
    app = one_account(tmp_path)
    for path in ("/", "/login", "/api/v1/agent/state"):
        app.test_client().get(path, headers={**PROXY, "Host": "lab.example.org"})
    assert not (state_dir_of(tmp_path) / one_person.MARK).exists()
    assert offered(app) is True


def test_a_mark_that_cannot_be_written_means_off(tmp_path, monkeypatch):
    app = one_account(tmp_path)
    client = Page(app, USER).client

    def full(*_, **__):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(one_person.private_files, "open_private", full)
    client.get("/api/v1/agent/state", headers=PROXY)
    assert settings.setting(app.config, "agent.values") is False


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="modes do not hold for root")
def test_a_state_directory_that_takes_no_mark_means_off(tmp_path):
    app = one_account(tmp_path)
    folder = state_dir_of(tmp_path)
    os.chmod(folder, 0o500)
    try:
        assert settings.setting(app.config, "agent.values") is False
    finally:
        os.chmod(folder, 0o700)


# ---- from on to off, for what was given already --------------------------------------------------------------------------------

@pytest.fixture
def drawn(tmp_path):
    """An agent with Values, and an SVG of its own set that was drawn for it: ``(app, page, grant id, read, results)``."""
    from annzarro.tests.server.test_agent_renders import CLAIM, document, uri
    app = one_account(tmp_path)
    page = Page(app, USER)
    _, gid = make_token(app, USER, datasets=["a.zarr"], name="Plots")
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "images": "on", "values": True}).status_code == 200

    def grant():
        return store.read(app.config)["grants"][gid]
    with app.test_request_context():
        made = renders.create(app.config, user_key(USER), grant(), dataset=kept(app, "a.zarr", USER), document=document(), purpose="figure", panels=None,
                              formats=["svg"], width=None, height=None, scale=None, reason="", values=True)
    token = page.post(f"renders/{made['id']}/claim", {"kind": "same"}).get_json()["claim"]
    body = {"ok": True, "state": "ready", "images": {"svg": uri(SVG, "image/svg+xml")}, "seconds": 1, "browser": "Chrome/1"}
    reply = page.put(f"renders/{made['id']}/panels/{made['panels'][0]['id']}", body, headers={CLAIM: token})
    assert reply.status_code == 200, reply.get_data()

    def read():
        with app.test_request_context():
            return render_tools.read_resource(app.config, user_key(USER), grant(), f"annzarro-render://{made['id']}/p0.svg")[1]

    def images():
        with app.test_request_context():
            return [i["format"] for i in render_tools.get_render(app.config, user_key(USER), grant(), made["id"])["results"][0]["images"]]
    assert read() == SVG and images() == ["svg"]
    return app, page, gid, read, images


def test_going_off_reaches_the_tick_the_state_and_a_drawing_already_made(drawn):
    app, page, gid, read, images = drawn
    before = page.get("state")
    page.client.get("/api/v1/agent/state", headers=PROXY)
    after = page.get("state", headers={"If-None-Match": before.headers["ETag"]})
    assert after.status_code == 200, "the page is not told that nothing changed"
    assert next(g for g in after.get_json()["grants"] if g["id"] == gid)["scopes"][kept(app, "a.zarr", USER)]["values"] is False
    with pytest.raises(render_tools.ToolRefusal) as refused:
        read()
    assert (refused.value.code, refused.value.message) == ("values_not_offered", errors.sentence("values_not_offered"))
    assert images() == []


def test_a_cleared_tick_reaches_a_drawing_already_made(drawn):
    _, page, gid, read, images = drawn
    assert page.post(f"grants/{gid}/scope", {"dataset": "a.zarr", "values": False}).status_code == 200
    with pytest.raises(render_tools.ToolRefusal) as refused:
        read()
    assert refused.value.code == "values_scope_needed" and "the box Values" in refused.value.message
    assert images() == []


# ---- the agent's two sentences -------------------------------------------------------------------------------------------------

def test_an_agent_without_the_tick_is_told_where_the_user_finds_it_and_never_where_there_is_none(tmp_path):
    app = one_account(tmp_path)
    grant = {"name": "Plots", "datasets": ["a.zarr"], "scopes": {"a.zarr": {"images": "on", "values": False}}}

    def refused(grant):
        with app.app_context():
            return datasets.values_refused(app.config, grant, "a.zarr")
    assert refused(grant) == (
        "values_scope_needed", 'This needs Values for a.zarr. The user can tick them: Agents, Connected agents, the row of "Plots", the line of '
                               "a.zarr, the box Values.")
    assert refused({**grant, "scopes": {"a.zarr": {"values": True}}}) is None
    app.config["agent"] = {"connections": True, "values": False}
    assert refused(grant) == (
        "values_not_offered", "This AnnZarro does not offer Values (exact coordinates and the numbers of plots) to agents. The user cannot switch "
                              "them on; the administrator of this AnnZarro can (setting agent.values). Do not ask the user to tick anything. PNG "
                              "drawings and the rules of plots still work.")


@pytest.mark.parametrize("chosen,code", [(False, "values_not_offered"), (True, "values_scope_needed")])
def test_a_drawing_and_the_numbers_of_a_plot_say_the_same_sentence(tmp_path, chosen, code):
    from annzarro.server.agent import tools
    from annzarro.tests.server.test_agent_renders import document
    app = one_account(tmp_path, agent={"connections": True, "values": chosen})
    _, gid = make_token(app, USER, datasets=["a.zarr"], name="Plots")
    grant = store.read(app.config)["grants"][gid]
    with app.app_context():
        _, words = datasets.values_refused(app.config, grant, "a.zarr")
    with app.test_request_context():
        with pytest.raises(render_tools.ToolRefusal) as refused:
            render_tools.render(app.config, user_key(USER), USER, grant, {"dataset": "a.zarr", "set": document(), "formats": ["svg"]})
        answer = tools.with_values_words({"numbers": {"status": "not_allowed"}}, app.config, grant, "a.zarr")
    assert (refused.value.code, refused.value.message) == (code, words) and answer["numbers"]["message"] == words
