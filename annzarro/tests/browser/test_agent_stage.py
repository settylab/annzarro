"""The stage frame of the agents' drawing lane (design 0.10.0, amendment 3; M2 contract section 3, `GET /agent/stage`).

A drawing for an agent is made in a hidden copy of the app inside the user's page. These tests hold what that copy may and may not do:

* the document refuses to run on its own, framed by a page that has no claim, or in a frame the host did not make;
* it draws through `annzarroHeadless.run` with a frame-size resize, and the images arrive in the page's `progress`;
* it persists NOTHING (amendment 3's "to verify"): not one write to the browser's storage, no history entry, no change of the address,
  and no request that saves anything on the server, from the frame, while the page's own view, address, history and storage stay as they
  were. The test is not vacuous: the frame's own storage shows that the app did try to autosave (it is held in memory and dropped).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import socket
import ssl
import threading
import urllib.error
import urllib.request

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.server.agent import owner  # noqa: E402
from annzarro.tests.agent.bridge.stub import make_ca  # noqa: E402
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_headless_api import A, B, STORE, _doc  # noqa: E402
from annzarro.tests.browser.test_memory_guard import _serve  # noqa: E402

CONFIG = "agent:\n  connections: true\nui:\n  autosave:\n    interval_ms: 200\n"


@pytest.fixture(scope="module")
def agents(tmp_path_factory):
    """(root url, state dir) of a server without sign-in, with agents on and an autosave every 200 ms."""
    root, proc = _serve(tmp_path_factory, CONFIG)
    home = proc.home
    assert (home / "instance-id").exists(), "the state directory is the home directory"
    try:
        yield root, {"state_dir": str(home)}
    finally:
        proc.terminate()
        proc.wait(10)


def _owner(state):
    assert owner.prepare_run_dir(state) is None
    return {owner.HEADER: owner.issue_token(state)}


#: records every write the browser is asked to make, in every frame of the page: storage, history, cookie; the frame reports into the top page
INSTRUMENT = """
(() => {
    const top = window.top;
    if (!top.__writes) top.__writes = [];
    const note = (what) => { if (window !== top && !window.__azStage) return; try { top.__writes.push(what); } catch (e) { /* cross-origin top: not ours */ } };
    for (const name of ['setItem', 'removeItem', 'clear']) {
        const real = Storage.prototype[name];
        Storage.prototype[name] = function (...args) { note('storage.' + name + ' ' + args[0]); return real.apply(this, args); };
    }
    for (const name of ['pushState', 'replaceState']) {
        const real = History.prototype[name];
        History.prototype[name] = function (...args) { note('history.' + name); return real.apply(this, args); };
    }
})();
"""


@pytest.fixture
def page(browser, agents):
    root, state = agents
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    context.add_init_script(INSTRUMENT)
    page = context.new_page()
    page.owner = _owner(state)
    page.root = root
    page.requests = []
    page.on("request", lambda r: page.requests.append((r.method, r.url, r.frame.url[:20] if r.frame else "")))
    page.on("dialog", lambda d: d.dismiss())
    try:
        yield page
    finally:
        context.close()


HOST = """async ([owner]) => {
    const { createStageHost } = await import('/static/js/agents/stage-host.js');
    window.__host = createStageHost({ appUrl: (p) => p, headers: () => owner });
    return true;
}"""


def _snapshot(page):
    return page.evaluate("""() => ({ url: location.href, length: history.length, state: JSON.stringify(history.state),
        local: JSON.stringify(Object.entries(localStorage).sort()), session: JSON.stringify(Object.entries(sessionStorage).sort()) })""")


def _start(page):
    parent = getattr(page, "parent", "/")          # test_agent_lane.py runs these under the desktop app's lane-host document
    page.goto(page.root + parent)
    page.wait_for_function("() => !!window.annzarroHeadless" if parent == "/" else "() => document.readyState === 'complete'", timeout=60000)
    page.evaluate(HOST, [page.owner])


# ---- who may run the document -------------------------------------------------------------------------------------

def test_the_stage_route_is_behind_the_page_guard_and_may_be_framed_by_this_origin_only(agents):
    root, state = agents

    def get(path, headers=None):
        try:
            return urllib.request.urlopen(urllib.request.Request(root + path, headers=headers or {}), timeout=10)
        except urllib.error.HTTPError as error:
            return error
    assert get("/agent/stage?dataset_path=x").status == 403, "no owner token: locked"
    ok = get("/agent/stage?dataset_path=x", _owner(state))
    assert ok.status == 200
    assert "frame-ancestors 'self'" in ok.headers["Content-Security-Policy"] and "'none'" not in ok.headers["Content-Security-Policy"].split("frame-ancestors")[1]
    stage_body = ok.read()
    assert b'name="annzarro-stage"' in stage_body
    index = get("/")
    assert "frame-ancestors 'none'" in index.headers["Content-Security-Policy"], "every other page stays unframeable"
    index_body = index.read()
    assert b'name="annzarro-stage"' not in index_body
    # the template guard `agents_on and not stage` (review M2-page-3 L2): the served stage document never loads the Agents
    # interface, while the page beside it, with agents on, does
    assert b"js/agents/boot.js" in index_body and b"css/agents.css" in index_body
    assert b"js/agents/boot.js" not in stage_body and b"css/agents.css" not in stage_body


def test_the_document_opened_on_its_own_refuses_to_run(page):
    page.context.set_extra_http_headers(page.owner)
    page.goto(page.root + "/agent/stage?dataset_path=x", wait_until="commit")
    page.wait_for_function("() => window.__azStage && window.__azStage.refused", timeout=30000)
    assert page.evaluate("() => window.__azStage.refused") == "not framed"
    assert page.evaluate("() => typeof window.annzarroHeadless") == "undefined"
    assert "cannot be used on its own" in page.inner_text("body")


def test_a_frame_of_the_app_without_a_claim_refuses_to_run(page):
    page.context.set_extra_http_headers(page.owner)
    page.goto(page.root + "/")
    page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
    page.evaluate("""() => { const f = document.createElement('iframe'); f.id = 'rogue'; f.src = '/agent/stage?dataset_path=x'; document.body.appendChild(f); }""")
    page.wait_for_function("() => document.getElementById('rogue').contentWindow.__azStage", timeout=30000)
    assert page.evaluate("() => document.getElementById('rogue').contentWindow.__azStage.refused") == "no drawing claimed"
    assert page.evaluate("() => typeof document.getElementById('rogue').contentWindow.annzarroHeadless") == "undefined"


def test_a_frame_the_host_did_not_make_refuses_even_while_a_claim_is_held(page):
    _start(page)
    page.evaluate("""async () => {
        window.annzarroAgentStage = { accepts: () => false };      // a claim exists, but not for this frame
        const f = document.createElement('iframe'); f.id = 'other';
        const r = await fetch('/agent/stage?dataset_path=x', { headers: %s });
        // with this page's address, as the host hands it over: else a browser that holds 'self' against none there runs nothing in it, and nothing says why
        f.srcdoc = (await r.text()).replaceAll('&#39;self&#39;', `&#39;self&#39; ${location.origin}`).replace('<head>', '<head><base href="/">');
        document.body.appendChild(f);
    }""" % __import__("json").dumps(page.owner))
    page.wait_for_function("() => document.getElementById('other').contentWindow.__azStage", timeout=30000)
    assert page.evaluate("() => document.getElementById('other').contentWindow.__azStage.refused") == "no drawing claimed"


# ---- drawing, and leaving the view alone --------------------------------------------------------------------------

DRAW = """async ([doc, store]) => {
    const frame = await window.__host.open({ id: 'r1', dataset: store });
    const handed = [];
    const result = await frame.run(doc, { formats: ['png'], timeoutMs: 90000, width: 640, height: 480, open: { dataset: store } },
        { progress: async (record) => { handed.push({ panel: record.panel, ok: record.ok, png: record.images && record.images.png ? record.images.png.length : 0,
                                                       size: [document.querySelector('iframe[data-az-stage]').clientWidth, document.querySelector('iframe[data-az-stage]').clientHeight] }); } });
    const w = frame.window();
    return { result: { status: result.status, panels: result.panels.map((p) => ({ panel: p.panel, ok: p.ok, state: p.state, reason: p.reason })) }, handed,
             frameStorage: Object.keys(w.localStorage).concat(Object.keys(w.sessionStorage)), blocked: w.__azStage.blocked, persistence: w.__azStage.persistence,
             frameUrl: w.location.href };
}"""


class Between:
    """What stands between the browser and the server, on a port of its own: a tunnel, which carries bytes, or a proxy that ends TLS and says so in the headers."""

    def __init__(self, port, cert=None, key=None):
        self.to, self.tls = port, None
        if cert:
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.load_cert_chain(cert, key)
        self.listener = socket.create_server(("127.0.0.1", 0), backlog=128)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(sock,), daemon=True).start()

    def _one(self, sock):
        try:
            sock.settimeout(120)
            with (self.tls.wrap_socket(sock, server_side=True) if self.tls else sock) as inside, socket.create_connection(("127.0.0.1", self.to), timeout=120) as to:
                if self.tls:      # one request a connection, so that each has the headers; a TLS socket is read and written by one thread
                    asked = b""
                    while b"\r\n\r\n" not in asked:
                        more = inside.recv(65536)
                        if not more:
                            return
                        asked += more
                    first, _, rest = asked.partition(b"\r\n")
                    kept = b"\r\n".join(line for line in rest.partition(b"\r\n\r\n")[0].split(b"\r\n") if not line.lower().startswith(b"connection:"))
                    to.sendall(first + b"\r\nX-Forwarded-For: 127.0.0.1\r\nX-Forwarded-Proto: https\r\nConnection: close\r\n" + kept + b"\r\n\r\n" + (body := rest.partition(b"\r\n\r\n")[2]))
                    length = next((int(line.split(b":")[1]) for line in kept.lower().split(b"\r\n") if line.startswith(b"content-length:")), 0)
                    while len(body) < length and (more := inside.recv(65536)):
                        to.sendall(more)
                        body += more
                else:
                    threading.Thread(target=self._carry, args=(inside, to), daemon=True).start()
                self._carry(to, inside)      # the answer, to its end
        except OSError:
            pass

    @staticmethod
    def _carry(one, other):
        try:
            while data := one.recv(65536):
                other.sendall(data)
        except (OSError, ValueError):
            pass

    def close(self):
        self.listener.close()


@pytest.fixture(scope="module")
def proxied(tmp_path_factory):
    """A server without sign-in that counts one proxy in front of it."""
    root, proc = _serve(tmp_path_factory, CONFIG + "server:\n  proxy_count: 1\n")
    yield root, {"state_dir": str(proc.home)}
    proc.terminate()
    proc.wait(10)


@pytest.mark.parametrize("way", ["a tunnel", "a proxy with TLS"])
def test_a_drawing_starts_under_the_address_the_browser_has_the_page_from(browser, request, tmp_path, way):
    """The server's own port is another one: the policy of the frame names what the browser says, and no address that the server was asked under."""
    tls = way != "a tunnel"
    root, state = request.getfixturevalue("proxied" if tls else "agents")
    _, cert, key = make_ca(tmp_path)
    between = Between(int(root.rsplit(":", 1)[1]), *((cert, key) if tls else ()))
    context = browser.new_context(viewport={"width": 1500, "height": 1000}, ignore_https_errors=tls)
    try:
        page = context.new_page()
        page.owner, page.root = _owner(state), f"{'https' if tls else 'http'}://localhost:{between.port}"
        _start(page)
        page.evaluate("() => { window.__host.kept = []; new MutationObserver(() => { const f = document.querySelector('iframe[data-az-stage]'); if (f && f.srcdoc) window.__host.kept.push(f.srcdoc); }).observe(document.body, { childList: true }); }")
        got = page.evaluate(DRAW, [_doc(), STORE])
        assert got["result"]["status"] == "success" and all(p["ok"] for p in got["result"]["panels"]), got
        policy = page.evaluate("() => /http-equiv=\"Content-Security-Policy\" content=\"([^\"]*)\"/.exec(window.__host.kept[0])[1]")
        assert {word for word in policy.replace(";", " ").split() if "//" in word} == {page.root}, policy
    finally:
        context.close()
        between.close()


def test_a_drawing_in_the_stage_frame_leaves_the_view_untouched(page):
    _start(page)
    before = _snapshot(page)
    writes_before = page.evaluate("() => window.__writes.length")
    page.requests.clear()
    got = page.evaluate(DRAW, [_doc(), STORE])
    assert got["result"]["status"] == "success", got
    assert [p["panel"] for p in got["result"]["panels"]] == [A, B] and all(p["ok"] for p in got["result"]["panels"]), got
    assert all(h["png"] > 5000 for h in got["handed"]), got["handed"]
    assert all(h["size"] == [640, 480] for h in got["handed"]), "the frame was sized for each plot"
    assert got["persistence"] == "off"
    # the app in the frame did try to keep its session (the autosave runs every 200 ms): into memory that is dropped with the frame
    assert got["frameStorage"], "the frame's own storage shows the autosave attempt; an empty one would make this test vacuous"
    # ...and the view is as it was: same address, same history, same stored values, and not one write of the browser's storage or history
    assert _snapshot(page) == before
    assert page.evaluate("() => window.__writes.slice(%d)" % writes_before) == []
    # no request left the frame that saves anything
    saves = [r for r in page.requests if r[0] not in ("GET", "HEAD", "OPTIONS") and any(s in r[1] for s in ("/sessions/", "/panel-sets/", "/write-flag", "/cache/reset", "/refresh", "/agent/"))]
    assert saves == [] and got["blocked"] == []
    page.evaluate("() => window.__host.close()")
    assert page.evaluate("() => document.querySelectorAll('iframe[data-az-stage]').length") == 0
    assert page.evaluate("() => typeof window.annzarroAgentStage") == "undefined", "the claim ends with the frame"


def test_the_frame_does_not_see_the_mark_of_a_preview_in_the_tab(page):
    """The app's start reads and clears `annzarro.previewOpen` (app/preview-entry.js): in the frame, of its own storage, not of the tab's."""
    _start(page)
    page.evaluate("() => sessionStorage.setItem('annzarro.previewOpen', JSON.stringify({ id: 'p', back: 0, idx: 1, links: ['x'] }))")
    before = _snapshot(page)
    got = page.evaluate(DRAW, [_doc(), STORE])
    assert got["result"]["status"] == "success", got
    assert "annzarro.previewOpen" not in got["frameStorage"]
    assert _snapshot(page) == before and "annzarro.previewOpen" in before["session"]
    page.evaluate("() => window.__host.close()")


def test_a_request_that_saves_never_leaves_the_frame(page):
    _start(page)
    page.evaluate("""async () => { const f = await window.__host.open({ id: 'r2', dataset: '%s' }); window.__frame = f; }""" % STORE)
    page.requests.clear()
    out = page.evaluate("""async () => {
        const w = window.__frame.window();
        const answers = [];
        for (const [method, path] of [['POST', '/api/v1/sessions/save'], ['DELETE', '/api/v1/sessions/delete?name=x'], ['POST', '/api/v1/dataset/panel-sets/save'],
                                      ['POST', '/api/v1/data/refresh'], ['POST', '/api/v1/cache/reset'], ['POST', '/api/v1/agent/pause-all']]) {
            const r = await w.fetch(path, { method });
            answers.push([r.status, (await r.json()).error]);
        }
        let xhr = 'no throw';
        try { const x = new w.XMLHttpRequest(); x.open('POST', '/api/v1/sessions/save'); } catch (e) { xhr = e.name; }
        return { answers, xhr, blocked: w.__azStage.blocked.length, beacon: w.navigator.sendBeacon('/api/v1/sessions/save', 'x'), popup: w.open('/') };
    }""")
    assert all(a == [403, "stage_mode"] for a in out["answers"]), out
    assert out["xhr"] == "SecurityError" and out["blocked"] == 7 and out["beacon"] is False and out["popup"] is None
    assert [r for r in page.requests if r[0] != "GET"] == []
    page.evaluate("() => window.__host.close()")


def test_the_frame_can_neither_swap_its_storage_back_nor_write_the_address(page):
    _start(page)
    page.evaluate("""async () => { window.__frame = await window.__host.open({ id: 'r3', dataset: '%s' }); }""" % STORE)
    before = _snapshot(page)
    writes_before = page.evaluate("() => window.__writes.length")
    out = page.evaluate("""() => {
        const w = window.__frame.window();
        w.localStorage.setItem('annzarro_autosave', 'x'); w.sessionStorage.setItem('k', 'v');
        w.history.pushState({}, '', '/elsewhere'); w.history.replaceState({}, '', '/elsewhere');
        w.document.cookie = 'stolen=1';
        let redefine = 'allowed';
        try { Object.defineProperty(w, 'localStorage', { value: {} }); } catch (e) { redefine = e.name; }
        return { redefine, parentCookie: document.cookie };
    }""")
    assert out["redefine"] == "TypeError" and "stolen" not in out["parentCookie"]
    assert _snapshot(page) == before
    assert page.evaluate("() => window.__writes.slice(%d)" % writes_before) == []
    page.evaluate("() => window.__host.close()")


# ---- the user's kept filter (design-0100-filter-intent, M2 "The stage frame") ---------------------------------------------------

KEPT = '{"where":[{"col":"cell_type","op":"in","values":["NK","T","gone"]},{"col":"no_such_column","op":">","value":1}],"size":500}'
KEEP_KEY = "() => Object.keys(sessionStorage).filter((k) => k.startsWith('annzarro.subsetSize:'))"


def _filtered():
    doc = _doc()
    doc["view"]["subset"] = {"n": None, "seed": 0, "where": [{"col": "cell_type", "op": "in", "values": ["Kupffer"]}]}
    return doc


def test_drawing_a_set_with_a_filter_leaves_the_kept_filter_byte_identical(page):
    """A same-origin frame shares the tab's sessionStorage; opening a view with a filter replaces the kept intent (F3). In the stage frame it must not."""
    _start(page)
    key = "annzarro.subsetSize:" + page.evaluate("() => location.origin") + "|local"
    page.evaluate("([k, v]) => sessionStorage.setItem(k, v)", [key, KEPT])
    before = page.evaluate("(k) => sessionStorage.getItem(k)", key)
    writes_before = page.evaluate("() => window.__writes.length")
    got = page.evaluate(DRAW, [_filtered(), STORE])
    assert got["result"]["status"] == "success" and all(p["ok"] for p in got["result"]["panels"]), got      # the filter names a category the dataset has, so cells remain
    assert page.evaluate("(k) => sessionStorage.getItem(k)", key) == before, "the user's kept filter is byte-identical after the drawing"
    assert page.evaluate("() => window.__writes.slice(%d)" % writes_before) == []
    assert not [k for k in got["frameStorage"] if k.startswith("annzarro.subsetSize:")], "the frame never keeps a filter of its own either"


def test_without_a_kept_filter_a_filtered_set_leaves_none_behind_and_the_frame_is_the_pages_own_origin(page):
    """R6: no `annzarro.subsetSize:` key after the run. And the framed document (fetched with the owner header, then framed) has the page's origin and base."""
    _start(page)
    assert page.evaluate(KEEP_KEY) == []
    got = page.evaluate(DRAW, [_filtered(), STORE])
    assert got["result"]["status"] == "success", got
    assert page.evaluate(KEEP_KEY) == [], "no kept filter appears in the tab after a drawing"
    page.evaluate("async ([store]) => { window.__f = await window.__host.open({ id: 'r2', dataset: store }); }", [STORE])
    facts = page.evaluate("() => ({ framed: window.__f.window().origin === window.origin, base: window.__f.window().document.baseURI.startsWith(location.origin + '/'),"
                          " csp: document.querySelector('iframe[data-az-stage]').getAttribute('sandbox') })")
    assert facts["framed"] and facts["base"] and facts["csp"] is None, "the frame has the page's own origin and base, and is not sandboxed into another one"


def test_a_set_whose_filter_this_dataset_cannot_apply_is_drawn_on_the_default_and_says_so(page):
    """R4/R5 for a drawing: the filter on a missing column does not apply (F3), the plots are drawn, the record says what was asked and what was applied,
    and the user's kept filter, with its dormant parts, is byte-identical."""
    _start(page)
    key = "annzarro.subsetSize:" + page.evaluate("() => location.origin") + "|local"
    page.evaluate("([k, v]) => sessionStorage.setItem(k, v)", [key, KEPT])
    before = page.evaluate("(k) => sessionStorage.getItem(k)", key)
    doc = _doc()
    asked = {"n": None, "seed": 0, "where": [{"col": "no_such_column", "op": "in", "values": ["x"]}]}
    doc["view"]["subset"] = asked
    got = page.evaluate("""async ([doc, store]) => {
        const frame = await window.__host.open({ id: 'r3', dataset: store });
        const result = await frame.run(doc, { formats: ['png'], timeoutMs: 90000, width: 640, height: 480, open: { dataset: store } }, {});
        return { status: result.status, panels: result.panels.map((p) => ({ panel: p.panel, ok: p.ok, subset: p.subset })) };
    }""", [doc, STORE])
    assert got["status"] == "success" and all(p["ok"] for p in got["panels"]), got
    for p in got["panels"]:
        assert p["subset"]["requested"]["where"] == asked["where"], "what the set asked"
        assert not (p["subset"]["applied"] or {}).get("where"), "the default was shown, not a filter"
        assert p["subset"]["n"] and p["subset"]["n_total"]
    assert page.evaluate("(k) => sessionStorage.getItem(k)", key) == before


def test_a_tab_that_runs_no_animation_frames_still_draws(page):
    """Review H2: a background tab pauses requestAnimationFrame. The host and the lane wait on a timer as well, so the drawing neither hangs nor holds the slot."""
    page.context.add_init_script("if (window.top !== window) window.requestAnimationFrame = () => 0;")      # the stage frame's own app gets no frames either
    _start(page)
    page.evaluate("() => { window.requestAnimationFrame = () => 0; }")        # the page's frames never fire, as in a hidden tab
    got = page.evaluate("""async ([doc, store]) => {
        const run = async () => {
            const frame = await window.__host.open({ id: 'r4', dataset: store });
            await frame.size(640, 480);
            const result = await frame.run(doc, { formats: ['png'], timeoutMs: 90000, width: 640, height: 480, open: { dataset: store } }, {});
            return { status: result.status, ok: result.panels.map((p) => p.ok) };
        };
        return Promise.race([run(), new Promise((resolve) => setTimeout(() => resolve({ status: 'hung' }), 100000))]);
    }""", [_doc(), STORE])
    assert got["status"] == "success" and all(got["ok"]), got


#: What stands for a minute of the page's timers, ms.
MINUTE_MS = 1000

#: what the page plans for a minute later comes `ms` after `aMinute(ms)`, what it has planned already as well; the frame itself has its whole minute to start, for an engine may need seconds
SHORT_MINUTE = """() => { const set = window.setTimeout, clear = window.clearTimeout, planned = new Map(); let short = null;
    window.setTimeout = (fn, wait, ...rest) => { const id = set.call(window, fn, wait === 60000 && short !== null ? short : wait, ...rest);
        if (wait === 60000 && short === null) planned.set(id, () => fn(...rest)); return id; };
    window.clearTimeout = (id) => { planned.delete(id); clear.call(window, id); };
    window.aMinute = (ms) => { short = ms; if (ms !== null) for (const [id, fn] of planned) { clear.call(window, id); set.call(window, fn, ms); } planned.clear(); }; }"""


def test_a_drawing_and_a_pause_may_last_over_a_minute_and_closing_the_frame_ends_the_call(page):
    """A frame that is removed while it draws may never answer, and the lane would wait for good. The frame's reads of data are held here."""
    held, holding = [], [True]

    def data(route):
        if holding[0] and route.request.frame.parent_frame:
            held.append(route)
        else:
            route.continue_()
    page.route("**/data/**", data)
    _start(page)
    page.evaluate(SHORT_MINUTE)
    page.evaluate("""([doc, store]) => {
        window.ids = Object.keys(doc.view.layout.panelConfigs);
        window.later = (ms) => { window.isLater = false; setTimeout(() => { window.isLater = true; }, ms); };
        window.ends = (call) => Promise.race([call.then((r) => r.status, (e) => `error: ${e.message}`), new Promise((r) => setTimeout(r, 45000, 'hung'))]);
        window.opens = (frame) => frame.headless().open(doc, { dataset: store, staged: true, only: ids, timeoutMs: 120000 });
        window.runs = (frame, open) => frame.run(open ? doc : null, { ids: ids.slice(0, 1), formats: ['png'], timeoutMs: 90000, width: 640, height: 480, ...(open ? { open: { dataset: store } } : {}) }, {});
    }""", [_doc(), STORE])
    page.evaluate("async ([store, ms]) => { window.frame = await __host.open({ id: 'long', dataset: store }); aMinute(ms); window.opening = opens(frame); opening.catch(() => {}); later(ms * 1.3); }",
                  [STORE, MINUTE_MS])
    page.wait_for_function("() => window.isLater", timeout=MINUTE_MS * 2 + 30000)
    assert held, "the case: the opening waits for the server"
    there = "() => !!document.querySelector('iframe[data-az-stage]')"
    assert page.evaluate(there), "the frame was removed under a call"
    holding[0] = False
    for route in held:
        route.continue_()
    assert page.evaluate("() => ends(opening)") == "success"
    page.evaluate("(ms) => later(ms)", MINUTE_MS * 1.3)      # the user goes on working: the next plot waits for a pause
    page.wait_for_function("() => window.isLater", timeout=MINUTE_MS * 2 + 30000)
    assert page.evaluate(there), "the frame was removed while the drawing waited for a pause"
    assert page.evaluate("() => ends(runs(frame, false))") == "success"
    holding[0] = True
    page.evaluate("() => aMinute(null)")      # the next frames start within their whole minute again
    for call in ("opens(frame)", "runs(frame, true)"):
        got = page.evaluate("async (store) => { const frame = await __host.open({ id: 'closed', dataset: store }); const call = ends(" + call + "); __host.close(); return call; }", STORE)
        assert got == "error: The drawing frame was closed.", call
