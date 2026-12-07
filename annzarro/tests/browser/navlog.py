"""A test-only event log of what a page does to its history and address, for flaky Back and link tests.

`NavLog(page)` installs, before any page script, listeners and wrappers that record with timestamps: history.pushState /
replaceState / back / forward / go (with the url and state written), Navigation API `navigate` events, popstate, hashchange,
pagehide, pageshow, beforeunload, DOMContentLoaded, and every change of the dataset button's text. The log lives in
sessionStorage, so it survives the reloads it is there to explain. The page's Python side adds frame navigations and console
output. Nothing here touches the app: it is the page's own events, observed from outside.

    log = NavLog(page)
    try: ...
    except BaseException: log.print("test name"); raise
"""
import json
import time

_INIT = r"""
(() => {
  if (window.__navlog) return;
  const KEY = '__navlog', t0 = performance.timeOrigin;
  const read = () => { try { return JSON.parse(sessionStorage.getItem(KEY) || '[]'); } catch { return []; } };
  let buf = read();
  const flush = () => { try { sessionStorage.setItem(KEY, JSON.stringify(buf.slice(-600))); } catch {} };
  const doc = (Math.random() * 1e6 | 0).toString(36);
  const log = (kind, data) => {
    buf.push({ t: Math.round(t0 + performance.now()), doc, kind, ...data, at: location.pathname + location.search.slice(0, 80) + location.hash.slice(0, 24), st: history.state && history.state.azIdx });
    flush();
  };
  window.__navlog = { read: () => { buf = read(); return buf; }, log };
  log('init', { ref: document.referrer.slice(0, 80) });
  const short = (u) => { u = String(u); const i = u.indexOf('?'); return i < 0 ? u : u.slice(i).slice(0, 90) + '|' + u.slice(-24); };
  for (const name of ['pushState', 'replaceState']) {
    const orig = History.prototype[name];
    History.prototype[name] = function (state, title, url) {
      log(name, { url: short(url), state: JSON.stringify(state), own: (new Error().stack || '').split('\n').slice(2, 4).map(s => s.trim().slice(0, 70)).join(' < ') });
      return orig.apply(this, arguments);
    };
  }
  for (const name of ['back', 'forward', 'go']) {
    const orig = History.prototype[name];
    History.prototype[name] = function () {
      log('history.' + name, { arg: arguments[0], own: (new Error().stack || '').split('\n').slice(2, 4).map(s => s.trim().slice(0, 70)).join(' < ') });
      return orig.apply(this, arguments);
    };
  }
  window.addEventListener('popstate', (e) => log('popstate', { state: JSON.stringify(e.state) }), true);
  window.addEventListener('hashchange', (e) => log('hashchange', { from: short(e.oldURL), to: short(e.newURL) }), true);
  window.addEventListener('pagehide', (e) => log('pagehide', { persisted: e.persisted }), true);
  window.addEventListener('pageshow', (e) => log('pageshow', { persisted: e.persisted }), true);
  window.addEventListener('beforeunload', () => log('beforeunload', {}), true);
  document.addEventListener('DOMContentLoaded', () => log('DOMContentLoaded', {}), true);
  if (window.navigation) {
    window.navigation.addEventListener('navigate', (e) => log('navigate', {
      type: e.navigationType, to: short(e.destination.url), same: e.destination.sameDocument, user: e.userInitiated,
      idx: e.destination.index, cur: window.navigation.currentEntry && window.navigation.currentEntry.index,
    }), true);
    window.navigation.addEventListener('navigatesuccess', () => log('navigatesuccess', {}), true);
    window.navigation.addEventListener('navigateerror', (e) => log('navigateerror', { msg: String(e.message || '') }), true);
  }
  const watch = () => {
    const b = document.getElementById('dataset-button');
    if (!b) return false;
    let last = null;
    const note = () => { const x = b.textContent.trim().slice(0, 40); if (x !== last) { last = x; log('dataset-button', { text: x }); } };
    note();
    new MutationObserver(note).observe(b, { childList: true, characterData: true, subtree: true });
    return true;
  };
  document.addEventListener('DOMContentLoaded', () => { if (!watch()) { const o = new MutationObserver(() => { if (watch()) o.disconnect(); }); o.observe(document.documentElement, { childList: true, subtree: true }); } });
})();
"""


class NavLog:
    def __init__(self, page):
        self.page = page
        self.python_side = []
        page.add_init_script(_INIT)
        page.on("framenavigated", lambda f: self._py("framenavigated", f.url[-110:]) if f == page.main_frame else None)
        page.on("console", lambda m: self._py("console." + m.type, m.text[:200]) if m.type in ("warning", "error") else None)
        page.on("pageerror", lambda e: self._py("pageerror", str(e)[:200]))

    def _py(self, kind, text):
        self.python_side.append({"t": int(time.time() * 1000), "doc": "py", "kind": kind, "text": text})

    def events(self):
        try:
            page_side = self.page.evaluate("() => window.__navlog ? window.__navlog.read() : []")
        except Exception as e:  # a page mid-navigation
            page_side = [{"t": int(time.time() * 1000), "doc": "py", "kind": "read-failed", "text": str(e)[:100]}]
        return sorted(page_side + self.python_side, key=lambda e: e["t"])

    def format(self):
        events = self.events()
        if not events:
            return "(no events)"
        t0 = events[0]["t"]
        rows = []
        for e in events:
            rest = {k: v for k, v in e.items() if k not in ("t", "doc", "kind", "at", "st") and v not in (None, "")}
            rows.append(f"+{e['t'] - t0:6d}ms [{e['doc']}] {e['kind']:<16} {json.dumps(rest)}  @{e.get('at', '')} idx={e.get('st')}")
        return "\n".join(rows)

    def print(self, title=""):
        print(f"\n=== navigation log: {title} ===\n{self.format()}\n=== end log ===", flush=True)
