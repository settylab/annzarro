"""``dataset.refresh``: who has the Refresh dataset button and may POST /data/refresh (server/refresh_policy.py).

Login on and off, the YAML and the admin overlay, the desktop app, the start checks, the three "then Refresh dataset"
hints and the rule that nothing under annzarro/core knows the key."""
import argparse
import json
import pathlib
import re

import pytest

from annzarro.core import freshness
from annzarro.server import refresh_policy
from annzarro.server.core import create_app
from annzarro.tests.server import admin_helpers as ah
from annzarro.tests.server.rich_store import make_rich_store

REFRESH = "/api/v1/data/refresh"
POLICY = "/api/v1/admin/policy"
ME = "/api/v1/auth/me"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    import annzarro.core as core
    core.zarr_reader.clear_cache()
    yield
    core.zarr_reader.clear_cache()


def mode(value):
    return {"server": {"dataset_refresh": value}}


def login_app(tmp_path, value=None, **config):
    tmp_path.mkdir(parents=True, exist_ok=True)
    app = ah.make_app(tmp_path, refresh_min_interval_s=0, **(mode(value) if value else {}), **config)
    store = make_rich_store(tmp_path / "data" / "r.zarr")
    return app, store


def plain_app(tmp_path, value=None, **config):
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    store = make_rich_store(tmp_path / "data" / "r.zarr")
    app = create_app({"TESTING": True, "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "t.log"),
                      "refresh_min_interval_s": 0, **(mode(value) if value else {}), **config})
    return app.test_client(), store


def refresh(client, store, **kw):
    return client.post(REFRESH, query_string={"dataset_path": store}, headers=ah.unsafe_headers(client) if kw.pop("csrf", False) else None)


def can_refresh(client):
    return client.get(ME).get_json()["can_refresh"]


def reason(reply):
    return reply.get_json()["reason"]


# 1
def test_login_on_default_lets_admin_and_user_refresh(tmp_path):
    app, store = login_app(tmp_path)
    for name in (ah.ADMIN, ah.USER):
        client = ah.login(app, name)
        assert refresh(client, store, csrf=True).status_code == 200
        assert can_refresh(client) is True


# 2
def test_login_on_off_refuses_everyone_and_changes_no_generation(tmp_path):
    app, store = login_app(tmp_path, "off")
    for name in (ah.ADMIN, ah.USER):
        client = ah.login(app, name)
        before = freshness.generation(store)
        reply = refresh(client, store, csrf=True)
        assert reply.status_code == 403 and reason(reply) == "refresh_off"
        assert reply.get_json()["key"] == "dataset.refresh" and reply.get_json()["message"] == "Refresh dataset is turned off."
        assert can_refresh(client) is False
        assert freshness.generation(store) == before, "a refused call starts no generation"


# 3
def test_login_on_admins_lets_the_admin_and_refuses_the_user(tmp_path):
    app, store = login_app(tmp_path, "admins")
    user, admin = ah.login(app, ah.USER), ah.login(app, ah.ADMIN)
    reply = refresh(user, store, csrf=True)
    assert reply.status_code == 403 and reason(reply) == "refresh_admins_only"
    assert refresh(admin, store, csrf=True).status_code == 200
    assert (can_refresh(user), can_refresh(admin)) == (False, True)


# 4
def test_no_login_hosted_off(tmp_path):
    client, store = plain_app(tmp_path, "off", host="0.0.0.0", hosted=True)
    reply = refresh(client, store)
    assert reply.status_code == 403 and reason(reply) == "refresh_off"
    assert can_refresh(client) is False


# 5
def test_no_login_loopback_default_and_off(tmp_path):
    client, store = plain_app(tmp_path / "a", host="127.0.0.1")
    assert refresh(client, store).status_code == 200 and can_refresh(client) is True
    client, store = plain_app(tmp_path / "b", "off", host="127.0.0.1")
    reply = refresh(client, store)
    assert reply.status_code == 403 and reason(reply) == "refresh_off" and can_refresh(client) is False


# 6
def test_the_desktop_app_has_the_same_two_cases_and_its_message_names_no_server(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    client, store = plain_app(tmp_path / "a", host="127.0.0.1")
    assert refresh(client, store).status_code == 200 and can_refresh(client) is True
    client, store = plain_app(tmp_path / "b", "off", host="127.0.0.1")
    reply = refresh(client, store)
    assert reply.status_code == 403 and reason(reply) == "refresh_off" and can_refresh(client) is False
    assert "server" not in reply.get_json()["message"].lower()


# 6b
def test_the_flag_sets_the_key_to_off_and_beats_the_files(tmp_path, monkeypatch):
    from annzarro.utils.config_manager import ConfigManager
    for var in [v for v in __import__("os").environ if v.startswith("ANNZARRO_")]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(ConfigManager, "SYSTEM_CONFIG_PATH", str(tmp_path / "none.yaml"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "all.yaml").write_text('server:\n  dataset_refresh: "all"\n')
    plain = ConfigManager()
    plain.load_config(env="production", config_path=str(tmp_path / "all.yaml"))
    assert refresh_policy.configured_mode(plain.to_flask_config()) == "all"
    flagged = ConfigManager()
    flagged.load_config(env="production", config_path=str(tmp_path / "all.yaml"),
                        cli_args=argparse.Namespace(no_dataset_refresh=True))
    assert refresh_policy.configured_mode(flagged.to_flask_config()) == "off"
    shipped = ConfigManager()
    shipped.load_config(env="production")
    assert refresh_policy.configured_mode(shipped.to_flask_config()) is None, "the shipped value is not a decision"


def test_both_commands_take_the_flag():
    from annzarro import cli
    from annzarro.server import serve
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers()
    serve.add_parser(sub)
    assert parser.parse_args(["serve", "--no-dataset-refresh"]).no_dataset_refresh is True
    assert parser.parse_args(["serve"]).no_dataset_refresh is False
    main = cli.create_parser() if hasattr(cli, "create_parser") else None
    if main is not None:
        assert main.parse_args(["start", "--no-dataset-refresh"]).no_dataset_refresh is True


# 7
def test_check_config():
    assert refresh_policy.check_config({"auth_enabled": False, **mode("admins")}) == \
        "server.dataset_refresh: admins needs login (auth.enabled). Use all or off."
    assert refresh_policy.check_config({"auth_enabled": True, **mode("admins")}) is None
    assert "is not one of" in refresh_policy.check_config({"auth_enabled": True, **mode("some")})
    assert refresh_policy.check_config({}) is None


def test_admins_without_login_stops_the_start(tmp_path):
    with pytest.raises(ValueError, match="admins needs login"):
        create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "t.log"), **mode("admins")})


# 8
def test_a_dataset_that_does_not_exist_answers_404_under_off(tmp_path):
    client, _ = plain_app(tmp_path, "off")
    assert client.post(REFRESH, query_string={"dataset_path": str(tmp_path / "data" / "nope.zarr")}).status_code == 404


# 9
def test_admin_round_trip_and_the_yaml_ceiling(tmp_path):
    app, store = login_app(tmp_path / "a")
    admin, user = ah.login(app, ah.ADMIN), ah.login(app, ah.USER)
    put = lambda body: admin.put(POLICY, json=body, headers=ah.unsafe_headers(admin))
    listing = json.dumps(admin.get(POLICY).get_json())
    assert "dataset.refresh" in listing and "Refresh dataset button" in listing
    assert put({"dataset.refresh": "off"}).status_code == 200
    assert refresh(user, store, csrf=True).status_code == 403
    assert put({"dataset.refresh": "all"}).status_code == 200
    assert refresh(user, store, csrf=True).status_code == 200
    app, store = login_app(tmp_path / "b", "admins")
    admin = ah.login(app, ah.ADMIN)
    reply = admin.put(POLICY, json={"dataset.refresh": "all"}, headers=ah.unsafe_headers(admin))
    assert reply.status_code == 409 and reply.get_json()["errors"] == {"dataset.refresh": "config_ceiling"}


# 10
def test_the_cache_reset_answers_as_before_under_off(tmp_path):
    app, store = login_app(tmp_path, "off")
    admin = ah.login(app, ah.ADMIN)
    assert admin.post("/api/v1/cache/reset", query_string={"dataset_path": store}, headers=ah.unsafe_headers(admin)).status_code == 200


# 13
def _stale_store(tmp_path):
    import numpy as np
    import zarr
    store = make_rich_store(tmp_path / "data" / "r.zarr")
    root = zarr.open_group(store, mode="r+", use_consolidated=False)
    new = root["obs"].create_array("new_score", data=np.arange(200, dtype="float64"))
    new.attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
    root["obs"].attrs["column-order"] = list(root["obs"].attrs["column-order"]) + ["new_score"]
    return store


def _record_stale(store):
    from annzarro.core.zarr_reader import consolidated_staleness
    freshness.revalidate(store, min_interval_s=0, inspect=lambda: {"consolidated_stale": consolidated_staleness(store)})


def _structure_message(client, store):
    notice = client.get("/api/v1/data/dataset_structure", query_string={"dataset_path": store}).get_json()["consolidated_metadata"]
    assert notice and notice["stale"] is True
    return notice["message"]


def test_the_hints_are_dropped_where_the_requester_has_no_button(tmp_path):
    for value in ("off", "all"):
        base = tmp_path / value
        (base / "data").mkdir(parents=True)
        store = _stale_store(base)
        client = create_app({"TESTING": True, "data_dir": str(base / "data"), "log_file": str(base / "t.log"),
                             "refresh_min_interval_s": 0, **mode(value)}).test_client()
        _record_stale(store)
        text = _structure_message(client, store)
        assert text.endswith("on the store, then Refresh dataset.") if value == "all" else text.endswith("on the store.")
        assert ("Refresh dataset" in text) == (value == "all")


def test_the_hints_follow_the_requester_not_a_shared_cache(tmp_path):
    app, store = login_app(tmp_path, "admins")
    store = _stale_store(tmp_path)
    admin, user = ah.login(app, ah.ADMIN), ah.login(app, ah.USER)
    _record_stale(store)
    assert "then Refresh dataset" in _structure_message(admin, store)      # admin first, to catch a shared cache
    assert "Refresh dataset" not in _structure_message(user, store)
    assert "then Refresh dataset" in _structure_message(admin, store)


def test_the_read_error_and_the_chunking_notice_follow_the_setting(monkeypatch):
    import zarr
    from flask import Flask
    import importlib
    from annzarro.utils import refresh_words
    read_guard = importlib.import_module("annzarro.core.read_guard")
    zarr_reader = importlib.import_module("annzarro.core.zarr_reader")
    monkeypatch.setattr(zarr_reader, "_metadata_mismatch", lambda node: "obs/x is on disk but not in it")
    items = [{"element": "obsp/a", "chunks": (1, 8), "row_read_mb": 1e6}]
    monkeypatch.setattr(read_guard, "pairwise_chunking_items", lambda root: items)
    full = zarr_reader.store_read_error(object(), RuntimeError("x")).args[0]
    note_all = read_guard.chunking_notice(object(), "p1")["message"]
    assert "Refresh dataset" in full and "then refresh" in full and note_all.endswith("then Refresh dataset.")
    refresh_words.set_reader(lambda: False)
    try:
        short = zarr_reader.store_read_error(object(), RuntimeError("x")).args[0]
        note_off = read_guard.chunking_notice(object(), "p2")["message"]
    finally:
        refresh_words.set_reader(None)
    assert "Refresh dataset" not in short and "then refresh" not in short and short.endswith("on the store.")
    assert "Refresh dataset" not in note_off and note_off.endswith("(whole rows, a few thousand columns).")


# 14
def test_nothing_under_core_imports_the_key():
    core = pathlib.Path(refresh_policy.__file__).parents[1] / "core"
    offenders = [str(p) for p in core.rglob("*.py") if re.search(r"refresh_policy", p.read_text(encoding="utf-8"))]
    assert offenders == []


# An access.json that cannot be trusted fails closed, as for every key (admin/settings.py user_layer): a non-admin is
# refused (503, and auth/me says can_refresh false and still answers); an administrator, who has no per-user layer, is not affected.
@pytest.mark.parametrize("content", ["{not json", "", "[]", "null", '{"principals": "x"}'])
def test_an_unreadable_access_file_fails_closed_for_refresh(tmp_path, content):
    import os
    from annzarro.server.admin import settings
    app, store = login_app(tmp_path)
    path = settings.access_path(app.config)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    user, admin = ah.login(app, ah.USER), ah.login(app, ah.ADMIN)
    before = freshness.generation(store)
    reply = refresh(user, store, csrf=True)
    # the access model refuses a non-admin's read of the dataset first (503 access_unavailable), before the key is looked at
    assert reply.status_code == 503 and reason(reply) == "access_unavailable", content
    assert freshness.generation(store) == before
    assert user.get(ME).status_code == 200 and can_refresh(user) is False
    assert refresh(admin, store, csrf=True).status_code == 200 and can_refresh(admin) is True


def test_an_unreadable_overlay_fails_closed_for_everyone(tmp_path, monkeypatch):
    """The engine itself raising (any stored layer) is off, not the YAML's value: auth/me answers, the route refuses."""
    app, store = login_app(tmp_path)
    from annzarro.server.policy import resolver
    real = resolver.PolicyEngine.resolve_all

    def broken(self, user, names=None, *a, **k):
        if names is not None and list(names) == [refresh_policy.KEY]:
            raise ValueError("boom")
        return real(self, user, names, *a, **k)
    monkeypatch.setattr(resolver.PolicyEngine, "resolve_all", broken)
    for name in (ah.ADMIN, ah.USER):
        client = ah.login(app, name)
        assert client.get(ME).status_code == 200 and can_refresh(client) is False
        reply = refresh(client, store, csrf=True)
        assert reply.status_code == 403 and reason(reply) == "refresh_off"
