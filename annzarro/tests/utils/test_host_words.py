"""The desktop app never says "server", "host", "upload" or "remote" about itself in a message it shows (design-091-desktop-words.md).

1. The table's web record is the wording the web always had, the desktop record has none of the four words, both hold the same keys.
2. Every message put through the table reads as it always did on the web and says none of the words in the desktop app.
3. A literal scan of the files whose messages reach the app: a string with one of the words, outside webonly(), hw() and the log, must
   be on the allowlist (host_words_allow.json), each entry with the reason it cannot reach the desktop app's user.
"""
import json
import re

import pytest

from annzarro.tests.utils.host_words_scan import BANNED, ROOT, SCANNED, findings
from annzarro.utils import host_words
from annzarro.utils.host_words import hw, table, webonly

ALLOW = json.loads((ROOT / "annzarro" / "tests" / "utils" / "host_words_allow.json").read_text(encoding="utf-8"))


@pytest.fixture
def desktop(monkeypatch):
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")


@pytest.fixture
def web(monkeypatch):
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)


def test_the_table_has_one_set_of_keys_and_the_desktop_record_is_free_of_the_words():
    t = table()
    assert set(t["web"]) == set(t["desktop"])
    for key, text in t["desktop"].items():
        assert not BANNED.search(text), (key, text)
    assert "_comment" not in t["web"]


def test_the_reader_follows_the_flag(monkeypatch):
    monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    assert hw("here") == "this server" and webonly("x") == "x" and not host_words.is_desktop()
    monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    assert hw("here") == "this computer" and webonly("x") == "" and host_words.is_desktop()


# message -> (the web wording it always had, a way to make it)
def _refusals():
    from annzarro.core.dataset_panel_sets import REFUSALS
    return {code: REFUSALS[code] for code in ("policy_off", "admins_only", "outside_roots", "needs_zarr3")}


WEB_REFUSALS = {
    "policy_off": "Saving into datasets is turned off on this server.",
    "admins_only": "Only administrators may save into datasets on this server.",
    "outside_roots": "This dataset is outside the server's data directories.",
    "needs_zarr3": "This store is zarr format 3, which this server's zarr library cannot write.",
}


def test_the_refusals_read_as_they_always_did_on_the_web(web):
    assert _refusals() == WEB_REFUSALS


def test_the_refusals_in_the_app_do_not_name_a_server(desktop):
    for code, text in _refusals().items():
        assert not BANNED.search(text), (code, text)
    from annzarro.server import dataset_sets_policy as p
    assert p.message("policy_off") == "Saving into datasets is turned off in AnnZarro's settings."


def test_the_data_folder_messages(web, desktop):
    # the same sentences from the table: web as before, desktop without the words
    assert hw("dataFolder") == "AnnZarro's data folder" and hw("allDataFolders") == "every data folder of AnnZarro"
    assert hw("remoteDisabled", reason="x", where="y").startswith("The desktop app opens datasets on this computer only.")
    assert not BANNED.search(hw("remoteDisabled", reason="x", where="y"))


WEB_SENTENCES = {
    "dataFolder": "the data directory this server shares",
    "allDataFolders": "every data directory of this server",
    "thisActor": "this server", "ThisActor": "This server", "thisActorPoss": "this server's",
    "actor": "the server", "Actor": "The server", "actorPoss": "the server's", "onHere": "on this server", "offSuffix": " on this server",
    "regexMissing": "This regular expression needs the `regex` package, which is not installed on this server (pip install regex).",
    "remoteDisabled": "Remote datasets are disabled on this server ({reason}). An administrator can allow them under {where}; "
                      "the configuration key is server.remote_stores",
}


def test_the_web_words_are_the_literals_the_messages_had(web):
    for key, text in WEB_SENTENCES.items():
        assert table()["web"][key] == text, key


def test_the_messages_build_from_the_table(web):
    from annzarro.core import read_guard, remote
    assert hw("remoteDisabled", reason="r", where=remote.ADMIN_WHERE) == (
        f"Remote datasets are disabled on this server (r). An administrator can allow them under {remote.ADMIN_WHERE}; "
        "the configuration key is server.remote_stores")
    assert f"{hw('Actor')} is busy. Try again in a moment." == "The server is busy. Try again in a moment."
    assert f"{hw('actorPoss')} read budget{webonly(' (server.max_read_mb)')}" == "the server's read budget (server.max_read_mb)"
    assert read_guard  # imported: the module builds its messages from the table at call time


def test_a_desktop_message_has_no_configuration_key(desktop):
    assert f"{hw('actorPoss')} read budget{webonly(' (server.max_read_mb)')}" == "AnnZarro's read budget"
    assert f"MB{webonly(' (server.max_read_mb)')}. Ask" == "MB. Ask"


def _allowed(rel, text):
    entry = ALLOW.get(rel)
    return bool(entry) and any(text.startswith(t[:40]) or t.startswith(text[:40]) for t in entry["texts"])


@pytest.mark.parametrize("rel", SCANNED)
def test_no_unlisted_literal_says_a_word_the_desktop_app_must_not(rel):
    new = [(line, text) for line, text in findings(rel) if not _allowed(rel, text)]
    assert not new, (f"{rel}: a message with server, host, upload or remote: build it from utils/host_words.py (hw, webonly), "
                     f"or list it in tests/utils/host_words_allow.json with the reason it cannot reach the desktop app: {new}")


def test_every_allowlist_entry_has_a_reason_and_still_matches_a_literal():
    for rel, entry in ALLOW.items():
        assert rel in SCANNED and len(entry["reason"].split()) >= 6, rel
        found = [text for _, text in findings(rel)]
        for t in entry["texts"]:
            assert any(f.startswith(t[:40]) or t.startswith(f[:40]) for f in found), f"{rel}: {t!r} is gone from the file: remove the entry"


def _index(tmp_path, monkeypatch, desktop):
    from annzarro.server.core import create_app
    (tmp_path / "data").mkdir(exist_ok=True)
    if desktop:
        monkeypatch.setenv("ANNZARRO_ELECTRON_MODE", "1")
    else:
        monkeypatch.delenv("ANNZARRO_ELECTRON_MODE", raising=False)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(tmp_path / "data"), "log_file": str(tmp_path / "t.log")})
    return app.test_client().get("/").get_data(as_text=True)


def test_the_first_page_is_rendered_in_the_words_of_the_app(tmp_path, monkeypatch):
    """The static headings and the file button are in the markup the server sends, so there is no flash of the web word."""
    web_page = _index(tmp_path, monkeypatch, False)
    assert 'data-hw="Here">On this server</span>' in web_page and 'data-hw="uploadFile">Upload file</span>' in web_page
    assert "Open a link from any AnnZarro server or app" in web_page
    app_page = re.sub(r"<!--.*?-->", "", _index(tmp_path, monkeypatch, True), flags=re.S)     # a comment is not what the user reads
    assert 'data-hw="Here">On this computer</span>' in app_page and 'data-hw="uploadFile">Open file...</span>' in app_page
    assert 'data-hw="Here">On this server' not in app_page and "Upload file" not in app_page
    assert "Open a link from any AnnZarro site or app" in app_page
