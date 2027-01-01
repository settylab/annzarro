"""A tab whose renderer is really killed (the browser protocol's Page.crash, Chromium only), and its reload.

Playwright gives a page up once it has crashed; a protocol session of the tab goes on working, so the reload after the crash and
every question to the page after it go through that session.
"""
import asyncio
import os

import pytest

from annzarro.tests.browser import rapid_helpers as R
from annzarro.tests.browser.loading_helpers import make_link, start_server

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

A = "cell-plot-A"
FIRST, OTHER = "fixture_small.zarr", "other_small.zarr"
#: `sessionStorage['test-hold'] = '1'`: the reads of cells never end, as a draw that takes long (an init script)
HOLD_READS = """(() => { const real = window.fetch.bind(window);
  const held = () => { try { return sessionStorage.getItem('test-hold') === '1'; } catch { return false; } };
  window.fetch = (...a) => { const u = String((a[0] && a[0].url) || a[0]);
    if (held() && /\\/data\\/(obs|obsm|X|names|cells)/.test(u) && !u.includes('fingerprint')) {
      window.heldReads = (window.heldReads || 0) + 1; return new Promise(() => {}); }
    return real(...a); }; })()"""
#: `sessionStorage['test-stop'] = '1'`: the next page has its scripts, and the server's first answer does not come; the one after it is free (an init script)
STOP_NEXT = """(() => { try { if (sessionStorage.getItem('test-stop') !== '1') return; sessionStorage.removeItem('test-stop'); } catch { return; }
  window.fetch = () => new Promise(() => {}); window.stopped = true; })()"""
HOLD = "() => sessionStorage.setItem('test-hold', '1')"
#: the page writes nothing from here on, not that it goes either: its reload is that of a tab that ended (in every engine; KilledTab ends one, in Chromium)
ENDS = "() => { Storage.prototype.setItem = Storage.prototype.removeItem = () => {}; }"
#: the page is drawing, its restore marker stands and its reads are held
DRAWING = "() => window.heldReads > 0 && !!localStorage.getItem('annzarro_restoring')"
#: the page is started, and nothing in it draws
QUIET = "() => window.sessionManager && !window.sessionManager.restoreMarker() && history.state && history.state.azPage"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory, prepare=R.prepare, config="ui:\n  autosave:\n    interval_ms: 300\n")
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def ctx():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": 1600, "height": 1000})
            context.set_default_timeout(30000)
            context.add_init_script(HOLD_READS)
            context.add_init_script(STOP_NEXT)
            yield context
        finally:
            browser.close()


def link_to(server, store=FIRST, ids=(A,)):
    root, data = server
    return make_link(root, data / store, ids=ids)


def drawing(ctx, server, store=FIRST):
    """A tab whose first link is being drawn, and goes on being drawn."""
    page = ctx.new_page()
    page.goto(server[0] + "/static/css/styles.css")
    page.evaluate(HOLD)
    page.goto(link_to(server, store))
    page.wait_for_function(DRAWING)
    return page


def drawn(ctx, server, store=FIRST):
    """A tab whose first link is drawn, and which is quiet."""
    page = ctx.new_page()
    page.goto(link_to(server, store))
    page.wait_for_selector(f'.tile[data-tile-id="{A}"] .js-plotly-plot .main-svg')
    page.wait_for_function(QUIET)
    return page


def held_back(got):
    """`got` (KilledTab.reload) is the welcome screen."""
    assert got["status"] != "open" and not got["tiles"], f"the view that crashed the tab is drawn again: {got}"
    assert "#view=" not in got["url"], got


class KilledTab:
    """`page`'s tab, its renderer killed at once. The reads of the pages after it are not held."""

    def __init__(self, page, stop_next=False):
        # (said before the kill: a tab without a renderer answers no call but the reload)
        if stop_next:
            page.evaluate("() => sessionStorage.setItem('test-stop', '1')")
        page.evaluate("() => sessionStorage.removeItem('test-hold')")
        self._cdp = page.context.new_cdp_session(page)
        self._cdp.send("Page.enable")
        with page.expect_event("crash", timeout=20000):
            # not waited for: the call has no answer, its renderer is gone
            page._loop.create_task(self._cdp._impl_obj.send("Page.crash")).add_done_callback(lambda task: task.cancelled() or task.exception())

    def value(self, js, timeout=60.0):
        """What the expression `js` gives in the tab (a promise is waited for, `timeout` seconds at most: the call has no limit of its own)."""
        got = self._cdp._sync(asyncio.wait_for(
            self._cdp._impl_obj.send("Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": True}), timeout))
        assert "exceptionDetails" not in got, got
        return got["result"].get("value")

    def _reload(self, timeout):
        loaded = asyncio.Event()
        self._cdp.once("Page.loadEventFired", lambda *_: loaded.set())
        self._cdp.send("Page.reload")
        self._cdp._sync(asyncio.wait_for(loaded.wait(), timeout))

    def reload_stopped_in_its_start(self, timeout=60.0):
        """Reload a tab made with `stop_next`: the new page has its scripts and waits for the server's first answer, which does not come."""
        self._reload(timeout)
        assert self.value("!!window.stopped && !!window.sessionManager && !(history.state || {}).azPage"), "the page is in its start"

    def reload(self, timeout=60.0):
        """Reload; `{status, url, tiles}` once the start-up of the new page is over."""
        self._reload(timeout)
        return self.value("""new Promise((started) => { const look = () => (window.annzarro && window.annzarro.ready ? started(window.annzarro.ready)
              : requestAnimationFrame(look)); look(); })
            .then(() => ({ status: window.annzarro.getDataset().status, url: location.href,
              tiles: [...document.querySelectorAll('.tile[data-tile-id*="plot"]')].map((t) => t.dataset.tileId).sort() }))""")
