"""The stage frame with sign-in on (review L6): the frame is a navigated `iframe.src` that carries the session cookie, the browser enforces
`frame-ancestors 'self'` on it, and a drawing in it leaves the view and the browser's storage alone. (test_agent_stage.py covers the owner form
with sign-in off, where the page fetches the document and frames what it got.)

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import subprocess
import sys
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_headless_api import A, B, STORE, _doc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import REPO, _serve  # noqa: E402


@pytest.fixture(scope="module")
def signed_in_server(tmp_path_factory):
    users = tmp_path_factory.getbasetemp() / "stage-login-users.json"
    config = f'auth:\n  enabled: true\n  user_file: "{users}"\nagent:\n  connections: true\n'
    site = tmp_path_factory.getbasetemp() / "stage-login-site.yaml"
    site.write_text(config)
    env = dict(os.environ, ANNZARRO_CONFIG=str(site), PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    subprocess.run([sys.executable, "-m", "annzarro.cli", "user", "add", "--username", "alice", "--password", "alice-pw"], env=env, cwd=REPO,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root, proc = _serve(tmp_path_factory, config, auth=True)
    try:
        yield root
    finally:
        proc.terminate()
        proc.wait(10)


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
    return { status: result.status, ok: result.panels.map((p) => p.ok), why: result.panels.map((p) => [p.state, p.message, p.reason]), problems: result.problems || null, persistence: w.__azStage.persistence, refused: w.__azStage.refused, blocked: w.__azStage.blocked, href: w.location.href,
             navigated: !element.hasAttribute('srcdoc') && element.getAttribute('src').includes('/agent/stage'), path: w.location.pathname };
}"""


@pytest.mark.parametrize("filtered,kept", [(False, True), (True, False), (True, True)])
def test_a_drawing_in_a_navigated_frame_with_sign_in_on_leaves_the_view_untouched(browser, signed_in_server, filtered, kept):
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = context.new_page()
    refused, said = [], []
    page.on("console", lambda m: said.append(m.text[:200]) if m.type in ("error", "warning") else None)
    page.on("response", lambda r: refused.append(f"{r.status} {r.request.method} {r.url.split('/api/')[-1][:60]}") if r.status >= 400 else None)
    try:
        page.goto(signed_in_server + "/?dataset_path=" + urllib.parse.quote(STORE, safe="/"))
        page.wait_for_selector("#username")
        page.fill("#username", "alice")
        page.fill("#password", "alice-pw")
        page.click("button[type=submit]")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.wait_for_function("() => !(new URL(location.href).searchParams.get('dataset_path') || '/').includes('/')", timeout=60000)      # the page has opened its dataset, settled its address
        page.evaluate(HOST)
        key = "annzarro.subsetSize:" + page.evaluate("() => location.origin") + "|alice"
        if kept:
            page.evaluate("([k]) => sessionStorage.setItem(k, '{\"where\":[{\"col\":\"gone\",\"op\":\"in\",\"values\":[\"x\"]}]}')", [key])
        # annzarro_restoring and annzarro_drawing are the page's own markers of a restore and a drawing, which the page sets and clears by itself; the frame's storage is separate and is not read here
        before = page.evaluate("() => JSON.stringify([location.href, history.length, Object.entries(sessionStorage).filter(([k]) => !['annzarro_restoring', 'annzarro_drawing'].includes(k)).sort(), Object.entries(localStorage).filter(([k]) => k !== 'annzarro_restoring').sort()])")
        doc = _doc()
        if filtered:
            doc["view"]["subset"] = {"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "in", "values": ["Kupffer"]}]}
        opened = page.evaluate("() => new URL(location.href).searchParams.get('dataset_path')")      # the path as the page itself holds it, which is what the lane passes
        doc["dataset"] = opened
        got = page.evaluate(DRAW, [doc, opened])
        assert got["status"] == "success" and all(got["ok"]), (got["blocked"], got["href"], got["why"], refused, said[-8:])      # the dict names why a panel did not draw
        assert got["navigated"] and got["path"].endswith("/agent/stage"), "the frame was navigated to the stage route, with the session cookie"
        assert got["persistence"] == "off" and got["refused"] == ""
        after = page.evaluate("() => JSON.stringify([location.href, history.length, Object.entries(sessionStorage).filter(([k]) => !['annzarro_restoring', 'annzarro_drawing'].includes(k)).sort(), Object.entries(localStorage).filter(([k]) => k !== 'annzarro_restoring').sort()])")
        assert after == before, "the address, history and both stores are as they were, the kept filter included"
    finally:
        context.close()


def test_a_navigated_frame_runs_its_import_map_so_a_plain_name_is_the_module_it_loaded(browser, signed_in_server):
    # the navigated frame gets only the stage document's own header: the import map must be admitted there, or the browser refuses it
    # and a plain-name import in the frame loads a second copy of the module
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    page = context.new_page()
    said, plain = [], []
    page.on("console", lambda m: said.append(m.text[:200]) if m.type == "error" else None)
    page.on("request", lambda r: plain.append(r.url) if urllib.parse.urlsplit(r.url).path.startswith("/static/js/") else None)
    try:
        page.goto(signed_in_server + "/")
        page.wait_for_selector("#username")
        page.fill("#username", "alice")
        page.fill("#password", "alice-pw")
        page.click("button[type=submit]")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.evaluate(HOST)
        page.evaluate("async ([store]) => { await window.__host.open({ id: 'map1', dataset: store }); return true; }", [STORE])
        frame = next(f for f in page.frames if "/agent/stage" in f.url)
        frame.evaluate("async () => { await import('/static/js/config.js'); return true; }")
        refused = [m for m in said if "Content Security Policy" in m and "inline script" in m]
        assert (plain, refused) == ([], []), "the frame's import map ran: a plain name resolves to the file under the build token"
    finally:
        context.close()
