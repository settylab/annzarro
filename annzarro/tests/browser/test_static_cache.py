"""The page's files come once per release, and a page says when the server was updated under it.

1. A module imported by its plain name (``/static/js/config.js``, as a test, an agent or the console does) resolves through the
   import map to the file the app loaded under the build token: one module instance, no second request.
2. A second navigation in the same browser context makes no network request under ``/static/`` (read from the DevTools protocol:
   ``page.route`` would switch the cache off).
3. When a reply names another build, the bar appears once, nothing is blocked or redrawn, the address does not change, and Reload
   comes back to the same dataset and view with no bar. A reply with no build header shows nothing.
4. A failed load shows the bar only when the server really is another build: a refused module of the old build (410) with the build
   changed does, the same import aborted by the network with the build unchanged does not.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import os
import re

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_cell_gene_panel import served, page  # noqa: E402,F401 (the fixtures)
from annzarro.tests.browser.test_cell_gene_plot_options import _configs, _drawn, _url  # noqa: E402

BAR = "#build-notice"
OTHER = "0.0.1-ffffffffff"


def _open(page, served):
    configs, pid = _configs("cell-plot")
    page.goto(_url(served, configs, pid))
    _drawn(page, pid)
    return pid


def _say_another_build(page, build=OTHER):
    """Every API reply of the server names `build` (None: no header at all), from now on."""
    def handler(route):
        response = route.fetch()
        headers = {k: v for k, v in response.headers.items() if k.lower() != "x-annzarro-build"}
        if build:
            headers["X-AnnZarro-Build"] = build
        route.fulfill(response=response, headers=headers)
    page.route(re.compile(r".*/api/v1/config.*"), handler)
    return handler


def test_a_module_imported_by_its_plain_name_is_the_one_the_app_loaded(page, served):
    _open(page, served)
    assert page.evaluate("() => !!document.querySelector('script[type=importmap]')")
    same = page.evaluate("""async () => {
        const before = performance.getEntriesByType('resource').map((r) => r.name).filter((n) => n.includes('/js/config.js'));
        const plain = await import('/static/js/config.js');
        const after = performance.getEntriesByType('resource').map((r) => r.name).filter((n) => n.includes('/js/config.js'));
        return { before, after, keys: Object.keys(plain).length };
    }""")
    assert len(same["before"]) == 1 and re.search(r"/static/v-[^/]+/js/config\.js", same["before"][0]), same
    assert same["after"] == same["before"], "the plain name made no second request: it is the loaded module"
    assert same["keys"] > 0


def test_a_second_visit_asks_the_network_for_no_static_file(page, served):
    configs, pid = _configs("cell-plot")
    url = _url(served, configs, pid)
    context = page.context.browser.new_context()   # its own cache, kept between the two pages
    first = context.new_page()
    first.goto(url)
    _drawn(first, pid)
    first.close()

    second = context.new_page()
    cdp = context.new_cdp_session(second)
    cdp.send("Network.enable")
    sent, cached = {}, set()
    cdp.on("Network.requestWillBeSent", lambda e: sent.__setitem__(e["requestId"], e["request"]["url"]))
    cdp.on("Network.requestServedFromCache", lambda e: cached.add(e["requestId"]))
    cdp.on("Network.responseReceived", lambda e: cached.add(e["requestId"]) if e["response"].get("fromDiskCache") else None)
    second.goto(url)
    _drawn(second, pid)
    static = [u for i, u in sent.items() if "/static/" in u]
    assert len(static) > 300, "the page really loaded its files"
    from_network = [u for i, u in sent.items() if "/static/" in u and i not in cached]
    assert from_network == [], from_network[:5]
    second.close()
    context.close()


def test_a_reply_of_another_build_shows_the_bar_once_and_reload_keeps_the_view(page, served):
    pid = _open(page, served)
    page.evaluate("() => { window.__sameDocument = true; }")   # a navigation or reload would drop it
    assert page.locator(BAR).count() == 0
    _say_another_build(page)
    page.evaluate("() => fetch('/api/v1/config')")
    page.wait_for_selector(BAR)
    page.evaluate("() => fetch('/api/v1/config')")
    page.evaluate("() => fetch('/api/v1/config')")
    assert page.locator(BAR).count() == 1
    assert "updated" in page.locator(BAR).inner_text() and page.locator(f"{BAR} button").inner_text() == "Reload"
    assert page.locator(BAR).get_attribute("role") == "status"
    assert page.evaluate("(id) => !!document.getElementById('plot-container-' + id)._fullLayout", pid), "the plot is still there"
    assert page.evaluate("() => window.__sameDocument === true"), "nothing navigated"
    page.unroute(re.compile(r".*/api/v1/config.*"))
    with page.expect_event("load"):   # not expect_navigation: the address is also rewritten in the same document
        page.click(f"{BAR} button")
    _drawn(page, pid)
    assert page.evaluate("() => window.__sameDocument === undefined"), "the page was loaded again"
    assert page.locator(BAR).count() == 0
    assert "dataset_path=" in page.url and "#view=" in page.url


def test_no_build_header_means_no_bar(page, served):
    _open(page, served)
    _say_another_build(page, build=None)
    page.evaluate("() => fetch('/api/v1/config')")
    page.evaluate("async () => { await fetch('/api/v1/config'); }")
    assert page.locator(BAR).count() == 0


def _fail_an_import(page, url):
    """Start an import nobody catches (the page hears an unhandled rejection) and wait for the confirming read of the build."""
    with page.expect_response(re.compile(r".*/api/v1/config.*")):
        # the rejection is meant: it is kept from the test's own "no page errors" check
        page.evaluate("(u) => { addEventListener('unhandledrejection', (e) => e.preventDefault()); import(u); }", url)


def test_a_refused_module_of_the_old_build_shows_the_bar_only_when_the_server_changed(page, served):
    _open(page, served)
    token = page.evaluate("() => document.querySelector('meta[name=annzarro-build]').content")
    old = f"/static/v-{token}/js/never-loaded.js"
    never = re.compile(r".*/never-loaded\.js.*")

    # the network failed the import and the server is the same build: nothing to say
    page.route(never, lambda route: route.abort())
    _fail_an_import(page, old)
    assert page.locator(BAR).count() == 0

    # the server was updated: the old build's module is refused (410) and the confirming read names the new build
    page.unroute(never)
    page.route(never, lambda route: route.fulfill(status=410, body="gone", headers={"Cache-Control": "no-store"}))
    _say_another_build(page)
    _fail_an_import(page, old + "?again")
    page.wait_for_selector(BAR)
    assert page.locator(BAR).count() == 1
