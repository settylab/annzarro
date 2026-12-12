"""The stage frame with sign-in on (review L6): the frame is a navigated `iframe.src` that carries the session cookie, the browser enforces
`frame-ancestors 'self'` on it, and a drawing in it leaves the view and the browser's storage alone. (test_agent_stage.py covers the owner form
with sign-in off, where the page fetches the document and frames what it got.)

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import subprocess
import sys
import time
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_headless_api import A, B, STORE, _doc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import DATA_DIR, REPO, _free_port  # noqa: E402


@pytest.fixture(scope="module")
def signed_in_server(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    port = _free_port()
    site = home / "site.yaml"
    site.write_text(f"auth:\n  user_file: \"{home / 'users.json'}\"\nagent:\n  connections: true\n")
    env = dict(os.environ, ANNZARRO_CONFIG=str(site), ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    subprocess.run([sys.executable, "-m", "annzarro.cli", "user", "add", "--username", "alice", "--password", "alice-pw"], env=env, cwd=REPO,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1", "--port", str(port), "--data-dir", DATA_DIR, "--no-browser"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    try:
        for step in range(160):
            try:
                urllib.request.urlopen(root + "/login", timeout=1)
                break
            except OSError:
                if proc.poll() is not None:
                    pytest.fail("the server exited")
                time.sleep(min(0.5, 0.1 * (step + 1)))
        else:
            pytest.fail("the server did not start")
        yield root
    finally:
        proc.terminate()
        proc.wait(15)


HOST = """async () => {
    const { createStageHost } = await import('/static/js/agents/stage-host.js');
    window.__host = createStageHost({ appUrl: (p) => p, headers: () => ({}) });
    return true;
}"""

DRAW = """async ([doc, store]) => {
    const frame = await window.__host.open({ id: 'login1', dataset: store });
    const result = await frame.run(doc, { formats: ['png'], timeoutMs: 90000, width: 640, height: 480, open: { dataset: store } }, {});
    const w = frame.window();
    const element = document.querySelector('iframe[data-az-stage]');
    return { status: result.status, ok: result.panels.map((p) => p.ok), persistence: w.__azStage.persistence, refused: w.__azStage.refused,
             navigated: !element.hasAttribute('srcdoc') && element.getAttribute('src').includes('/agent/stage'), path: w.location.pathname };
}"""


def test_a_drawing_in_a_navigated_frame_with_sign_in_on_leaves_the_view_untouched(browser, signed_in_server):
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = context.new_page()
    try:
        page.goto(signed_in_server + "/")
        page.wait_for_selector("#username")
        page.fill("#username", "alice")
        page.fill("#password", "alice-pw")
        page.click("button[type=submit]")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.evaluate(HOST)
        key = "annzarro.subsetSize:" + page.evaluate("() => location.origin") + "|alice"
        page.evaluate("([k]) => sessionStorage.setItem(k, '{\"where\":[{\"col\":\"gone\",\"op\":\"in\",\"values\":[\"x\"]}]}')", [key])
        before = page.evaluate("() => JSON.stringify([location.href, history.length, Object.entries(sessionStorage).sort(), Object.entries(localStorage).sort()])")
        doc = _doc()
        doc["view"]["subset"] = {"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "in", "values": ["T"]}]}
        got = page.evaluate(DRAW, [doc, STORE])
        assert got["status"] == "success" and all(got["ok"]), got
        assert got["navigated"] and got["path"].endswith("/agent/stage"), "the frame was navigated to the stage route, with the session cookie"
        assert got["persistence"] == "off" and got["refused"] == ""
        after = page.evaluate("() => JSON.stringify([location.href, history.length, Object.entries(sessionStorage).sort(), Object.entries(localStorage).sort()])")
        assert after == before, "the address, history and both stores are as they were, the kept filter included"
    finally:
        context.close()
