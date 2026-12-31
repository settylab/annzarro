"""A panel set saved on the server keeps its ``description`` as capped plain text (design 0.10.0, "Words for the story")."""
import pytest

from annzarro.server.core import create_app

API = "/api/v1/sessions"
INJECTION = '<img src=x onerror="alert(1)"><script>1</script>'


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"),
                      "log_file": str(tmp_path / "test.log"), "auth_enabled": False, "secret_key": "test-only-secret"})
    return app.test_client()


def _saved(client, name, **extra):
    assert client.post(f"{API}/save", json={"name": name, "dataset": "d.zarr", **extra}).status_code == 200
    return client.get(f"{API}/load", query_string={"name": name}).get_json()


def test_a_description_is_kept(client):
    assert _saved(client, "story", description="Two panels about CD3E.")["description"] == "Two panels about CD3E."


def test_a_long_description_is_cut_to_2000_characters(client):
    assert _saved(client, "long", description="y" * 5000)["description"] == "y" * 2000


def test_control_characters_are_removed(client):
    assert _saved(client, "ctl", description="a\x00b\x07c")["description"] == "abc"


@pytest.mark.parametrize("value", [None, 5, ["a"], {"a": 1}, "", "  "])
def test_what_is_not_text_is_dropped(client, value):
    assert "description" not in _saved(client, "nottext", description=value)


def test_html_is_stored_as_the_text_it_is(client):
    assert _saved(client, "inj", description=INJECTION)["description"] == INJECTION


def test_a_set_without_a_description_stays_without(client):
    assert "description" not in _saved(client, "plain")
