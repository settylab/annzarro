"""The admin Data sources page warns that links are followed while ``server.follow_symlinks_outside`` is on.

A server with login on and one admin; the admin opens /admin#data. With the setting at its default (on) the page shows the
notice; with it set to false the notice is not there. Needs Playwright with Chromium; skipped otherwise, unless
ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os
import socket
import subprocess
import sys
import urllib.request

import pytest

REQUIRED = os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1"
if REQUIRED:
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
NOTICE = "#data-follow-links-notice"


def _gunicorn():
    exe = os.environ.get("ANNZARRO_TEST_GUNICORN") or os.path.join(os.path.dirname(sys.executable), "gunicorn")
    if os.path.exists(exe):
        return exe
    if REQUIRED:
        pytest.fail(f"gunicorn not found at {exe} (set ANNZARRO_TEST_GUNICORN)")
    pytest.skip("gunicorn not installed")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(tmp_path, setting):
    port = _free_port()
    data = tmp_path / "data"
    data.mkdir()
    extra = "" if setting is None else f"  follow_symlinks_outside: {setting}\n"
    site = tmp_path / "site.yaml"
    site.write_text(f"""server:
  host: 127.0.0.1
  port: {port}
  data_dir: "{data}"
  log_file: "{tmp_path / 'app.log'}"
{extra}auth:
  user_file: "{tmp_path / 'users.json'}"
""")
    env = dict(os.environ, ANNZARRO_CONFIG=str(site), ANNZARRO_HOME=str(tmp_path / "home"),
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""), PYTHONUNBUFFERED="1")
    subprocess.run([sys.executable, "-m", "annzarro.cli", "user", "add", "--username", "root", "--password", "root-pw", "--admin"],
                   env=env, cwd=REPO, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log = open(tmp_path / "server.log", "w")
    proc = subprocess.Popen([_gunicorn(), "-c", "python:annzarro.server.gunicorn_config", "--bind", f"127.0.0.1:{port}",
                             "--workers", "1", "annzarro.server.wsgi:create_wsgi_app()"],
                            env=env, cwd=str(tmp_path), stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(300):
        try:
            urllib.request.urlopen(url + "/login", timeout=1)
            return proc, log, url
        except OSError:
            try:
                proc.wait(0.2)                       # waits on the process itself: it ending is the only event
            except subprocess.TimeoutExpired:
                continue
            pytest.fail("the server exited: " + (tmp_path / "server.log").read_text()[-2000:])
    proc.terminate()
    pytest.fail("the server did not start")


@pytest.mark.parametrize("setting,shown", [(None, True), ("true", True), ("false", False)])
def test_the_page_warns_about_links_only_while_they_are_followed(tmp_path, setting, shown):
    proc, log, url = _serve(tmp_path, setting)
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page()
                page.goto(url + "/login")
                page.fill("#username", "root")
                page.fill("#password", "root-pw")
                page.click("button[type=submit]")
                page.wait_for_url(lambda u: "/login" not in u, timeout=30000)
                page.goto(url + "/admin#data")
                page.wait_for_selector("#local-data-heading", timeout=30000)
                if shown:
                    page.wait_for_selector(NOTICE, timeout=30000)
                    text = page.inner_text(NOTICE)
                    assert "followed wherever they point" in text and "server.follow_symlinks_outside" in text
                else:
                    assert page.locator(NOTICE).count() == 0
            finally:
                browser.close()
    finally:
        proc.terminate()                           # this test's own server, by PID
        proc.wait(15)
        log.close()
