"""``ANNZARRO_REQUIRE_TOKEN``: the server of an export run answers only requests that carry its token."""
import pytest

from annzarro.server.core import create_app
from annzarro.server.request_token import ENV, HEADER

TOKEN = "t" * 43


def make_app(tmp_path):
    return create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path), "log_file": str(tmp_path / "t.log"),
                       "auth_enabled": False})


@pytest.fixture
def guarded(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, TOKEN)
    return make_app(tmp_path).test_client()


@pytest.mark.parametrize("path", ["/", "/api/v1/config", "/static/js/main.js", "/api/v1/nothing-here"])
def test_every_route_refuses_a_request_without_the_token(guarded, path):
    response = guarded.get(path)
    assert response.status_code == 403
    assert b"forbidden" in response.data


@pytest.mark.parametrize("value", ["", "x", TOKEN[:-1], TOKEN + "x", TOKEN.upper()])
def test_a_wrong_token_is_refused(guarded, value):
    assert guarded.get("/api/v1/config", headers={HEADER: value}).status_code == 403


def test_the_right_token_is_served_pages_scripts_and_data(guarded):
    headers = {HEADER: TOKEN}
    assert guarded.get("/api/v1/config", headers=headers).status_code == 200
    assert guarded.get("/", headers=headers).status_code == 200
    assert guarded.get("/static/js/main.js", headers=headers).status_code == 200


def test_unsafe_methods_are_refused_without_the_token_before_anything_else_runs(guarded):
    assert guarded.post("/api/v1/config", json={}).status_code == 403
    assert guarded.delete("/api/v1/config").status_code == 403


def test_without_the_variable_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    client = make_app(tmp_path).test_client()
    assert client.get("/api/v1/config").status_code == 200
    assert client.get("/api/v1/config", headers={HEADER: "anything"}).status_code == 200


def test_an_empty_variable_means_no_token(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, "")
    assert make_app(tmp_path).test_client().get("/api/v1/config").status_code == 200
