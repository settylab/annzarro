/**
 * Plotly's scattergl plot step, wrapped: a pan or zoom no longer sends
 * every point to the GPU again, and a large plot keeps no second copy of
 * its positions once they are drawn.
 *
 * 1. Positions are uploaded once. Plotly's scattergl `plot` (called on
 *    every relayout: each pan, zoom, resize) ends with
 *    `scene.scatter2d.update(scene.markerOptions)` to reset the context's
 *    marker options, and those options carry each trace's `positions`.
 *    regl-scatter2d cannot tell they are the ones it has (it keeps a
 *    flattened copy, so its identity test never matches), and so it
 *    flattens, bounds-scans, splits into float32 hi/lo and re-uploads every
 *    point at every relayout: 222 ms and 340 MB at 20M points (about 1 s at
 *    95.6M), and the same positions twice on a first draw. Here the regl
 *    scatter instances of the scene (`scatter2d`, `select2d`) leave out a
 *    trace's positions when they are the very array that instance was last
 *    given for that trace. Positions Plotly builds anew (any calc) are new
 *    arrays and are uploaded as before; so are the ones setGlPoint
 *    (gl-markers.js) gives. Only `update` calls with one array of options
 *    (the form Plotly uses) are filtered; any other form forgets what was
 *    sent, so the next one uploads. A trace whose x and y are Float32Arrays
 *    (large-plot mode) has no calc positions in the Plotly fork
 *    (annzarro/perf-a): its scene options hold views of the trace's own
 *    arrays, which regl-scatter2d knows by their buffer range and uploads
 *    once; this filter changes nothing for them. It still saves the uploads
 *    of a regular plot, whose x and y are plain arrays.
 *
 * 2. Graphs without hover: once drawn, Plotly's calc positions (16 B a
 *    point) and point ids (4 B) are not kept. Plotly reads them again only
 *    to fill (no AnnZarro trace fills), to hover (none without hover) and to
 *    select (no AnnZarro plot selects: utils/plot-theme.js MODEBAR_REMOVE);
 *    in case one ever does, they are rebuilt from the trace's own x and y the
 *    moment they are read, and the scene options get them back before a plot
 *    step that selects. Since the fork, a large plot (Float32 x and y) has no
 *    calc positions to give up: this is for a regular plot with Show hover
 *    info off, whose traces are plain arrays.
 *
 * 3. A preview draw for a gesture (utils/gesture-lod.js, plotly-explore-083.md section 8): while a stride is set (`glPreview`), the
 *    scene's draw gives regl-scatter2d every k-th point of each visible trace (its own draw-with-indices form, the typed arrays
 *    spread as separate arguments) and the drag's range updates tell the preview's host that a gesture is moving the view.
 *
 * It relies on Plotly's scattergl internals (vendored Plotly 2.35.3): the
 * subplot's `_scene`, its marker options and regl components, and the calc
 * stash. Anything not as expected is left to Plotly as it is.
 */

import { lodIndices } from './gesture-lod.js';

const WRAPPED = '__azGlScene';
const REGL_COMPONENTS = ['scatter2d', 'select2d'];
const guarded = new WeakSet();
const deduped = new WeakSet();

let disabled = false;

const isTyped = (v) => ArrayBuffer.isView(v) && !(v instanceof DataView);

/**
 * Filter what one regl-scatter2d instance is sent: positions it already has
 * for a group are left out (see 1. above). Idempotent.
 */
function dedupPositions(instance) {
  if (!instance || typeof instance.update !== 'function' || deduped.has(instance)) return instance;
  const update = instance.update;
  // the positions array each group was last given, by group index; held weakly: the large plot's are dropped (2.)
  const sent = [];
  const was = (i, p) => !!sent[i] && sent[i].deref() === p;
  instance.update = function (...args) {
    if (disabled || args.length !== 1 || !Array.isArray(args[0])) {
      sent.length = 0;
      return update.apply(this, args);
    }
    const list = args[0].map((o, i) => {
      if (o === undefined) return o;                         // regl-scatter2d keeps the group
      if (o === null || typeof o !== 'object' || Array.isArray(o) || isTyped(o)) {
        sent[i] = undefined;                                 // removed, or positions in a form not tracked
        return o;
      }
      if (!('positions' in o)) return o;
      const p = o.positions;
      if (p && was(i, p)) {
        const rest = { ...o };
        delete rest.positions;
        return rest;
      }
      sent[i] = p && typeof p === 'object' ? new WeakRef(p) : undefined;
      return o;
    });
    // regl-scatter2d keeps as many groups as this call names
    if (sent.length > list.length) sent.length = list.length;
    return update.call(this, list);
  };
  deduped.add(instance);
  return instance;
}

/**
 * Every regl scatter instance the scene holds or makes later goes through
 * dedupPositions: Plotly creates them inside its plot step (scatter2d on a
 * first draw, select2d on a first selection), so the scene's properties
 * become accessors that filter on assignment. False when the scene does
 * not have them as plain properties.
 */
function guardScene(scene) {
  if (guarded.has(scene)) return true;
  for (const key of REGL_COMPONENTS) {
    const d = Object.getOwnPropertyDescriptor(scene, key);
    if (!d || !('value' in d) || !d.configurable || !d.writable) return false;
  }
  if (typeof scene.draw !== 'function') return false;
  const draw = scene.draw;
  // the range updates of a drag or a wheel (Plotly's dragbox, before it draws): the preview's host hears them
  const update = scene.update;
  if (typeof update === 'function') {
    scene.update = function (opt) {
      if (!disabled && opt && opt.range) { const on = rangeHeard.get(scene); if (on) on(); }
      return update.apply(this, arguments);
    };
  }
  // the groups of traces hidden in the scene (setGlVisible) are not drawn
  scene.draw = function () {
    const stride = disabled ? 0 : strideOf.get(scene) || 0;
    if (stride && previewDraw(scene, stride)) return undefined;
    const skip = disabled ? [] : hiddenGroups(graphOf.get(scene), scene);
    if (!skip.length) return draw.apply(this, arguments);
    const kept = skip.map((i) => scene.markerOptions[i]);
    for (const i of skip) scene.markerOptions[i] = null;
    try {
      return draw.apply(this, arguments);
    } finally {
      skip.forEach((i, k) => { scene.markerOptions[i] = kept[k]; });
    }
  };
  for (const key of REGL_COMPONENTS) {
    let value = dedupPositions(scene[key]);
    Object.defineProperty(scene, key, {
      configurable: true,
      enumerable: true,
      get: () => value,
      set: (v) => { value = dedupPositions(v); }
    });
  }
  guarded.add(scene);
  return true;
}

/** Whether Plotly's plot step selects (its scattergl `isSelectMode`): it then needs every trace's positions. */
function selecting(gd, cdata) {
  const fl = gd && gd._fullLayout;
  if (!fl) return true;
  if (fl.dragmode === 'select' || fl.dragmode === 'lasso') return true;
  if (typeof fl.clickmode === 'string' && fl.clickmode.indexOf('select') > -1) return true;
  return cdata.some((cd) => cd && cd[0] && cd[0].trace && cd[0].trace.selectedpoints);
}

const noHover = (gd) => !!(gd && gd._fullLayout && gd._fullLayout.hovermode === false);

/** A property that is computed from `make` when first read, and is a plain value from then on (or when set). */
function lazy(obj, key, make) {
  const settle = (v) => {
    Object.defineProperty(obj, key, { value: v, writable: true, configurable: true, enumerable: true });
    return v;
  };
  Object.defineProperty(obj, key, {
    configurable: true,
    enumerable: true,
    get: () => settle(make()),
    set: (v) => { settle(v); }
  });
}

/**
 * Plotly's calc positions of a trace on linear axes: x and y interleaved, a missing value NaN (scattergl calc.js), in
 * the kind of array the calc left (a plain Array, or the Float64Array of scattergl-calc.js typedPositions).
 */
function positionsOf(x, y, plain) {
  const n = Math.min(x.length, y.length);
  const out = plain ? new Array(n * 2) : new Float64Array(n * 2);
  for (let i = 0; i < n; i++) {
    const a = x[i], b = y[i];
    out[2 * i] = a === undefined ? NaN : a;
    out[2 * i + 1] = b === undefined ? NaN : b;
  }
  return out;
}

function idsOf(n, plain) {
  const out = plain ? new Array(n) : new Uint32Array(n);
  for (let i = 0; i < n; i++) out[i] = i;
  return out;
}

const DROPPED = '_azPositionsDropped';

/** Each drawn trace of the scene: its calcdata stash and scene index. */
function stashes(scene, cdata) {
  const out = [];
  for (const cd of cdata) {
    const c0 = cd && cd[0];
    const t = c0 && c0.t;
    if (t && t._scene === scene && typeof t.index === 'number') out.push({ t, trace: c0.trace });
  }
  return out;
}

/**
 * Plotly's calc positions and ids of the drawn traces, given up (2. above). Only for a trace drawn as markers alone on
 * linear axes whose scene options still hold the positions calc made.
 */
function dropPositions(scene, cdata) {
  for (const { t, trace } of stashes(scene, cdata)) {
    const opts = scene.markerOptions && scene.markerOptions[t.index];
    if (!opts || !opts.positions || opts.positions !== t.positions || t[DROPPED]) continue;
    const i = t.index;
    const other = ['lineOptions', 'fillOptions', 'errorXOptions', 'errorYOptions', 'textOptions'];
    if (other.some((k) => scene[k] && scene[k][i])) continue;
    const xa = trace && trace._xA, ya = trace && trace._yA;
    if (!xa || !ya || xa.type !== 'linear' || ya.type !== 'linear' || !t.x || !t.y) continue;
    delete opts.positions;
    const plainPositions = Array.isArray(t.positions), plainIds = Array.isArray(t.ids);
    lazy(t, 'positions', () => positionsOf(t.x, t.y, plainPositions));
    if (plainIds || isTyped(t.ids)) lazy(t, 'ids', () => idsOf(Math.min(t.x.length, t.y.length), plainIds));
    t[DROPPED] = true;
  }
}

/** The scene options of every trace whose positions were dropped get them back (from the trace's x and y). */
function restorePositions(scene, cdata) {
  for (const { t } of stashes(scene, cdata)) {
    if (!t[DROPPED]) continue;
    const opts = scene.markerOptions && scene.markerOptions[t.index];
    if (opts && !opts.positions) opts.positions = t.positions;
    t[DROPPED] = false;
  }
}

/** The graph each guarded scene draws (its plot step's `gd`). */
const graphOf = new WeakMap();
/** The preview stride each scene draws with (0: in full), and what to call when a drag's range update arrives. */
const strideOf = new WeakMap();
const rangeHeard = new WeakMap();
/** scene -> {stride, arrays}: the index arrays of a stride, made once per stride and scene. */
const previewArrays = new WeakMap();

/** The points of a trace as the scene holds them: the calc's x and y, whichever the stash kept. */
function chunkLength(cd) {
  const t = cd && cd[0] && cd[0].t;
  if (t && t.x && t.y) return Math.min(t.x.length, t.y.length);
  const trace = cd && cd[0] && cd[0].trace;
  return trace && Number.isFinite(trace._length) ? trace._length : 0;
}

/**
 * Draw every `stride`-th point of every visible group (index 0, k, 2k, ...), on a canvas the caller cleared. False when the scene
 * cannot (the caller draws in full).
 */
function previewDraw(scene, stride) {
  const gd = graphOf.get(scene);
  const cdata = gd && sceneCalcdata(gd, scene);
  const glcanvas = gd && gd._fullLayout && gd._fullLayout._glcanvas;
  const regl = glcanvas && typeof glcanvas.data === 'function' && glcanvas.data()[0] && glcanvas.data()[0].regl;
  if (!cdata || !regl || !scene.scatter2d || typeof scene.scatter2d.draw !== 'function') return false;
  let made = previewArrays.get(scene);
  if (!made || made.stride !== stride || made.cdata !== gd.calcdata) {
    made = { stride, cdata: gd.calcdata, arrays: cdata.map((cd) => lodIndices(chunkLength(cd), stride)) };
    previewArrays.set(scene, made);
  }
  const hidden = new Set(hiddenGroups(gd, scene));
  const empty = new Uint32Array(0);
  const args = made.arrays.map((a, i) => (hidden.has(i) || !scene.markerOptions[i] ? empty : a));
  if (typeof regl._refresh === 'function') regl._refresh();
  scene.scatter2d.draw(...args);
  scene.dirty = false;
  return true;
}

/** The calcdata of every trace in the scene, in scene order; null when they are not exactly scene.count traces. */
function sceneCalcdata(gd, scene) {
  if (!gd || !Array.isArray(gd.calcdata)) return null;
  const out = [];
  for (const cd of gd.calcdata) {
    const t = cd && cd[0] && cd[0].t;
    if (t && t._scene === scene && typeof t.index === 'number') out[t.index] = cd;
  }
  return out.length === scene.count && out.every(Boolean) ? out : null;
}

/** Scene indices of the traces the scene holds that are not visible now (hidden in place by setGlVisible). */
function hiddenGroups(gd, scene) {
  const out = [];
  if (!gd || !Array.isArray(gd.calcdata)) return out;
  for (const cd of gd.calcdata) {
    const c0 = cd && cd[0];
    const t = c0 && c0.t;
    if (t && t._scene === scene && typeof t.index === 'number' && c0.trace && c0.trace.visible !== true) out.push(t.index);
  }
  return out;
}

function scenePlot(plot, self, args) {
  const [gd, subplot] = args;
  let cdata = args[2];
  const scene = subplot && subplot._scene;
  if (disabled || !scene || typeof scene !== 'object' || !Array.isArray(cdata) || !guardScene(scene)) {
    return plot.apply(self, args);
  }
  graphOf.set(scene, gd);
  // Plotly hands its plot step the visible traces only; with a trace hidden in place, the scene still holds it, and
  // the step's per-trace loop runs over every one the scene holds (scene.count)
  if (!scene.dirty && hiddenGroups(gd, scene).length) {
    const all = sceneCalcdata(gd, scene);
    if (all) {
      cdata = all;
      args = [gd, subplot, all, ...Array.prototype.slice.call(args, 3)];
    }
  }
  const select = selecting(gd, cdata);
  if (select) restorePositions(scene, cdata);
  const out = plot.apply(self, args);
  if (!select && noHover(gd)) dropPositions(scene, cdata);
  return out;
}

/**
 * Wrap the plot step of the scattergl trace module `module` (idempotent). Returns whether it is wrapped.
 * Installed with scattergl-calc.js's calc wrapper (installGlColors), from the same module.
 */
export function wrapScatterglPlot(module) {
  if (!module || module.name !== 'scattergl' || typeof module.plot !== 'function') return false;
  if (module.plot[WRAPPED]) return true;
  const plot = module.plot;
  const wrapped = function () { return scenePlot(plot, this, arguments); };
  // the plot step carries its precompiled regl commands (reglPrecompiled)
  for (const key of Object.keys(plot)) wrapped[key] = plot[key];
  wrapped[WRAPPED] = plot;
  module.plot = wrapped;
  return true;
}

/**
 * The xy regl scene of `gd`, when every trace is a scattergl trace of it, drawn through the wrapped plot step, and
 * Plotly's state is the graph's input (not inside a plotly-batch.js batch, whose `gd.data` is a copy). Else null.
 */
function graphScene(gd) {
  const fl = gd && gd._fullLayout;
  const scene = fl && fl._plots && fl._plots.xy && fl._plots.xy._scene;
  if (disabled || !scene || !guarded.has(scene) || graphOf.get(scene) !== gd || scene.dirty
      || !scene.scatter2d || typeof scene.scatter2d.update !== 'function'
      || !Array.isArray(scene.markerOptions) || !fl._glcanvas || typeof fl._glcanvas.each !== 'function'
      || !Array.isArray(gd.data) || !Array.isArray(gd._fullData) || !Array.isArray(gd.calcdata)
      || gd._fullData.length !== gd.data.length || gd.calcdata.length !== gd.data.length
      || !gd.layout || typeof globalThis.Plotly === 'undefined' || typeof globalThis.Plotly.restyle !== 'function') {
    return null;
  }
  const ok = gd._fullData.every((t, i) => t && t._input === gd.data[i] && t.type === 'scattergl'
    && (t.xaxis || 'x') === 'x' && (t.yaxis || 'y') === 'y' && t._module && t._module.plot && t._module.plot[WRAPPED]);
  return ok ? scene : null;
}

/** The scene index of trace `i`, or -1 when the scene does not hold it (it was not visible at the last calc). */
function groupOf(gd, scene, i) {
  const cd = gd.calcdata[i];
  const t = cd && cd[0] && cd[0].t;
  return t && t._scene === scene && typeof t.index === 'number' && scene.markerOptions[t.index] ? t.index : -1;
}

/**
 * Plotly takes the new state in with a restyle that is a style edit only: the `showlegend` of one trace, set to what it
 * is. That runs Plotly's supplyDefaults (gd._fullData from gd.data), redraws the legend and emits plotly_afterplot and
 * plotly_restyle, as the restyle it stands for would, with no calc. Null when no trace has a showlegend of its own.
 */
function styleEdit(gd, prefer) {
  const at = prefer.concat(gd.data.map((_, i) => i)).find((i) => typeof (gd.data[i] && gd.data[i].showlegend) === 'boolean');
  return at === undefined ? null : () => globalThis.Plotly.restyle(gd, { showlegend: [gd.data[at].showlegend] }, [at]);
}

/**
 * The scene of a large plot's preview (utils/gesture-lod.js), when it is the one graphScene reaches: how many points it draws,
 * a stride (0: in full) for its draws, a call when a drag's range update arrives, and a full draw on a cleared canvas. Null (after
 * nothing changed) when the scene is not reachable: the plot then draws in full, as before.
 * @param {HTMLElement} gd
 * @returns {{points: number, setStride: (k: number) => void, onRange: (fn: ?Function) => void, redraw: () => void}|null}
 */
export function glPreview(gd) {
  const scene = graphScene(gd);
  if (!scene) return null;
  let points = 0;
  for (const cd of sceneCalcdata(gd, scene) || []) points += chunkLength(cd);
  if (!points) return null;
  return {
    points,
    setStride: (k) => { if (k > 0) strideOf.set(scene, k); else strideOf.delete(scene); },
    onRange: (fn) => { if (fn) rangeHeard.set(scene, fn); else rangeHeard.delete(scene); },
    redraw: () => redraw(gd, scene)
  };
}

/** Draw the scene again on a cleared canvas (as utils/gl-markers.js does). */
function redraw(gd, scene) {
  gd._fullLayout._glcanvas.each((c) => { if (c && c.regl) c.regl.clear({ color: [0, 0, 0, 0], depth: 1 }); });
  scene.draw();
}

const isAutorange = (ax) => !!(ax && ax.autorange);

/**
 * Show or hide traces (`visible` true or 'legendonly', one per index in `traces`) in the regl scene, without
 * Plotly.restyle: a restyle of `visible` reruns calc for every trace and uploads every point again (1.07 s at 20M
 * points, several seconds at 95.6M). The scene keeps a hidden trace's group and leaves it out of each draw; gd.data,
 * gd._fullData and the legend take the new state as the restyle would set it. Returns false, with nothing changed,
 * when this cannot be the same as the restyle: the graph is not one scattergl scene, a trace to show is not in the
 * scene (it was hidden at the last calc), or an axis is autoranged (Plotly fits it again to the traces now visible).
 * The caller restyles then.
 * @param {HTMLElement} gd
 * @param {number[]} traces
 * @param {Array<true|'legendonly'>} visible
 * @returns {boolean}
 */
export function setGlVisible(gd, traces, visible) {
  const scene = graphScene(gd);
  if (!scene || !Array.isArray(traces) || !Array.isArray(visible) || traces.length !== visible.length) return false;
  const fl = gd._fullLayout;
  if (isAutorange(fl.xaxis) || isAutorange(fl.yaxis)) return false;
  for (let k = 0; k < traces.length; k++) {
    const i = traces[k], v = visible[k];
    if (!gd.data[i] || (v !== true && v !== 'legendonly') || gd.data[i].visible === false) return false;
    if (v === true && groupOf(gd, scene, i) < 0) return false;
  }
  const edit = styleEdit(gd, traces);
  if (!edit) return false;
  traces.forEach((i, k) => { gd.data[i].visible = visible[k]; });
  edit();
  redraw(gd, scene);
  return true;
}

/** color-space 1.16 hsl.rgb: hue in degrees, saturation and lightness in percent, to channels 0..255 (not rounded). */
function hslToRgb(hsl) {
  const h = hsl[0] / 360, s = hsl[1] / 100, l = hsl[2] / 100;
  if (s === 0) {
    const v = l * 255;
    return [v, v, v];
  }
  const t2 = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const t1 = 2 * l - t2;
  const rgb = [0, 0, 0];
  for (let i = 0; i < 3; i++) {
    let t3 = h + 1 / 3 * -(i - 1);
    if (t3 < 0) t3++;
    else if (t3 > 1) t3--;
    let val;
    if (6 * t3 < 1) val = t1 + (t2 - t1) * 6 * t3;
    else if (2 * t3 < 1) val = t2;
    else if (3 * t3 < 2) val = t1 + (t2 - t1) * (2 / 3 - t3) * 6;
    else val = t1;
    rgb[i] = val * 255;
  }
  return rgb;
}

const NUM = '([+-]?(?:\\d+\\.?\\d*|\\.\\d+))';
const RGB = new RegExp(`^rgb(a?)\\(\\s*${NUM}\\s*,\\s*${NUM}\\s*,\\s*${NUM}\\s*(?:,\\s*${NUM}\\s*)?\\)$`);
const HSL = new RegExp(`^hsl(a?)\\(\\s*${NUM}\\s*,\\s*${NUM}%\\s*,\\s*${NUM}%\\s*(?:,\\s*${NUM}\\s*)?\\)$`);

/**
 * A CSS colour as Plotly's scattergl convert gives it to the scene: color-normalize(colour, 'uint8') (regl-scatter2d
 * parses the same way), for the forms written here: #rgb, #rrggbb, rgb(), rgba(), hsl() and hsla() with plain
 * numbers (and % for saturation and lightness; the default category palette is hsl). Not a hue in `deg`: Plotly's
 * colour check (tinycolor) refuses it. The steps are those of
 * color-parse 1.4, color-rgba 2.1 and color-normalize 1.5 as Plotly 2.35.3 bundles them, quirks included (every
 * channel, the hue too, is clamped to 0..255 before an hsl conversion). Null for any other form (the caller restyles).
 */
// export-unused-ok: unit-tested (gl-scene.test.mjs) and checked against Plotly's own scene colours (test_gl_scene.py)
export function sceneColor(css) {
  if (typeof css !== 'string') return null;
  const s = css.trim().toLowerCase();
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  let parts, alpha = 1, hsl = false;
  let m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/.exec(s);
  if (m) {
    const h = m[1].length === 3 ? m[1].split('').map((c) => c + c).join('') : m[1];
    parts = [0, 2, 4].map((k) => parseInt(h.slice(k, k + 2), 16));
  } else if ((m = RGB.exec(s))) {
    // color-parse: rgb() has alpha 1 whatever it lists; rgba() the fourth number
    if (m[1] && m[5] === undefined) return null;
    parts = [m[2], m[3], m[4]].map(parseFloat);
    if (m[1]) alpha = parseFloat(m[5]);
  } else if ((m = HSL.exec(s))) {
    parts = [m[2], m[3], m[4]].map(parseFloat);
    if (m[5] !== undefined) alpha = parseFloat(m[5]);
    hsl = true;
  } else {
    return null;
  }
  // color-rgba
  let c = parts.map((v) => clamp(v, 0, 255));
  if (hsl) c = hslToRgb(c);
  c.push(clamp(alpha, 0, 1));
  // color-normalize, 'uint8'
  c[0] /= 255;
  c[1] /= 255;
  c[2] /= 255;
  const out = new Uint8Array(4);
  const isInt = (c[0] > 1 || c[0] === 0) && (c[1] > 1 || c[1] === 0) && (c[2] > 1 || c[2] === 0) && (!c[3] || c[3] > 1);
  if (isInt) {
    out[0] = c[0];
    out[1] = c[1];
    out[2] = c[2];
    out[3] = c[3] != null ? c[3] : 255;
    return out;
  }
  for (let k = 0; k < 3; k++) out[k] = clamp(Math.floor(c[k] * 255), 0, 255);
  out[3] = c[3] == null ? 255 : clamp(Math.floor(c[3] * 255), 0, 255);
  return out;
}

/**
 * Set the single marker colour of traces (`colors`, CSS colour strings, one per index in `traces`) in the regl scene,
 * without Plotly.restyle: a restyle of `marker.color` reruns calc for every trace and uploads every point again
 * (751 ms at 20M points). gd.data, gd._fullData and the legend take the new colours as the restyle would set them;
 * the scene options hold what a fresh calc puts there (sceneColor), so it draws the same. Returns false, with nothing
 * changed, when a trace is not a single-colour trace drawn the plain way (a colour per point, an open symbol, a colour
 * form sceneColor does not read) or the graph is not one scattergl scene; the caller restyles then.
 * @param {HTMLElement} gd
 * @param {number[]} traces
 * @param {string[]} colors
 * @returns {boolean}
 */
export function setGlColors(gd, traces, colors) {
  const scene = graphScene(gd);
  if (!scene || !Array.isArray(traces) || !Array.isArray(colors) || traces.length !== colors.length) return false;
  for (let k = 0; k < traces.length; k++) {
    const i = traces[k];
    const m = gd.data[i] && gd.data[i].marker;
    const full = gd._fullData[i];
    if (!m || !sceneColor(colors[k]) || typeof m.color !== 'string' || !full || !full.marker) return false;
    if (typeof full.marker.symbol !== 'string' || /-open/.test(full.marker.symbol)) return false;
    if (!full.marker.line || !sceneColor(full.marker.line.color)) return false;
    const g = groupOf(gd, scene, i);
    const opts = g >= 0 ? scene.markerOptions[g] : null;
    if (opts && (opts.colors || opts.borderColors || !opts.color)) return false;
  }
  const edit = styleEdit(gd, traces);
  if (!edit) return false;
  traces.forEach((i, k) => { gd.data[i].marker.color = colors[k]; });
  edit();
  const update = scene.markerOptions.map(() => undefined);
  for (const i of traces) {
    const g = groupOf(gd, scene, i);
    if (g < 0) continue;
    // the edge colour as Plotly's defaults now give it (it can follow other attributes)
    const m = gd._fullData[i].marker;
    const change = { color: sceneColor(m.color), borderColor: m.line ? sceneColor(m.line.color) : null };
    if (!change.color || !change.borderColor) {
      // not a form read here: Plotly draws it (gd.data already holds the colours)
      globalThis.Plotly.restyle(gd, { 'marker.color': colors }, traces);
      return true;
    }
    update[g] = change;
  }
  update.forEach((change, g) => { if (change) Object.assign(scene.markerOptions[g], change); });
  scene.scatter2d.update(update);
  redraw(gd, scene);
  return true;
}

/** For tests and measurements: Plotly's plot step as it is (or wrapped again). */
// export-unused-ok: the browser tests (test_gl_scene.py) and the Node tests turn the module off to compare with Plotly's own path
export function _setGlSceneDisabled(v) { disabled = !!v; }
