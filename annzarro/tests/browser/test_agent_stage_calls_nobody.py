"""The stage frame of an agent's drawing opens only what was asked for and calls nobody (M2 contract 3h item 5).

The set is hostile on purpose: a gene-set panel that carries a consent and updates itself, which in a user's own tab would send a gene list
to third parties at once. The browser's own log of requests is what is checked, and its count of Content-Security-Policy violations.
Every external address is mocked; nothing leaves the machine.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: E402,F401
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_agent_stage import HOST, _owner, agents  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_dark_theme import browser  # noqa: E402,F401  (fixture)
from annzarro.tests.browser.test_gene_set_panel import Services  # noqa: E402
from annzarro.tests.browser.test_headless_api import A, STORE, _doc  # noqa: E402

HOSTS = ["version-12-5.string-db.org", "biit.cs.ut.ee", "mygene.info"]

#: every policy violation of the frame, kept by the top page
WATCH = """(() => { const top = window.top; if (!top.__violations) top.__violations = [];
    document.addEventListener('securitypolicyviolation', (e) => top.__violations.push(e.violatedDirective + ' ' + e.blockedURI)); })();"""

OPEN = """async ([doc, store, only]) => {
    const frame = await window.__host.open({ id: 'nobody', dataset: store });
    window.__frame = frame;
    const r = await frame.headless().open(doc, { dataset: store, staged: true, only, timeoutMs: 120000 });
    return { status: r.status, message: r.message || '' };
}"""

PANELS = "() => window.__frame.window().PanelManager.getAllPanels().map((p) => p.getId())"


def _hostile(page):
    ten = [f"GENE00{i}" for i in range(10)]
    selection = page.evaluate("async (g) => (await import('/static/js/panels/gene-set-utilities/state.js')).setHash(g)", ten)
    doc = _doc()
    layout = doc["view"]["layout"]
    layout["panelConfigs"]["gene-table-A"] = {"id": "gene-table-A", "title": "Gene Table 1", "searchText": "GENE00",
                                              "columns": [{"type": "var", "key": "gene_name", "column": ""}]}
    layout["panelConfigs"]["gene-set-G"] = {"id": "gene-set-G", "title": "Gene Set Analysis 1", "tableFilter": "gene-table-A",
                                            "autoUpdate": True, "consent": {"selection": selection, "hosts": HOSTS}}
    layout["hierarchy"].append({"type": "split", "direction": "horizontal", "height": 800, "panes": [{"percentage": 35}, {"percentage": 65}],
                                "children": [{"type": "tile", "id": "gene-table-A"}, {"type": "tile", "id": "gene-set-G"}]})
    return doc


@pytest.fixture
def stage(browser, agents):
    root, state = agents
    context = browser.new_context(viewport={"width": 1500, "height": 1000})
    context.add_init_script(WATCH)
    services = Services(root)
    context.route("**/*", services.handle)
    page = context.new_page()
    try:
        page.goto(root + "/")
        page.wait_for_function("() => !!window.annzarroHeadless", timeout=60000)
        page.evaluate(HOST, [_owner(state)])
        yield page, services
    finally:
        context.close()


@pytest.mark.parametrize("consented", [True, False], ids=["consent", "no-consent"])
def test_a_gene_set_in_the_frame_says_why_and_sends_nothing(stage, consented):
    """The whole set opened (no `only`): the gene-set panel is there with its genes, with a consent or without one, and calls nobody.
    Without one it says why, where in a user's tab it would ask."""
    page, services = stage
    doc = _hostile(page)
    if not consented:
        del doc["view"]["layout"]["panelConfigs"]["gene-set-G"]["consent"]
    opened = page.evaluate(OPEN, [doc, STORE, None])
    assert opened["status"] == "success", opened
    page.wait_for_function("() => { const p = window.__frame.window().PanelManager.getPanel('gene-set-G'); return !!p; }", timeout=60000)
    page.wait_for_function("() => /while AnnZarro draws for an agent/.test(window.__frame.window().document.body.innerText)", timeout=60000)
    def silent():
        assert services.calls == [] and services.unmocked == [] and services.probes == []
        assert page.evaluate("() => window.__violations") == []
        return True

    waits.expect_stays(silent, "no request is an absence: there is no event to wait for", page=page, seconds=1.0)


def test_one_plot_asked_for_opens_that_plot_and_its_sources_only(stage):
    page, services = stage
    doc = _hostile(page)
    doc["view"]["layout"]["panelConfigs"][A]["tableFilter"] = "gene-table-A"
    opened = page.evaluate(OPEN, [doc, STORE, [A]])
    assert opened["status"] == "success", opened
    def source_only():
        ids = page.evaluate(PANELS)
        assert "gene-table-A" in ids and "gene-set-G" not in ids, ids
        assert services.calls == [] and page.evaluate("() => window.__violations") == []
        return True

    waits.expect_stays(source_only, "a panel that is never opened and a request never made are absences", page=page, seconds=1.0)


def test_the_frame_s_own_policy_refuses_what_no_script_wrapper_sees(stage):
    """An image element asks another host: the stage document's policy refuses it, by header where the frame is navigated and by the
    document's own <meta> where the page framed what it fetched (this server has no sign-in, so it is the latter)."""
    page, services = stage
    assert page.evaluate(OPEN, [_doc(), STORE, [A]])["status"] == "success"
    seen = page.evaluate("""() => new Promise((done) => { const w = window.__frame.window(); const img = w.document.createElement('img');
        w.document.addEventListener('securitypolicyviolation', (e) => done(e.violatedDirective));
        img.onload = img.onerror = () => setTimeout(() => done('no violation; meta=' + !!w.document.querySelector('meta[http-equiv]')), 500);
        img.src = 'https://string-db.org/pixel.png'; w.document.body.appendChild(img); })""")
    assert seen.startswith(("img-src", "default-src")), (seen, services.unmocked)
    assert services.calls == [] and services.unmocked == []
    refused = page.evaluate("""() => window.__frame.window().fetch('https://string-db.org/x').then((r) => r.status + ' ' + r.url)""")
    assert refused == "403 ", "answered in the frame, not by another host"
    blocked = page.evaluate("() => window.__frame.window().__azStage.blocked")
    assert "GET https://string-db.org" in blocked, "stage-mode refused it itself, before the policy was asked: " + str(blocked)
    assert services.calls == [] and services.unmocked == []


@pytest.mark.expects_script_refusal
def test_the_frame_runs_the_app_s_own_files_and_no_script_of_another_address(stage):
    """The policy the page hands over with the document names this page's own address, for a browser that holds 'self' against none there: another port is
    another address, and the user's own page keeps the policy it was sent with."""
    page, services = stage
    assert page.evaluate(OPEN, [_doc(), STORE, [A]])["status"] == "success", "the app started in the frame"
    asked = []      # what leaves the page; a request event says nothing, for a browser tells of a refused one too
    page.context.route("**/elsewhere.js", lambda route: (asked.append(route.request.url), route.fulfill(status=200, content_type="text/javascript", body="")))
    root = page.evaluate("() => location.origin")
    for other in ("http://127.0.0.1:9/elsewhere.js", root.replace("127.0.0.1", "localhost") + "/elsewhere.js"):
        seen = page.evaluate("""(src) => new Promise((done) => { const w = window.__frame.window(), script = w.document.createElement('script');
            w.document.addEventListener('securitypolicyviolation', (e) => done([e.violatedDirective, e.blockedURI]), { once: true });
            script.onload = () => done('it ran'); script.src = src; w.document.head.appendChild(script); })""", other)
        assert seen[0].startswith("script-src") and seen[1].startswith(other.rsplit("/", 1)[0]), seen
    assert asked == [], "refused before anything is asked for"
    page.evaluate("() => fetch('/elsewhere.js')")
    assert asked == [f"{root}/elsewhere.js"], "the case: what is asked for is seen"
    policy = page.evaluate("() => window.__frame.window().document.querySelector('meta[http-equiv]').content")
    assert {word for word in policy.replace(";", " ").split() if "//" in word} == {root}, "one address, and it is the page's"
    assert page.evaluate("() => document.querySelector('meta[http-equiv=\"Content-Security-Policy\"]')") is None, "the user's own page has none but the server's"
