/**
 * Hover, click and the focused-cell highlight of a large plot.
 *
 * large-plot.js gives Plotly no per-point data, so what the regular path gets
 * from Plotly's hover layer is done here from the point index
 * (utils/point-index.js):
 *
 *   - hover: the pointer, mapped through the axes, finds the nearest drawn
 *     point within HOVER_PX; a small HTML tooltip shows its coordinates at
 *     once and its name and colour value once the server has answered for
 *     that one row (a few hundred rows are remembered, nothing per point);
 *     a provider's colour (a score, a grouping) is held by the plot, and its
 *     value is read there at once;
 *   - click: the regular path's action, `setFocusedCell(name)`. A click
 *     before the index is ready (seconds or more at 95.6M points) is kept, in data
 *     units: the cursor and the status strip say so ("Preparing click
 *     selection…"), and it is applied once the index is there;
 *   - highlight: one layout shape (a circle, sized in pixels) at the focused cell. A shape is redrawn without calculating the
 *     traces again, which a restyle or added trace of a 95M-point plot is not.
 *
 * Everything reads `plotContainer.__largeState`, replaced on each draw, so the
 * listeners are added once per graph.
 *
 * A large 3D plot (design-next/large-3d-083.md 2) has no point index: hover and click are Plotly's own pick, on demand
 * (`plotly_hover`, `plotly_click` give a trace and a point number, which the trace's place in the drawn buffer turns into the
 * drawn point and its row), and the tooltip below is the same. Its state has `kind: '3d'`.
 */
import { isProviderType } from '../../utils/source-registry.js';
import { DataManager } from '../../data-manager.js';
import { nearestPoint, pointOfRow } from '../../utils/point-index.js';
import { axisName, colourTitleText } from '../../utils/plot-titles.js'; import { settingsDrawn } from '../../utils/drawn-sources.js';
import { CLICK_MAX_MS, CLICK_MAX_MOVE_PX, noteDoublePress, noteClickRelease, isDoubleClick, deferFocus, cancelDeferredFocus,
  trackGesture, LEGEND_POINTS, noteFree, quickPress } from './plot-make-helper.js';
import { focusShapeStyle } from '../../utils/focus-style.js';
import { pointerPaused, pausedSince } from './resize-stretch.js';
import { setStatusTag } from '../../utils/panel-surface.js';

const HOVER_PX = 10;           // how close the pointer must be to a point
const HOVER_MS = 16;           // hover lookups are coalesced to one per this long
const DWELL_MS = 100;          // the pointer rests this long before the server is asked
/** How long after a quick, still press its pick may arrive and still be its click (ms): a pick pass of 95.6M points takes about 0.7 s. */
const PICK_WAIT_MS = 5000;
const REMEMBERED = 200;        // rows whose name and colour are kept
// A click focuses only when it is quick and still, decided on release: a pan or zoom that
// starts on a point must not focus. The rule and values are the regular plot's (CLICK_MAX_MS,
// CLICK_MAX_MOVE_PX, imported above).

const _cache = new Map();      // `${generation}:${row}:${colour}` -> {name, colour}
const _names = new Map();      // `${generation}:${row}` -> name: a click after a hover needs no request
let _tip = null;

function tooltip() {
  if (_tip && _tip.isConnected) return _tip;
  _tip = document.createElement('div');
  _tip.className = 'large-plot-tip';
  Object.assign(_tip.style, { position: 'fixed', zIndex: '10000', pointerEvents: 'none', display: 'none',
    padding: '3px 7px', font: '12px/1.35 Arial, Helvetica, sans-serif', whiteSpace: 'nowrap',
    background: 'var(--bs-body-bg, #fff)', color: 'var(--bs-body-color, #212529)',
    border: '1px solid #888', borderRadius: '3px', boxShadow: '0 1px 4px rgba(0,0,0,.25)' });
  document.body.appendChild(_tip);
  return _tip;
}

const _fmt = (v) => (typeof v === 'number' ? Number(v.toPrecision(5)).toString() : String(v));

/**
 * The points of traces hidden with the legend, as sorted [from, to) pairs of
 * point numbers (or null when none is hidden). Each point trace of a large
 * plot is a view of the drawn points' buffer (`st.points`, large-plot.js), so
 * its byte offset says which points it draws, wherever a reorder moved it
 * among the traces. Hiding is read from the graph at each lookup, so a legend
 * click needs no rebuild of the index (1 s and 4 B a point at 95.6M, against
 * a pass over the few dozen traces).
 */
// export-unused-ok: unit-tested (large-interact-hidden.test.mjs)
export function hiddenRanges(gd, st) {
  const points = st && st.points, data = gd && gd.data;
  if (!points || !Array.isArray(data)) return null;
  const base = points.byteOffset / points.BYTES_PER_ELEMENT;
  const runs = [];
  for (const t of data) {
    if (!t || (t.visible !== false && t.visible !== 'legendonly')) continue;
    const x = t.x;
    if (!ArrayBuffer.isView(x) || x.buffer !== points.buffer || x.BYTES_PER_ELEMENT !== points.BYTES_PER_ELEMENT) continue;
    const from = x.byteOffset / x.BYTES_PER_ELEMENT - base;
    runs.push([from, from + x.length]);
  }
  if (!runs.length) return null;
  runs.sort((p, q) => p[0] - q[0]);
  const out = [];
  for (const [from, to] of runs) {
    if (out.length && out[out.length - 1] === from) out[out.length - 1] = to;
    else out.push(from, to);
  }
  return Uint32Array.from(out);
}

/**
 * Where a pointer event is in data units, with the search radius mapped
 * through the axes: `{cx, cy, rx, ry}`, or null off the plot area (or on the
 * modebar, legend or colour bar). Needs no index.
 */
function queryAt(gd, clientX, clientY, target) {
  if (pointerPaused(gd) || (target && target.closest && target.closest('.modebar, .legend, .colorbar'))) return null;
  const area = gd.querySelector('.nsewdrag');
  const fl = gd._fullLayout;
  if (!area || !fl || !fl.xaxis || !fl.yaxis) return null;
  const box = area.getBoundingClientRect();
  const mx = clientX - box.left, my = clientY - box.top;
  if (mx < 0 || my < 0 || mx > box.width || my > box.height) return null;
  const xa = fl.xaxis, ya = fl.yaxis;
  return { cx: xa.p2d(mx), cy: ya.p2d(my),
    rx: Math.abs(xa.p2d(mx + HOVER_PX) - xa.p2d(mx - HOVER_PX)) / 2,
    ry: Math.abs(ya.p2d(my + HOVER_PX) - ya.p2d(my - HOVER_PX)) / 2 };
}

/** The drawn point nearest to a query of queryAt, or null. `{p, row}` as for pointAt. */
function pointOfQuery(gd, st, q) {
  if (!q || !st.index) return null;
  const p = nearestPoint(st.index, q.cx, q.cy, q.rx, q.ry, hiddenRanges(gd, st));
  return p < 0 ? null : { p, row: st.index.rows[p] };
}

/**
 * The point under a pointer event, or null. `{p, row}`: p is the drawn point,
 * row its cell's position among the cells shown.
 */
function pointAt(gd, st, clientX, clientY, target) {
  return st.index ? pointOfQuery(gd, st, queryAt(gd, clientX, clientY, target)) : null;
}

const PREPARING = { text: 'Preparing click selection…',
  title: 'The index that finds the point under the pointer is being built; the click is applied when it is ready' };

/** Say that a click waits for the index (cursor and status strip), or stop saying it. */
function showWaiting(gd, on) {
  const area = gd.querySelector && gd.querySelector('.nsewdrag');
  if (area && on && area.dataset.largeBusy === undefined) {
    area.dataset.largeBusy = area.style.cursor || '';
    area.style.cursor = 'progress';
  } else if (area && !on && area.dataset.largeBusy !== undefined) {
    area.style.cursor = area.dataset.largeBusy;
    delete area.dataset.largeBusy;
  }
  setStatusTag(gd, 'click', on ? PREPARING : null);
}

/**
 * Apply the click that waited for the point index, now that it is ready
 * (large-plot.js calls this when the build ends), or drop it when the build
 * failed and there is no index. Nothing to do without one.
 * @param {HTMLElement} gd  the plot
 */
export function applyPendingClick(gd) {
  const st = gd && gd.__largeState;
  if (!st || !st.pending) return;
  const q = st.pending;
  st.pending = null;
  showWaiting(gd, false);
  const hit = pointOfQuery(gd, st, q);
  if (hit) focusRow(gd, st, hit).catch((err) => console.warn('Focus by click failed:', err && err.message));
}

/**
 * Whether the tooltip asks the server for a row's colour value: a column's, yes; a provider's is held by the plot
 * (st.colourAt), or there is none to show (it could not be drawn).
 */
function asksColour(colour) {
  return !!colour && colour.type !== 'none' && !isProviderType(colour.type);
}

/** The cells the page shows now. A drawing keeps them (`st.cells`): its rows are places in those, and are asked of no others. */
export const cellsNow = () => `${DataManager.datasetHeld()}|${DataManager.getSubsetParam() || ''}`, ofCellsNow = (st) => st.cells === cellsNow();

/** What a remembered row depends on: the dataset, the cells it is a place in, the row and the colour asked for it. */
const nameKey = (st, row) => `${DataManager.getDatasetGeneration()}:${st.cells}:${row}`;
const rowKey = (st, row, colour) => `${nameKey(st, row)}:${asksColour(colour) ? JSON.stringify(colour) : ''}`;

/** Name and colour value of one row, from the server (remembered); neither while the page shows other cells than the drawing. */
async function describeRow(st, row) {
  if (!ofCellsNow(st)) return {};
  const colour = st.settings.color, key = rowKey(st, row, colour);
  if (_cache.has(key)) return _cache.get(key);
  const [name, value] = await Promise.all([
    // the name is remembered as soon as it is here: a click needs only that
    DataManager.cellNameAt(row).then((n) => {
      _names.set(nameKey(st, row), n);
      if (_names.size > REMEMBERED) _names.delete(_names.keys().next().value);
      return n;
    }),
    asksColour(colour) ? DataManager.loadCellValue(colour, { shown: true, position: row }).catch(() => null) : Promise.resolve(null)
  ]);
  const out = { name, colour: value };
  _cache.set(key, out);
  _names.set(nameKey(st, row), name);
  if (_names.size > REMEMBERED) _names.delete(_names.keys().next().value);
  if (_cache.size > REMEMBERED) _cache.delete(_cache.keys().next().value);
  return out;
}

/** The coordinates of drawn point `p`: [x, y] of a 2D plot, [x, y, z] of a 3D one. */
function coordsOf(st, p) {
  return st.kind === '3d' ? [st.points[p], st.Y[p], st.Z[p]] : [st.index.X[p], st.index.Y[p]];
}

function showTip(gd, st, hit, clientX, clientY) {
  const tip = tooltip();
  const lines = coordsOf(st, hit.p).map((v, i) => `${axisName(st.settings, 'xyz'[i])}: ${_fmt(v)}`);
  const colour = st.settings.color;
  // a colour the plot holds is read now; another one arrives with the row's name
  const held = st.colourAt ? st.colourAt(hit.row) : null;
  const draw = (info) => {
    const rows = [];
    if (info && info.name !== undefined) rows.push(String(info.name));
    rows.push(...lines);
    const value = st.colourAt ? held : info && info.colour;
    if (value !== null && value !== undefined && colour && colour.type !== 'none') {
      rows.push(`${colourTitleText(colour).replace('<br>', ' · ')}: ${[_fmt(value), st.colourNote && st.colourNote(hit.row)].filter(Boolean).join(' ')}`);
    }
    tip.replaceChildren(...rows.map((t, i) => {
      const d = document.createElement('div');
      if (i === 0 && info && info.name !== undefined) d.style.fontWeight = '600';
      d.textContent = t;
      return d;
    }));
  };
  const key = rowKey(st, hit.row, colour);
  draw(_cache.get(key));
  tip.style.display = 'block';
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.min(clientX + 14, window.innerWidth - w - 4)}px`;
  tip.style.top = `${Math.min(clientY + 14, window.innerHeight - h - 4)}px`;
  if (!_cache.has(key)) {
    clearTimeout(st.dwell);
    st.dwell = setTimeout(() => {
      describeRow(st, hit.row).then((info) => {
        if (st.hovered === hit.p && tip.style.display !== 'none') draw(info);
      }).catch(() => {});
    }, DWELL_MS);
  }
}

function hideTip(gd, st) {
  clearTimeout(st.dwell);
  st.hovered = -1;
  if (_tip) _tip.style.display = 'none';
  const area = gd.querySelector && gd.querySelector('.nsewdrag');
  if (area && area.dataset.largeCursor) { area.style.cursor = area.dataset.largeCursor; delete area.dataset.largeCursor; }
}

/** The regular path's click: focus the cell (other panels follow). */
async function focusRow(gd, st, hit) {
  const name = ofCellsNow(st) ? _names.get(nameKey(st, hit.row)) ?? await DataManager.cellNameAt(hit.row) : null;
  if (!name || !ofCellsNow(st)) return;
  DataManager.rememberCell(name, { index: hit.row });
  st.lastFocus = { name, row: hit.row, p: hit.p };
  DataManager.setFocusedCell(name, false);
}

/**
 * Make the graph interactive from `index`, which may be null while it is
 * still being built (`st.index` is set when it is ready; until then hover shows
 * nothing and a click waits for it, see applyPendingClick). Safe to call on
 * every draw: the listeners are added once, the state replaced; a click still
 * waiting is kept for a draw of the same axes. Returns the state.
 * @param {HTMLElement} gd  the plot
 * @param {Object} settings  the panel's settings
 * @param {Object|null} index  from buildPointIndex; `cells`: those the drawing began with (cellsNow)
 * @param {null|((row: number) => (number|string|null))} [colourAt]  a cell's colour value where the plot holds it
 *   (large-plot.js heldColour): the tooltip reads it there, not from the server
 * @param {null|((row: number) => (string|null))} [colourNote]  how a cell's category is drawn when it shares a colour, said after its value
 */
export function attachLargeInteraction(gd, settings, index, cells, colourAt = null, colourNote = null) {
  // a plot that was 3D (its listeners are plotly's events, not the pointer's) is taken off first
  if (gd.__largeState && gd.__largeState.kind === '3d') detachLargeInteraction(gd);
  const old = gd.__largeState; settings = settingsDrawn(gd, settings);      // the names of this picture, whatever is chosen after it
  const same = old && old.pending && JSON.stringify([old.settings.x, old.settings.y]) === JSON.stringify([settings.x, settings.y]);
  const st = gd.__largeState = { index, settings, cells, colourAt, colourNote, hovered: -1, dwell: 0, lastFocus: null, seq: old ? old.seq : 0,
    pending: same ? old.pending : null };
  if (old) clearTimeout(old.dwell);
  if (old && old.pending && !same) showWaiting(gd, false);
  if (gd.__largeOff) return st;
  const off = [];
  gd.__largeOff = off;
  const listen = (target, type, fn, capture) => {
    target.addEventListener(type, fn, capture);
    off.push(() => target.removeEventListener(type, fn, capture));
  };
  let frame = 0, last = null, down = null;
  off.push(() => { clearTimeout(frame); frame = 0; });
  listen(gd, 'mousemove', (e) => {
    const s = gd.__largeState;
    last = { x: e.clientX, y: e.clientY, target: e.target, buttons: e.buttons };
    // a pointer that left the axes (onto the toolbar, a legend or a colour bar, or into a margin) hovers no point NOW: the tip
    // and the hovered point go at once, not after the coalescing timer, so a key pressed at that moment (C copies the hover) acts on
    // what is under the pointer
    if (s && s.hovered !== -1 && !queryAt(gd, e.clientX, e.clientY, e.target)) hideTip(gd, s);
    if (frame) return;
    // a short timer, not requestAnimationFrame: frames are not run for an idle or hidden page
    frame = setTimeout(() => {
      frame = 0;
      if (!s || gd.__largeState !== s || !last) return;
      const hit = last.buttons ? null : pointAt(gd, s, last.x, last.y, last.target);
      if (!hit) { if (s.hovered !== -1) hideTip(gd, s); return; }
      const area = gd.querySelector('.nsewdrag');
      if (area && !area.dataset.largeCursor) { area.dataset.largeCursor = area.style.cursor || ''; }
      if (area && area.dataset.largeBusy === undefined) area.style.cursor = 'pointer';
      if (hit.p !== s.hovered) s.hovered = hit.p;
      showTip(gd, s, hit, last.x, last.y);
    }, HOVER_MS);
  });
  listen(gd, 'mouseleave', () => { if (gd.__largeState) hideTip(gd, gd.__largeState); });
  // pointer events, not click: Plotly's drag layer takes the mouse between
  // press and release, so no click reaches the graph
  listen(gd, 'pointerdown', (e) => {
    const primary = e.isPrimary && (e.pointerType !== 'mouse' || e.button === 0);
    const seq = primary ? noteDoublePress(gd, e) : 0;
    down = primary && e.target.closest && e.target.closest('.draglayer, .nsewdrag')
      ? { id: e.pointerId, t: e.timeStamp, x: e.clientX, y: e.clientY, seq } : null;
  }, true);
  listen(document, 'pointerup', (e) => {
    const s = gd.__largeState;
    const d = down;
    down = null;
    if (!d || e.pointerId !== d.id || !s || !gd.isConnected || pausedSince(gd, d.t)) return;
    if (e.timeStamp - d.t > CLICK_MAX_MS || Math.hypot(e.clientX - d.x, e.clientY - d.y) > CLICK_MAX_MOVE_PX) return;
    const q = queryAt(gd, e.clientX, e.clientY, e.target);
    if (!q) return;
    if (!s.index) {
      // a double click while the index is built: no click waits (the first one's is dropped)
      const second = isDoubleClick(gd, d.seq);
      noteClickRelease(gd, e);
      if (second) { s.pending = null; showWaiting(gd, false); return; }
      // the index is still being built: the click waits for it, and says so
      s.pending = q;
      showWaiting(gd, true);
      return;
    }
    if (s.pending) { s.pending = null; showWaiting(gd, false); }
    const hit = pointOfQuery(gd, s, q);
    if (hit) deferFocus(gd, e, () => focusRow(gd, s, hit).catch((err) => console.warn('Focus by click failed:', err && err.message)), d.seq);
  }, true);
  return st;
}

/**
 * Take the large-plot interaction off the graph: the listeners, the tooltip,
 * the hand cursor and the point index (the state holds it). The graph leaves
 * large-plot mode (a subset small enough for a regular plot, a lost context,
 * the panel closing) and Plotly's own hover is the only one left. Safe on a
 * graph that never had it.
 * @param {HTMLElement} gd  the plot
 */
export function detachLargeInteraction(gd) {
  if (!gd) return;
  cancelDeferredFocus(gd);
  const st = gd.__largeState;
  // the index and the drawn points' buffer (hiddenRanges) go with the plot: nothing of a released large plot is held
  if (st) { clearTimeout(st.dwell); hideTip(gd, st); st.index = null; st.points = null; st.seq++; }
  if (st && st.pending) { st.pending = null; showWaiting(gd, false); }
  if (gd.__largeOff) { for (const f of gd.__largeOff) f(); gd.__largeOff = null; }
  gd.__largeState = null;
  const area = gd.querySelector && gd.querySelector('.nsewdrag');
  if (area && area.dataset.largeCursor !== undefined) { area.style.cursor = area.dataset.largeCursor; delete area.dataset.largeCursor; }
}

/**
 * The shape that marks the focused cell: a filled circle sized in pixels, in
 * the panel's Focused style as the regular path's marker (utils/focus-style.js;
 * a shape's opacity covers fill and edge, as a marker's does).
 */
/** The highlight's shape name: the one shape of a large plot this module adds and takes off. */
const FOCUS_SHAPE = 'Focused cell';

function focusShape(x, y, settings) {
  const { r, opacity, fillcolor, line } = focusShapeStyle(settings);
  return { name: FOCUS_SHAPE, type: 'circle', xref: 'x', yref: 'y', xsizemode: 'pixel', ysizemode: 'pixel',
    xanchor: x, yanchor: y, x0: -r, x1: r, y0: -r, y1: r, layer: 'above', opacity, fillcolor, line };
}

function setShape(gd, shape) {
  // only the highlight is ours here: the plot's other shapes (the scale bar) stay, and a plot with no highlight to take off is
  // left alone. The whole array is set (Plotly draws the shapes only); an anchor set attribute by attribute (`shapes[i].xanchor`)
  // makes Plotly calculate every trace again, and an object at an index it has is inserted, not put in its place
  const shapesNow = () => (Array.isArray(gd.layout && gd.layout.shapes) ? gd.layout.shapes : []);
  const mine = (s) => !!s && s.name === FOCUS_SHAPE;
  if (!shape && !shapesNow().some(mine)) return Promise.resolve();
  return Promise.resolve()
    .then(() => {
      const others = shapesNow().filter(s => !mine(s));
      if (!shape && others.length === shapesNow().length) return undefined;
      return Plotly.relayout(gd, { shapes: shape ? [...others, shape] : others });
    })
    .catch(error => console.warn('Focused-cell highlight skipped:', error && error.message ? error.message : error));
}

/** Take the highlight off a large plot (the toggle was turned off). */
export function clearLargeFocus(gd) {
  if (!gd || !gd.__largeState) return Promise.resolve();
  gd.__largeState.seq++;
  if (gd.__largeState.kind === '3d') return moveFocus3d(gd, null);
  return setShape(gd, null);
}

/**
 * Put the highlight on the focused cell, when the setting is on and the cell
 * is among the points drawn; take it off otherwise. The cell's row is found
 * by name (the server's index) and its point by a scan of the drawn rows, so
 * no per-point table is kept; a cell clicked on skips both.
 */
export async function highlightLargeFocus(gd, settings) {
  const st = gd && gd.__largeState;
  if (st && st.kind === '3d') return highlightLarge3dFocus(gd, settings);
  if (!st || !st.index) return;
  const seq = ++st.seq;
  const name = ofCellsNow(st) && DataManager.getFocusedCell();
  if (!name || !settings.highlightFocusedCell) return setShape(gd, null);
  let p = -1;
  const last = st.lastFocus;
  if (last && last.name === name && st.index.rows[last.p] === last.row) {
    p = last.p;
  } else {
    const cell = await DataManager.locateCell(name);
    // the plot may have been drawn again or released while the cell was located (its index is then gone): nothing to find a point in
    if (seq !== st.seq || gd.__largeState !== st || !st.index) return;
    if (cell && cell.shown && cell.position >= 0) p = pointOfRow(st.index, cell.position);
  }
  if (seq !== st.seq || gd.__largeState !== st || !st.index) return;
  if (p < 0) return setShape(gd, null);
  return setShape(gd, focusShape(st.index.X[p], st.index.Y[p], settings));
}

/**
 * Draw the highlight shape, where it is, in the panel's Focused style as it
 * is now (a Plot options change, the point size, the app theme). No shape,
 * or one drawn so already: nothing to do.
 */
export function restyleLargeFocus(gd, settings) {
  // a 3D plot's focus is a trace, restyled with the others (plot-update.js restyleFocus, restyleMarkers)
  if (gd && gd.__largeState && gd.__largeState.kind === '3d') return Promise.resolve();
  const shapes = gd && gd.layout && gd.layout.shapes;
  const shape = Array.isArray(shapes) ? shapes.find(s => s && s.name === FOCUS_SHAPE) : null;
  if (!shape) return Promise.resolve();
  const next = focusShape(shape.xanchor, shape.yanchor, settings);
  const line = shape.line || {};
  if (shape.x1 === next.x1 && shape.opacity === next.opacity && shape.fillcolor === next.fillcolor
      && line.color === next.line.color && line.width === next.line.width) return Promise.resolve();
  return setShape(gd, next);
}


// -- large 3D: Plotly's own pick, on demand --------------------------------------------------------------------------------

/**
 * The drawn point an event of Plotly's pick names, or null: `pt` is `{curveNumber, pointNumber}`. A trace's x is a view of the
 * drawn points' buffer (`st.points`), so its byte offset says where in the buffer the trace starts; the legend's proxies, the colour
 * bar, the focus trace and any trace of another buffer are not drawn points.
 * @param {HTMLElement} gd
 * @param {{points: Float32Array, kept: number, rows: Uint32Array}} st
 * @param {{curveNumber: number, pointNumber: number}} pt
 * @returns {?{p: number, row: number}}
 */
export function pointOfEvent(gd, st, pt) {
  const t = pt && gd && gd.data && gd.data[pt.curveNumber];
  if (!t || t.meta !== LEGEND_POINTS || !ArrayBuffer.isView(t.x) || !st || !st.points || t.x.buffer !== st.points.buffer) return null;
  const p = (t.x.byteOffset - st.points.byteOffset) / 4 + pt.pointNumber;
  return Number.isInteger(p) && p >= 0 && p < st.kept && pt.pointNumber >= 0 && pt.pointNumber < t.x.length
    ? { p, row: st.rows[p] } : null;
}

/**
 * Hover, click and the focus of a large 3D plot. No point index is built: Plotly's scene picks on demand (the fork draws a pick pass
 * after the camera comes to rest, and none during a preview), and `plotly_hover` and `plotly_click` name the point. Safe to call on every
 * draw: what the last draw attached is taken off first.
 * @param {HTMLElement} gd  the plot
 * @param {Object} settings  the panel's settings
 * @param {{X: Float32Array, Y: Float32Array, Z: Float32Array, R: Uint32Array}} pts  the drawn points
 * @param {number} kept  how many of them there are; `cells`: those the drawing began with (cellsNow)
 * @param {null|((row: number) => (number|string|null))} [colourAt]  as attachLargeInteraction
 * @returns {Object} the state (`gd.__largeState`)
 */
export function attachLarge3dInteraction(gd, settings, pts, kept, cells, colourAt = null, colourNote = null) {
  const seq = gd.__largeState ? gd.__largeState.seq : 0; settings = settingsDrawn(gd, settings);
  detachLargeInteraction(gd);
  const st = gd.__largeState = { kind: '3d', index: null, settings, cells, colourAt, colourNote, points: pts.X, Y: pts.Y, Z: pts.Z, rows: pts.R, kept,
    hovered: -1, dwell: 0, lastFocus: null, seq };
  const off = gd.__largeOff = [];
  const mine = () => gd.__largeState === st;
  const listen = (target, type, fn, capture) => { target.addEventListener(type, fn, capture); off.push(() => target.removeEventListener(type, fn, capture)); };
  // where the pointer is: the tooltip stands there (plotly's events carry no pixel position of their own that matches the page's)
  listen(gd, 'pointermove', (e) => { gd.__pointerAt = { x: e.clientX, y: e.clientY, buttons: e.buttons }; }, true);
  listen(gd, 'mouseleave', () => { if (mine()) hideTip(gd, st); });
  const onHover = (e) => {
    const pt = e && e.points && e.points[0];
    const at = gd.__pointerAt;
    if (!mine() || !pt || (at && at.buttons)) return;       // a button down is a turn or a pan, not a hover
    const hit = pointOfEvent(gd, st, pt);
    if (!hit) return;
    if (lateClick(hit)) return;                               // the pick of a press that has been released: its click
    st.hovered = hit.p;
    showTip(gd, st, hit, at ? at.x : 0, at ? at.y : 0);
  };
  const onUnhover = () => { if (mine()) hideTip(gd, st); };
  /** Focus the cell of a pick that came after its press was released (a quick, still press within PICK_WAIT_MS, near the pointer). */
  const lateClick = (hit) => {
    const r = st.release;
    const at = gd.__pointerAt;
    if (!r || r.used || performance.now() - r.at > PICK_WAIT_MS) return false;
    if (at && Math.hypot(at.x - r.x, at.y - r.y) > CLICK_MAX_MOVE_PX) return false;
    r.used = true;
    deferFocus(gd, { clientX: r.x, clientY: r.y }, () => focusRow(gd, st, hit).catch((err) => console.warn('Focus by click failed:', err && err.message)), r.seq);
    return true;
  };
  const onClick = (e) => {
    const pt = e && e.points && e.points[0];
    const hit = mine() && pt ? pointOfEvent(gd, st, pt) : null;
    const gesture = hit ? trackGesture(gd) : null;
    if (!gesture) return;
    if (st.press) st.press.clicked = true;
    const run = () => { if (st.release) st.release.used = true; return focusRow(gd, st, hit).catch((err) => console.warn('Focus by click failed:', err && err.message)); };
    // trackGesture settles a click that is down, just released, or released less than LATE_CLICK_MS ago; a pick that took longer is the release's
    if (gesture.down || gesture.click || gesture.late) gesture.settle(run);
    else if (!lateClick(hit)) gesture.settle(run);
  };
  trackGesture(gd);       // listens to the pointer from now on: the click of a press is told apart from a turn on release
  // At tens of millions of points the pick pass of a press takes longer than the press: the scene then reports its result after the release,
  // as a hover (it reports a click only while the button is down), or as a click later than trackGesture waits for. A quick, still press is
  // therefore remembered for PICK_WAIT_MS, and the first pick that follows it near the same place is its click (whichever event carries it).
  listen(gd, 'pointerdown', (e) => {
    const g = gd.__azGesture;
    st.press = { t: e.timeStamp, x: e.clientX, y: e.clientY, id: e.pointerId, seq: g && g.down ? g.down.seq : 0 };
    noteFree(st.press);
    st.release = null;
  }, true);
  listen(window, 'pointerup', (e) => {
    const d = st.press;
    st.press = null;
    if (!d || e.pointerId !== d.id) return;
    if (quickPress(d, e.timeStamp) && Math.hypot(e.clientX - d.x, e.clientY - d.y) <= CLICK_MAX_MOVE_PX) {
      st.release = { at: performance.now(), x: e.clientX, y: e.clientY, seq: d.seq, used: !!d.clicked };
    }
  }, true);
  gd.on('plotly_hover', onHover);
  gd.on('plotly_unhover', onUnhover);
  gd.on('plotly_click', onClick);
  off.push(() => {
    for (const [name, fn] of [['plotly_hover', onHover], ['plotly_unhover', onUnhover], ['plotly_click', onClick]]) {
      if (typeof gd.removeListener === 'function') gd.removeListener(name, fn);
    }
  });
  return st;
}

/** The index of a large 3D plot's focus trace (the last one), or -1. */
function focusIndex(gd) {
  const data = gd && gd.data;
  return Array.isArray(data) && data.length && data[data.length - 1].name === FOCUS_SHAPE ? data.length - 1 : -1;
}

/** Move the focus trace of a large 3D plot to `at` ([x, y, z]), or take it off the plot (null): one restyle with data. */
function moveFocus3d(gd, at) {
  const idx = focusIndex(gd);
  if (idx < 0) return Promise.resolve();
  const t = gd.data[idx];
  const want = at || [null, null, null];
  if (t.x && t.x[0] === want[0] && t.y[0] === want[1] && t.z[0] === want[2]) return Promise.resolve();
  return Promise.resolve()
    .then(() => Plotly.restyle(gd, { x: [[want[0]]], y: [[want[1]]], z: [[want[2]]] }, [idx]))
    .catch((error) => console.warn('Focused-cell highlight skipped:', error && error.message ? error.message : error));
}

/**
 * The drawn position of the focused cell of a large 3D plot ([x, y, z]), or null when the highlight is off or the cell is not among
 * the points drawn. A cell clicked on skips the lookup; otherwise the cell's row comes from the server's name index and its point from
 * a native scan of the drawn rows (about 0.1 s at 95.6M).
 * @param {{points: Float32Array, Y: Float32Array, Z: Float32Array, rows: Uint32Array, kept: number, lastFocus: ?Object}} st
 */
export async function focusedPoint3d(st, settings) {
  const name = ofCellsNow(st) && DataManager.getFocusedCell();
  if (!name || !settings.highlightFocusedCell) return null;
  let p = -1;
  const last = st.lastFocus;
  if (last && last.name === name && st.rows[last.p] === last.row) {
    p = last.p;
  } else {
    const cell = await DataManager.locateCell(name);
    if (cell && cell.shown && cell.position >= 0) p = st.rows.subarray(0, st.kept).indexOf(cell.position);
  }
  return p < 0 ? null : { p, at: [st.points[p], st.Y[p], st.Z[p]] };
}

/** Put the focus trace of a large 3D plot on the focused cell, or take it off (the cell is not drawn, or the highlight is off). */
export async function highlightLarge3dFocus(gd, settings) {
  const st = gd && gd.__largeState;
  if (!st || st.kind !== '3d') return;
  const seq = ++st.seq;
  const found = await focusedPoint3d(st, settings);
  if (seq !== st.seq || gd.__largeState !== st) return;
  return moveFocus3d(gd, found ? found.at : null);
}
