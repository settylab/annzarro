"""A real ``annzarro start`` as the desktop app runs it, with the app's per-run request token (Q73): the server refuses a request
without the token, writes the token into its owner-only run file, and ``agent connect --app`` pairs through that file."""
import json
import os
import stat

import pytest

from annzarro.agent.bridge import local
from annzarro.utils import process
from annzarro.tests.server.test_agent_desktop_start import APP, Server, _get

pytestmark = pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")
TOKEN = "RUN-TOKEN-" + "q" * 40
SETTINGS = "SETTINGS-TOKEN-" + "s" * 40


def _guarded(tmp_path, token=TOKEN, settings=SETTINGS):
    """As the app starts it: the run's token and the Settings window's secret, both new for every start, both in the environment."""
    return Server(tmp_path, {**APP, "ANNZARRO_REQUIRE_TOKEN": token, "ANNZARRO_SETTINGS_TOKEN": settings}, ready=(200, 403))


def _state_text(tmp_path):
    return "".join(p.read_text(errors="replace") for p in sorted((tmp_path / "state").rglob("*")) if p.is_file())


def test_a_local_agent_pairs_with_the_guarded_app_through_the_run_file(tmp_path):
    server = _guarded(tmp_path)
    try:
        assert _get(server.url + "/api/v1/agent/hello")[0] == 403, "a request without the token is still refused"
        runs = list((tmp_path / "state" / "run").glob("agent-*.json"))
        assert len(runs) == 1
        assert stat.S_IMODE(runs[0].stat().st_mode) == 0o600 and stat.S_IMODE(runs[0].parent.stat().st_mode) == 0o700
        written = json.loads(runs[0].read_text())
        assert written["request_token"] == TOKEN and written["machine"] == process.machine_id()
        paired = server.cli("agent", "connect", "--app", "--name", "probe")
        assert paired.returncode == 0, (paired.stdout, paired.stderr)
        assert TOKEN not in paired.stdout + paired.stderr
        assert _get(server.url + "/api/v1/agent/hello")[0] == 403, "pairing opened nothing to a request without the token"
    finally:
        server.stop()
    assert TOKEN not in server.log.read_text(), "the token reached the server's log"


def test_an_unguarded_server_writes_no_token_into_its_run_file(tmp_path):
    server = Server(tmp_path, APP)
    try:
        run = next((tmp_path / "state" / "run").glob("agent-*.json"))
        assert "request_token" not in json.loads(run.read_text())
        assert local.read_run_file(str(tmp_path / "state")).request_token is None
    finally:
        server.stop()


def test_a_restarted_app_server_writes_a_fresh_run_file_with_the_fresh_token_only(tmp_path):
    """Retry, or a new data folder, stops the server and starts another one on the same state directory (desktop/electron/main.js)."""
    records = []
    for token, settings in ((TOKEN, SETTINGS), (TOKEN + "-2", SETTINGS + "-2")):
        server = _guarded(tmp_path, token, settings)
        try:
            runs = list((tmp_path / "state" / "run").glob("agent-*.json"))
            assert len(runs) == 1, "the earlier start left its run file"
            records.append(json.loads(runs[0].read_text()))
            assert records[-1]["request_token"] == token
            assert local.read_run_file(str(tmp_path / "state")).request_token == token
            assert SETTINGS not in _state_text(tmp_path), "the Settings window's secret reached a file"
        finally:
            server.stop()
        assert SETTINGS not in server.log.read_text()
    first, second = records
    assert first["instance"] == second["instance"], "the same install: the same file name, rewritten"
    assert all(first[key] != second[key] for key in ("pid", "secret", "request_token", "started"))
