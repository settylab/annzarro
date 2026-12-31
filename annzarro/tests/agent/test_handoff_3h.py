"""M2-CONTRACT 3h, the hand-off's items: one list of what a view may hold (item 2, L20), the browser given a file and not the link (item 4, L21),
a port the system chooses and the one setting that writes pinned off (item 4, L19). Each fails on the code before."""
import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from annzarro.agent import handoff
from annzarro.agent.schema import panel_schema
from annzarro.core import dataset_panel_sets
from annzarro.headless.recipe import view_from_link
from annzarro.tests.agent.test_handoff import config_for, set_file
from annzarro.tests.core.panel_sets_store import make_store, sample_set

ROOT = Path(__file__).resolve().parents[3]
SECRET = "/home/alice/private/patient-0042/pbmc.zarr"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "state"))


# -------------------------------------------------------------------------------------------- L20: the one list of view keys

def test_a_view_keeps_only_the_keys_the_page_reads_through_link_save_and_check(tmp_path):
    """probe6_link_places turned round: places under keys no one reads (`dataset`, `datasetAbs`, `datasetPath`, `notes`) are not in the link."""
    dataset = make_store("v2", tmp_path, name="mine")
    doc = sample_set("Leaky")
    doc["view"] = dict(doc["view"])
    doc["view"].update({"dataset": SECRET, "datasetAbs": SECRET, "datasetPath": SECRET, "notes": "see " + SECRET, "intent": {"x": 1}})
    path = tmp_path / "leaky.json"
    path.write_text(json.dumps(doc))
    link = handoff.link(dataset, str(path), config_path=config_for(tmp_path))
    _, view = view_from_link("http://x/" + link)
    assert SECRET not in json.dumps(view) and not ({"dataset", "datasetAbs", "datasetPath", "notes", "intent"} & set(view))
    assert set(view) <= set(dataset_panel_sets.VIEW_KEYS) and "layout" in view and "constants" in view
    assert handoff.save(dataset, str(path), "kept", state_dir=str(tmp_path / "state"))["name"] == "kept"
    from annzarro.agent.check import normal_form
    assert not ({"dataset", "datasetAbs", "datasetPath", "notes", "intent"} & set(normal_form(doc)["view"]))


def test_the_one_list_is_the_schemas_view_keys_and_what_the_page_reads():
    schema_keys = set(panel_schema()["document"]["view"]["keys"])
    assert schema_keys | {"description"} == set(dataset_panel_sets.VIEW_KEYS)      # description is the set's words, cleaned apart
    body = (ROOT / "static" / "js" / "utils" / "deeplink.js").read_text(encoding="utf-8")
    body = body[body.index("export function normalizeView"):]
    body = body[:body.index("\n}\n")]
    read = set(re.findall(r"\bout\.(\w+) =", body)) | {"v"}
    assert read == set(dataset_panel_sets.VIEW_KEYS), (read ^ set(dataset_panel_sets.VIEW_KEYS))


# --------------------------------------------------------------------------------------------- L21: a file, not the link

def test_the_browser_is_given_a_private_file_that_sends_it_on_and_the_link_is_in_no_argument(tmp_path, monkeypatch):
    """probe7_argv turned round: no `#view=` in what the browser program receives; and a link over 128 KiB opens."""
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    url = "http://127.0.0.1:8000/?dataset_path=mine.zarr#view=z1." + "A" * 200_000
    target = handoff._redirect_file(url)
    assert target.startswith("file://") and "#view=" not in target and len(target) < 400
    path = Path(target[len("file://"):])
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert url.replace("&", "&amp;") in path.read_text(encoding="utf-8") and 'content="0; url=' in path.read_text(encoding="utf-8")


def test_a_redirect_file_older_than_ten_minutes_is_removed_by_the_next_one(tmp_path):
    first = Path(handoff._redirect_file("http://127.0.0.1:1/")[len("file://"):])
    os.utime(first, (1, 1))
    second = Path(handoff._redirect_file("http://127.0.0.1:1/")[len("file://"):])
    assert second.exists() and not first.exists()


def test_open_hands_the_browser_the_file_not_the_link(tmp_path, monkeypatch):
    import webbrowser
    from annzarro.tests.agent.test_handoff import make_record, Healthy  # noqa: F401
    dataset = make_store("v2", tmp_path, name="mine")
    from http.server import HTTPServer
    import threading
    server = HTTPServer(("127.0.0.1", 0), Healthy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        make_record(tmp_path, server.server_address[1])
        opened = []
        monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
        out = handoff.open(dataset, set_file(tmp_path), config_path=config_for(tmp_path))
    finally:
        server.shutdown()
    assert out["browser_opened"] and len(opened) == 1 and "#view=" not in opened[0]
    assert "#view=" in Path(opened[0][len("file://"):]).read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- L19 and the port: what the started server is given

def test_the_child_environment_pins_the_settings_that_open_a_no_sign_in_server(tmp_path, monkeypatch):
    monkeypatch.setenv("ANNZARRO_SERVER_DATASET_PANEL_SETS_WRITE", "all")
    env = handoff._child_environment(handoff._real(make_store("v2", tmp_path, name="mine")))
    assert env["ANNZARRO_SERVER_DATASET_PANEL_SETS_WRITE"] == "off"
    assert env["ANNZARRO_SERVER_CORS_ENABLED"] == "false"   # a site file's cors_enabled would open /api to every origin of a server with no sign-in


def test_start_takes_a_port_the_system_chooses_not_the_configured_one(tmp_path, monkeypatch):
    dataset = make_store("v2", tmp_path, name="mine")
    taken = []
    monkeypatch.setattr(handoff, "_pick_port", lambda host, preferred: taken.append(preferred) or 54321)
    monkeypatch.setattr(handoff, "_start", lambda d, port: {"port": port, "data_dir": "x", "dataset_path": "mine", "own": False})
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: True)
    out = handoff.open(dataset, set_file(tmp_path), start=True, config_path=config_for(tmp_path, port=8123))
    assert taken == [0]                                  # never the configured 8123
    assert out["url"].startswith("http://127.0.0.1:54321/")
