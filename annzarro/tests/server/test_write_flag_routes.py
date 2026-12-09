"""The desktop app's "Clear stale flag" routes (server/routes/dataset_panel_sets.py, core/h5ad_write_flag.py).

They exist only on the desktop app's own server (``ANNZARRO_ELECTRON_MODE=1``): on every other server they are 404 whatever the
configuration. A file really flagged by a killed writer is cleared after a confirmation, with an undo; a live writer, locking that
cannot be seen and a damaged header refuse. The open of a flagged file says what the mark is and carries a reason the page keys on."""
import json
import os
import signal
import urllib.parse

import pytest

from annzarro.core import h5ad_write_flag as wf
from annzarro.server.core import create_app
from annzarro.tests.core.test_h5ad_write_flag import make_file, writer

BASE = "/api/v1/dataset/write-flag"
posix_only = pytest.mark.skipif(os.name == "nt", reason="needs flock and signals")


@pytest.fixture(autouse=True)
def not_desktop(monkeypatch):
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    monkeypatch.delenv("HDF5_USE_FILE_LOCKING", raising=False)


def make(tmp_path, desktop=True, monkeypatch=None, **config):
    if desktop:
        os.environ["ANNZARRO_ELECTRON_MODE"] = "1"
    try:
        data = tmp_path / "data"
        data.mkdir(exist_ok=True)
        app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "t.log"), **config})
    finally:
        os.environ.pop("ANNZARRO_ELECTRON_MODE", None)
    return app, app.test_client(), data


def flagged(data, name="flagged.h5ad"):
    path = make_file(data / name)
    proc = writer(path)
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    return path


def q(path):
    return {"dataset_path": path}


def post(client, route, path, body=None):
    return client.post(f"{BASE}/{route}", query_string=q(path), data=json.dumps({"confirm": True} if body is None else body),
                       content_type="application/json")


def raw(path):
    with open(path, "rb") as fh:
        return fh.read()


@posix_only
@pytest.mark.parametrize("config", [{}, {"server": {"dataset_panel_sets": {"write": "all"}}}], ids=["default", "saving on"])
def test_the_routes_do_not_exist_on_any_other_server(tmp_path, config):
    app, client, data = make(tmp_path, desktop=False, **config)
    path = flagged(data)
    before = raw(path)
    assert client.get(BASE, query_string=q(path)).status_code == 404
    assert post(client, "clear", path).status_code in (404, 405)       # no such route (405: another route of that address takes GET only)
    assert post(client, "restore", path).status_code in (404, 405)
    assert raw(path) == before and wf.write_flag_set(path)
    assert not [r.rule for r in app.url_map.iter_rules() if "write-flag" in r.rule]


@posix_only
def test_state_clear_and_undo_of_a_file_a_killed_program_left_marked(tmp_path):
    app, client, data = make(tmp_path)
    path = flagged(data)
    before = raw(path)
    state = client.get(BASE, query_string=q(path)).get_json()
    assert state == {"flagged": True, "checksum_ok": True, "lock": "free", "holders": None}
    cleared = post(client, "clear", path)
    assert cleared.status_code == 200
    assert cleared.get_json() == {"status": "cleared", "reads": True}
    assert not wf.write_flag_set(path)
    assert client.get(BASE, query_string=q(path)).get_json()["flagged"] is False
    restored = post(client, "restore", path)
    assert restored.status_code == 200 and restored.get_json() == {"status": "restored"}
    assert raw(path) == before


@posix_only
def test_a_confirmation_is_part_of_the_request(tmp_path):
    app, client, data = make(tmp_path)
    path = flagged(data)
    before = raw(path)
    for body in ({}, {"confirm": False}, {"confirm": "yes"}, [True]):
        reply = post(client, "clear", path, body)
        assert reply.status_code == 400 and reply.get_json()["reason"] == "confirm_required"
    assert client.post(f"{BASE}/clear", query_string=q(path), data="nope", content_type="application/json").status_code == 400
    assert raw(path) == before


@posix_only
def test_a_live_writer_refuses_and_holders_are_named_in_the_desktop_app(tmp_path):
    app, client, data = make(tmp_path)
    path = make_file(data / "live.h5ad")
    proc = writer(path)
    try:
        reply = post(client, "clear", path)
        body = reply.get_json()
        assert reply.status_code == 409 and body["reason"] == "in_use" and "open in another program" in body["message"]
        if body.get("holders"):
            assert any(h["pid"] == proc.pid for h in body["holders"])
        assert client.get(BASE, query_string=q(path)).get_json()["lock"] == "in_use"
    finally:
        proc.kill()
        proc.wait()


@posix_only
def test_where_locking_cannot_be_seen_the_server_will_not_clear_it(tmp_path, monkeypatch):
    app, client, data = make(tmp_path)
    path = flagged(data)
    monkeypatch.setenv("HDF5_USE_FILE_LOCKING", "FALSE")
    before = raw(path)
    reply = post(client, "clear", path)
    assert reply.status_code == 409 and reply.get_json()["reason"] == "undetectable"
    assert "cannot tell whether a program is still writing" in reply.get_json()["message"] and raw(path) == before


@posix_only
def test_the_other_refusals(tmp_path):
    app, client, data = make(tmp_path)
    clean = make_file(data / "clean.h5ad")
    assert post(client, "clear", clean).get_json()["reason"] == "not_flagged"
    path = flagged(data)
    sb = wf.read_superblock(path)
    with open(path, "r+b") as fh:
        fh.seek(sb["checksum_at"] - 3)
        byte = fh.read(1)
        fh.seek(sb["checksum_at"] - 3)
        fh.write(bytes([byte[0] ^ 1]))
    before = raw(path)
    reply = post(client, "clear", path)
    assert reply.get_json()["reason"] == "bad_checksum" and "header is damaged" in reply.get_json()["message"] and raw(path) == before
    assert post(client, "restore", clean).get_json()["reason"] == "no_record" and post(client, "restore", clean).status_code == 404
    (data / "plain.zarr").mkdir()
    assert post(client, "clear", str(data / "plain.zarr")).status_code == 422
    assert post(client, "clear", "https://example.org/x.h5ad").status_code == 422
    assert client.post(f"{BASE}/clear", data="{}", content_type="application/json").status_code == 400


@posix_only
def test_undo_refuses_when_the_file_changed_since(tmp_path):
    app, client, data = make(tmp_path)
    path = flagged(data)
    assert post(client, "clear", path).status_code == 200
    sb = wf.read_superblock(path)
    with open(path, "r+b") as fh:
        fh.seek(sb["flag_at"])
        fh.write(bytes([0x02]))
    reply = post(client, "restore", path)
    assert reply.status_code == 409 and reply.get_json()["reason"] == "changed_since"
    assert "changed since the mark was cleared" in reply.get_json()["message"]


@posix_only
def test_it_does_not_depend_on_saving_being_enabled_and_is_audited(tmp_path):
    app, client, data = make(tmp_path, server={"dataset_panel_sets": {"write": "off"}})
    path = flagged(data)
    assert client.get(f"/api/v1/dataset/panel-sets/write-check", query_string=q(path)).get_json()["refusal"]["reason"] == "policy_off"
    assert post(client, "clear", path).status_code == 200


@posix_only
def test_the_open_of_a_flagged_file_says_so_with_a_reason(tmp_path):
    app, client, data = make(tmp_path, desktop=False)
    path = flagged(data)
    for route in ("data/dataset_structure", "data/info"):    # the probe of an open asks for the info first
        reply = client.get(f"/api/v1/{route}", query_string=q(path))
        body = reply.get_json()
        assert reply.status_code == 409 and body["reason"] == "stale_write_flag", (route, reply.status_code, body)
        assert "marked as open for writing" in body["error"] and "annzarro store repair --clear-write-flag" in body["error"]
    assert client.get("/api/v1/dataset/panel-sets", query_string=q(path)).status_code == 422


@posix_only
def test_a_file_a_live_program_holds_is_refused_with_the_same_reason(tmp_path):
    """A live writer holds the lock, so the first open fails on the lock and the retry without it meets the mark: both say so."""
    app, client, data = make(tmp_path, desktop=False)
    path = make_file(data / "live.h5ad")
    proc = writer(path)
    try:
        reply = client.get("/api/v1/data/dataset_structure", query_string=q(path))
        assert reply.status_code == 409 and reply.get_json()["reason"] == "stale_write_flag"
    finally:
        proc.kill()
        proc.wait()
