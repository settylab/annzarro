"""``/api/v1/dataset/panel-sets``: the panel sets stored in a dataset, the policy that lets users save them, the lock
check and the startup rules (server/routes/dataset_panel_sets.py, server/dataset_sets_policy.py)."""
import argparse
import json
import logging
import os
import shutil
import threading

import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_gate
from annzarro.server import dataset_sets_policy as policy_keys
from annzarro.server.core import create_app
from annzarro.tests.core.panel_sets_store import make_store, sample_set, store_copy
from annzarro.tests.core.test_dataset_panel_sets_h5ad import Holder
from annzarro.tests.server import admin_helpers as ah

BASE = "/api/v1/dataset/panel-sets"
KINDS = ["v2", "h5ad"]


@pytest.fixture(autouse=True)
def no_clone(monkeypatch):
    from annzarro.core import h5ad_panel_sets
    monkeypatch.setattr(h5ad_panel_sets, "CLONE_ENABLED", False)
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    monkeypatch.delenv("HDF5_USE_FILE_LOCKING", raising=False)


def write_on(mode="all"):
    return {"server": {"dataset_panel_sets": {"write": mode}}}


class Records:
    """Log records of the routes' logger (the app's logging does not propagate to the root, where caplog listens)."""

    def __init__(self):
        self.records = []
        self.handler = logging.Handler(logging.DEBUG)
        self.handler.emit = self.records.append
        self.logger = logging.getLogger("annzarro.server.routes.dataset_panel_sets")

    def __enter__(self):
        self.logger.addHandler(self.handler)
        self.level, _ = self.logger.level, self.logger.setLevel(logging.DEBUG)
        return self

    def __exit__(self, *exc):
        self.logger.removeHandler(self.handler)
        self.logger.setLevel(self.level)

    def messages(self):
        return [r.getMessage() for r in self.records]


def make_client(tmp_path, kind="v2", sets=None, default=None, **config):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    store = make_store(kind, data, sets, default=default, name="atlas") if sets is not None else store_copy(kind, data, "atlas")
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "t.log"), **config})
    return app, app.test_client(), store


def q(path, **extra):
    return {"dataset_path": path, **extra}


def post(client, route, path, body, **kw):
    return client.post(f"{BASE}/{route}", query_string=q(path), data=json.dumps(body), content_type="application/json", **kw)


def tree(path):
    import hashlib
    digest = hashlib.sha256()
    if os.path.isfile(path):
        return hashlib.sha256(open(path, "rb").read()).hexdigest()
    for here, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(here, name)
            digest.update(os.path.relpath(full, path).encode() + open(full, "rb").read())
    return digest.hexdigest()


# ---- reading ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
def test_the_listing_the_load_and_the_default(tmp_path, kind):
    app, client, store = make_client(tmp_path, kind, {"A": sample_set("A"), "B": sample_set("B")}, default="B", **write_on())
    reply = client.get(BASE, query_string=q(store))
    body = reply.get_json()
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    assert [s["key"] for s in body["sets"]] == ["A", "B"] and body["default"] == "B" and body["version"] == "1.0"
    assert body["format"] == ("h5ad" if kind == "h5ad" else "zarr") and body["can_write"] is True and body["refusal"] is None
    assert body["limits"]["sets"] == ps.MAX_SETS and "default_set" not in body and store not in json.dumps(body)
    with_default = client.get(BASE, query_string=q(store, with_default="1")).get_json()
    assert with_default["default_set"]["key"] == "B" and with_default["default_set"]["set"]["name"] == "B"
    loaded = client.get(f"{BASE}/load", query_string=q(store, key="A"))
    assert loaded.status_code == 200 and loaded.get_json()["set"]["view"]["layout"]["hierarchy"]
    assert "dataset" not in loaded.get_json()["set"] and "someone" not in loaded.get_data(as_text=True)


@pytest.mark.parametrize("kind", KINDS)
def test_a_dataset_without_sets_and_a_key_that_is_not_listed(tmp_path, kind):
    app, client, store = make_client(tmp_path, kind)
    body = client.get(BASE, query_string=q(store)).get_json()
    assert body["sets"] == [] and body["default"] is None and body["present"] is False
    for key in ("nope", "../x", ""):
        assert client.get(f"{BASE}/load", query_string=q(store, key=key)).status_code == 404
    assert client.get(f"{BASE}/load", query_string=q(store)).status_code == 404
    assert client.get(BASE).status_code == 400
    assert client.get(BASE, query_string=q(str(tmp_path / "data" / "missing.zarr"))).status_code == 404


def test_a_read_only_store_lists_and_says_why_it_cannot_be_written(tmp_path):
    if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
        pytest.skip("needs a user the mode applies to")
    app, client, store = make_client(tmp_path, "v2", {"A": sample_set()}, **write_on())
    target = os.path.join(store, "uns", "annzarro", "panel_sets", "sets")
    os.chmod(target, 0o555)
    try:
        body = client.get(BASE, query_string=q(store)).get_json()
        assert [s["key"] for s in body["sets"]] == ["A"] and body["can_write"] is False and body["refusal"]["reason"] == "read_only"
        assert client.get(f"{BASE}/write-check", query_string=q(store)).get_json()["refusal"]["reason"] == "read_only"
    finally:
        os.chmod(target, 0o755)


def test_a_remote_store_lists_and_is_never_written(tmp_path):
    pytest.importorskip("fsspec")
    pytest.importorskip("aiohttp")
    import functools
    import http.server
    from annzarro.tests import zarr_compat
    served = tmp_path / "served"
    served.mkdir()
    store = make_store("v2", served, {"Overview": sample_set()}, default="Overview", name="toy")
    zarr_compat.consolidate(store)
    quiet = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a, **k: None})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(quiet, directory=str(served)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/toy.zarr"
        app, client, _ = make_client(tmp_path, "v2", **write_on())
        body = client.get(BASE, query_string=q(url, with_default="1")).get_json()
        assert body["format"] == "remote" and body["default"] == "Overview" and body["default_set"]["key"] == "Overview"
        assert body["can_write"] is False and body["refusal"]["reason"] == "remote"
        check = client.get(f"{BASE}/write-check", query_string=q(url)).get_json()
        assert check["can_write"] is False and check["refusal"]["reason"] == "remote" and check["format"] == "remote"
        assert post(client, "save", url, {"name": "X", "set": sample_set()}).get_json()["reason"] == "remote"
    finally:
        server.shutdown()
        server.server_close()


# ---- the policy ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
def test_by_default_nothing_is_written_and_a_confirmation_does_not_change_that(tmp_path, kind):
    app, client, store = make_client(tmp_path, kind, {"A": sample_set()})
    before = tree(store)
    body = client.get(BASE, query_string=q(store)).get_json()
    assert body["can_write"] is False and body["refusal"]["reason"] == "policy_off" and "turned off" in body["refusal"]["message"]
    check = client.get(f"{BASE}/write-check", query_string=q(store)).get_json()
    assert check["can_write"] is False and check["refusal"]["reason"] == "policy_off" and check["confirm"] is None
    for route, payload in (("save", {"name": "B", "set": sample_set("B"), "confirm_unlocked": True}), ("delete", {"key": "A"}),
                           ("default", {"key": "A"})):
        reply = post(client, route, store, payload)
        assert reply.status_code == 403 and reply.get_json()["reason"] == "disabled_by_policy"
    assert tree(store) == before


def test_the_desktop_app_has_saving_off_until_chosen(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    assert policy_keys._default_write({}) == "off"
    app, client, store = make_client(tmp_path, "v2")
    check = client.get(BASE, query_string=q(store)).get_json()
    assert check["can_write"] is False and check["refusal"]["reason"] == "policy_off"
    reply = post(client, "save", store, {"name": "B", "set": sample_set("B")})
    assert reply.status_code == 403 and reply.get_json()["reason"] == "disabled_by_policy"


@pytest.mark.parametrize("kind", KINDS)
def test_the_desktop_app_saves_when_set_to_all(tmp_path, monkeypatch, kind):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    app, client, store = make_client(tmp_path, kind, **write_on("all"))
    assert client.get(BASE, query_string=q(store)).get_json()["can_write"] is True
    saved = post(client, "save", store, {"name": "Overview", "set": sample_set(), "default": True})
    assert saved.status_code == 200 and saved.get_json()["key"] == "Overview" and saved.get_json()["status"] == "saved"


def test_the_desktop_app_can_still_turn_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    app, client, store = make_client(tmp_path, "v2", **write_on("off"))
    assert client.get(BASE, query_string=q(store)).get_json()["refusal"]["reason"] == "policy_off"


@pytest.mark.parametrize("kind", KINDS)
def test_save_overwrite_default_and_delete_through_the_routes(tmp_path, kind):
    app, client, store = make_client(tmp_path, kind, **write_on())
    first = post(client, "save", store, {"name": "Overview", "set": sample_set(), "default": True}).get_json()
    assert first["created"] is True and first["default"] == "Overview" and first["bytes"] > 100
    again = post(client, "save", store, {"name": "overview", "set": sample_set()})
    assert again.status_code == 409 and again.get_json()["reason"] == "exists"
    over = post(client, "save", store, {"name": "overview", "set": sample_set(constants={"focusedGene": "G"}), "overwrite": True})
    assert over.status_code == 200 and over.get_json()["created"] is False and over.get_json()["key"] == "Overview"
    assert client.get(f"{BASE}/load", query_string=q(store, key="Overview")).get_json()["set"]["constants"] == {"focusedGene": "G"}
    post(client, "save", store, {"name": "Second", "set": sample_set("Second")})
    assert post(client, "default", store, {"key": "Second"}).get_json()["default"] == "Second"
    assert client.get(BASE, query_string=q(store)).get_json()["default"] == "Second"
    assert post(client, "default", store, {"key": None}).get_json()["default"] is None
    assert post(client, "default", store, {"key": "Nope"}).status_code == 404
    deleted = post(client, "delete", store, {"key": "Overview"})
    assert deleted.status_code == 200 and deleted.get_json()["status"] == "deleted"
    assert post(client, "delete", store, {"key": "Overview"}).status_code == 404
    assert [s["key"] for s in client.get(BASE, query_string=q(store)).get_json()["sets"]] == ["Second"]


@pytest.mark.parametrize("payload,status,reason", [
    ({"name": "", "set": {}}, 422, "bad_name"),
    ({"name": "X", "set": [1]}, 422, "not_a_set"),
    ({"name": "X", "set": {"nothing": 1}}, 422, "not_a_set"),
    ({"name": "X", "set": sample_set(), "overwrite": "yes"}, 400, "bad_request"),
    ({"name": "X", "set": sample_set(), "default": "yes"}, 400, "bad_request"),
    ({"name": "CON", "set": sample_set()}, 422, "bad_name"),
])
def test_bad_requests_are_refused_and_change_nothing(tmp_path, payload, status, reason):
    app, client, store = make_client(tmp_path, "v2", {"A": sample_set()}, **write_on())
    before = tree(store)
    reply = post(client, "save", store, payload)
    assert reply.status_code == status and reply.get_json()["reason"] == reason
    assert tree(store) == before


def test_malformed_bodies_and_a_missing_path(tmp_path):
    app, client, store = make_client(tmp_path, "v2", **write_on())
    assert client.post(f"{BASE}/save", query_string=q(store), data="[1]", content_type="application/json").status_code == 400
    assert client.post(f"{BASE}/save", query_string=q(store), data="nope", content_type="application/json").status_code == 400
    assert client.post(f"{BASE}/save", data="{}", content_type="application/json").status_code == 400
    huge = json.dumps({"name": "X", "set": sample_set(constants={"pad": "x" * (3 * ps.MAX_SET_BYTES)})})
    assert client.post(f"{BASE}/save", query_string=q(store), data=huge, content_type="application/json").status_code == 413
    assert post(client, "delete", store, {"key": 5}).status_code == 404
    assert post(client, "default", store, {}).status_code == 400


def test_a_set_over_the_size_limit_is_413(tmp_path):
    app, client, store = make_client(tmp_path, "v2", **write_on())
    big = sample_set(constants={"pad": "x" * (ps.MAX_SET_BYTES + 1)})
    reply = post(client, "save", store, {"name": "Big", "set": big})
    assert reply.status_code == 413 and reply.get_json()["reason"] == "set_too_large"


def test_a_server_that_names_nobody_for_admins_does_not_start(tmp_path):
    with pytest.raises(ValueError, match="admins needs login"):
        make_client(tmp_path, "v2", **write_on("admins"))


def test_without_login_every_write_is_logged_with_the_client_address(tmp_path):
    app, client, store = make_client(tmp_path, "v2", **write_on())
    with Records() as log:
        post(client, "save", store, {"name": "Overview", "set": sample_set()})
    line = [m for m in log.messages() if "dataset_panel_set.save" in m]
    assert line and "no login" in line[0] and "client" in line[0] and "atlas" in line[0]


# ---- login ------------------------------------------------------------------------------------------------------

def login_app(tmp_path, mode=None, kind="v2", **config):
    app = ah.make_app(tmp_path, **({"server": {"dataset_panel_sets": {"write": mode}}} if mode else {}), **config)
    data = tmp_path / "data"
    store = make_store(kind, data, {"A": sample_set()}, default="A", name="atlas")
    return app, store


def test_with_login_it_is_off_until_the_admin_enables_it(tmp_path):
    app, store = login_app(tmp_path)
    for name in (ah.ADMIN, ah.USER):
        client = ah.login(app, name)
        assert client.get(BASE, query_string=q(store)).get_json()["refusal"]["reason"] == "policy_off"
        assert post(client, "save", store, {"name": "B", "set": sample_set()}, headers=ah.unsafe_headers(client)).status_code == 403
    admin = ah.login(app, ah.ADMIN)
    changed = admin.put("/api/v1/admin/policy", json={"dataset.panel_sets.write": "all"}, headers=ah.unsafe_headers(admin))
    assert changed.status_code == 200, changed.get_data(as_text=True)
    user = ah.login(app, ah.USER)
    assert post(user, "save", store, {"name": "B", "set": sample_set("B")}, headers=ah.unsafe_headers(user)).status_code == 200


def test_the_settings_page_lists_the_key_with_its_warning(tmp_path):
    app, _ = login_app(tmp_path)
    admin = ah.login(app, ah.ADMIN)
    body = admin.get("/api/v1/admin/policy").get_json()
    text = json.dumps(body)
    assert "dataset.panel_sets.write" in text and "Know the risks" in text and "dataset.panel_sets.offer_default" in text


def test_admins_only_lets_an_admin_and_refuses_a_user(tmp_path):
    app, store = login_app(tmp_path, "admins")
    user, admin = ah.login(app, ah.USER), ah.login(app, ah.ADMIN)
    body = user.get(BASE, query_string=q(store)).get_json()
    assert body["can_write"] is False and body["refusal"]["reason"] == "admins_only"
    refused = post(user, "save", store, {"name": "B", "set": sample_set()}, headers=ah.unsafe_headers(user))
    assert refused.status_code == 403 and refused.get_json()["reason"] == "admins_only"
    assert admin.get(BASE, query_string=q(store)).get_json()["can_write"] is True
    saved = post(admin, "save", store, {"name": "B", "set": sample_set("B"), "default": True}, headers=ah.unsafe_headers(admin))
    assert saved.status_code == 200
    audit = open(os.path.join(app.admin_dir, "audit.jsonl")).read()
    assert "dataset_panel_set.save" in audit and '"key":"B"' in audit.replace(" ", "") and ah.ADMIN in audit


def test_with_all_every_signed_in_user_who_can_open_the_dataset_may_save_and_the_audit_names_them(tmp_path):
    app, store = login_app(tmp_path, "all")
    user = ah.login(app, ah.USER)
    assert post(user, "save", store, {"name": "B", "set": sample_set("B")}, headers=ah.unsafe_headers(user)).status_code == 200
    assert post(user, "delete", store, {"key": "B"}, headers=ah.unsafe_headers(user)).status_code == 200
    audit = open(os.path.join(app.admin_dir, "audit.jsonl")).read()
    assert "dataset_panel_set.save" in audit and "dataset_panel_set.delete" in audit and ah.USER in audit
    assert app.test_client().get(BASE, query_string=q(store)).status_code in (302, 401)       # login comes first


def test_a_write_without_the_csrf_token_is_refused(tmp_path):
    app, store = login_app(tmp_path, "all")
    user = ah.login(app, ah.USER)
    before = tree(store)
    reply = user.post(f"{BASE}/save", query_string=q(store), data=json.dumps({"name": "B", "set": sample_set()}),
                      content_type="application/json", headers={"X-AnnZarro-CSRF": "wrong"})
    assert reply.status_code == 403
    assert tree(store) == before


def test_a_restricted_user_without_the_dataset_gets_the_datasets_404(tmp_path):
    from annzarro.server import access
    app, store = login_app(tmp_path, "all")
    access.set_restricted(app.config, ah.USER, True)
    user = ah.login(app, ah.USER)
    for method, route, kwargs in (("get", "", {}), ("get", "/load", {"key": "A"}), ("get", "/write-check", {})):
        assert getattr(user, method)(BASE + route, query_string=q(store, **kwargs)).status_code == 404
    reply = post(user, "save", store, {"name": "B", "set": sample_set()}, headers=ah.unsafe_headers(user))
    assert reply.status_code == 404
    access.add_grant(app.config, ah.USER, "store", store, actor=ah.ADMIN)
    assert user.get(BASE, query_string=q(store)).status_code == 200


def test_a_confined_server_never_writes_outside_its_roots(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = make_store("v2", outside, {"A": sample_set()}, name="secret")
    app, store = login_app(tmp_path, "all")
    admin = ah.login(app, ah.ADMIN)
    reply = post(admin, "save", secret, {"name": "B", "set": sample_set()}, headers=ah.unsafe_headers(admin))
    assert reply.status_code in (403, 404)
    assert [s["key"] for s in ps.read_listing(secret)["sets"]] == ["A"]


# ---- the lock check ----------------------------------------------------------------------------------------------

def test_write_check_of_a_zarr_store_has_no_lock(tmp_path):
    app, client, store = make_client(tmp_path, "v2", **write_on())
    body = client.get(f"{BASE}/write-check", query_string=q(store)).get_json()
    assert body == {"can_write": True, "refusal": None, "format": "zarr", "lock": "not_applicable", "confirm": None,
                    "holders": None, "stale_write_flag": False}
    assert client.get(f"{BASE}/write-check", query_string=q(store)).headers["Cache-Control"] == "no-store"


@pytest.mark.skipif(os.name == "nt", reason="HDF5 takes no lock on Windows")
def test_write_check_and_save_of_an_h5ad_that_another_program_has_open(tmp_path):
    app, client, store = make_client(tmp_path, "h5ad", {"A": sample_set()}, **write_on())
    free = client.get(f"{BASE}/write-check", query_string=q(store)).get_json()
    assert free["can_write"] is True and free["lock"] == "free" and free["format"] == "h5ad" and free["confirm"] is None
    before = tree(store)
    with Holder(store):
        busy = client.get(f"{BASE}/write-check", query_string=q(store)).get_json()
        assert busy["can_write"] is False and busy["lock"] == "in_use" and busy["refusal"]["reason"] == "in_use"
        assert "open in another program" in busy["refusal"]["message"] and busy["holders"] is None      # names: desktop app only
        reply = post(client, "save", store, {"name": "B", "set": sample_set("B")})
        assert reply.status_code == 409 and reply.get_json()["reason"] == "in_use"
        assert post(client, "delete", store, {"key": "A"}).status_code == 409
        assert post(client, "default", store, {"key": None}).status_code == 409
    assert tree(store) == before
    assert post(client, "save", store, {"name": "B", "set": sample_set("B")}).status_code == 200


@pytest.mark.skipif(os.name == "nt", reason="needs flock")
def test_where_locking_cannot_be_detected_the_save_asks_for_a_confirmation_and_the_policy_comes_first(tmp_path, monkeypatch):
    monkeypatch.setenv("HDF5_USE_FILE_LOCKING", "FALSE")
    app, client, store = make_client(tmp_path, "h5ad", {"A": sample_set()}, **write_on())
    check = client.get(f"{BASE}/write-check", query_string=q(store)).get_json()
    assert check["can_write"] is True and check["lock"] == "undetectable" and check["confirm"]["reason"] == "cannot_lock"
    assert "cannot detect" in check["confirm"]["message"]
    before = tree(store)
    reply = post(client, "save", store, {"name": "B", "set": sample_set("B")})
    assert reply.status_code == 409 and reply.get_json()["reason"] == "confirm_needed" and reply.get_json()["confirm"]["reason"] == "cannot_lock"
    assert tree(store) == before
    ok = post(client, "save", store, {"name": "B", "set": sample_set("B"), "confirm_unlocked": True})
    assert ok.status_code == 200
    (tmp_path / "off").mkdir()
    app2, client2, store2 = make_client(tmp_path / "off", "h5ad", {"A": sample_set()})
    off = client2.get(f"{BASE}/write-check", query_string=q(store2)).get_json()
    assert off["refusal"]["reason"] == "policy_off" and off["confirm"] is None, "no save and no confirm where saving is not enabled"
    refused = post(client2, "save", store2, {"name": "B", "set": sample_set(), "confirm_unlocked": True})
    assert refused.status_code == 403


def test_a_confirmed_save_without_a_lock_is_audited_as_such(tmp_path, monkeypatch):
    monkeypatch.setenv("HDF5_USE_FILE_LOCKING", "FALSE")
    app, client, store = make_client(tmp_path, "h5ad", {"A": sample_set()}, **write_on())
    with Records() as log:
        assert post(client, "save", store, {"name": "B", "set": sample_set("B"), "confirm_unlocked": True}).status_code == 200
    assert any("confirmed_without_lock" in m for m in log.messages())


@pytest.mark.skipif(os.name == "nt", reason="needs flock and killed writers")
def test_a_file_marked_open_for_writing_by_a_killed_program(tmp_path):
    import signal
    import h5py
    from annzarro.tests.core.test_h5ad_write_flag import make_file, writer
    app, client, _ = make_client(tmp_path, "v2", **write_on())
    path = make_file(tmp_path / "data" / "flagged.h5ad")
    proc = writer(path)
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    check = client.get(f"{BASE}/write-check", query_string=q(path)).get_json()
    assert check["can_write"] is False and check["stale_write_flag"] is True and check["refusal"]["reason"] == "stale_write_flag"
    reply = post(client, "save", path, {"name": "B", "set": sample_set()})
    assert reply.status_code == 409 and reply.get_json()["reason"] == "stale_write_flag"
    listing = client.get(BASE, query_string=q(path))
    assert listing.status_code == 422 and "marked as open for writing" in listing.get_json()["error"]


# ---- locks and caches ---------------------------------------------------------------------------------------------

def test_two_parallel_saves_of_different_keys_both_land(tmp_path):
    app, client, store = make_client(tmp_path, "v2", **write_on())
    results = []

    def save(i):
        results.append(post(app.test_client(), "save", store, {"name": f"set {i}", "set": sample_set(f"set {i}")}).status_code)
    threads = [threading.Thread(target=save, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [200] * 4
    assert [s["key"] for s in client.get(BASE, query_string=q(store)).get_json()["sets"]] == [f"set {i}" for i in range(4)]


@pytest.mark.parametrize("kind", KINDS)
def test_a_held_lock_gives_503_busy(tmp_path, kind):
    from annzarro.server import atomic_store
    app, client, store = make_client(tmp_path, kind, {"A": sample_set()}, lock_timeout_s=0.3, **write_on())
    ready, release = threading.Event(), threading.Event()

    def hold():
        with ps.dataset_lock(store, str(h5ad_gate.state_root())):
            ready.set()
            release.wait(10)
    thread = threading.Thread(target=hold)
    thread.start()
    ready.wait(5)
    try:
        before = tree(store)
        reply = post(client, "save", store, {"name": "B", "set": sample_set("B")})
        assert reply.status_code == 503 and reply.headers["Retry-After"] and reply.get_json()["reason"] in ("busy", "gate_busy")
        assert tree(store) == before
    finally:
        release.set()
        thread.join()
        atomic_store.set_default_lock_timeout(10)


def test_the_result_cache_token_moves_for_a_consolidated_store_only_when_its_listing_changes(tmp_path):
    from annzarro.core import freshness
    from annzarro.tests import zarr_compat
    app, client, store = make_client(tmp_path, "v2", {"A": sample_set()}, **write_on())
    before = freshness.token(store)
    assert post(client, "save", store, {"name": "B", "set": sample_set("B")}).status_code == 200
    assert freshness.token(store) == before, "an unconsolidated store keeps its caches warm"
    zarr_compat.consolidate(store)
    before = freshness.token(store)
    assert post(client, "save", store, {"name": "A", "set": sample_set(constants={"x": 2}), "overwrite": True}).status_code == 200
    assert freshness.token(store) == before, "a listing that does not change is not rewritten"
    assert post(client, "save", store, {"name": "C", "set": sample_set("C")}).status_code == 200
    assert freshness.token(store) != before, "a new member changes the listing, which moves it"


def test_the_info_route_still_describes_a_store_with_sets_and_does_not_list_them_as_unknown(tmp_path):
    app, client, store = make_client(tmp_path, "v2", **write_on())
    post(client, "save", store, {"name": "A", "set": sample_set(), "default": True})
    body = client.get("/api/v1/datasets/info", query_string={"path": store, "parts": "about"}).get_json()
    assert body["about"]["unknown"] == [] and body["about"]["schema"]["version"] == "1.1"


# ---- starting ----------------------------------------------------------------------------------------------------------

def test_the_startup_warning():
    local = {"host": "127.0.0.1", "port": 8765, "auth_enabled": False, **write_on()}
    text = policy_keys.startup_warning({"host": "127.0.0.1", "port": 8765, "auth_enabled": False,
                                        "config_tree": write_on(), "config_origins": {"server.dataset_panel_sets.write": "user"}})
    assert text and text.startswith("WARNING: saving panel sets into datasets is ON") and "no login, so anyone who can reach http://127.0.0.1:8765" in text
    assert "--allow-dataset-writes" in text and "reachable from other computers" not in text
    reachable = policy_keys.startup_warning({"host": "0.0.0.0", "port": 8765, "auth_enabled": False, "server": {"dataset_panel_sets": {"write": "all"}}})
    assert "reachable from other computers" in reachable
    assert policy_keys.startup_warning({"host": "127.0.0.1", "auth_enabled": True, "server": {"dataset_panel_sets": {"write": "all"}}}) is None
    assert policy_keys.startup_warning({"host": "127.0.0.1", "auth_enabled": False}) is None
    assert policy_keys.startup_warning({"host": "127.0.0.1", "auth_enabled": False, "server": {"dataset_panel_sets": {"write": "off"}}}) is None
    assert local


def test_the_desktop_app_prints_no_warning(monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    assert policy_keys.startup_warning({"host": "127.0.0.1", "auth_enabled": False}) is None
    # also when someone chose all: the app's server is its own window's
    assert policy_keys.startup_warning({"host": "127.0.0.1", "auth_enabled": False,
                                        "server": {"dataset_panel_sets": {"write": "all"}}}) is None


def test_check_config():
    assert policy_keys.check_config({"auth_enabled": False, "server": {"dataset_panel_sets": {"write": "admins"}}}) == (
        "server.dataset_panel_sets.write: admins needs login (auth.enabled). Use all or off.")
    assert policy_keys.check_config({"auth_enabled": True, "server": {"dataset_panel_sets": {"write": "admins"}}}) is None
    assert policy_keys.check_config({"auth_enabled": False, "server": {"dataset_panel_sets": {"write": "all"}}}) is None
    assert "is not one of" in policy_keys.check_config({"auth_enabled": False, "server": {"dataset_panel_sets": {"write": "sometimes"}}})
    assert policy_keys.check_config({}) is None


def test_the_flag_sets_the_key_to_all_and_beats_the_files(tmp_path, monkeypatch):
    from annzarro.utils.config_manager import ConfigManager
    for var in list(os.environ):
        if var.startswith("ANNZARRO_"):
            monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(ConfigManager, "SYSTEM_CONFIG_PATH", str(tmp_path / "none.yaml"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "off.yaml").write_text('server:\n  dataset_panel_sets:\n    write: "off"\n')
    plain = ConfigManager()
    plain.load_config(env="production", config_path=str(tmp_path / "off.yaml"))
    assert policy_keys.configured_mode(plain.to_flask_config()) == "off"
    flagged = ConfigManager()
    flagged.load_config(env="production", config_path=str(tmp_path / "off.yaml"), cli_args=argparse.Namespace(allow_dataset_writes=True))
    assert policy_keys.configured_mode(flagged.to_flask_config()) == "all"
    shipped = ConfigManager()
    shipped.load_config(env="production")
    assert policy_keys.configured_mode(shipped.to_flask_config()) is None, "the value the package ships is not a decision"


def test_both_commands_take_the_flag():
    from annzarro import cli
    from annzarro.server import serve
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers()
    serve.add_parser(sub)
    assert parser.parse_args(["serve", "--allow-dataset-writes"]).allow_dataset_writes is True
    assert parser.parse_args(["serve"]).allow_dataset_writes is False
    main = cli.create_parser() if hasattr(cli, "create_parser") else None
    if main is not None:
        assert main.parse_args(["start", "--allow-dataset-writes"]).allow_dataset_writes is True


def test_an_unquoted_off_in_the_yaml_means_off():
    key = policy_keys.REGISTRY if hasattr(policy_keys, "REGISTRY") else None
    from annzarro.server.policy import REGISTRY
    assert REGISTRY.get(policy_keys.WRITE_KEY).type.validate(False) == "off"


# ---- after an overwrite every read path gives the new content ---------------------------------------------------------

@pytest.mark.parametrize("listing", ["plain", "consolidated"])
@pytest.mark.parametrize("kind", KINDS)
def test_after_an_overwrite_every_read_path_returns_the_new_set(tmp_path, kind, listing):
    """Overwriting does not have to move the freshness token (the listing of a consolidated store may be unchanged), so no
    server cache may hold a set: /load, the listing's metadata, the offer's default_set and the info route are all asked after
    each overwrite, same size and within the same clock tick included."""
    from annzarro.core import freshness
    from annzarro.tests import zarr_compat
    app, client, store = make_client(tmp_path, kind, {"A": sample_set("A")}, default="A", **write_on())
    if listing == "consolidated" and kind != "h5ad":
        zarr_compat.consolidate(store)
    for gene in ("GENE001", "GENE002", "GENE003"):                       # equal lengths: the same size every time
        before = freshness.token(store)
        reply = post(client, "save", store, {"name": "A", "set": sample_set("A", constants={"focusedGene": gene}), "overwrite": True})
        assert reply.status_code == 200
        assert client.get(f"{BASE}/load", query_string=q(store, key="A")).get_json()["set"]["constants"] == {"focusedGene": gene}
        body = client.get(BASE, query_string=q(store, with_default="1")).get_json()
        assert body["default_set"]["set"]["constants"] == {"focusedGene": gene}
        assert [s["key"] for s in body["sets"]] == ["A"] and body["sets"][0]["bytes"] == len(json.dumps(
            ps.clean_set(sample_set("A", constants={"focusedGene": gene})), ensure_ascii=False, separators=(",", ":")).encode())
        info = client.get("/api/v1/datasets/info", query_string={"path": store, "parts": "about,structure"})
        assert info.status_code == 200
        assert client.get(f"{BASE}/load", headers={"If-None-Match": '"x"'}, query_string=q(store, key="A")).headers["Cache-Control"] == "no-store"
        if kind == "h5ad":
            assert freshness.token(store) != before, "an h5ad file is replaced or rewritten, so its token moves"
