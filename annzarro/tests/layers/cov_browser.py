"""Browser side of the collectors: per-page CDP sessions for JS coverage and CPU throttling.

Playwright's ``new_page`` is patched (on ``Browser`` and ``BrowserContext``) so every page a test opens gets a CDP
session with ``Profiler.startPreciseCoverage`` and, if asked, ``Emulation.setCPUThrottlingRate``. Precise coverage is
a delta since the previous take, and a page's counters die with its document and its target, so the coverage is
taken (and merged by union) *before* anything that ends a document or a page: ``Page.goto``, ``Page.reload``,
``Page.close``, ``BrowserContext.close``, ``Browser.close``, ``Playwright.stop``, the exit of ``with sync_playwright()``, and at the end of the test.
Without the flush before ``goto``/``reload`` a reload test lost about 1 % of its lines (y1, measured).

Page-initiated navigations (a link, ``location.reload()`` or ``location.href`` in the app) cannot be flushed in
time: the CDP events (``Page.frameRequestedNavigation``, ``frameStartedLoading``, ``Runtime.executionContextDestroyed``)
arrive after the old document is gone, and a take inside them returns nothing (measured). They are *detected*
instead: a main-frame ``Page.frameNavigated`` that no hooked ``goto``/``reload``/``go_back``/``go_forward`` announced
marks the test ``incomplete`` (reason ``navigation``), and the map treats an incomplete test as touching every line of
every file it touched. A popup is attached through the context's ``page`` event, but its scripts have mostly run by then (measured: none
recorded), so every popup marks the test ``incomplete`` (reason ``popup``). Iframe navigations are not detected.

Nothing is patched unless ``install`` is called, and the plugin calls it only when coverage or a throttle is on.
"""
import os
import re
import time
from urllib.parse import urlparse

from annzarro.tests.layers import cov_v8

_STATIC_JS = re.compile(r"^/static/(?:v-[A-Za-z0-9._-]+/)?(js/.+\.js)$")
# the opening of a page whose server is measured too: 10 to 55 s on our machines, 3 to 4 s unmeasured; Playwright's own limit is 30 s
OPENING_MS = 120_000


class PageTracker:
    def __init__(self, repo, coverage=True, throttle=1.0):
        self.repo = repo
        self.coverage = coverage
        self.throttle = throttle
        self.entries = []               # [{"page", "cdp", "pending", "unflushed"}]
        self.incomplete = set()         # reasons this test's coverage may miss lines: "navigation", "popup"
        self._contexts = set()
        self._lost_unflushed = False    # a navigation seen on a page that has since closed
        self.js = None                  # {rel path: set(lines)} for the test being recorded
        self.flush_s = 0.0
        self.installed = False
        self._originals = []

    # ---- source mapping -------------------------------------------------
    def static_file(self, url):
        m = _STATIC_JS.match(urlparse(url).path)
        if not m:
            return None
        rel = "static/" + m.group(1)
        full = os.path.join(self.repo, rel)
        return (rel, full) if os.path.isfile(full) else None

    # ---- taking coverage -------------------------------------------------
    def _take(self, entry):
        """Coverage since the last take of this page; ``False`` if the page is gone."""
        t0 = time.perf_counter()
        try:
            res = entry["cdp"].send("Profiler.takePreciseCoverage")
        except Exception:
            return False
        if self.js is not None:
            for script in res.get("result", []):
                hit = self.static_file(script["url"])
                if hit and any(r["count"] for f in script["functions"] for r in f["ranges"]):
                    rel, full = hit
                    self.js.setdefault(rel, set()).update(cov_v8.covered_lines(full, script["functions"]))
        self.flush_s += time.perf_counter() - t0
        return True

    def flush(self):
        if not self.coverage:
            return
        alive = []
        for e in self.entries:
            if self._take(e):
                alive.append(e)
            elif e["unflushed"]:
                self._lost_unflushed = True
        self.entries = alive

    def begin_test(self):
        """Start a record. Pages opened by module fixtures live on: their earlier coverage is dropped."""
        if not self.coverage:
            return
        self.js = None
        self.flush()
        self.js = {}
        self.flush_s = 0.0
        self.incomplete = set()
        self._lost_unflushed = False
        for e in self.entries:
            e["unflushed"] = 0

    def end_test(self):
        """``(js, flush_s, incomplete)`` of the test. Taken after the test's own teardown has closed what it opened."""
        if not self.coverage:
            return {}, 0.0, []
        self.flush()
        out, self.js = self.js or {}, None
        if any(e["unflushed"] for e in self.entries) or self._lost_unflushed:
            self.incomplete.add("navigation")
        self._lost_unflushed = False
        return out, self.flush_s, sorted(self.incomplete)

    # ---- hooks ---------------------------------------------------------------
    def track(self, page, popup=False):
        """Attach to ``page`` (once). A popup that cannot be attached marks the test incomplete."""
        try:
            if any(e["page"] is page for e in self.entries):
                return
            if page.context.browser.browser_type.name != "chromium":
                return
            cdp = page.context.new_cdp_session(page)
            entry = {"page": page, "cdp": cdp, "pending": False, "unflushed": 0}
            if self.coverage:
                page.set_default_navigation_timeout(OPENING_MS)
                cdp.send("Profiler.enable")
                cdp.send("Profiler.startPreciseCoverage", {"callCount": False, "detailed": True})
                cdp.send("Page.enable")
                cdp.on("Page.frameNavigated", lambda e, _e=entry: self._navigated(_e, e))
            if self.throttle and self.throttle > 1:
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": self.throttle})
            if self.coverage:
                self.entries.append(entry)
                ctx = page.context
                if ctx not in self._contexts:
                    self._contexts.add(ctx)
                    ctx.on("page", self._popup)
        except Exception:
            if popup:
                self.incomplete.add("popup")

    def _popup(self, page):
        """A page the app opened. Its scripts have mostly run before CDP can attach (measured: nothing recorded), so a
        popup always marks the test incomplete; later activity in it is still recorded."""
        try:
            if page.opener() is None:       # opened by a test (``new_page`` tracks it), not by the app
                return
        except Exception:
            pass
        self.incomplete.add("popup")
        self.flush()        # a same-process popup shares the isolate: starting its profiler would drop the opener's counts
        self.track(page, popup=True)

    def _navigated(self, entry, event):
        """A main-frame document change. Expected only right after a hooked ``goto``/``reload``/``go_back``/``go_forward``."""
        if "parentId" in event.get("frame", {}):
            return
        if entry["pending"]:
            entry["pending"] = False
        else:
            entry["unflushed"] += 1

    def announce_navigation(self, page):
        for e in self.entries:
            if e["page"] is page:
                e["pending"] = True

    def settle_navigation(self, page):
        for e in self.entries:
            if e["page"] is page:
                e["pending"] = False

    def install(self):
        if self.installed:
            return
        from playwright.sync_api import Browser, BrowserContext, Page, Playwright
        tracker = self

        for cls in (Browser, BrowserContext):
            orig = cls.new_page

            def new_page(self, *a, _o=orig, **k):
                page = _o(self, *a, **k)
                tracker.track(page)
                return page
            self._patch(cls, "new_page", new_page)

        def wrap(cls, name):
            orig = getattr(cls, name)

            def flushing(self, *a, _o=orig, **k):
                tracker.flush()
                return _o(self, *a, **k)
            self._patch(cls, name, flushing)

        for name in ("goto", "reload", "go_back", "go_forward"):
            orig_nav = getattr(Page, name)

            def navigating(self, *a, _o=orig_nav, **k):
                tracker.flush()
                tracker.announce_navigation(self)
                try:
                    return _o(self, *a, **k)
                finally:
                    tracker.settle_navigation(self)
            self._patch(Page, name, navigating)
        wrap(Page, "close")
        wrap(BrowserContext, "close")
        wrap(Browser, "close")
        wrap(Playwright, "stop")
        from playwright.sync_api import sync_playwright
        wrap(type(sync_playwright()), "__exit__")       # ``with sync_playwright()`` ends here, pages still open
        self.installed = True

    def _patch(self, cls, name, new):
        self._originals.append((cls, name, getattr(cls, name)))
        setattr(cls, name, new)

    def uninstall(self):
        for cls, name, orig in reversed(self._originals):
            setattr(cls, name, orig)
        self._originals = []
        self.installed = False
