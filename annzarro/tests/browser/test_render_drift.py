"""Render drift: a plot edited step by step draws what a plot made from its final config draws (0.8.0).

A run of edits must never leave a plot drawn differently from the same plot opened fresh. Each case here opens a
panel, applies a sequence of real edits to it (its controls, its Undo, the focus, or its public ``updateConfig``, the
path Back and Forward take), then records what Plotly resolved: every trace of ``gd._fullData`` (type, visibility,
marker, line, colour scale, colour bar, the x/y/z data by length and hash) and ``gd._fullLayout`` (axes, ranges,
legend, annotations, shapes, scenes, colour axes), and, for a 2D WebGL plot, the marker options in the regl scene
(utils/gl-markers.js writes size and opacity there). The same panels are then carried to a fresh page by the share
link (``encodeViewPayload`` of ``saveLayout()``, with the focused gene and cell) and recorded again. The two records
must be equal: whatever the edits did, the drawing is a function of the final config.

Volatile fields are left out: ``uid``, the ``*revision`` keys, the figure's pixel size and template, and Plotly's
private ``_`` fields. The 3D camera and the 3D scene ranges are compared within a small tolerance; 2D axis ranges are compared
EXACTLY (the fixed axis padding makes the fit independent of the marker size, design-090-axis-padding.md; the tolerance existed for the
autorange's padding by the marker size in pixels).

Sequences are seeded random walks over each panel's options (``SEEDS`` x ``STEPS``) and a few hand-written ones that
have broken before: dots and heatmap, a section removed and undone, 3D on and off, Color by on and off, the 2D
density's layers, and the Cell Plot's large-plot mode. ``ANNZARRO_DRIFT_EACH=1`` compares after every step and stops
at the first that drifts (for diagnosis; slow). ``ANNZARRO_DRIFT_SEEDS`` / ``ANNZARRO_DRIFT_STEPS`` change the walk.

Panels: Cell Plot (regular and large-plot mode), Gene Plot, Cell-Gene Plot and Count Plot. The Cell-Gene and Count
Plots draw the whole figure from their config (Plotly.react through panel-surface.js `drawPlot`) and must not drift.
The Cell and Gene Plots update incrementally on purpose (restyle, relayout, the regl scene); a case of theirs that
drifts is marked xfail with its cause (design-next/render-drift-080.md) until it is fixed.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import contextlib
import json
import os
import random
import re
import urllib.parse
from types import SimpleNamespace

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.map_picker import pick_map, pick_palette  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

SEEDS = int(os.environ.get("ANNZARRO_DRIFT_SEEDS", "5"))
STEPS = int(os.environ.get("ANNZARRO_DRIFT_STEPS", "12"))
EACH = os.environ.get("ANNZARRO_DRIFT_EACH") == "1"
DATA = gstore.make_data()
GENES = [gstore.gene(i) for i in range(gstore.N_VAR)]
CELLS = [gstore.cell(i) for i in range(0, gstore.N_OBS, 97)]

CP, GP, CG, CC = "cell-plot-D", "gene-plot-D", "cell-gene-D", "cell-count-D"
S1, S2 = "gene-signature-D1", "gene-signature-D2"
CT_TABLE, SIG = "cell-table-D", "gene-signature-DS"
TILE = '.tile[data-tile-id="{}"]'


def _make_store(path):
    gstore.make_store(str(path), "csc", "zarr", data=DATA)
    return str(path)


def _server(tmp_path_factory, config=None):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        return _serve(tmp_path_factory, config)
    finally:
        _focus._make_store = original


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    proc, root, store = _server(tmp_path_factory)
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def served_large(tmp_path_factory):
    """Large-plot mode above 10 points: the 1,200 cells are drawn large."""
    proc, root, store = _server(tmp_path_factory, "ui:\n  defaults:\n    large_plot_points: 10\n")
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        try:
            yield b
        finally:
            b.close()


# ------------------------------------------------------------------ in the page

# every request in flight (fetch and XHR): a plot is not settled while it still loads
INFLIGHT = """(() => {
  if (window.__azInflight !== undefined) return;
  window.__azInflight = 0;
  const f = window.fetch;
  window.fetch = function (...a) { window.__azInflight++;
    return f.apply(this, a).finally(() => { window.__azInflight--; }); };
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (...a) { window.__azInflight++;
    this.addEventListener('loadend', () => { window.__azInflight--; }, { once: true });
    return send.apply(this, a); };
})();"""

INSTRUMENT = INFLIGHT + """
(() => {
  // one size for every plot, in both pages: a figure is laid out in pixels, and the lines above a plot (an Undo
  // label, a message) are not the same after edits as on a fresh page; what is compared is the drawing, not the chrome
  const pin = () => { const st = document.createElement('style');
    st.textContent = '.js-plotly-plot { width: 900px !important; height: 560px !important; min-height: 560px !important;'
      + ' max-height: 560px !important; flex: 0 0 560px !important; }';
    document.head.appendChild(st); };
  if (document.head) pin(); else document.addEventListener('DOMContentLoaded', pin);
})();"""

# what Plotly resolved, as plain data: numbers to 6 significant digits, long series by length and hash
SNAP = """(sel) => {
  const tile = document.querySelector(sel);
  const gd = tile && tile.querySelector('.js-plotly-plot');
  if (!gd || !gd._fullLayout || !gd._fullData) return { drawn: false };
  const R = (v) => typeof v === 'number' ? (Number.isFinite(v) ? Number(v.toPrecision(6)) : String(v)) : v;
  const isArr = (v) => Array.isArray(v) || ArrayBuffer.isView(v);
  const hash = (arr) => {
    let h = 2166136261;
    const put = (s) => { for (let j = 0; j < s.length; j++) { h ^= s.charCodeAt(j); h = Math.imul(h, 16777619); } h ^= 44; h = Math.imul(h, 16777619); };
    const walk = (a) => { for (let i = 0; i < a.length; i++) { const v = a[i]; if (isArr(v)) { put('['); walk(v); put(']'); } else put(String(R(v))); } };
    walk(arr);
    return (h >>> 0).toString(16);
  };
  const SKIP = new Set(['uid', 'uirevision', 'datarevision', 'editrevision', 'selectionrevision', 'meta', 'template', 'index']);
  const TOP = new Set(['width', 'height', 'autosize', 'computed']);
  const plain = (v, depth) => {
    if (v === null || v === undefined) return v;
    if (typeof v === 'function') return undefined;
    if (typeof v !== 'object') return R(v);
    if (typeof Node !== 'undefined' && v instanceof Node) return undefined;
    if (isArr(v)) {
      const deep = v.length && isArr(v[0]);
      const objects = !deep && Array.prototype.some.call(v, (x) => x !== null && typeof x === 'object');
      if (deep || (!objects && v.length > 24)) return { n: v.length, h: hash(v) };
      return Array.prototype.map.call(v, (x) => plain(x, depth + 1));
    }
    if (depth > 7) return '<deep>';
    const out = {};
    for (const k of Object.keys(v).sort()) {
      if (k.startsWith('_') || SKIP.has(k)) continue;
      const p = plain(v[k], depth + 1);
      if (p !== undefined) out[k] = p;
    }
    // automatic ticks: dtick and tick0 are what the last tick pass computed, kept or not by the path that drew;
    // the ticks drawn are compared from the page (ticks, below)
    if (v.tickmode === 'auto') { delete out.dtick; delete out.tick0; }
    // explicit ticks (an axis whose labels are given) and an axis that is not shown (the bands beside the Cell-Gene matrix): the
    // ticks drawn are compared, in the ticks of the page and in tickvals; the step Plotly last computed is a leftover that
    // depends on the ranges the axis passed through, as a zoom made after the draw has it
    if (v.tickmode === 'array' || v.visible === false) { delete out.dtick; delete out.tick0; }
    // a 3D scene's autoranged axis (true, or 'reversed' for a flipped one): gl3d writes the range it computed back only on some
    // paths (a relayout; a fresh draw keeps Plotly's placeholder [-1, 6] for a flipped axis), so the range is not compared; what
    // gl3d draws is, as `bounds3d` below. An explicit range is still compared
    // (a 3D axis is told by spikesides, or by showbackground when its spikes are off and spikesides is not resolved: the
    // Count Plot's and the Cell-Gene Plot's z axis). Its explicit ticks are compared; the step gl3d computed for them is not.
    const axis3d = v.spikesides !== undefined || v.showbackground !== undefined;
    if (axis3d && (v.autorange === true || v.autorange === 'reversed')) delete out.range;
    if (axis3d && v.tickmode === 'array') { delete out.dtick; delete out.tick0; }
    return out;
  };
  const layout = {};
  for (const k of Object.keys(gd._fullLayout).sort()) {
    if (k.startsWith('_') || SKIP.has(k) || TOP.has(k)) continue;
    const p = plain(gd._fullLayout[k], 1);
    if (p !== undefined) layout[k] = p;
  }
  // a legend below the axes: legend-below.js derives its y (a fraction) from where the axis text was drawn, and the
  // fraction and the plot's height have more than one pair that draws it in the same place; the place is compared
  const lg = layout.legend;
  if (lg && lg.orientation === 'h' && lg.yanchor === 'top' && typeof lg.y === 'number' && lg.y <= 0.5) {
    const box = gd.querySelector('.legend');
    const g = gd.getBoundingClientRect(), b = box && box.getBoundingClientRect();
    lg.y = b ? { drawnTop: Math.round((b.top - g.top) / 4) * 4, drawnLeft: Math.round((b.left - g.left) / 4) * 4 } : '<not drawn>';
  }
  // the bounds gl3d drew each autoranged 3D axis to (glplot.bounds: [[x, y, z] low, [x, y, z] high]), in place of its range
  const bounds3d = {};
  for (const k of Object.keys(gd._fullLayout)) {
    const sc = /^scene\d*$/.test(k) ? gd._fullLayout[k] : null;
    const b = sc && sc._scene && sc._scene.glplot && sc._scene.glplot.bounds;
    if (!b) continue;
    ['x', 'y', 'z'].forEach((a, i) => {
      const ax = sc[a + 'axis'];
      if (ax && (ax.autorange === true || ax.autorange === 'reversed')) (bounds3d[k] = bounds3d[k] || {})[a] = [R(Number(b[0][i])), R(Number(b[1][i]))];
    });
  }
  const traces = gd._fullData.map((t) => plain(t, 1));
  // the regl scene of a 2D WebGL plot: size and opacity set there (gl-markers.js) are what is seen
  const scene = gd._fullLayout._plots && gd._fullLayout._plots.xy && gd._fullLayout._plots.xy._scene;
  const regl = scene && Array.isArray(scene.markerOptions)
    ? scene.markerOptions.map((o) => o ? { size: plain(o.size, 1), opacity: plain(o.opacity, 1), color: plain(o.color, 1),
        colors: plain(o.colors, 1), borderSize: plain(o.borderSize, 1), borderColor: plain(o.borderColor, 1),
        positions: plain(o.positions, 1) } : null)
    : null;
  const said = [...tile.querySelectorAll('.plot-status .ps-summary, .coverage-notice, .score-notice, .filter-notice, .coverage-placeholder')]
    .filter((e) => e.offsetParent !== null).map((e) => e.textContent.trim().replace(/\\s+/g, ' ')).filter(Boolean);
  const ticks = {};
  for (const t of gd.querySelectorAll('g[class$="tick"] > text, g[class$="tick2"] > text')) {
    const k = t.parentNode.getAttribute('class');
    (ticks[k] = ticks[k] || []).push(t.textContent);
  }
  // the labels drawn, in value order: a reversed axis lists its tick nodes in either order depending on the path
  for (const k of Object.keys(ticks)) ticks[k].sort();
  return { drawn: true, said, ticks, size: [Math.round(gd._fullLayout.width), Math.round(gd._fullLayout.height)], traces, layout, regl, bounds3d };
}"""

# settled: the panel says it is done, nothing loads, and the record has not changed for 800 ms
STABLE = """([sel, ready]) => {
  const tile = document.querySelector(sel);
  if (!tile) return false;
  const ok = (%s)(tile);
  const snap = (%s)(sel);
  const fp = JSON.stringify(snap) + '|' + ok;
  const now = performance.now();
  const S = (window.__azStable = window.__azStable || {});
  const was = S[sel];
  if (!was || was.fp !== fp) { S[sel] = { fp, since: now }; return false; }
  return ok && window.__azInflight === 0 && now - was.since >= 800;
}"""

READY = {
    # the Cell and Gene Plots: drawn, no loading overlay or spinner in the tile
    "plot": """(t) => { const gd = t.querySelector('.js-plotly-plot');
        const busy = [...t.querySelectorAll('.az-wait[data-state=working]')].some((e) => e.offsetParent !== null);
        return !!gd && !!gd._fullLayout && !busy; }""",
    "cell-gene": """(t) => { const r = t.querySelector('.cgene-panel');
        return !!r && !['loading', 'computing', 'working'].includes(r.dataset.state); }""",
    "cell-count": """(t) => { const r = t.querySelector('.ccnt-panel'); if (!r) return false;
        const c = window.PanelManager.getPanel(r.dataset.panelId).getConfig();
        return r.dataset.state !== 'loading' && r.dataset.state !== 'computing' && (r.dataset.state !== 'ready' || r.dataset.drawn === c.mode); }""",
}


def _settle(page, pid, kind, timeout=60000):
    sel = TILE.format(pid)
    page.evaluate("(s) => { if (window.__azStable) delete window.__azStable[s]; }", sel)
    page.wait_for_function(STABLE % (READY[kind], SNAP), arg=[sel, kind], timeout=timeout, polling=100)


def _snap(page, pid):
    return page.evaluate(SNAP, TILE.format(pid))


# The harness's own wait, in the pages it opens. It does not guess from a long quiet spell that nothing more will come: it
# counts what is still due. Timers of up to TIMER_LIMIT_MS that have not fired or been cleared (every debounce and delayed
# redraw a plot has), and response bodies still being read, on top of the requests INSTRUMENT counts. With none of these
# left, a short unchanged spell is enough for what no counter sees (animation frames, chains of promises). Not counted:
# the timers of the address bar (view-history.js) and of the crash marker (session-manager.js), which draw nothing and are
# set again by every edit.
TIMER_LIMIT_MS = 1000
QUIET_MS = 150
DUE = """(() => {
  if (window.__azDue) return;
  const due = new Set();
  const set = window.setTimeout, clear = window.clearTimeout;
  window.setTimeout = function (fn, ms, ...rest) {
    if (typeof fn !== 'function' || (ms || 0) > %d || /\\/(view-history|session-manager)\\.js/.test(new Error().stack)) return set.call(window, fn, ms, ...rest);
    const id = set.call(window, function (...a) { due.delete(id); return fn.apply(this, a); }, ms, ...rest);
    due.add(id); return id;
  };
  window.clearTimeout = function (id) { due.delete(id); return clear.call(window, id); };
  for (const name of ['json', 'text', 'arrayBuffer', 'blob']) {
    const read = Response.prototype[name];
    Response.prototype[name] = function (...a) { window.__azInflight++; return read.apply(this, a).finally(() => { window.__azInflight--; }); };
  }
  window.__azDue = () => due.size;
  addEventListener('mousedown', () => { window.__azPressed = performance.now(); }, true);
})();""" % TIMER_LIMIT_MS

# as STABLE, but nothing due, and the record unchanged for QUIET_MS over at least three looks
AT_REST = """([sel, ready]) => {
  const tile = document.querySelector(sel);
  if (!tile) return false;
  const ok = (%%s)(tile);
  const fp = JSON.stringify((%%s)(sel)) + '|' + ok;
  const now = performance.now();
  const S = (window.__azStable = window.__azStable || {});
  const was = S[sel];
  if (!was || was.fp !== fp || window.__azInflight > 0 || window.__azDue() > 0) { S[sel] = { fp, since: now, looks: 0 }; return false; }
  was.looks++;
  return ok && was.looks >= 2 && now - was.since >= %d;
}""" % QUIET_MS


def _at_rest(page, pid, kind, timeout=60000):
    """`_settle` for a page that has DUE (the harness's own pages)."""
    sel = TILE.format(pid)
    page.evaluate("(s) => { if (window.__azStable) delete window.__azStable[s]; }", sel)
    page.wait_for_function(AT_REST % (READY[kind], SNAP), arg=[sel, kind], timeout=timeout, polling=50)


# ------------------------------------------------------------------ links

def _link(served, view_payload):
    root, store = served
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={view_payload}"


def _encode(view):
    return base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")


def _view(configs, open_ids, constants=None):
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in open_ids]

    def tree(nodes):
        if len(nodes) == 1:
            return nodes[0]
        return {"type": "split", "direction": "horizontal", "panes": [{"percentage": 100 // len(nodes)}, {"percentage": 100 - 100 // len(nodes)}],
                "children": [nodes[0], tree(nodes[1:])]}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [tree(tiles)], "controlState": {i: True for i in open_ids}, "panelConfigs": configs}}
    if constants:
        view["constants"] = constants
    return view


SHARE = """async () => {
  // the view as a share link carries it (SessionManager.captureView): constants (focus), the subset, the layout
  const d = await import('/static/js/utils/deeplink.js');
  return d.encodeViewPayload(window.sessionManager.captureView());
}"""


# a page's state for the other files of this kind: `state` (a JS function) once nothing loads or is due, `ready(state)`
# holds and the state has not changed for QUIET_MS over three looks. The page needs INFLIGHT + DUE (`borrowed` gives it).
STATE_AT_REST = """() => {
  const s = (%s)();
  const fp = JSON.stringify(s);
  const now = performance.now();
  const was = window.__azState;
  if (!was || was.fp !== fp || was.key !== %s || window.__azInflight > 0 || window.__azDue() > 0) {
    window.__azState = { key: %s, fp, since: now, looks: 0 }; return false; }
  was.looks++;
  return (%s)(s) && was.looks >= 2 && now - was.since >= %d && { s };
}"""


def wait_state(page, state, ready="(s) => true", timeout=60000):
    """`state()` of the page at rest (see STATE_AT_REST)."""
    page.evaluate("() => { delete window.__azState; }")
    key = json.dumps(ready)
    js = STATE_AT_REST % (state, key, key, ready, QUIET_MS)
    return page.wait_for_function(js, timeout=timeout, polling=50).json_value()["s"]


# everything on the page a check can read: each plot as SNAP records it, the words shown and what the controls hold
PAGE = """() => {
  const snap = (%s);
  return [[...document.querySelectorAll('.tile[data-tile-id]')].map((t) => snap(`.tile[data-tile-id="${t.dataset.tileId}"]`)),
    document.body.innerText, [...document.querySelectorAll('input, select')].map((e) => [e.value, e.checked, e.disabled])];
}""" % SNAP


def count_due(page):
    """Give a page what `wait_state` and `quiet` need; before its first goto."""
    page.add_init_script(INFLIGHT + DUE)


def quiet(page):
    """Nothing loading or due, and nothing a check reads (PAGE) still changing."""
    wait_state(page, PAGE)


@contextlib.contextmanager
def borrowed(browser):
    """What a test that started a browser of its own uses, on the module's browser: `chromium.launch()` gives an object
    whose `new_page` opens a context of its own (with INFLIGHT + DUE) and whose `close` closes those contexts."""
    made = []

    class Own:
        def new_context(self, **kwargs):
            ctx = browser.new_context(**kwargs)
            ctx.add_init_script(INFLIGHT + DUE)
            made.append(ctx)
            return ctx

        def new_page(self, **kwargs):
            return self.new_context(**kwargs).new_page()

        def close(self):
            while made:
                made.pop().close()

    own = Own()
    try:
        yield SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: own))
    finally:
        own.close()


def _harness_page(browser):
    ctx, page = _new_page(browser)
    ctx.add_init_script(DUE)          # before the first goto: the page's own init scripts run in the order added
    return ctx, page


def _new_page(browser):
    ctx = browser.new_context(viewport={"width": 1500, "height": 1000}, color_scheme="light")
    ctx.set_default_timeout(60000)
    ctx.add_init_script(INSTRUMENT)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return ctx, page


# ------------------------------------------------------------------ comparing

def _tolerant(path):
    if ".camera." in path:
        return True
    # a 3D scene's axis ranges (Plotly's own margin around the data); the 2D axes' are exact
    if path.startswith("bounds3d."):                  # what gl3d drew an autoranged axis to: the same tolerance as an explicit range
        return True
    return ".scene" in path and (path.endswith(".range") or path.endswith(".range[0]") or path.endswith(".range[1]"))


def _diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += _diff(a.get(k, "<missing>"), b.get(k, "<missing>"), f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} items != {len(b)} items"]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, f"{path}[{i}]")
        return out
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and _tolerant(path):
        return [] if abs(a - b) <= 0.02 * max(1.0, abs(a), abs(b)) else [f"{path}: {a!r} != {b!r}"]
    return [] if a == b else [f"{path}: {_short(a)} != {_short(b)}"]


def _short(v):
    s = json.dumps(v, sort_keys=True) if not isinstance(v, str) else repr(v)
    return s if len(s) < 160 else s[:157] + "..."


def _grouped(diffs):
    """One line per field, trace and list indices folded: 'traces[*].marker.size (x6): 3 != 8'."""
    seen = {}
    for d in diffs:
        path, _, rest = d.partition(": ")
        key = re.sub(r"\[\d+\]", "[*]", path)
        if key not in seen:
            seen[key] = [0, rest]
        seen[key][0] += 1
    return [f"{k} (x{n}): {rest}" if n > 1 else f"{k}: {rest}" for k, (n, rest) in seen.items()]


# Drift found and not fixed yet: the field, when it is this drift, and the cause. A case whose only differences are
# these is xfail with the reason; any other difference fails. A fix makes the difference go and the case pass; its
# entry is then removed.
KNOWN = {
    # none: the three found in the first round (gl-markers' selection opacities, the Hide NaN extent, the colour bar
    # title side) are fixed. An entry is (field regex, when(config, fresh record), cause).
}


def _classify(kind, diffs, config, fresh):
    unknown, known = [], set()
    for d in diffs:
        path = d.partition(": ")[0]
        hit = next((why for pat, when, why in KNOWN.get(kind, ()) if re.match(pat, path) and when(config, fresh)), None)
        if hit:
            known.add(hit)
        else:
            unknown.append(d)
    return unknown, known


def _diff_records(edited, fresh):
    out = []
    for key in ("drawn", "said", "ticks", "size", "traces", "layout", "regl", "bounds3d"):
        out += _diff(edited.get(key), fresh.get(key), key)
    return out


# ------------------------------------------------------------------ the harness

class Harness:
    """One panel under edit in one page; `fresh()` opens its final config in a new page and diffs the drawings."""

    def __init__(self, browser, served, pid, kind, configs, open_ids, constants=None):
        self.browser, self.served, self.pid, self.kind = browser, served, pid, kind
        self.steps = []
        self.ctx, self.page = _harness_page(browser)
        self.page.goto(_link(served, _encode(_view(configs, open_ids, constants))))
        self.settle()

    def settle(self):
        _at_rest(self.page, self.pid, self.kind)

    def step(self, name, act):
        """Apply one edit (`act(page)` returns False when it does not apply now) and wait for the plot to settle."""
        if act(self.page) is False:
            return False
        self.steps.append(name)
        self.settle()
        return True

    def fresh(self):
        payload = self.page.evaluate(SHARE)
        ctx, page = _harness_page(self.browser)
        try:
            page.goto(_link(self.served, payload))
            _at_rest(page, self.pid, self.kind)
            edited, opened = _snap(self.page, self.pid), _snap(page, self.pid)
            errors = list(page.errors)
        finally:
            ctx.close()
        return _diff_records(edited, opened), errors, opened

    def check(self, label):
        """(unknown differences, known ones by reason, page errors, message)."""
        diffs, errors, opened = self.fresh()
        errors += self.page.errors
        config = self.page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", self.pid)
        unknown, known = _classify(self.kind, diffs, config, opened)
        msg = (f"{label}: the edited plot and the plot opened from its final config differ\n"
               f"edits ({len(self.steps)}):\n  " + "\n  ".join(self.steps) + "\n"
               f"differences ({len(unknown)}, one per field):\n  " + "\n  ".join(_grouped(unknown)))
        return unknown, known, errors, msg

    def close(self):
        self.ctx.close()


def _verdict(h, label, final):
    unknown, known, errors, msg = h.check(label)
    if final or unknown:
        assert not errors, errors
        assert not unknown, msg
    if final and known:
        pytest.xfail("known drift, not fixed yet (design-next/render-drift-080.md): " + "; ".join(sorted(known)))


def _run(h, edits, label):
    """Apply `edits` ([(name, act)]); compare at the end (or after every step with ANNZARRO_DRIFT_EACH)."""
    try:
        for name, act in edits:
            if h.step(name, act) and EACH:
                _verdict(h, label, False)
        _verdict(h, label, True)
    finally:
        h.close()


def _walk(h, rng, vocabulary, steps, label):
    """A seeded random walk: `steps` edits drawn from `vocabulary` ([(name, factory(rng) -> (name, act))])."""
    edits = []
    tries = 0
    while len(h.steps) < steps and tries < steps * 6:
        tries += 1
        name, act = rng.choice(vocabulary)(rng)
        if h.step(name, act) and EACH:
            _verdict(h, label, False)
        edits.append(name)
    try:
        _verdict(h, label, True)
    finally:
        h.close()


# ------------------------------------------------------------------ editing helpers

def _update(pid, patch):
    """The panel's public updateConfig with a whole config (the path Back and Forward take): one edit."""
    def act(page):
        page.evaluate("""([id, patch]) => { const p = window.PanelManager.getPanel(id);
            const c = JSON.parse(JSON.stringify(p.getConfig()));
            for (const [k, v] of Object.entries(patch)) { if (v === null) delete c[k]; else c[k] = v; }
            p.updateConfig(c); }""", [pid, patch])
    return act


# Plot options as a walk step (0.8.2, plot unification M0): the schema's own fields, so a field added to a kind is walked
# without anyone remembering it. The step picks a field of the kind from the page (`fieldsOf`, once the panels have
# registered theirs) and either stores a valid non-default value or takes the value away, through the panel's public
# updateConfig (the path Back and Forward take). The random numbers are drawn when the step is made, so a seed always
# makes the same walk; the field chosen is printed (pytest shows it with a failure).
PLOT_OPTION = """async ([id, kind, pick, val]) => {
  const S = await import('/static/js/panels/plot-utilities/options-schema.js');
  const p = window.PanelManager.getPanel(id);
  const fields = S.fieldsOf(kind).filter((f) => f.section !== 'export');
  const f = fields[Math.min(fields.length - 1, Math.floor(pick * fields.length))];
  const dflt = S.defaultOf(f, kind);
  const frac = Math.max(0, Math.min(1, (val - 0.2) / 0.8));
  let v = null;                       // val under 0.2: the value is taken away (absent)
  if (val >= 0.2) {
    if (f.type === 'check') v = !dflt;
    else if (f.type === 'number' || f.type === 'range') {
      const step = f.step || 1;
      v = Math.round((f.min + frac * (f.max - f.min)) / step) * step;
      v = Number(Math.max(f.min, Math.min(f.max, v)).toFixed(4));
      if (v === dflt) v = f.max === dflt ? f.min : f.max;
    } else if (f.type === 'select') {
      const values = f.choices.map((c) => (Array.isArray(c) ? c[0] : c)).filter((c) => c !== dflt);
      v = values[Math.min(values.length - 1, Math.floor(frac * values.length))];
    } else if (f.type === 'color') v = '#' + Math.floor(frac * 0xffffff).toString(16).padStart(6, '0');
    else if (f.type === 'text') v = 'T' + Math.floor(frac * 99);
    else return null;
  }
  const config = JSON.parse(JSON.stringify(p.getConfig()));
  p.updateConfig(S.writeField(config, f, v, kind));
  return f.path + ' = ' + JSON.stringify(v);
}"""


def _plot_option(pid, kind, pick, val):
    """One generated Plot options edit of `kind` (the walk's `pick` and `val`, both in [0, 1))."""
    def act(page):
        chosen = page.evaluate(PLOT_OPTION, [pid, kind, pick, val])
        if chosen is None:
            return False
        print(f"generated plot option ({pid}): {chosen}")
    return act


def _look(pid, look):
    """The panel's `look` set whole (a page edit, as _update does), merged into the one it has."""
    def act(page):
        page.evaluate("""([id, look]) => { const p = window.PanelManager.getPanel(id); const c = JSON.parse(JSON.stringify(p.getConfig()));
            c.look = { ...(c.look || {}), ...look }; p.updateConfig(c); }""", [pid, look])
    return act


def _preset(pid, kind, name):
    """A preset of Plot options (Default, Publication, Bare) applied to the panel, as the pop-over does it."""
    def act(page):
        page.evaluate("""async ([id, kind, name]) => { const S = await import('/static/js/panels/plot-utilities/options-schema.js');
            const p = window.PanelManager.getPanel(id); p.updateConfig(S.applyPreset(JSON.parse(JSON.stringify(p.getConfig())), name, kind)); }""",
                      [pid, kind, name])
    return act


def _turn_scene(plot_selector, eye):
    """Turn the 3D scene through the page, as Back or a panel set does (a relayout of scene.camera): the panel stores it once it rests.
    False when the plot is not a scene."""
    def act(page):
        done = page.evaluate("""([sel, eye]) => { const gd = document.querySelector(sel);
            if (!gd || !gd._fullLayout || !gd._fullLayout.scene || !gd._fullLayout.scene._scene) return false;
            Plotly.relayout(gd, { 'scene.camera': { eye, center: { x: 0, y: 0, z: 0 }, up: { x: 0, y: 0, z: 1 } } }); return true; }""", [plot_selector, eye])
        return None if done else False
    return act


def _zoom_to_middle(plot_selector):
    """Zoom the plot the way a drag does (a relayout of both ranges, into the middle half). False when the plot has no
    plane to zoom (a pie, a Venn, a 3D scene): the edit is skipped."""
    def act(page):
        done = page.evaluate("""async (sel) => {
            const gd = document.querySelector(sel);
            const l = gd && gd._fullLayout;
            if (!l || !l.xaxis || !l.yaxis || l.scene || l.xaxis.fixedrange || l.yaxis.fixedrange || l.xaxis.visible === false) return false;
            const mid = (r) => [r[0] + (r[1] - r[0]) / 4, r[1] - (r[1] - r[0]) / 4];
            const [x, y] = [mid(l.xaxis.range), mid(l.yaxis.range)];
            await Plotly.relayout(gd, { 'xaxis.range[0]': x[0], 'xaxis.range[1]': x[1], 'yaxis.range[0]': y[0], 'yaxis.range[1]': y[1] });
            return true; }""", plot_selector)
        return None if done else False
    return act


def _focus_cell(name):
    def act(page):
        page.evaluate("async (n) => (await import('/static/js/data-manager.js')).DataManager.setFocusedCell(n)", name)
    return act


def _focus_gene(name):
    def act(page):
        page.evaluate("async (n) => (await import('/static/js/data-manager.js')).DataManager.setFocusedGene(n)", name)
    return act


def _usable(page, sel):
    return page.evaluate("""(s) => { const e = document.querySelector(s);
        return !!e && !e.disabled && e.offsetParent !== null && !e.closest('[hidden]'); }""", sel)


def _select(sel, value):
    def act(page):
        if not _usable(page, sel):
            return False
        ok = page.evaluate("""([s, v]) => { const e = document.querySelector(s);
            const o = [...e.options].find((o) => o.value === v && !o.disabled); return !!o && e.value !== v; }""", [sel, value])
        if not ok:
            return False
        page.select_option(sel, value)
    return act


def _cg_stat(which, value):
    """Choose a statistic in the Cell-Gene Plot's aggregation button, as _select does in a select: False when it cannot be chosen."""
    btn = f"{G_TILE} button.cgene-{which}"
    menu = "[data-popover='aggregation']"

    def act(page):
        if not _usable(page, btn):
            return False
        page.click(btn)
        page.locator(menu).wait_for(state="visible")
        ok = page.evaluate("""(v) => { const o = document.querySelector(`[data-popover='aggregation'] [data-agg='${v}']`);
            return !!o && !o.disabled && o.getAttribute('aria-checked') !== 'true'; }""", value)
        if not ok:
            page.keyboard.press("Escape")
            page.locator(menu).wait_for(state="hidden")
            return False
        page.click(f"{menu} [data-agg='{value}']")
    return act


def _method(sel, value):
    """Choose a method in the menu of a converted select (H2: Scale, binning Method, Count Plot values): False when it cannot be chosen."""
    menu = "[data-popover='aggregation']"

    def act(page):
        if not _usable(page, sel):
            return False
        page.click(sel)
        page.locator(menu).wait_for(state="visible")
        ok = page.evaluate("""(v) => { const o = document.querySelector(`[data-popover='aggregation'] [data-agg='${v}']`);
            return !!o && !o.disabled && o.getAttribute('aria-checked') !== 'true'; }""", value)
        if not ok:
            page.keyboard.press("Escape")
            page.locator(menu).wait_for(state="hidden")
            return False
        page.click(f"{menu} [data-agg='{value}']")
    return act


def _click(sel):
    def act(page):
        if not _usable(page, sel):
            return False
        page.click(sel)
    return act


def _fill(sel, value):
    def act(page):
        if not _usable(page, sel):
            return False
        page.fill(sel, str(value))
        page.press(sel, "Tab")
    return act


def _subset(n):
    """The subset dialog: show `n` cells, or every cell (None)."""
    def act(page):
        page.click("#subset-button")
        page.wait_for_selector("#subset-modal", state="visible")
        if n is None:
            if not page.is_checked("#subset-enabled"):
                page.click("#subset-modal .btn-close, #subset-modal [data-bs-dismiss='modal']")
                page.wait_for_selector("#subset-modal", state="hidden")
                return False
            page.set_checked("#subset-enabled", False)
        else:
            page.set_checked("#subset-enabled", True)
            if page.is_checked("#subset-n-all"):
                page.set_checked("#subset-n-all", False)
            page.fill("#subset-n", str(n))
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
        page.click("#subset-apply")
        page.wait_for_selector("#subset-modal", state="hidden")
    return act


def _slider(pid, prefix, fraction):
    """Drag a range slider of the plot's colour bar: input events along the way, then a change, as a pointer does."""
    sel = f"#{prefix}-{pid}"

    def act(page):
        if not _usable(page, sel):
            return False
        page.evaluate("""async ([s, f]) => { const e = document.querySelector(s); const lo = +e.min, hi = +e.max, from = +e.value;
            for (let k = 1; k <= 6; k++) { e.value = String(from + (lo + (hi - lo) * f - from) * k / 6);
              e.dispatchEvent(new Event('input', { bubbles: true })); await new Promise((r) => requestAnimationFrame(r)); }
            e.dispatchEvent(new Event('change', { bubbles: true })); }""", [sel, fraction])
    return act


def _table_search(text):
    sel = f'{TILE.format(CT_TABLE)} input[type="search"]'

    def act(page):
        if not _usable(page, sel) or page.input_value(sel) == text:
            return False
        page.fill(sel, text)
    return act



# ================================================================== Count Plot

# (SCORE below the Gene Plot's section is a function: the Count Plot's obs column has its own name)
CT = {"source": {"type": "obs", "key": "cell_type"}}
COND = {"source": {"type": "obs", "key": "condition"}}
COUNT_SCORE = {"source": {"type": "obs", "key": "score"}}
DEPTH = {"source": {"type": "obs", "key": "depth"}}
PSEUDO = {"source": {"type": "obs", "key": "pseudotime"}}
C_TILE = TILE.format(CC)


def _count_config(**extra):
    return {"id": CC, "title": "Count 1", "version": 1, "mode": "bar", "x": CT, "split": COND, **extra}


def _count(browser, served, **extra):
    return Harness(browser, served, CC, "cell-count", {CC: _count_config(**extra)}, [CC])


def _count_mode(mode):
    return _select(f"{C_TILE} .ccnt-mode", mode)


COUNT_MODES = ["bar", "histogram", "hist2d", "density", "density2d", "pie", "heatmap"]
COUNT_VOCABULARY = [
    lambda r: (lambda m: (f"mode {m} (control)", _count_mode(m)))(r.choice(COUNT_MODES)),
    lambda r: (lambda m: (f"mode {m} (control)", _count_mode(m)))(r.choice(COUNT_MODES)),
    lambda r: ("undo (control)", _click(f"{C_TILE} .ccnt-undo")),
    lambda r: (lambda x: (f"x {x['source']['key']}", _update(CC, {"x": x})))(r.choice([CT, COND, COUNT_SCORE, DEPTH])),
    lambda r: (lambda y: (f"y {y['source']['key']}", _update(CC, {"y": y})))(r.choice([COUNT_SCORE, DEPTH, PSEUDO, CT])),
    lambda r: (lambda s: (f"split {s and s['source']['key']}", _update(CC, {"split": s})))(r.choice([None, COND, CT])),
    lambda r: (lambda a: (f"arrangement {a}", _update(CC, {"arrangement": a})))(r.choice(["stack", "dodge", "overlay", "fill"])),
    lambda r: (lambda v: (f"labels {v}", _update(CC, {"labels": v})))(r.choice(["none", "count", "share"])),
    lambda r: (lambda k, v: (f"{k} {v}", _update(CC, {k: v})))(r.choice(["reverse", "horizontal", "log", "ring", "fade", "names"]), r.choice([True, None])),
    # a Venn's own fields (0.8.0): only a Venn reads them, so in the other modes they must change nothing
    lambda r: (lambda v: (f"vennLabels {v}", _update(CC, {"vennLabels": v})))(r.choice(["count", "share", "none", None])),
    lambda r: (lambda v: (f"vennNames {v}", _update(CC, {"vennNames": v})))(r.choice([False, None])),
    lambda r: (lambda v: (f"vennArea {v}", _update(CC, {"vennArea": v})))(r.choice([True, None])),
    lambda r: (lambda v: (f"sort {v}", _update(CC, {"sort": v})))(r.choice(["height", None])),
    lambda r: ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
    # the user's zoom (0.8.2): kept through every redraw, and in the link the edited page makes
    lambda r: ("zoom", _zoom_to_middle(f"{C_TILE} .ccnt-plot")),
    lambda r: ("zoom", _zoom_to_middle(f"{C_TILE} .ccnt-plot")),
    lambda r: (lambda v: (f"adjust {v}", _update(CC, {"adjust": v})))(r.choice([0.5, 1, 2])),
    lambda r: (lambda v: (f"scale {v}", _update(CC, {"scale": v})))(r.choice(["level", "size"])),
    lambda r: (lambda v: (f"layers {v}", _update(CC, {"layers": v})))(
        r.choice([{"image": True}, {"lines": True}, {"fill": True}, {"fill": True, "lines": True}, {"image": True, "points": True},
                  {"lines": True, "points": True}])),
    lambda r: (lambda v: (f"pointSize {v}", _update(CC, {"pointSize": v})))(r.choice([2, 6])),
    # the Plot options text colour (0.8.2): every text of the plot follows it, set or cleared
    lambda r: (lambda v: (f"text colour {v}", _update(CC, {"look": v})))(r.choice([None, {"textColor": "#cc3300"}, {"textColor": "#0033cc"}])),
    lambda r: (lambda v: (f"color {v}", _update(CC, {"color": v})))(
        r.choice([None, {"map": "Reds"}, {"map": "RdBu", "reverse": True}, {"min": 0, "max": 50}, {"palette": "tab10"}, {"slices": "levels"}])),
    # a Plot options field of the schema, generated (0.8.2): two of the walk's random numbers pick the field and its value
    lambda r: (lambda a, b: (f"plot option {a:.3f}/{b:.3f} (generated)", _plot_option(CC, "cell-count", a, b)))(r.random(), r.random()),
]


@pytest.mark.parametrize("seed", range(SEEDS))
def test_count_plot_random_walk(browser, served, seed):
    _walk(_count(browser, served), random.Random(1000 + seed), COUNT_VOCABULARY, STEPS, f"count plot, seed {seed}")


COUNT_RISKY = {
    "subset-in-and-out": [("subset 300", _subset(300)), ("mode pie (control)", _count_mode("pie")), ("subset all", _subset(None))],
    "color-by-off-and-on": [("split none", _update(CC, {"split": None})), ("split condition", _update(CC, {"split": COND})),
                            ("split none", _update(CC, {"split": None}))],
    "density-layers": [("x score", _update(CC, {"x": COUNT_SCORE})), ("y depth", _update(CC, {"y": DEPTH})),
                       ("mode density2d (control)", _count_mode("density2d")),
                       ("layers image", _update(CC, {"layers": {"image": True}})),
                       ("layers lines+points", _update(CC, {"layers": {"lines": True, "points": True}})),
                       ("layers fill", _update(CC, {"layers": {"fill": True}})),
                       ("split none", _update(CC, {"split": None})),
                       ("layers image+lines", _update(CC, {"layers": {"image": True, "lines": True}}))],
    # 3D (WP-11): on, a colour change redrawn in the scene, off; and a 3D height of its own, back through a mode that has no bars
    "3d-toggle-colour-back": [("x score", _update(CC, {"x": COUNT_SCORE})), ("y depth", _update(CC, {"y": DEPTH})),
                              ("mode hist2d (control)", _count_mode("hist2d")), ("split none", _update(CC, {"split": None})),
                              ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")), ("color Reds", _update(CC, {"color": {"map": "Reds"}})),
                              ("height share", _update(CC, {"height": "share:total"})), ("color RdBu", _update(CC, {"color": {"map": "RdBu", "reverse": True}})),
                              ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")), ("color none", _update(CC, {"color": None}))],
    "3d-through-a-mode-without-bars": [("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")), ("mode pie (control)", _count_mode("pie")),
                                       ("mode bar (control)", _count_mode("bar")), ("mode heatmap (control)", _count_mode("heatmap")),
                                       ("undo (control)", _click(f"{C_TILE} .ccnt-undo"))],
    "modes-round-trip": [("mode pie (control)", _count_mode("pie")), ("mode heatmap (control)", _count_mode("heatmap")),
                         ("mode histogram (control)", _count_mode("histogram")), ("mode bar (control)", _count_mode("bar"))],
    # a pie's labels mode and colour mode (0.8.0): names, then the level palette for bins of a number, each undone
    "pie-names-and-colour-modes": [("mode pie (control)", _count_mode("pie")), ("x depth", _update(CC, {"x": DEPTH, "split": None})),
                                   ("labels count", _update(CC, {"labels": "count"})), ("names", _update(CC, {"names": True})),
                                   ("colour levels", _update(CC, {"color": {"slices": "levels"}})), ("labels none", _update(CC, {"labels": None})),
                                   ("undo (control)", _click(f"{C_TILE} .ccnt-undo")), ("undo (control)", _click(f"{C_TILE} .ccnt-undo")),
                                   ("colour continuous", _update(CC, {"color": None})), ("x cell_type", _update(CC, {"x": CT}))],
    # the zoom stays through the redraws a setting causes, a mode there and back, and Undo (0.8.2)
    "zoom-then-settings-and-undo": [("zoom", _zoom_to_middle(f"{C_TILE} .ccnt-plot")), ("arrangement dodge", _update(CC, {"arrangement": "dodge"})),
                                    ("labels count", _update(CC, {"labels": "count"})), ("mode histogram (control)", _count_mode("histogram")),
                                    ("mode bar (control)", _count_mode("bar")), ("undo (control)", _click(f"{C_TILE} .ccnt-undo")),
                                    ("subset 300", _subset(300)), ("subset all", _subset(None))],
    "zoom-then-other-categories": [("zoom", _zoom_to_middle(f"{C_TILE} .ccnt-plot")), ("x condition", _update(CC, {"x": COND})),
                                   ("x cell_type", _update(CC, {"x": CT}))],
    "zoom-hist2d-and-density2d": [("x score", _update(CC, {"x": COUNT_SCORE})), ("y depth", _update(CC, {"y": DEPTH})),
                                  ("mode hist2d (control)", _count_mode("hist2d")), ("zoom", _zoom_to_middle(f"{C_TILE} .ccnt-plot")),
                                  ("split none", _update(CC, {"split": None})), ("mode density2d (control)", _count_mode("density2d")),
                                  ("zoom", _zoom_to_middle(f"{C_TILE} .ccnt-plot")), ("layers image", _update(CC, {"layers": {"image": True}}))],
    "mode-and-undo": [("x score", _update(CC, {"x": COUNT_SCORE})), ("y depth", _update(CC, {"y": DEPTH})),
                      ("mode hist2d (control)", _count_mode("hist2d")), ("mode density (control)", _count_mode("density")),
                      ("undo (control)", _click(f"{C_TILE} .ccnt-undo")), ("undo (control)", _click(f"{C_TILE} .ccnt-undo"))],
    # Plot options set in 3D, where the Axes block did not reach the scene, then 2D, then 3D again (0.8.2)
    "look-in-3d-and-back": [("mode heatmap (control)", _count_mode("heatmap")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
                            ("grid lines off, axis lines on, font size 16", _look(CC, {"grid": False, "axisLines": True, "fontSize": 16})),
                            ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn"))],
    # the labels' options and the camera, in 3D, through the page and Undo (0.8.2)
    "3d-labels-and-camera": [("mode heatmap (control)", _count_mode("heatmap")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
                             ("label rotation X vertical", _update(CC, {"labels3d": {"rotation": "xvertical"}})),
                             ("turn the scene", _turn_scene(f"{C_TILE} .ccnt-plot", {"x": 0.3, "y": -2, "z": 0.5})),
                             ("label padding 20", _update(CC, {"labels3d": {"rotation": "xvertical", "padding": 20}})),
                             ("undo (control)", _click(f"{C_TILE} .ccnt-undo")),
                             ("turn the scene", _turn_scene(f"{C_TILE} .ccnt-plot", {"x": 1.6, "y": 1.6, "z": 1.1}))],
    # the 3D section's fields, then Undo (0.8.2); Undo is as many steps as were made through the page
    "3d-section-fields": [("mode heatmap (control)", _count_mode("heatmap")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
                          ("footprint 0.6", _update(CC, {"view3d": {"footprint": 0.6}})), ("lighting off", _update(CC, {"view3d": {"footprint": 0.6, "lighting": False}})),
                          ("box off", _update(CC, {"view3d": {"footprint": 0.6, "lighting": False, "box": False}})),
                          ("height title", _update(CC, {"view3d": {"footprint": 0.6, "lighting": False, "box": False, "zTitle": "Cells"}})),
                          ("undo (control)", _click(f"{C_TILE} .ccnt-undo")), ("undo (control)", _click(f"{C_TILE} .ccnt-undo"))],
    "tick-labels-off-then-turn": [("mode heatmap (control)", _count_mode("heatmap")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
                                  ("tick labels off", _look(CC, {"tickLabels": False})),
                                  ("turn the scene", _turn_scene(f"{C_TILE} .ccnt-plot", {"x": 0.3, "y": -2, "z": 0.5})),
                                  ("tick labels on", _look(CC, {"tickLabels": None}))],
    "preset-in-3d": [("mode heatmap (control)", _count_mode("heatmap")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
                     ("preset Publication", _preset(CC, "cell-count", "publication")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn")),
                     ("preset Bare", _preset(CC, "cell-count", "bare")), ("3D (control)", _click(f"{C_TILE} .ccnt-3d-btn"))],
}


@pytest.mark.parametrize("name", sorted(COUNT_RISKY))
def test_count_plot_risky_sequence(browser, served, name):
    _run(_count(browser, served), COUNT_RISKY[name], f"count plot, {name}")


# a Venn's labels, names and Area reflects counts (0.8.0), each through its control and undone, against the fresh link of the
# final config; the sets are the fixture's own columns
VENN_SETS = [{"source": CT["source"], "member": {"levels": ["c:B cell"]}},
             {"source": PSEUDO["source"], "member": {"op": ">", "value": 0.5}},
             {"source": COUNT_SCORE["source"], "member": {"op": ">", "value": 0}}]
VENN_CONTROLS = [("labels count", _select(f"{C_TILE} .ccnt-labels", "count")), ("area on", _click(f"{C_TILE} .ccnt-venn-area")),
                 ("labels share", _select(f"{C_TILE} .ccnt-labels", "share")), ("names off", _click(f"{C_TILE} .ccnt-names")),
                 ("undo (control)", _click(f"{C_TILE} .ccnt-undo")), ("labels none", _select(f"{C_TILE} .ccnt-labels", "none")),
                 ("area off", _click(f"{C_TILE} .ccnt-venn-area")), ("undo (control)", _click(f"{C_TILE} .ccnt-undo")),
                 ("mode upset (control)", _count_mode("upset")), ("mode venn (control)", _count_mode("venn")),
                 ("labels both", _select(f"{C_TILE} .ccnt-labels", "both")), ("area on", _click(f"{C_TILE} .ccnt-venn-area"))]


def test_count_plot_venn_controls(browser, served):
    _run(_count(browser, served, mode="venn", sets=VENN_SETS), VENN_CONTROLS, "count plot, venn controls")


# the views follow the X axis type (0.8.0): a link stored as a Histogram of categories opens as a Bar; edited from there,
# through a number (a Histogram), its arrangements and back, it draws what the fresh link of its final config draws
COUNT_VIEWS = [("arrangement overlay", _update(CC, {"arrangement": "overlay"})), ("x score", _update(CC, {"x": COUNT_SCORE})),
               ("mode histogram (control)", _count_mode("histogram")), ("arrangement dodge", _update(CC, {"arrangement": "dodge"})),
               ("arrangement fill", _update(CC, {"arrangement": "fill"})), ("undo (control)", _click(f"{C_TILE} .ccnt-undo")),
               ("x cell_type", _update(CC, {"x": CT}))]


def test_count_plot_histogram_link_of_categories_and_the_views(browser, served):
    _run(_count(browser, served, mode="histogram", arrangement="dodge"), COUNT_VIEWS, "count plot, views by X")


# ================================================================== Cell-Gene Plot

G_TILE = TILE.format(CG)


def _gene_config(**extra):
    return {"id": CG, "title": "Cell-Gene 1", "version": 1, "mode": "dots", "cellAxis": {"type": "obs", "key": "cell_type"},
            "sections": [{"source": S1, "rows": "genes"}], "color": {"stat": "mean", "layer": "logged"},
            "size": {"stat": "fraction_of_cells", "layer": "logged"}, **extra}


def _cell_gene(browser, served, **extra):
    configs = {CG: _gene_config(**extra), S1: {"id": S1, "title": "Markers A", "genes": GENES[0:5]},
               S2: {"id": S2, "title": "Markers B", "genes": GENES[10:13]}}
    return Harness(browser, served, CG, "cell-gene", configs, [CG, S1, S2])


def _cg_mode(mode):
    return _select(f"{G_TILE} select.cgene-mode", mode)


def _cg_remove(index):
    def act(page):
        sec = page.locator(f"{G_TILE} .cgene-section")
        if sec.count() <= index:
            return False
        sec.nth(index).locator(".az-card__more").click()
        page.locator("[data-popover='card-menu'] .az-card__op[data-op='remove']").click()
    return act


def _cg_add_section(rows):
    return _update(CG, {"sections": [{"source": S1, "rows": "genes"}, {"source": S2, "rows": rows}]})


CELL_GENE_VOCABULARY = [
    lambda r: (lambda m: (f"mode {m} (control)", _cg_mode(m)))(r.choice(["dots", "heatmap"])),
    lambda r: (lambda m: (f"mode {m} (control)", _cg_mode(m)))(r.choice(["dots", "heatmap"])),
    lambda r: (lambda s: (f"scale {s} (control)", _method(f"{G_TILE} .cgene-scale", s)))(r.choice(["none", "var", "group", "z_groups", "z_pooled"])),
    lambda r: (lambda s: (f"color {s} (control)", _cg_stat("color", s)))(r.choice(["mean", "fraction_of_cells", "sum", "sd"])),
    lambda r: ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")),
    # the user's zoom (0.8.2): kept through every redraw, and in the link the edited page makes
    lambda r: ("zoom", _zoom_to_middle(f"{G_TILE} .cgene-plot")),
    lambda r: ("zoom", _zoom_to_middle(f"{G_TILE} .cgene-plot")),
    lambda r: ("undo (control)", _click(f"{G_TILE} .cgene-undo")),
    lambda r: ("remove section 2 (control)", _cg_remove(1)),
    lambda r: (lambda rows: (f"add section ({rows})", _cg_add_section(rows)))(r.choice(["genes", "set"])),
    lambda r: (lambda v: (f"swap {v}", _update(CG, {"swap": v})))(r.choice([True, None])),
    lambda r: (lambda v: (f"cellAxis {v}", _update(CG, {"cellAxis": {"type": "obs", "key": v}})))(r.choice(["cell_type", "condition"])),
    lambda r: (lambda v: (f"colorScale {v}", _update(CG, {"colorScale": v})))(r.choice([None, "Viridis", "RdBu"])),
    lambda r: (lambda v: (f"reverse {v}", _update(CG, {"reverse": v})))(r.choice([True, None])),
    lambda r: (lambda v: (f"limits {v}", _update(CG, {"limits": v})))(r.choice([None, [0, 1], [None, 2]])),
    lambda r: (lambda v: (f"printValues {v}", _update(CG, {"printValues": v})))(r.choice([True, None])),
    lambda r: (lambda v: (f"dotSmallest {v}", _update(CG, {"dotSmallest": v})))(r.choice([None, 8])),
    lambda r: (lambda v: (f"gap {v}", _update(CG, {"gap": v})))(r.choice([None, 0, 3])),
    lambda r: (lambda v: (f"text colour {v}", _update(CG, {"look": v})))(r.choice([None, {"textColor": "#cc3300"}, {"textColor": "#0033cc"}])),
    lambda r: (lambda v: (f"totals {v}", _update(CG, {"totals": v})))(r.choice([True, None])),
    lambda r: (lambda v: (f"legend {v}", _update(CG, {"legend": v})))(r.choice([None, {"colorBar": False}, {"sizeLegend": False, "strips": False}])),
    lambda r: (lambda v: (f"cluster {v}", _update(CG, {"cluster": v})))(r.choice([None, {"genes": "sections"}, {"groups": "all"}, {"genes": "sections", "groups": "all"}])),
    # a Plot options field of the schema, generated (0.8.2): two of the walk's random numbers pick the field and its value
    lambda r: (lambda a, b: (f"plot option {a:.3f}/{b:.3f} (generated)", _plot_option(CG, "cell-gene", a, b)))(r.random(), r.random()),
]


@pytest.mark.parametrize("seed", range(SEEDS))
def test_cell_gene_plot_random_walk(browser, served, seed):
    _walk(_cell_gene(browser, served), random.Random(2000 + seed), CELL_GENE_VOCABULARY, STEPS, f"cell-gene plot, seed {seed}")


CELL_GENE_RISKY = {
    "subset-in-and-out": [("subset 300", _subset(300)), ("mode heatmap (control)", _cg_mode("heatmap")), ("subset all", _subset(None))],
    "dots-heatmap-dots": [("mode heatmap (control)", _cg_mode("heatmap")), ("mode dots (control)", _cg_mode("dots")),
                          ("mode heatmap (control)", _cg_mode("heatmap")), ("mode dots (control)", _cg_mode("dots"))],
    # the zoom stays through the redraws a setting causes and Undo; other groups or genes draw fitted (0.8.2)
    "zoom-then-settings-and-undo": [("zoom", _zoom_to_middle(f"{G_TILE} .cgene-plot")), ("mode heatmap (control)", _cg_mode("heatmap")),
                                    ("scale var (control)", _method(f"{G_TILE} .cgene-scale", "var")), ("color sum (control)", _cg_stat("color", "sum")),
                                    ("undo (control)", _click(f"{G_TILE} .cgene-undo")), ("mode dots (control)", _cg_mode("dots")),
                                    ("gap 3", _update(CG, {"gap": 3})), ("totals", _update(CG, {"totals": True}))],
    "zoom-then-other-groups-and-genes": [("zoom", _zoom_to_middle(f"{G_TILE} .cgene-plot")), ("groups condition (control)", _select(f"{G_TILE} .cgene-axis-key", "condition")),
                                         ("groups cell_type (control)", _select(f"{G_TILE} .cgene-axis-key", "cell_type")),
                                         ("add section (genes)", _cg_add_section("genes")), ("swap", _update(CG, {"swap": True}))],
    "remove-section-and-undo": [("add section (set)", _cg_add_section("set")), ("remove section 2 (control)", _cg_remove(1)),
                                ("undo (control)", _click(f"{G_TILE} .cgene-undo"))],
    "3d-on-and-off": [("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")), ("mode heatmap (control)", _cg_mode("heatmap")),
                      ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")), ("mode dots (control)", _cg_mode("dots"))],
    # the plot kept drawing the old column's groups (its own 'axis:' source was never told): fixed in cell-gene.js
    "groups-column-change-and-undo": [("groups condition (control)", _select(f"{G_TILE} .cgene-axis-key", "condition")),
                                      ("undo (control)", _click(f"{G_TILE} .cgene-undo")),
                                      ("groups condition, as Back or Forward", _update(CG, {"cellAxis": {"type": "obs", "key": "condition"}}))],
    "clustered-heatmap-back-to-dots": [("cluster genes and groups", _update(CG, {"cluster": {"genes": "sections", "groups": "all"}})),
                                       ("mode heatmap (control)", _cg_mode("heatmap")), ("cluster none", _update(CG, {"cluster": None})),
                                       ("mode dots (control)", _cg_mode("dots"))],
    # Plot options set in 3D, where the Axes block did not reach the scene, then 2D, then 3D again (0.8.2). The panel's grid
    # is off by default, so the step turns it on
    "look-in-3d-and-back": [("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")),
                            ("grid lines on, axis lines on, font size 16", _look(CG, {"grid": True, "axisLines": True, "fontSize": 16})),
                            ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")), ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn"))],
    "3d-labels-and-camera": [("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")),
                             ("label rotation X vertical", _update(CG, {"labels3d": {"rotation": "xvertical"}})),
                             ("turn the scene", _turn_scene(f"{G_TILE} .cgene-plot", {"x": 0.3, "y": -2, "z": 0.5})),
                             ("label padding 20", _update(CG, {"labels3d": {"rotation": "xvertical", "padding": 20}})),
                             ("undo (control)", _click(f"{G_TILE} .cgene-undo")),
                             ("turn the scene", _turn_scene(f"{G_TILE} .cgene-plot", {"x": 1.6, "y": 1.6, "z": 1.1}))],
    "3d-section-fields": [("mode heatmap (control)", _cg_mode("heatmap")), ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")),
                          ("footprint 0.6", _update(CG, {"view3d": {"footprint": 0.6}})), ("lighting off", _update(CG, {"view3d": {"footprint": 0.6, "lighting": False}})),
                          ("box off", _update(CG, {"view3d": {"footprint": 0.6, "lighting": False, "box": False}})),
                          ("height title", _update(CG, {"view3d": {"footprint": 0.6, "lighting": False, "box": False, "zTitle": "Mean"}})),
                          ("undo (control)", _click(f"{G_TILE} .cgene-undo")), ("undo (control)", _click(f"{G_TILE} .cgene-undo"))],
    "tick-labels-off-then-turn": [("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")), ("tick labels off", _look(CG, {"tickLabels": False})),
                                  ("turn the scene", _turn_scene(f"{G_TILE} .cgene-plot", {"x": 0.3, "y": -2, "z": 0.5})),
                                  ("tick labels on", _look(CG, {"tickLabels": None}))],
    "preset-in-3d": [("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")), ("preset Publication", _preset(CG, "cell-gene", "publication")),
                     ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn")), ("preset Bare", _preset(CG, "cell-gene", "bare")),
                     ("3D (control)", _click(f"{G_TILE} .cgene-3d-btn"))],
}


@pytest.mark.parametrize("name", sorted(CELL_GENE_RISKY))
def test_cell_gene_plot_risky_sequence(browser, served, name):
    _run(_cell_gene(browser, served), CELL_GENE_RISKY[name], f"cell-gene plot, {name}")


# ------------------------------------------------------------------ a transaction (A5 V2)

def _transaction(pid, previews, end="commit"):
    """A drag of a Values slider as the panel sees it: a transaction, a preview of each patch (the config as it is, with the patch laid
    over it), then its end: `commit` (one undo step) or `cancel` (the config as it was)."""
    def act(page):
        page.evaluate("""([id, previews, end]) => { const p = window.PanelManager.getPanel(id); const tx = p.transaction('drift');
            for (const patch of previews) {
                const c = JSON.parse(JSON.stringify(p.getConfig()));
                for (const [k, v] of Object.entries(patch)) { if (v === null) delete c[k]; else c[k] = v; }
                tx.preview(c);
            }
            if (end === 'commit') tx.commit(); else tx.cancel(); }""", [pid, previews, end])
    return act


def test_count_plot_transactions_draw_what_a_fresh_load_of_their_final_config_draws(browser, served):
    """Case 16, Count Plot: a drag that ends in a commit, one that is cancelled, one that ends where it began."""
    h = _count(browser, served, mode="hist2d", x=DEPTH, y=COUNT_SCORE, split=None)
    _run(h, [("drag max, committed", _transaction(CC, [{"color": {"min": 0, "max": 40}}, {"color": {"min": 0, "max": 25}}, {"color": {"min": 0, "max": 12}}])),
             ("drag min, cancelled", _transaction(CC, [{"color": {"min": 5, "max": 12}}, {"color": {"min": 8, "max": 12}}], "cancel")),
             ("drag max and back", _transaction(CC, [{"color": {"min": 0, "max": 30}}, {"color": {"min": 0, "max": 12}}])),
             ("undo (control)", _click(f"{C_TILE} .ccnt-undo"))], "count plot, transactions")


def test_cell_gene_plot_transactions_draw_what_a_fresh_load_of_their_final_config_draws(browser, served):
    """Case 16, Cell-Gene Plot: the color range, the dot sizes and a cancelled drag."""
    h = _cell_gene(browser, served)
    _run(h, [("drag color max, committed", _transaction(CG, [{"limits": [None, 0.9]}, {"limits": [None, 0.5]}])),
             ("drag size max, committed", _transaction(CG, [{"dotMax": 0.9}, {"dotMax": 0.6}])),
             ("drag color min, cancelled", _transaction(CG, [{"limits": [0.1, 0.5]}], "cancel")),
             ("drag size min, committed", _transaction(CG, [{"dotMin": 0.1}]))], "cell-gene plot, transactions")


# ================================================================== Cell Plot and Gene Plot (plot-utilities)

def _axis(pid, axis, field):
    """Choose a field in the axis's type, key and column selects, as a user does; False when one is not offered."""
    base = f'{TILE.format(pid)} '

    def act(page):
        t = base + f'.axis-type-select[data-axis="{axis}"]'
        if not _usable(page, t):
            return False
        if field["type"] == "gene-score":
            # a signature is picked in the item picker of a layer, its method in the aggregation button's menu
            from annzarro.tests.browser import axis_sets
            tile = TILE.format(pid)
            if page.evaluate("([b, a]) => { const x = document.querySelector(b + `button.axis-agg-btn[data-axis=\"${a}\"]`); return !!x; }", [base, axis]) \
                    and axis_sets.aggregation_of(page, tile, axis) == field.get("column"):
                return False
            if not page.evaluate("([s]) => !!document.querySelector(s) && !document.querySelector(s).disabled", [axis_sets.sel(tile, axis, "type")]):
                return False
            axis_sets.pick_set(page, tile, axis, field["key"])
            if field.get("column") and axis_sets.aggregation_of(page, tile, axis) != field["column"]:
                axis_sets.choose_aggregation(page, tile, axis, field["column"])
            return None
        cur = page.evaluate("""([b, a]) => ['type', 'key', 'column'].map((k) => {
            const e = document.querySelector(b + `.axis-${k}-select[data-axis="${a}"]`); return e ? e.value : ''; })""", [base, axis])
        if cur == [field["type"], field.get("key", ""), field.get("column", "")]:
            return False
        offered = page.evaluate("([s, v]) => [...document.querySelector(s).options].some((o) => o.value === v && !o.disabled)", [t, field["type"]])
        if not offered:
            return False
        if cur[0] != field["type"]:
            page.select_option(t, field["type"])
        if field["type"] == "none":
            return None
        key = base + f'.axis-key-select[data-axis="{axis}"]'
        page.wait_for_function("([s, v]) => [...document.querySelector(s).options].some((o) => o.value === v)", arg=[key, field["key"]])
        if page.input_value(key) != field["key"]:
            page.select_option(key, field["key"])
        if field.get("column"):
            col = base + f'.axis-column-select[data-axis="{axis}"]'
            page.wait_for_function("([s, v]) => [...document.querySelector(s).options].some((o) => o.value === v)", arg=[col, field["column"]])
            if page.input_value(col) != field["column"]:
                page.select_option(col, field["column"])
    return act


def _aggregation(pid, axis, value):
    """Another aggregation of the set an axis reads, from the button's menu; False when the axis reads no set (or has it)."""
    def act(page):
        from annzarro.tests.browser import axis_sets
        tile = TILE.format(pid)
        if not page.evaluate("(s) => { const b = document.querySelector(s); return !!b && b.offsetParent !== null; }", axis_sets.button(tile, axis)):
            return False
        rows = {r["v"]: r for r in axis_sets.aggregations(page, tile, axis)}
        if value not in rows or rows[value]["off"] or rows[value]["on"]:
            return False
        axis_sets.choose_aggregation(page, tile, axis, value)
    return act


def _aggregate_layer(pid, axis, layer):
    """The layer a set is read on, in the row's own layer list; False when the axis reads no set."""
    def act(page):
        from annzarro.tests.browser import axis_sets
        tile = TILE.format(pid)
        if not page.evaluate("(s) => { const b = document.querySelector(s); return !!b && b.offsetParent !== null; }", axis_sets.button(tile, axis)):
            return False
        return _select(axis_sets.sel(tile, axis, "key"), layer)(page)
    return act


def _menu_control(pid, prefix, how, value=None):
    """A control of the plot's toolbar or of its Plot options menu (opened, every group unfolded, when needed)."""
    sel = f"#{prefix}-{pid}"
    # the color map and the palette are chosen in their menus (ui/map-picker.js, ui/palette-picker.js); the select is the hidden value holder
    picker = f"#{prefix}-button-{pid}" if prefix in ("color-scale", "category-palette") and how == "select" else None

    def act(page):
        if picker:
            if not _usable(page, picker):
                return False
            ok = page.evaluate("""([s, v]) => { const e = document.querySelector(s);
                return [...e.options].some((o) => o.value === v && !o.disabled) && e.value !== v; }""", [sel, value])
            if not ok:
                return False
            if page.query_selector(".az-popover"):
                page.keyboard.press("Escape")            # a user closes Plot options before reaching for the strip
                page.wait_for_selector(".az-popover", state="detached")
            if prefix == "color-scale":
                pick_map(page, pid, value)
            else:
                pick_palette(page, pid, value)
            return None
        if not page.query_selector(sel) or not _usable(page, sel):
            if page.query_selector(f"#aesthetics-menu-btn-{pid}") and not page.query_selector(f"details[data-panel='{pid}']"):
                page.click(f"#aesthetics-menu-btn-{pid}")
                page.wait_for_selector(f"details[data-panel='{pid}']", state="visible")
            for d in page.query_selector_all(f"details[data-panel='{pid}']"):
                if not d.evaluate("e => e.open"):
                    d.query_selector("summary").click()
        if not page.query_selector(sel) or not _usable(page, sel):
            return False
        if how == "toggle":
            if page.evaluate("(s) => document.querySelector(s).type === 'checkbox'", sel):
                page.set_checked(sel, not page.is_checked(sel))
            else:
                page.click(sel)
        elif how == "select":
            ok = page.evaluate("""([s, v]) => { const e = document.querySelector(s);
                return [...e.options].some((o) => o.value === v && !o.disabled) && e.value !== v; }""", [sel, value])
            if not ok:
                return False
            page.select_option(sel, value)
        elif how == "fill":
            if page.input_value(sel) == str(value):
                return False
            page.fill(sel, str(value))
            page.press(sel, "Tab")
    return act


def _plot_options_vocabulary(pid):
    """The options the Cell and Gene Plots share: colour map, range, points, axes, legend, grid."""
    return [
        lambda r: (lambda v: (f"colour map {v}", _menu_control(pid, "color-scale", "select", v)))(r.choice(["Viridis", "Reds", "RdBu", "Portland"])),
        lambda r: ("reverse colour map", _menu_control(pid, "reverse-colormap", "toggle")),
        lambda r: ("log colour", _menu_control(pid, "log-color", "toggle")),
        lambda r: ("lock colour range", _menu_control(pid, "lock-range", "toggle")),
        lambda r: (lambda v: (f"colour min {v}", _menu_control(pid, "color-min", "fill", v)))(r.choice(["0", "0.5", ""])),
        lambda r: (lambda v: (f"colour max {v}", _menu_control(pid, "color-max", "fill", v)))(r.choice(["1", "3", ""])),
        lambda r: (lambda v: (f"palette {v}", _menu_control(pid, "category-palette", "select", v)))(r.choice(["uns", "tab10", "Set1", "Dark2"])),
        lambda r: ("hide NaN", _menu_control(pid, "hide-nan", "toggle")),
        lambda r: ("sort by colour", _menu_control(pid, "sort-by-color", "toggle")),
        lambda r: (lambda v: (f"point size {v}", _menu_control(pid, "point-size-input", "fill", v)))(r.choice([3, 8])),
        lambda r: (lambda v: (f"point opacity {v}", _menu_control(pid, "point-opacity-input", "fill", v)))(r.choice([0.4, 1])),
        lambda r: ("flip x", _menu_control(pid, "flip-x", "toggle")),
        lambda r: ("flip y", _menu_control(pid, "flip-y", "toggle")),
        lambda r: ("equal aspect", _menu_control(pid, "equal-aspect", "toggle")),
        lambda r: ("grid", _menu_control(pid, "grid-toggle", "toggle")),
        lambda r: ("legend", _menu_control(pid, "show-legend", "toggle")),
        lambda r: (lambda v: (f"legend position {v}", _menu_control(pid, "legend-position", "select", v)))(r.choice(["right", "bottom", "top-left"])),
        lambda r: ("highlight focused", _menu_control(pid, "highlight-focused-cell", "toggle")),
        lambda r: ("3D (toolbar)", _menu_control(pid, "z-axis-toggle", "toggle")),
    ]


UMAP = lambda c: {"type": "obsm", "key": "X_umap", "column": str(c)}  # noqa: E731
WIDE = lambda c: {"type": "obsm", "key": "X_wide", "column": str(c)}  # noqa: E731
OBS = lambda k: {"type": "obs", "key": k, "column": ""}  # noqa: E731
NONE = {"type": "none", "key": "", "column": ""}


def _cell_plot_config(**extra):
    return {"id": CP, "title": "Cell Plot 1", "x": UMAP(0), "y": UMAP(1), "z": None, "color": OBS("cell_type"), **extra}


def _cell_plot(browser, served, **extra):
    """A Cell Plot beside what its sources need: a Cell Table searched for "B cell" (Table filter) and a Gene Signature
    (Gene score); a focused gene (layer) and cell (obsp)."""
    configs = {CP: _cell_plot_config(**extra),
               CT_TABLE: {"id": CT_TABLE, "title": "Cells", "columns": [OBS("cell_type")], "searchText": "B cell"},
               SIG: {"id": SIG, "title": "Markers", "genes": GENES[0:6]}}
    return Harness(browser, served, CP, "plot", configs, [CP, CT_TABLE, SIG], constants={"focusedGene": GENES[3], "focusedCell": CELLS[2]})


SCORE = lambda method: {"type": "gene-score", "key": SIG, "column": method}  # noqa: E731
OBSP = {"type": "obsp", "key": "connectivities", "column": ""}
METHODS = ["zscore_mean", "mean", "sum", "fraction_of_genes"]


CELL_PLOT_VOCABULARY = [
    lambda r: (lambda f: (f"colour {f['type']} {f['key']}", _axis(CP, "color", f)))(
        r.choice([NONE, OBS("cell_type"), OBS("score"), OBS("condition"), OBS("pseudotime"), {"type": "layer", "key": "logged", "column": ""}])),
    lambda r: (lambda f: (f"colour {f['type']} {f['key']}", _axis(CP, "color", f)))(r.choice([NONE, OBS("cell_type"), OBS("score")])),
    lambda r: (lambda f: (f"x {f['type']} {f['key']} {f['column']}", _axis(CP, "x", f)))(r.choice([UMAP(0), UMAP(1), WIDE(2), OBS("score")])),
    lambda r: (lambda f: (f"y {f['type']} {f['key']} {f['column']}", _axis(CP, "y", f)))(r.choice([UMAP(1), UMAP(0), WIDE(3), OBS("depth")])),
    lambda r: (lambda g: (f"focus gene {g}", _focus_gene(g)))(r.choice(GENES[:8])),
    lambda r: (lambda c: (f"focus cell {c}", _focus_cell(c)))(r.choice(CELLS)),
    # the paths of the second round: table filter, subset, obsp, gene score (method and layer), colour sliders
    lambda r: (lambda v: (f"table filter {v}", _menu_control(CP, "table-filter", "select", v)))(r.choice([CT_TABLE, "none"])),
    lambda r: ("remove cells not in the table", _menu_control(CP, "remove-non-table-entries", "toggle")),
    lambda r: (lambda t: (f"table search {t!r}", _table_search(t)))(r.choice(["B cell", "T cell", "cell", ""])),
    lambda r: (lambda n: (f"subset {n}", _subset(n)))(r.choice([300, 600, None])),
    lambda r: ("colour obsp connectivities", _axis(CP, "color", OBSP)),
    lambda r: (lambda m: (f"colour gene score {m}", _axis(CP, "color", SCORE(m))))(r.choice(METHODS)),
    lambda r: (lambda v: (f"score layer {v}", _aggregate_layer(CP, "color", v)))(r.choice(["X", "logged", "counts"])),
    lambda r: (lambda f: (f"drag colour min to {f}", _slider(CP, "color-min-slider", f)))(r.choice([0.1, 0.3])),
    lambda r: (lambda f: (f"drag colour max to {f}", _slider(CP, "color-max-slider", f)))(r.choice([0.6, 0.9])),
] + _plot_options_vocabulary(CP)


@pytest.mark.parametrize("seed", range(SEEDS))
def test_cell_plot_random_walk(browser, served, seed):
    _walk(_cell_plot(browser, served), random.Random(3000 + seed), CELL_PLOT_VOCABULARY, STEPS, f"cell plot, seed {seed}")


CELL_PLOT_RISKY = {
    "colour-by-off-and-on": [("colour none", _axis(CP, "color", NONE)), ("colour obs score", _axis(CP, "color", OBS("score"))),
                             ("colour none", _axis(CP, "color", NONE)), ("colour obs cell_type", _axis(CP, "color", OBS("cell_type")))],
    # Equal aspect in the scene (0.8.2): the data's proportions, switched in place, then 3D off and on with it set
    "equal-aspect-in-3d": [("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle")), ("equal aspect", _menu_control(CP, "equal-aspect", "toggle")),
                           ("equal aspect", _menu_control(CP, "equal-aspect", "toggle")), ("equal aspect", _menu_control(CP, "equal-aspect", "toggle")),
                           ("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle")), ("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle"))],
    "3d-on-and-off": [("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle")), ("colour obs score", _axis(CP, "color", OBS("score"))),
                      ("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle"))],
    "categorical-to-numeric-and-back": [("colour obs score", _axis(CP, "color", OBS("score"))), ("colour map RdBu", _menu_control(CP, "color-scale", "select", "RdBu")),
                                        ("colour obs cell_type", _axis(CP, "color", OBS("cell_type")))],
    "axis-swap": [("x obsm X_umap 1", _axis(CP, "x", UMAP(1))), ("y obsm X_umap 0", _axis(CP, "y", UMAP(0)))],
    "table-filter-then-search": [("table filter", _menu_control(CP, "table-filter", "select", CT_TABLE)),
                                 ("remove cells not in the table", _menu_control(CP, "remove-non-table-entries", "toggle")),
                                 ("table search 'T cell'", _table_search("T cell")), ("colour obs score", _axis(CP, "color", OBS("score"))),
                                 ("table filter none", _menu_control(CP, "table-filter", "select", "none"))],
    "subset-in-and-out": [("subset 300", _subset(300)), ("colour obs score", _axis(CP, "color", OBS("score"))),
                          ("subset 600", _subset(600)), ("subset all", _subset(None))],
    "subset-leaves-large-mode": [("subset 8", _subset(8)), ("colour obs score", _axis(CP, "color", OBS("score"))),
                                 ("point size 7", _menu_control(CP, "point-size-input", "fill", 7)), ("subset all", _subset(None))],
    "obsp-follows-focus": [("colour obsp connectivities", _axis(CP, "color", OBSP)), ("focus cell", _focus_cell(CELLS[6])),
                           ("focus cell", _focus_cell(CELLS[9]))],
    "gene-score-method-and-layer": [("colour gene score z-score mean", _axis(CP, "color", SCORE("zscore_mean"))),
                                    ("method mean", _aggregation(CP, "color", "mean")),
                                    ("layer logged", _aggregate_layer(CP, "color", "logged")),
                                    ("method detected", _aggregation(CP, "color", "fraction_of_genes"))],
    "colour-slider-drag": [("colour obs score", _axis(CP, "color", OBS("score"))), ("drag colour min", _slider(CP, "color-min-slider", 0.3)),
                           ("drag colour max", _slider(CP, "color-max-slider", 0.7)), ("colour obs depth", _axis(CP, "color", OBS("depth"))),
                           ("drag colour min", _slider(CP, "color-min-slider", 0.1))],
    "point-style-then-colour": [("point size 9", _menu_control(CP, "point-size-input", "fill", 9)),
                                ("point opacity 0.3", _menu_control(CP, "point-opacity-input", "fill", 0.3)),
                                ("colour obs score", _axis(CP, "color", OBS("score")))],
    # Undo (WP-5b, plot-undo.js): each step re-applies the config before it the way Back and Forward do
    "edits-then-undo": [("colour obs score", _axis(CP, "color", OBS("score"))), ("point size 9", _menu_control(CP, "point-size-input", "fill", 9)),
                        ("grid", _menu_control(CP, "grid-toggle", "toggle")), ("undo (toolbar)", _click(f"#plot-undo-{CP}")),
                        ("undo (toolbar)", _click(f"#plot-undo-{CP}")), ("equal aspect", _menu_control(CP, "equal-aspect", "toggle")),
                        ("undo (toolbar)", _click(f"#plot-undo-{CP}"))],
}


@pytest.mark.parametrize("name", sorted(CELL_PLOT_RISKY))
def test_cell_plot_risky_sequence(browser, served, name):
    _run(_cell_plot(browser, served), CELL_PLOT_RISKY[name], f"cell plot, {name}")


@pytest.mark.parametrize("seed", range(SEEDS))
def test_cell_plot_large_mode_random_walk(browser, served_large, seed):
    _walk(_cell_plot(browser, served_large), random.Random(4000 + seed), CELL_PLOT_VOCABULARY, STEPS, f"large cell plot, seed {seed}")


@pytest.mark.parametrize("name", sorted(CELL_PLOT_RISKY))
def test_cell_plot_large_mode_risky_sequence(browser, served_large, name):
    _run(_cell_plot(browser, served_large), CELL_PLOT_RISKY[name], f"large cell plot, {name}")


# a grouping's look changed in place (0.8.2, T4): a rename, a reorder and a color change restyle the legend with no
# request and no new traces (utils/cell-group-source.js updateLook); the figure must be the one a fresh load draws
GA_D = "cell-grouping-D"
CG_COLOUR = {"type": "cell-group", "key": GA_D, "column": ""}
NK_KEY = ["c:NK cell"]


def _grouped_cell_plot(browser, served, **extra):
    grouping = {"id": GA_D, "title": "Cell types", "version": 1, "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}], "order": {"by": "name"}}
    configs = {CP: _cell_plot_config(color=CG_COLOUR, **extra), GA_D: grouping}
    return Harness(browser, served, CP, "plot", configs, [CP, GA_D])


GROUPING_LOOK = {
    "rename": [("rename NK cell", _update(GA_D, {"groupOverrides": [{"name": "NK cell", "key": NK_KEY, "label": "Natural killer"}]}))],
    "color": [("color NK cell", _update(GA_D, {"groupOverrides": [{"name": "NK cell", "key": NK_KEY, "color": "#123456"}]}))],
    "reorder": [("order by name, reversed", _update(GA_D, {"order": {"by": "name", "reverse": True}}))],
    "all-three-and-back": [("rename", _update(GA_D, {"groupOverrides": [{"name": "NK cell", "key": NK_KEY, "label": "Natural killer", "color": "#123456"}]})),
                           ("order by size", _update(GA_D, {"order": {"by": "size"}})),
                           ("reset", _update(GA_D, {"groupOverrides": None, "order": {"by": "name"}}))],
}


@pytest.mark.parametrize("name", sorted(GROUPING_LOOK))
def test_cell_plot_grouping_look_in_place(browser, served, name):
    _run(_grouped_cell_plot(browser, served), GROUPING_LOOK[name], f"cell plot on a grouping, {name}")


# ------------------------------------------------------------------ Gene Plot

ROW = lambda layer: {"type": "layer", "key": layer, "column": ""}  # noqa: E731
VAR = lambda k: {"type": "var", "key": k, "column": ""}  # noqa: E731


def _gene_plot(browser, served, **extra):
    cell = CELLS[1]
    cfg = {"id": GP, "title": "Gene Plot 1", "x": {"type": "layer", "key": "logged", "column": cell},
           "y": {"type": "layer", "key": "X", "column": cell}, "z": None, "color": VAR("gene_name"), **extra}
    return Harness(browser, served, GP, "plot", {GP: cfg}, [GP], constants={"focusedCell": cell})


GENE_PLOT_VOCABULARY = [
    lambda r: (lambda f: (f"colour {f['type']} {f['key']}", _axis(GP, "color", f)))(r.choice([NONE, VAR("gene_name"), ROW("counts"), ROW("logged")])),
    lambda r: (lambda f: (f"x {f['type']} {f['key']}", _axis(GP, "x", f)))(r.choice([ROW("logged"), ROW("counts"), ROW("X")])),
    lambda r: (lambda f: (f"y {f['type']} {f['key']}", _axis(GP, "y", f)))(r.choice([ROW("X"), ROW("counts"), ROW("logged")])),
    lambda r: (lambda c: (f"focus cell {c}", _focus_cell(c)))(r.choice(CELLS)),
    lambda r: (lambda g: (f"focus gene {g}", _focus_gene(g)))(r.choice(GENES[:8])),
    lambda r: (lambda n: (f"subset {n}", _subset(n)))(r.choice([300, None])),
    lambda r: (lambda f: (f"drag colour min to {f}", _slider(GP, "color-min-slider", f)))(r.choice([0.1, 0.3])),
    lambda r: (lambda f: (f"drag colour max to {f}", _slider(GP, "color-max-slider", f)))(r.choice([0.6, 0.9])),
] + _plot_options_vocabulary(GP)


@pytest.mark.parametrize("seed", range(SEEDS))
def test_gene_plot_random_walk(browser, served, seed):
    _walk(_gene_plot(browser, served), random.Random(5000 + seed), GENE_PLOT_VOCABULARY, STEPS, f"gene plot, seed {seed}")


GENE_PLOT_RISKY = {
    "colour-by-off-and-on": [("colour none", _axis(GP, "color", NONE)), ("colour layer counts", _axis(GP, "color", ROW("counts"))),
                             ("colour none", _axis(GP, "color", NONE)), ("colour var gene_name", _axis(GP, "color", VAR("gene_name")))],
    "equal-aspect-in-3d": [("3D (toolbar)", _menu_control(GP, "z-axis-toggle", "toggle")), ("equal aspect", _menu_control(GP, "equal-aspect", "toggle")),
                           ("equal aspect", _menu_control(GP, "equal-aspect", "toggle")), ("3D (toolbar)", _menu_control(GP, "z-axis-toggle", "toggle"))],
    "3d-on-and-off": [("3D (toolbar)", _menu_control(GP, "z-axis-toggle", "toggle")), ("3D (toolbar)", _menu_control(GP, "z-axis-toggle", "toggle"))],
    "focus-moves-the-axes": [("focus cell", _focus_cell(CELLS[5])), ("colour layer counts", _axis(GP, "color", ROW("counts"))),
                             ("focus cell", _focus_cell(CELLS[7]))],
    "subset-and-slider": [("colour layer counts", _axis(GP, "color", ROW("counts"))), ("subset 300", _subset(300)),
                          ("drag colour max", _slider(GP, "color-max-slider", 0.5)), ("subset all", _subset(None))],
    # Undo (WP-5b, plot-undo.js)
    "edits-then-undo": [("colour layer counts", _axis(GP, "color", ROW("counts"))), ("legend position bottom", _menu_control(GP, "legend-position", "select", "bottom")),
                        ("undo (toolbar)", _click(f"#plot-undo-{GP}")), ("3D (toolbar)", _menu_control(GP, "z-axis-toggle", "toggle")),
                        ("undo (toolbar)", _click(f"#plot-undo-{GP}")), ("undo (toolbar)", _click(f"#plot-undo-{GP}"))],
}


@pytest.mark.parametrize("name", sorted(GENE_PLOT_RISKY))
def test_gene_plot_risky_sequence(browser, served, name):
    _run(_gene_plot(browser, served), GENE_PLOT_RISKY[name], f"gene plot, {name}")


# ================================================================== the harness itself

def _stray(pid, js):
    def act(page):
        page.evaluate("([s, js]) => { const gd = document.querySelector(s + ' .js-plotly-plot'); return (0, eval)(js)(gd); }",
                      [TILE.format(pid), js])
    return act


@pytest.mark.parametrize("case", ["count-relayout", "cell-plot-restyle"])
def test_the_harness_sees_a_stale_key(browser, served, case):
    """A key left by a stray Plotly call, as an incremental path could leave it, is a difference: the harness is not blind."""
    if case == "count-relayout":
        h, pid, js = _count(browser, served), CC, "(gd) => Plotly.relayout(gd, {'xaxis.showgrid': false, 'xaxis.title.text': 'stale'})"
    else:
        h, pid, js = _cell_plot(browser, served), CP, "(gd) => Plotly.restyle(gd, {'marker.symbol': 'square'}, [0])"
    try:
        assert h.step("stray Plotly call", _stray(pid, js))
        unknown, known, errors, msg = h.check(case)
        assert unknown, "the stray key was not seen"
    finally:
        h.close()
