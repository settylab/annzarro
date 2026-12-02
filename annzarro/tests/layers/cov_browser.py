"""Browser side of the collectors: per-page CDP sessions for JS coverage and CPU throttling.

Playwright's ``new_page`` is patched (on ``Browser`` and ``BrowserContext``) so every page a test opens gets a CDP
session with ``Profiler.startPreciseCoverage`` and, if asked, ``Emulation.setCPUThrottlingRate``. Precise coverage is
a delta since the previous take, and a page's counters die with its document and its target, so the coverage is
taken (and merged by union) *before* anything that ends a document or a page: ``Page.goto``, ``Page.reload``,
``Page.close``, ``BrowserContext.close``, ``Browser.close``, ``Playwright.stop``, the exit of ``with sync_playwright()``, and at the end of the test.
Without the flush before ``goto``/``reload`` a reload test lost about 1 % of its lines (y1, measured).

Known gap: a navigation the page makes itself (a link, ``location.reload()`` in the app) is not hooked, so the
earlier document's coverage is lost. Popup pages are not tracked.

Nothing is patched unless ``install`` is called, and the plugin calls it only when coverage or a throttle is on.
"""
import os
import re
import time
from urllib.parse import urlparse

from annzarro.tests.layers import cov_v8

_STATIC_JS = re.compile(r"^/static/(js/.+\.js)$")


class PageTracker:
    def __init__(self, repo, coverage=True, throttle=1.0):
        self.repo = repo
        self.coverage = coverage
        self.throttle = throttle
        self.entries = []               # [{"page", "cdp"}]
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
                if hit:
                    rel, full = hit
                    self.js.setdefault(rel, set()).update(cov_v8.covered_lines(full, script["functions"]))
        self.flush_s += time.perf_counter() - t0
        return True

    def flush(self):
        if not self.coverage:
            return
        self.entries = [e for e in self.entries if self._take(e)]

    def begin_test(self):
        """Start a record. Pages opened by module fixtures live on: their earlier coverage is dropped."""
        if not self.coverage:
            return
        self.js = None
        self.flush()
        self.js = {}
        self.flush_s = 0.0

    def end_test(self):
        """The record of the test: ``(js, flush_s)``. Taken after the test's own teardown has closed what it opened."""
        if not self.coverage:
            return {}, 0.0
        self.flush()
        out, self.js = self.js or {}, None
        return out, self.flush_s

    # ---- hooks ---------------------------------------------------------------
    def track(self, page):
        try:
            if page.context.browser.browser_type.name != "chromium":
                return
            cdp = page.context.new_cdp_session(page)
            if self.coverage:
                cdp.send("Profiler.enable")
                cdp.send("Profiler.startPreciseCoverage", {"callCount": False, "detailed": True})
            if self.throttle and self.throttle > 1:
                cdp.send("Emulation.setCPUThrottlingRate", {"rate": self.throttle})
            if self.coverage:
                self.entries.append({"page": page, "cdp": cdp})
        except Exception:
            pass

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

        for name in ("goto", "reload", "close"):
            wrap(Page, name)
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
