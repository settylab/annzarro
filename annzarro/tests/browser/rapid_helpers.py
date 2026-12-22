"""Quick successive changes made while every load is still held: the harness.

Two stores that differ in every value an axis or a colour can read (so a reply from the wrong
dataset, or from a superseded request, shows in the drawn points), a route that holds every data
reply until the test releases it (in any order), and readers of what a plot really drew.
"""
import json
import os
import re

import numpy as np

from annzarro.tests import zarr_compat
from annzarro.tests.browser.test_memory_guard import until
from annzarro.tests.browser.waits import expect_stays

N = 200
HELD = "/api/v1/data/"
#: The name-index prewarm (data-manager.js prewarmCellNames: /data/names with an empty query and limit 1) is not a panel's
#: request, like the fingerprint: neither counted, held nor traced. The page sends it 5 s after a large draw, whenever that
#: falls in a scenario. ``is_prewarm`` and ``PREWARM`` (the page's copy) must say the same.
PREWARM = r"""((url) => url.includes('/data/names') && /[?&]q=(&|$)/.test(url) && /[?&]limit=1(&|$)/.test(url))"""


def is_prewarm(url):
    return "/data/names" in url and bool(re.search(r"[?&]q=(&|$)", url)) and bool(re.search(r"[?&]limit=1(&|$)", url))
#: the held replies of a dataset are released by these (the dataset browser and its listing are never held)
G = 20          # genes per store
AXES = {
    "umap0": {"type": "obsm", "key": "X_umap", "column": "0"},
    "umap1": {"type": "obsm", "key": "X_umap", "column": "1"},
    "pca0": {"type": "obsm", "key": "X_pca", "column": "0"},
    "pca1": {"type": "obsm", "key": "X_pca", "column": "1"},
    "pca2": {"type": "obsm", "key": "X_pca", "column": "2"},
    "counts": {"type": "obs", "key": "total_counts", "column": ""},
}
#: the axes of a gene plot (one point per gene)
GENE_AXES = {
    "g0": {"type": "varm", "key": "X_gpca", "column": "0"},
    "g1": {"type": "varm", "key": "X_gpca", "column": "1"},
    "g2": {"type": "varm", "key": "X_gpca", "column": "2"},
    "gmean": {"type": "var", "key": "mean", "column": ""},
}
COLORS = {
    "cell_type": {"type": "obs", "key": "cell_type", "column": ""},
    "leiden": {"type": "obs", "key": "leiden", "column": ""},
    "counts": {"type": "obs", "key": "total_counts", "column": ""},
    "none": {"type": "none", "key": "", "column": ""},
    # more categories than a legend names one by one (utils/categories.js GROUP_COLOURS): its labels are a read of their own
    "many": {"type": "obs", "key": "cluster", "column": ""},
}


def _values(store_name):
    """The numbers each store holds for every axis: distinct per store and per axis."""
    shift = 0.0 if store_name == "fixture_small.zarr" else 1000.0
    rng = np.random.default_rng(7 if shift == 0 else 8)
    pca = (rng.normal(0, 1, (N, 3)) * np.array([1.0, 2.0, 3.0]) + shift).astype("float32")
    return pca, shift


def prepare(data):
    """Add X_pca to both stores and move every axis value of the second store far from the first's; a folder with a store."""
    import shutil
    from annzarro.tests.browser.loading_helpers import FIXTURE
    (data / "sub").mkdir()
    shutil.copytree(FIXTURE, data / "sub" / "third_small.zarr")
    for name in ("fixture_small.zarr", "other_small.zarr"):
        path = data / name
        zarr_compat.drop_consolidated(path)
        g = zarr_compat.open_group(path, mode="r+")
        pca, shift = _values(name)
        zarr_compat.write_array(g["obsm"], "X_pca", pca)
        # the genes: three coordinates and a mean per gene, different in each store
        rng = np.random.default_rng(21 if not shift else 22)
        gpca = (rng.normal(0, 1, (G, 3)) * np.array([1.0, 2.0, 3.0]) + shift).astype("float32")
        zarr_compat.write_array(g["varm"], "X_gpca", gpca).attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        mean = (rng.uniform(0, 5, G) + shift).astype("float64")
        zarr_compat.write_array(g["var"], "mean", mean).attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        g["var"].attrs["column-order"] = list(g["var"].attrs["column-order"]) + ["mean"]
        many = g["obs"].create_group("cluster")
        many.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
        zarr_compat.write_array(many, "categories", np.array([f"c{i:03d}" for i in range(100)]))
        zarr_compat.write_array(many, "codes", (np.arange(N) % 100).astype("int8"))
        many["categories"].attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
        many["codes"].attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        g["obs"].attrs["column-order"] = list(g["obs"].attrs["column-order"]) + ["cluster"]
        g["obsm"]["X_pca"].attrs.update({"encoding-type": "array", "encoding-version": "0.2.0"})
        if shift:
            u = np.asarray(g["obsm"]["X_umap"][:])
            g["obsm"]["X_umap"][:] = (u + shift).astype(u.dtype)
            t = np.asarray(g["obs"]["total_counts"][:])
            g["obs"]["total_counts"][:] = t + shift
        zarr_compat.consolidate(path)


def truth(data, store_name, axis):
    """The values of an axis as the store holds them."""
    g = zarr_compat.open_group(data / store_name, mode="r")
    a = AXES.get(axis) or GENE_AXES[axis]
    if a["type"] in ("obs", "var"):
        return np.asarray(g[a["type"]][a["key"]][:], dtype=float)
    return np.asarray(g[a["type"]][a["key"]][:], dtype=float)[:, int(a["column"])]


DIAG = """() => ({
  dataset: window.annzarro && window.annzarro.getDataset ? (({ path, status, error }) => ({ path: String(path).split('/').pop(), status, error }))(window.annzarro.getDataset()) : null,
  outstanding: window.__az ? { out: window.__az.out, held: window.__az.held, arrived: window.__az.arrived } : null,
  history: { length: history.length, state: history.state },
  address: location.hash.slice(0, 24),
  overlays: [...document.querySelectorAll('.az-wait[data-state=working]')].filter(e => e.offsetParent !== null)
    .map(e => (e.className + ' ' + e.innerText.slice(0, 40)).trim()),
  tiles: [...document.querySelectorAll('.tile[data-tile-id]')].map(t => t.dataset.tileId + ':' + !!t.querySelector('.js-plotly-plot')),
  dialog: !!document.querySelector('#dataset-browser.show')
})"""


def _timeout_error():
    """Playwright's TimeoutError, imported when a wait runs (this module is imported by tests that skip without Playwright)."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    return PlaywrightTimeout


def _last_state(page, extra=None):
    try:
        state = page.evaluate(DIAG)
    except Exception as error:      # noqa: BLE001  the page may be gone
        state = f"unreadable ({error})"
    return f"{state}" + (f"; {extra()}" if extra else "")


def wait(page, what, js, arg=None, timeout=30000, extra=None):
    """``page.wait_for_function`` that names itself: a timeout says which wait it was, how long it waited and the last state
    of the page (dataset, outstanding and held requests, history, address, loading indicators, tiles)."""
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout)
    except _timeout_error() as error:
        raise AssertionError(f"timed out after {timeout / 1000:g}s waiting for {what}; last state: {_last_state(page, extra)}") from error


def wait_selector(page, what, selector, timeout=30000):
    """``page.wait_for_selector`` that names itself, as ``wait`` does."""
    try:
        page.wait_for_selector(selector, timeout=timeout)
    except _timeout_error() as error:
        raise AssertionError(f"timed out after {timeout / 1000:g}s waiting for {what} ({selector}); last state: {_last_state(page)}") from error


COUNT = """(() => {
  const real = window.fetch.bind(window);
  window.__az = { out: 0, held: 0, arrived: 0, prewarms: 0 };
  window.fetch = function (...args) {
    const url = String((args[0] && args[0].url) || args[0]);
    if (PREWARM(url)) { window.__az.prewarms++; return real(...args); }
    const mine = url.includes('/api/v1/data/') && !url.includes('/data/fingerprint');
    if (!mine) return real(...args);
    window.__az.out++;
    return real(...args).finally(() => { window.__az.out--; });
  };
})()""".replace("PREWARM(url)", PREWARM + "(url)")


#: the replies of a panel's own series (an index lookup, columns=_index, is not one): what a plot reads once it knows the dataset (structure, names, cells and genes pass)
SERIES = ("/data/obs", "/data/var", "/data/obsm/", "/data/layer/", "/data/X", "/data/obsp/", "/data/uns/")

TRACE = """(() => {
  const az = (window.__az = window.__az || {});
  az.log = []; az.seq = 0;
  az.mark = (name) => az.log.push({ ev: 'mark', name });
  const real = window.fetch;
  window.fetch = function (...args) {
    const url = String((args[0] && args[0].url) || args[0]);
    if (!url.includes('/api/v1/data/') || url.includes('/data/fingerprint') || PREWARM(url)) return real.apply(this, args);
    const id = ++az.seq;
    az.log.push({ ev: 'req', id, url });
    return real.apply(this, args).then((res) => {
      az.log.push({ ev: 'res', id, status: res.status });
      for (const m of ['arrayBuffer', 'text', 'json']) {
        const orig = res[m].bind(res);
        res[m] = function () { az.log.push({ ev: 'body', id }); return orig(); };
      }
      return res;
    }, (err) => {
      az.log.push({ ev: err && err.name === 'AbortError' ? 'abort' : 'fail', id });
      throw err;
    });
  };
  const DATA = ['x', 'y', 'z', 'marker.color', 'customdata', 'text'];
  const series = (u) => Object.keys(u || {}).some((k) => DATA.includes(k) && Array.isArray(u[k])
    && u[k].some((v) => Array.isArray(v) || ArrayBuffer.isView(v)));
  const tile = (gd) => { const el = typeof gd === 'string' ? document.getElementById(gd) : gd;
    const t = el && el.closest && el.closest('.tile'); return t ? t.dataset.tileId : null; };
  const wrap = (P) => {
    for (const name of ['newPlot', 'react', 'restyle', 'relayout', 'update', 'addTraces', 'deleteTraces']) {
      const orig = P[name];
      if (typeof orig !== 'function') continue;
      const fn = function (gd, a, b) {
        const kind = (name === 'newPlot' || name === 'react') ? 'full'
          : ((name === 'restyle' && series(a)) || (name === 'update' && series(a))) ? 'data' : 'style';
        az.log.push({ ev: 'draw', tile: tile(gd), kind, call: name });
        return orig.apply(this, arguments);
      };
      try { P[name] = fn; } catch (e) { Object.defineProperty(P, name, { value: fn, configurable: true, writable: true }); }
    }
  };
  let held;
  Object.defineProperty(window, 'Plotly', { configurable: true, get() { return held; },
    set(v) { held = v; if (v && !v.__azTraced) { try { wrap(v); v.__azTraced = true; } catch (e) { az.log.push({ ev: 'traceerror', msg: String(e) }); } } } });
})()""".replace("PREWARM(url)", PREWARM + "(url)")


def norm(url):
    """A request address as path plus sorted query (what two runs of the page compare)."""
    import urllib.parse
    u = urllib.parse.urlsplit(url)
    return u.path + "?" + "&".join(sorted(u.query.split("&"))) if u.query else u.path


def tokens(url):
    """What a data request reads, one token per resource and column: the first load asks for ``cols=0,1`` of a matrix
    in one request where a later axis change asks for ``column_name=1``, so two runs are compared by what they read."""
    import urllib.parse
    u = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qs(u.query)
    cols = []
    for key in ("cols", "column_name", "columns"):
        for v in q.get(key, []):
            cols += v.split(",")
    if not cols:
        return {norm(url)}
    return {f"{u.path}|{c}" for c in cols}


class Needs:
    """The requests of a direct load of the final view (``Trace`` of it), as a test of 'does the final view need this'."""

    def __init__(self, trace):
        self.urls = set(trace.urls("res"))
        self.tokens = set().union(*(tokens(u) for u in self.urls)) if self.urls else set()

    def __contains__(self, url):
        return url in self.urls or bool(tokens(url) & self.tokens)


class Trace:
    """The events of ``TRACE`` as the test reads them: requests, their ends, decoded bodies, Plotly draws and marks."""

    def __init__(self, events):
        self.events = list(events)

    @classmethod
    def of(cls, page):
        return cls(page.evaluate("() => window.__az.log"))

    def after(self, mark):
        """The events after the last ``mark`` of that name."""
        at = max(i for i, e in enumerate(self.events) if e["ev"] == "mark" and e["name"] == mark)
        return Trace(self.events[at + 1:])

    def before(self, mark):
        at = max(i for i, e in enumerate(self.events) if e["ev"] == "mark" and e["name"] == mark)
        return Trace(self.events[:at])

    def requests(self):
        return {e["id"]: norm(e["url"]) for e in self.events if e["ev"] == "req"}

    def ended(self, how):
        return {e["id"] for e in self.events if e["ev"] == how}

    def urls(self, ev):
        """The addresses (normalised) of the requests that ended with ``ev`` (``req`` for every request started), in order."""
        req = self.requests()
        if ev == "req":
            return [req[e["id"]] for e in self.events if e["ev"] == "req"]
        return [req[e["id"]] for e in self.events if e["ev"] == ev and e["id"] in req]

    def draws(self, tile, kinds=("full", "data")):
        return [e for e in self.events if e["ev"] == "draw" and e["tile"] == tile and e["kind"] in kinds]


def frame(page, n=1):
    """Wait for ``n`` animation frames of the page: its own beat, which a test that polls a condition ticks on."""
    page.evaluate("(n) => new Promise((resolve) => { const t = (k) => (k ? requestAnimationFrame(() => t(k - 1)) : resolve()); t(n); })", n)


def direct(browser, url, viewport=None):
    """Open ``url`` in a fresh context with the trace and nothing held, wait until idle, return its ``Trace``."""
    page = browser.new_context(viewport=viewport or {"width": 1600, "height": 1000}).new_page()
    try:
        page.add_init_script(COUNT)
        page.add_init_script(TRACE)
        page.goto(url)
        page.wait_for_selector(".tile[data-tile-id] .js-plotly-plot", timeout=60000)
        idle(page)
        # negative: nothing late (a grace period's request, a second draw) starts after the page is idle
        seen = page.evaluate("() => window.__az.log.length")
        expect_stays(lambda: page.evaluate("() => window.__az.log.length") == seen,
                     "a direct load has nothing more to do once idle: no waiter can say so", page=page, seconds=0.6)
        return Trace.of(page)
    finally:
        page.context.close()


class Holder:
    """Holds every data reply until the test lets it through, in the order the test chooses.

    The request goes to the server at once; its reply is kept and handed to the page by ``release``, so the order the
    page sees the replies in is the test's, not the network's. The page counts its own outstanding data requests
    (``COUNT``), so ``settle`` can wait until every one of them is held.
    """

    def __init__(self, page, series_only=False, trace=False):
        self.page = page
        self.series_only = series_only
        self.pending = []      # (route, response, url) in the order asked
        self.log = []
        self.passing = True
        page.add_init_script(COUNT)
        if trace:
            page.add_init_script(TRACE)
        page.route("**/api/v1/data/**", self._handler)

    def _handler(self, route):
        # the dataset browser reads fingerprints to list its rows: never held; nor is the prewarm
        if self.passing or "/data/fingerprint" in route.request.url or is_prewarm(route.request.url):
            return route.continue_()
        if self.series_only and (not any(k in route.request.url for k in SERIES) or "columns=_index" in route.request.url):
            return route.continue_()      # the page's own lookups of cells by position are not a panel's series
        url = route.request.url
        try:
            response = route.fetch()
        except Exception:      # noqa: BLE001  the page gave the request up (aborted) before the server answered
            return
        if self.passing:      # released while the server was answering
            return route.fulfill(response=response)
        self.pending.append((route, response, url))
        self.log.append(url.split("/api/v1/data/")[1].split("?")[0])
        self.page.evaluate("n => { window.__az.held = n; window.__az.arrived++; }", len(self.pending))

    def hold(self):
        self.passing = False

    def settle(self, minimum=1, timeout=30000):
        """Wait until every data request the page has outstanding is held (and at least ``minimum`` are)."""
        wait(self.page, f"every outstanding data request to be held (at least {minimum})",
             "(m) => window.__az.out >= m && window.__az.held >= window.__az.out", arg=minimum, timeout=timeout,
             extra=lambda: f"held so far: {self.log[-12:]}")

    def open_dataset_through(self, mark, timeout=30000):
        """The dataset being opened gets its replies (every one asked after the first ``mark`` held ones) until it is open;
        the held replies before ``mark``, and what the open dataset's panels ask for after, stay held."""
        deadline = timeout
        while True:
            wait(self.page, "the dataset to open or every request it asked for to be held",
                 "() => window.annzarro.getDataset().status === 'open' || (window.__az.out >= 1 && window.__az.held >= window.__az.out)",
                 timeout=deadline, extra=lambda: f"held so far: {self.log[-12:]}")
            if self.page.evaluate("() => window.annzarro.getDataset().status === 'open'"):
                return
            arrived = self.page.evaluate("() => window.__az.arrived")
            batch, self.pending = self.pending[mark:], self.pending[:mark]
            self.page.evaluate("n => { window.__az.held = n; }", len(self.pending))
            for route, response, _ in batch:
                try:
                    route.fulfill(response=response)
                except Exception:      # noqa: BLE001
                    pass
            wait(self.page, "the dataset to open or the next request it asks for",
                 "(a) => (window.annzarro.getDataset().status === 'open') || window.__az.arrived > a", arg=arrived, timeout=deadline,
                 extra=lambda: f"held so far: {self.log[-12:]}")
            if self.page.evaluate("() => window.annzarro.getDataset().status === 'open'"):
                return

    def release_at(self, index):
        """Let the held reply at ``index`` of the held ones through; the others stay held."""
        route, response, url = self.pending.pop(index)
        self.page.evaluate("k => { window.__az.held = k; }", len(self.pending))
        try:
            route.fulfill(response=response)
        except Exception:      # noqa: BLE001
            pass
        return url

    def release_matching(self, wanted):
        """Let the held replies whose address ``wanted`` accepts through now; the others stay held."""
        keep, let = [], []
        for item in self.pending:
            (let if wanted(item[2]) else keep).append(item)
        self.pending = keep
        self.page.evaluate("k => { window.__az.held = k; }", len(keep))
        for route, response, _ in let:
            try:
                route.fulfill(response=response)
            except Exception:      # noqa: BLE001
                pass
        return len(let)

    def release_oldest(self, n=1):
        """Let the ``n`` oldest held replies through now and keep holding the rest (and what is asked later)."""
        batch, self.pending = self.pending[:n], self.pending[n:]
        self.page.evaluate("k => { window.__az.held = k; }", len(self.pending))
        for route, response, _ in batch:
            try:
                route.fulfill(response=response)
            except Exception:      # noqa: BLE001
                pass
        return len(batch)

    def drain(self, order="in"):
        """Let the replies through (``in`` the order asked, ``reversed``, or ``oldest_last``) and stop holding;
        returns how many were released."""
        self.passing = True
        batch, self.pending = self.pending, []
        self.page.evaluate("() => { window.__az.held = 0; }")
        if order == "reversed":
            batch = batch[::-1]
        elif order == "oldest_last":
            batch = batch[1:][::-1] + batch[:1] if len(batch) > 1 else batch
        for route, response, _ in batch:
            try:
                route.fulfill(response=response)
            except Exception:      # noqa: BLE001  gone with its page's abort
                pass
        return len(batch)


ORDERS = ("in", "reversed", "oldest_last")

DRAWN = """(id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`); return !!(t && t.data && t.data.length && t._fullLayout); }"""

IDLE = """() => {
  const busy = [...document.querySelectorAll('.az-wait[data-state=working]')].filter(e => e.offsetParent !== null).length;
  const st = window.annzarro && window.annzarro.getDataset && window.annzarro.getDataset();
  return !busy && window.__az.out === 0 && st && st.status === 'open';
}"""


# a view being brought back stands only once its dataset is in: the view before it stays on screen until then
ARRIVED = "() => !(window.sessionManager.restoreMarker()?.hold > 0)"


def idle(page, timeout=60000):
    """Nothing outstanding, no loading indicator, the dataset open."""
    wait(page, "the page to be idle (dataset open, nothing outstanding, no loading indicator)", IDLE, timeout=timeout)


PLOT = """(id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
  if (!t || !t._fullData || !t._fullLayout) return null;
  // legend-only traces (one null point each, large-plot mode) and the focused-cell marker are not points
  const pts = t._fullData.filter(tr => tr.x && tr.x.length && !/Focused/.test(tr.name || '')
                                && !(tr.x.length === 1 && (tr.x[0] === null || /^trace \\d+$/.test(tr.name || ''))) && tr.mode !== 'lines' && tr.type !== 'heatmap');
  return { n: pts.reduce((a, tr) => a + tr.x.length, 0),
           x: pts.flatMap(tr => Array.from(tr.x)), y: pts.flatMap(tr => Array.from(tr.y)),
           large: !!t.__isLarge,
           names: t._fullData.filter(tr => tr.name && tr.showlegend !== false && !/Focused/.test(tr.name)).map(tr => tr.name),
           title: [t._fullLayout.xaxis.title.text, t._fullLayout.yaxis.title.text] }; }"""


def choose(page, pid, axis, spec, trail=None, ids=()):
    """Pick an axis (or the colour) the way a user does: its type, then its key, then its column; does not wait for data.
    After every step the view on screen is added to ``trail`` (each is a view the page really had)."""
    base = f'.tile[data-tile-id="{pid}"] '

    def step():
        if trail is not None:
            trail.append(raw_snapshot(page, ids))

    page.select_option(base + f'select.axis-type-select[data-axis="{axis}"]', spec["type"])
    step()
    if spec["key"]:
        page.select_option(base + f'.axis-key-select[data-axis="{axis}"]', spec["key"])
        step()
    if spec["column"]:
        col = base + f'.axis-column-select[data-axis="{axis}"]'
        wait(page, f"the {axis} column list of {pid} to offer {spec['column']}",
             "([s, v]) => [...document.querySelector(s).options].some(o => o.value === v)", arg=[col, spec["column"]], timeout=15000)
        page.select_option(col, spec["column"])
        step()


CONFIG = """(id) => { const p = window.PanelManager.getPanel(id); const c = p && p.getConfig && p.getConfig();
  return c && { x: c.x, y: c.y, color: c.color }; }"""

ADDRESS = """async () => {
  const D = await import('/static/js/utils/deeplink.js');
  const parts = D.parseDeepLinkLocation(window.location);
  const view = parts && parts.payload ? await D.decodeViewPayload(parts.payload) : null;
  const panels = view && view.layout && view.layout.panelConfigs || {};
  return { dataset: parts && parts.datasetPath, panels: Object.fromEntries(Object.entries(panels).map(
    ([id, c]) => [id, { x: c.x, y: c.y, color: c.color }])) };
}"""


def same_spec(a, b):
    return bool(a) and bool(b) and (a["type"], a["key"], a["column"]) == (b["type"], b["key"], b["column"])


def categories(data, store_name, key):
    g = zarr_compat.open_group(data / store_name, mode="r")
    cats = [str(c) for c in g["obs"][key]["categories"][:]]
    codes = np.asarray(g["obs"][key]["codes"][:])
    return [c for i, c in enumerate(cats) if (codes == i).any()]


def check_drawn(page, data, store_name, pid, x, y, color, rows=None):
    """What the plot drew is exactly the cells of ``store_name`` at (x, y), coloured by ``color``: no value of any other
    dataset or of an axis that was asked for earlier and then replaced. ``rows``: only these cells (a table's filter)."""
    got = page.evaluate(PLOT, pid)
    assert got, f"{pid} drew nothing"
    want = np.stack([truth(data, store_name, x), truth(data, store_name, y)], axis=1).astype("float32").astype(float)
    if rows is not None:
        want = want[sorted(rows)]
    have = np.stack([np.asarray(got["x"], dtype=float), np.asarray(got["y"], dtype=float)], axis=1)
    assert have.shape == want.shape, f"{pid}: {have.shape[0]} points drawn, {want.shape[0]} wanted in {store_name}"
    order_w = np.lexsort((want[:, 1], want[:, 0]))
    order_h = np.lexsort((have[:, 1], have[:, 0]))
    assert np.allclose(have[order_h], want[order_w], rtol=1e-4, atol=1e-4), \
        f"{pid}: drawn points differ from {store_name} {x}/{y}: {have[order_h][:3].tolist()} vs {want[order_w][:3].tolist()}"
    if color["type"] == "obs" and color["key"] in ("cell_type", "leiden") and rows is None:
        assert sorted(got["names"]) == sorted(categories(data, store_name, color["key"])), (pid, got["names"])
    return got


HOVER = """(id) => { const t = document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`);
  const out = {}; for (const tr of t._fullData) { if (!tr.text || !tr.hovertext) continue;
    for (let i = 0; i < tr.text.length; i++) out[tr.text[i]] = tr.hovertext[i]; }
  return out; }"""


def check_hover(page, data, store_name, pid, columns, rows=None):
    """Every drawn point's hover text lists exactly ``columns`` with the values of ``store_name`` (the late reply of
    another column set or dataset would show another number)."""
    got = page.evaluate(HOVER, pid)
    g = zarr_compat.open_group(data / store_name, mode="r")
    ids = [str(v) for v in g["obs"]["_index"][:]]
    cats = {c: ([str(v) for v in g["obs"][c]["categories"][:]], np.asarray(g["obs"][c]["codes"][:])) for c in ("cell_type", "leiden")}
    wanted = range(len(ids)) if rows is None else sorted(rows)
    assert len(got) == len(list(wanted)), f"{pid}: hover text for {len(got)} points, wanted {len(list(wanted))}"
    for i in wanted:
        text = got[ids[i]]
        parts = [seg for seg in text.split("<br>") if seg]
        assert [seg.split(": ")[0] for seg in parts] == list(columns), (pid, ids[i], text)
        for seg in parts:
            name, value = seg.split(": ", 1)
            if name in cats:
                assert value == cats[name][0][int(cats[name][1][i])], (pid, ids[i], seg)
            else:
                want = float(np.asarray(g["obs"][name][:], dtype=float)[i])
                assert abs(float(value) - want) <= abs(want) * 2e-3 + 1e-3, (pid, ids[i], seg, want)


def axes_for(pid):
    return GENE_AXES if pid.startswith("gene-plot") else AXES


def check_plot(page, data, store_name, pid, x, y, color, rows=None):
    """The settings the panel holds, the controls and the drawn points all say (x, y, color) of ``store_name``."""
    cfg = page.evaluate(CONFIG, pid)
    color_spec = COLORS[color] if isinstance(color, str) else color
    for axis, want in (("x", axes_for(pid)[x]), ("y", axes_for(pid)[y]), ("color", color_spec)):
        assert same_spec(cfg[axis], want), f"{pid}: {axis} is {cfg[axis]}, wanted {want}"
        shown = page.input_value(f'.tile[data-tile-id="{pid}"] select.axis-type-select[data-axis="{axis}"]')
        assert shown == want["type"], f"{pid}: the {axis} control shows {shown}, wanted {want['type']}"
    return check_drawn(page, data, store_name, pid, x, y, color_spec, rows)


def check_address(page, store_name, expected):
    """The address holds the final view: the dataset and, per plot, x, y and color. ``expected``: pid -> (x, y, color)."""
    want = {pid: [axes_for(pid)[x], axes_for(pid)[y], COLORS[c]] for pid, (x, y, c) in expected.items()}
    try:
        until(page,
              """async ([name, want]) => {
                const D = await import('/static/js/utils/deeplink.js');
                const parts = D.parseDeepLinkLocation(window.location);
                if (!parts || !parts.payload || !parts.datasetPath.endsWith(name)) return false;
                const view = await D.decodeViewPayload(parts.payload);
                const cfgs = view.layout.panelConfigs;
                const same = (a, b) => a && a.type === b.type && a.key === b.key && a.column === b.column;
                return Object.entries(want).every(([id, w]) => cfgs[id] && same(cfgs[id].x, w[0]) && same(cfgs[id].y, w[1]) && same(cfgs[id].color, w[2]));
              }""", arg=[store_name, want], timeout=30.0)
    except Exception as error:      # noqa: BLE001  until raises its own error
        raise AssertionError(f"timed out after 30s waiting for the address to hold {store_name} and {want}; "
                             f"last state: {_last_state(page)}") from error


def name_of(spec, table):
    for k, v in table.items():
        if same_spec(spec, v):
            return k
    raise AssertionError(f"{spec} is not one of the test's choices")


def live_store(page):
    return os.path.basename(page.evaluate("() => window.annzarro.getDataset().path"))


def snapshot(page, ids):
    """The views the panels hold now, as names: ``(store, {pid: (x, y, color)})``."""
    out = {}
    for pid in ids:
        c = page.evaluate(CONFIG, pid)
        out[pid] = (name_of(c["x"], AXES), name_of(c["y"], AXES), name_of(c["color"], COLORS))
    return live_store(page), out


def check_live(page, data, ids):
    """Whatever view the page is on, every plot draws exactly its own settings on the dataset it shows."""
    store, panels = snapshot(page, ids)
    for pid, (x, y, c) in panels.items():
        check_drawn(page, data, store, pid, x, y, COLORS[c])
    return store, panels


def _raw(spec):
    return (spec["type"], spec["key"], spec["column"])


def raw_snapshot(page, ids):
    """``(store, ((pid, x, y, color), ...))`` as raw (type, key, column) triples: a view as the controls hold it."""
    out = []
    for pid in ids:
        c = page.evaluate(CONFIG, pid)
        out.append((pid, _raw(c["x"]), _raw(c["y"]), _raw(c["color"])))
    return (live_store(page), tuple(out))


def check_live_raw(page, data, ids):
    """Every plot draws its own settings on the dataset shown; views that use a choice outside the test's tables (a
    transient axis of another type) are only checked for drawing every cell."""
    snap = raw_snapshot(page, ids)
    store = snap[0]
    axes = {_raw(v): k for k, v in {**AXES, **GENE_AXES}.items()}
    colors = {_raw(v): k for k, v in COLORS.items()}
    for pid, x, y, c in snap[1]:
        if x in axes and y in axes and c in colors:
            check_drawn(page, data, store, pid, axes[x], axes[y], COLORS[colors[c]])
        else:
            got = page.evaluate(PLOT, pid)
            assert got and got["n"] == (G if pid.startswith("gene-plot") else N), f"{pid}: {got and got['n']} points drawn"
    return snap


def make_view_link(root, store, plots, tables=()):
    """A share link of cell plots, gene plots and tables with the given settings. ``plots``: pid -> (x, y, color) names
    (a gene plot's id starts with ``gene-plot``); ``tables``: ids of cell tables (default columns)."""
    import base64
    import urllib.parse
    configs = {}
    for pid, (x, y, c) in plots.items():
        table = GENE_AXES if pid.startswith("gene-plot") else AXES
        configs[pid] = {"id": pid, "title": pid, "x": table[x], "y": table[y], "z": None, "color": COLORS[c]}
    for tid in tables:
        configs[tid] = {"id": tid}
    ids = list(plots) + list(tables)
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in ids],
                               "controlState": {i: True for i in ids}, "panelConfigs": configs}}
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(str(store), safe='/')}#view={payload}"
