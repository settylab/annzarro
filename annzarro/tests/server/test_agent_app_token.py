"""A real ``annzarro start`` as the desktop app runs it, with the app's per-run request token (Q73): the server refuses a request on the page's
port without the token, writes the token into no file, and ``agent connect --app`` asks at the entrance for agents."""
import json
import os
import stat

import pytest

from annzarro.tests.server.test_agent_desktop_start import APP, Server, _get

pytestmark = pytest.mark.skipif(os.name == "nt", reason="stops the server with SIGTERM")
TOKEN = "RUN-TOKEN-" + "q" * 40
SETTINGS = "SETTINGS-TOKEN-" + "s" * 40


def _guarded(tmp_path, token=TOKEN, settings=SETTINGS):
    """As the app starts it: the run's token and the Settings window's secret, both new for every start, both in the environment."""
    return Server(tmp_path, {**APP, "ANNZARRO_REQUIRE_TOKEN": token, "ANNZARRO_SETTINGS_TOKEN": settings}, ready=(200, 403))


def _state_text(tmp_path):
    return "".join(p.read_text(errors="replace", encoding="utf-8") for p in sorted((tmp_path / "state").rglob("*")) if p.is_file())


def test_a_local_agent_asks_the_guarded_app_at_the_entrance_and_the_token_is_in_no_file(tmp_path):
    server = _guarded(tmp_path)
    try:
        assert _get(server.url + "/api/v1/agent/hello")[0] == 403, "a request without the token is still refused"
        runs = list((tmp_path / "state" / "run").glob("agent-*.json"))
        assert len(runs) == 1
        assert stat.S_IMODE(runs[0].stat().st_mode) == 0o600 and stat.S_IMODE(runs[0].parent.stat().st_mode) == 0o700
        assert TOKEN not in _state_text(tmp_path)
        paired = server.cli("agent", "connect", "--app", "--name", "probe")
        assert paired.returncode == 0, (paired.stdout, paired.stderr)
        assert TOKEN not in paired.stdout + paired.stderr
        assert _get(server.url + "/api/v1/agent/hello")[0] == 403, "pairing opened nothing to a request without the token"
    finally:
        server.stop()
    assert TOKEN not in server.log.read_text(encoding="utf-8"), "the token reached the server's log"


def test_a_restarted_app_server_writes_a_fresh_run_file_with_neither_secret(tmp_path):
    """Retry, or a new data folder, stops the server and starts another one on the same state directory (desktop/electron/main.js)."""
    records = []
    for token, settings in ((TOKEN, SETTINGS), (TOKEN + "-2", SETTINGS + "-2")):
        server = _guarded(tmp_path, token, settings)
        try:
            runs = list((tmp_path / "state" / "run").glob("agent-*.json"))
            assert len(runs) == 1, "the earlier start left its run file"
            records.append(json.loads(runs[0].read_text(encoding="utf-8")))
            assert SETTINGS not in _state_text(tmp_path) and TOKEN not in _state_text(tmp_path), "a secret of the app reached a file"
        finally:
            server.stop()
        assert SETTINGS not in server.log.read_text(encoding="utf-8")
    first, second = records
    assert first["instance"] == second["instance"], "the same install: the same file name, rewritten"
    assert all(first[key] != second[key] for key in ("pid", "secret", "started"))
