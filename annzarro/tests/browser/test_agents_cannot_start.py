"""Agents switched on in a server that cannot start them: the page has an Agents button that says so, and its dialog gives the reason and
the command (also what the desktop app's File > Agents... opens). With a 0755 state directory the server starts them."""
import os
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from annzarro.tests.browser.test_agents_page import DATA_DIR, REPO, _free_port, browser  # noqa: F401  (fixture)
from annzarro.tests.browser.waits import dialog_open

pytestmark = pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX permissions")


def _serve(tmp_path, mode):
    home = tmp_path / "home"
    home.mkdir()
    os.chmod(home, mode)
    (tmp_path / "site.yaml").write_text("agent:\n  connections: true\n")
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1", ANNZARRO_CONFIG=str(tmp_path / "site.yaml"),
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    port = _free_port()
    out = open(tmp_path / "out.txt", "wb")
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--auth-disabled", "--host", "127.0.0.1", "--port", str(port),
                             "--data-dir", DATA_DIR, "--no-browser"], env=env, cwd=REPO, stdout=out, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    for i in range(120):
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            break
        except OSError:
            try:
                proc.wait(timeout=min(0.5, 0.1 * (i + 1)))
                pytest.fail("server exited at start")
            except subprocess.TimeoutExpired:
                pass
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield root, home, tmp_path / "out.txt"
    proc.terminate()
    proc.wait(10)
    out.close()


@pytest.fixture
def page(browser):
    context = browser.new_context()
    yield context.new_page()
    context.close()


@pytest.fixture(scope="module")
def blocked_server(tmp_path_factory):
    yield from _serve(tmp_path_factory.mktemp("agents-blocked"), 0o775)


@pytest.fixture(scope="module")
def readable_server(tmp_path_factory):
    yield from _serve(tmp_path_factory.mktemp("agents-0755"), 0o755)


def test_the_button_says_agents_could_not_start_and_its_dialog_gives_the_command(page, blocked_server):
    root, home, out = blocked_server
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(root + "/", wait_until="load")
    button = page.locator("#btn-agents")
    button.wait_for(state="visible")
    assert button.get_attribute("data-state") == "cannot-start"
    assert button.get_attribute("aria-label") == "Agents: could not start"
    button.click()
    dialog = page.locator(".agents-dialog")
    dialog.wait_for(state="visible")
    assert "Agents are switched on but could not start." in dialog.inner_text()
    assert str(home) in dialog.inner_text()
    assert dialog.locator("code").inner_text() == f"chmod go-w {home}"
    dialog_open(page)
    dialog.locator(".btn-close").click()
    dialog.wait_for(state="detached")
    # File > Agents... of the desktop app asks the page with this event
    assert page.evaluate("document.dispatchEvent(new CustomEvent('annzarro:open-agents', {cancelable: true}))") is False
    dialog.wait_for(state="visible")
    assert stat.S_IMODE(home.stat().st_mode) == 0o775
    assert f"chmod go-w {home}" in out.read_text(), "said at start too"
    assert errors == []


def test_with_a_0755_state_directory_agents_start_and_the_directory_stays_0755(page, readable_server):
    root, home, out = readable_server
    page.goto(root + "/", wait_until="load")
    button = page.locator("#btn-agents")
    button.wait_for(state="visible")
    assert button.get_attribute("data-state") == "locked"
    assert stat.S_IMODE(home.stat().st_mode) == 0o755 and stat.S_IMODE((home / "run").stat().st_mode) == 0o700
    assert "Agent features are off" not in out.read_text()
