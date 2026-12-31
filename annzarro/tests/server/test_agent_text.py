"""``GET /agent``: the text a prompt names for an agent without the helper (``server/agent_text.py``; contract 0.10.0, 6.5)."""
import argparse
import re

import pytest

from annzarro.agent.bridge import command
from annzarro.server.agent_text import OFF, ON
from annzarro.server.request_token import ENV, HEADER
from annzarro.tests.server.admin_helpers import ADMIN, USER, login, make_app
from annzarro.tests.server.agent_helpers import make_agent_app, make_token

PORT = 39562
BASE = f"http://127.0.0.1:{PORT}"


def said(client, path="/agent", **sent):
    reply = client.get(path, **sent)
    assert (reply.status_code, reply.mimetype) == (200, "text/plain"), reply.get_data(as_text=True)[:200]
    assert reply.headers["Cache-Control"] == "no-store" and reply.headers["X-Content-Type-Options"] == "nosniff"
    return reply


@pytest.mark.parametrize("auth", [True, False])
def test_everybody_reads_the_same_text(tmp_path, auth):
    app = make_agent_app(tmp_path / "one", auth=auth, app_name="Name of this site")
    token, _ = make_token(app, user=USER if auth else None)
    asked = [(app.test_client(), {}), (app.test_client(), {"environ_base": {"REMOTE_ADDR": "10.1.2.3"}}),
             (app.test_client(), {"headers": {"Authorization": f"Bearer {token}"}}),
             (app.test_client(), {"headers": {"Origin": "https://other.example", "Sec-Fetch-Site": "cross-site"}}),
             (app.test_client(), {"environ_overrides": {"SCRIPT_NAME": "/mounted"}})]
    asked += [(login(app, name), {}) for name in (USER, ADMIN)] if auth else []
    replies = [said(client, **sent) for client, sent in asked]
    assert {r.get_data(as_text=True) for r in replies} == {ON}
    for r in replies:
        assert "X-AnnZarro-Instance" not in r.headers and "Set-Cookie" not in r.headers
    assert said(app.test_client(), "/agent/").get_data(as_text=True) == ON, "a program that adds a slash reads it too"
    another = make_agent_app(tmp_path / "two", auth=not auth)
    assert said(another.test_client()).get_data(as_text=True) == ON, "another AnnZarro says the same"


@pytest.mark.parametrize("auth", [True, False])
def test_where_agents_are_off_it_says_so_and_names_nothing_to_run(tmp_path, auth):
    client = make_app(tmp_path, auth=auth).test_client()
    assert [said(client, path).get_data(as_text=True) for path in ("/agent", "/agent/")] == [OFF, OFF]
    assert "Agents are off on this AnnZarro" in OFF and "`" not in OFF


@pytest.mark.parametrize("auth", [True, False])
def test_where_agents_could_not_start_it_says_that_they_are_off_and_not_why(tmp_path, auth):
    state = tmp_path / "state"
    state.mkdir()
    state.chmod(0o775)
    app = make_agent_app(tmp_path, auth=auth)
    assert "annzarro_agent_problem" in app.extensions and "annzarro_agent" not in app.extensions
    assert said(app.test_client()).get_data(as_text=True) == OFF


@pytest.mark.parametrize("text", [ON, OFF])
def test_the_text_is_short_and_holds_no_address_no_source_and_no_whole_command(text):
    assert len(text.splitlines()) <= 10 and text.isascii()
    for pattern in (r"(?m)^\s*[$>#%]", r"\b(uv|uvx|pip|pipx|conda|npx|curl|wget|sudo|sh|bash)\b", r"https?://", r"\w\.(org|com|io)\b", r"(^|\s)[~.]?/\w",
                    r"AZ[CA]1-", r"--\w", r"\d{4,}"):
        assert not re.search(pattern, text), pattern


def test_the_commands_it_names_are_the_helpers():
    parser = argparse.ArgumentParser()
    command.add_parsers(parser.add_subparsers())
    named = re.findall(r"`annzarro ([^`]+)`", ON)
    assert named == ["agent connect", "mcp"]
    for words in named:
        more = ["--connect", "http://127.0.0.1:1"] if words == "mcp" else []
        assert parser.parse_args([*words.split(), *more]).func


def test_the_choice_it_names_is_the_pages():
    assert re.findall(r'"([^"]+)"', ON) == ["Other ways to connect"], "the fold of the Agents panel, in the page's words"


def test_the_app_answers_it_without_its_token_and_nothing_else_with_it(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    monkeypatch.setenv("HOME", str(tmp_path))                  # the endpoint file is written under the home folder
    monkeypatch.setenv(ENV, "t" * 43)
    client = make_agent_app(tmp_path / "app").test_client()
    for path in ("/agent", "/agent/"):
        assert said(client, path, base_url=BASE).get_data(as_text=True) == ON
        assert client.get(path, base_url=f"http://other.example:{PORT}").status_code == 403, "the host rule holds"
        assert client.post(path, base_url=BASE).status_code == 403
    for path in ("/", "/agent//", "/agent/stage", "/agent/lane", "/agentx", "/api/v1/agent/hello"):
        assert client.get(path, base_url=BASE).status_code == 403, path


def test_the_server_of_an_export_goes_on_answering_nobody_without_its_token(tmp_path, monkeypatch):
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    monkeypatch.setenv(ENV, "t" * 43)
    client = make_app(tmp_path, auth=False).test_client()
    assert client.get("/agent").status_code == 403
    assert said(client, headers={HEADER: "t" * 43}).get_data(as_text=True) == OFF
