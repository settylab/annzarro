/**
 * The range of a fitted 2D axis (Cell and Gene Plots, normal and large-plot mode): the extent of ALL the points plus a margin that does not depend on
 * the current point size (design-090-axis-padding.md). Plotly is given it as autorangeoptions.minallowed / maxallowed, which its autorange takes
 * exactly, so the axes stay `autorange` (Reset axes, double click, "fitted" everywhere) and a resize, a split or a close costs one relayout.
 * The margin is 5% of the span, or the radius of the largest marker a normal plot can draw (the Size slider's maximum) in px when that is more,
 * which only a plot area under 220 px makes it: then the bounds depend on the axis length, and go into the relayout of the resize.
 */
import { registerAxisFit } from '../../utils/covered-area.js';
import { POINT_SIZE_RANGE } from '../../utils/slider-scales.js';

/**
 * The Plotly axis type a loaded series needs: text (categorical, string) is
 * drawn on a category axis, everything else on a linear one. Set on every draw:
 * left to Plotly's own guess, an axis keeps the type it was first given when
 * the graph is redrawn in place, and numbers switched onto a text axis were
 * drawn as categories (and the reverse) until the page was reloaded.
 * @param {{type?: string}|null|undefined} series - as loadAxisData returns it
 * @returns {'category'|'linear'}
 */
export function axisKind(series) {
  const t = series && series.type;
  return t === 'categorical' || t === 'string' ? 'category' : 'linear';
}

/** Radius (px) of the largest marker a normal plot can draw: the Size slider's maximum. The one marker term of the fit; the focus marker and Not-in-table points are left out. */
// export-unused-ok: held by the Node tests
export const FIT_RADIUS = POINT_SIZE_RANGE.max / 2;
// A span below this fraction of the larger |value| is flat. 3D: the GL scene works in float32 (24 bits, relative precision 6e-8), so a range
// narrower than ~1e-6 of its magnitude is lost in rounding and the scene draws nothing. 2D: scattergl normalizes in float64 and draws such an
// axis correctly (measured at 3e-13), so only an exactly constant axis is flat there, as Plotly pads it itself.
const FLAT_2D = 0;
const FLAT_3D = 1e-6;

/**
 * The extent of all the points of a series, for the fit: [lo, hi] over its finite values (a category axis: its categories
 * at 0 .. n-1). Not reduced by Hide NaN, Hide outliers, a table filter or a legend click.
 * @param {?Object} series - {values, type}
 * @returns {?{lo: number, hi: number, category: boolean}} null when no value is finite
 */
// export-unused-ok: held by the Node tests
export function fitExtent(series) {
  const values = series && series.values;
  if (!values || typeof values.length !== 'number') return null;
  if (axisKind(series) === 'category') {
    const seen = new Set();
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      if (v !== null && v !== undefined && !(typeof v === 'number' && Number.isNaN(v))) seen.add(v);
    }
    return seen.size ? { lo: 0, hi: seen.size - 1, category: true } : null;
  }
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i < values.length; i++) {
    const v = values[i];
    if (typeof v === 'number' && Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
  }
  return lo === Infinity ? null : { lo, hi, category: false };
}

/**
 * Whether an extent is flat: its span is lost in the magnitude of its values. An exactly constant column is, and so is one that is constant but for
 * float noise (a diffusion map's first eigenvector: 886 values within 3e-15 of -0.0108). Plotly pads only an exactly constant axis, so a flat 3D one
 * is given its range here (FLAT_2D and FLAT_3D say what is flat in each).
 * @param {?{lo: number, hi: number, category: boolean}} extent
 * @param {number} [relative] - the span as a fraction of the larger |value| at or below which the extent is flat
 */
// export-unused-ok: held by the Node tests
export function isFlat(extent, relative = FLAT_2D) {
  if (!extent || extent.category) return false;
  return extent.hi - extent.lo <= relative * Math.max(Math.abs(extent.lo), Math.abs(extent.hi));
}

/** The margin around a flat extent: 5% of its value, or 0.5 around zero. */
function flatMargin(extent) {
  return Math.max(Math.abs(extent.lo), Math.abs(extent.hi)) * 0.05 || 0.5;
}

/**
 * The extents of a 3D plot's three axes ([x, y, z], each as fitExtent gives it), from the series it was given.
 * @param {?Object} data - holds the loaded series x, y, z
 */
export function sceneExtents(data) {
  return ['x', 'y', 'z'].map(a => fitExtent(data && data[a]));
}

/** The same from a drawn graph's scatter3d traces, for a change that has no series at hand (Equal aspect toggled). Null for an axis with no number. */
export function drawnSceneExtents(gd) {
  const out = [null, null, null];
  for (const t of (gd && gd.data) || []) {
    if (!t || t.type !== 'scatter3d') continue;
    ['x', 'y', 'z'].forEach((a, i) => {
      const e = fitExtent({ type: 'numerical', values: t[a] });
      if (e) out[i] = out[i] ? { lo: Math.min(out[i].lo, e.lo), hi: Math.max(out[i].hi, e.hi), category: false } : e;
    });
  }
  return out;
}

/**
 * The width a flat scene axis is drawn at: the largest span of the others, so its points lie on a plane in the middle of a box as wide as
 * the data is (a cube, if the others are as wide as each other). With no other spread, 10% of its value (or 1 around zero).
 * @param {Array<?Object>} extents - sceneExtents
 */
function flatWidth(extents) {
  const spans = extents.filter(e => e && !isFlat(e, FLAT_3D)).map(e => e.hi - e.lo);
  const widest = spans.reduce((m, v) => Math.max(m, v), 0);
  return widest > 0 ? widest : 2 * flatMargin(extents.find(e => e) || { lo: 0, hi: 0 });
}

/**
 * The scene axes that are flat, as the keys that give each its range [c - 1/2, c + 1/2] (one data unit) and no autorange, which Plotly cannot fit
 * there (its range collapses in the GL scene and nothing is drawn); a flipped axis runs backwards. A changed axis that is not flat is fitted
 * again. One data unit because gl3d scales an axis by 1 / (its data bounds): see sceneAnchors, which makes the bounds one unit wide.
 * @param {Array<?Object>} extents - sceneExtents
 * @param {boolean[]} flipped - per axis
 * @param {string} prefix - before each key: '' for the layout's scene, 'scene.' for a relayout
 * @param {number[]} [changed] - indexes of the axes whose field changed: the others are touched only when flat. All, when omitted.
 * @param {boolean} [layout] - the keys of a layout (autorange not given for an axis that is fitted)
 */
export function sceneFlatKeys(extents, flipped, prefix = '', changed = [0, 1, 2], layout = false) {
  const out = {};
  ['x', 'y', 'z'].forEach((a, i) => {
    const e = extents[i], key = `${prefix}${a}axis.`;
    if (isFlat(e, FLAT_3D)) {
      const c = (e.lo + e.hi) / 2;
      out[`${key}range`] = flipped[i] ? [c + 0.5, c - 0.5] : [c - 0.5, c + 0.5];
      out[`${key}autorange`] = false;
    } else if (!layout && changed.includes(i)) {
      out[`${key}autorange`] = flipped[i] ? 'reversed' : true;
    }
  });
  return out;
}

/**
 * Two invisible scene annotations on each flat axis, one data unit apart around its value, and none otherwise. gl3d scales an axis by 1 / (the
 * span of its DATA bounds) and orients every axis title and tick label from the projected unit vector of the scaled axes: a column constant but
 * for float noise (span 3e-15) is scaled by 3e14 against 30 for the others, and the labels of that axis and of its neighbours spin from frame to
 * frame, from any camera. Annotations count in those bounds (scene.js computeAnnotationBounds) and draw nothing here, so the points keep their
 * values (hover, copies and exports read them) and the scale is that of an exactly constant column: 1.
 * @param {Array<?Object>} extents - sceneExtents
 * @returns {Object[]}
 */
export function sceneAnchors(extents) {
  const mid = extents.map(e => (e ? (e.lo + e.hi) / 2 : 0));
  const out = [];
  extents.forEach((e, i) => {
    if (!isFlat(e, FLAT_3D)) return;
    for (const d of [-0.5, 0.5]) {
      const at = mid.slice();
      at[i] += d;
      out.push({ x: at[0], y: at[1], z: at[2], text: ' ', showarrow: false, visible: true, captureevents: false, font: { size: 1, color: 'rgba(0,0,0,0)' } });
    }
  });
  return out;
}

/**
 * The scene's aspect. Equal aspect off: a cube, each axis filling it whatever its range (Plotly's own 'auto' is data-proportional unless the
 * ranges differ by more than 4 to 1). On: the data's own proportions ('data'), which Plotly takes from the DATA bounds, not the axis ranges, so
 * a flat axis (extent ~0) would collapse the box to a sliver and nothing would draw: with a flat axis the ratio is given ('manual'), the flat
 * axis as wide as the widest of the others (flatWidth).
 * @param {boolean} equal
 * @param {Array<?Object>} extents - sceneExtents
 * @param {string} prefix - '' or 'scene.'
 */
export function sceneAspectKeys(equal, extents, prefix = '') {
  if (!equal) return { [`${prefix}aspectmode`]: 'cube' };
  if (!extents.some(e => isFlat(e, FLAT_3D))) return { [`${prefix}aspectmode`]: 'data' };
  const w = flatWidth(extents);
  const widths = extents.map(e => (!e ? 1 : isFlat(e, FLAT_3D) ? w : e.category ? Math.max(1, e.hi - e.lo) : e.hi - e.lo));
  const top = widths.reduce((m, v) => Math.max(m, v), 0);
  const [x, y, z] = widths.map(v => v / top);
  return { [`${prefix}aspectmode`]: 'manual', [`${prefix}aspectratio`]: { x, y, z } };
}

/** sceneFlatKeys and sceneAspectKeys into a layout's `scene` (nested), for the plot being made. */
export function applySceneFlat(scene, data, flipped, equal) {
  const ext = sceneExtents(data);
  for (const [k, v] of Object.entries({ ...sceneFlatKeys(ext, flipped, '', [], true), ...sceneAspectKeys(equal, ext) })) {
    const [a, leaf] = k.split('.');
    if (leaf) (scene[a] = scene[a] || {})[leaf] = v; else scene[a] = v;
  }
  const anchors = sceneAnchors(ext);
  if (anchors.length) scene.annotations = anchors;
}

/** The extents of a 2D plot's axes: {x, y}, each as fitExtent gives it. Kept for the graph (noteExtent), so no later call scans the points again. */
export function fitExtents(data) {
  return data ? { x: fitExtent(data.x), y: fitExtent(data.y) } : { x: null, y: null };
}

/**
 * The margin (data units) on each side of an axis' extent: 5% of the span, or the radius of the largest marker in px when that
 * is more, for an axis of `length` px. Only the plot area decides, never the current point size: 22 R <= L is the normal case
 * and costs no pixel of thought. A plot as small as the marker (L <= 2R + 20) has no sensible margin: 5%.
 * @param {number} span - hi - lo
 * @param {number} length - the axis length in px (unknown or not positive: 5%)
 * @param {number} [radius]
 */
// export-unused-ok: held by the Node tests
export function fitMargin(span, length, radius = FIT_RADIUS) {
  const base = 0.05 * span;
  if (!(length > 0) || 22 * radius <= length || length <= 2 * radius + 20) return base;
  return radius * span / (length - 2 * radius);
}

/**
 * The range a fitted axis shows: its extent widened by the margin on each side (a category axis: by half a category at least).
 * @param {?{lo: number, hi: number, category: boolean}} extent
 * @param {number} [length] - axis length in px
 * @returns {?number[]} [min, max]
 */
// export-unused-ok: held by the Node tests
export function fitBounds(extent, length) {
  if (!extent) return null;
  const span = extent.hi - extent.lo;
  if (isFlat(extent)) {
    const c = (extent.lo + extent.hi) / 2, f = flatMargin(extent);
    return [c - f, c + f];
  }
  const m = extent.category ? Math.max(0.5, fitMargin(span, length)) : fitMargin(span, length);
  return [extent.lo - m, extent.hi + m];
}

/**
 * The relayout keys that give a 2D plot its bounds; null clears an axis with no finite value.
 * @param {{x: ?Object, y: ?Object}} extents - fitExtents
 * @param {{x: number, y: number}} [lengths] - the axis lengths in px, when known
 * @returns {Object} relayout keys
 */
export function fitKeys(extents, lengths) {
  const out = {};
  for (const axis of ['x', 'y']) {
    const e = extents && extents[axis];
    // a category axis keeps Plotly's own half-category margin: numbers given as bounds are taken for two more categories
    const bounds = e && e.category ? null : fitBounds(e, lengths && lengths[axis]);
    out[`${axis}axis.autorangeoptions.minallowed`] = bounds ? bounds[0] : null;
    out[`${axis}axis.autorangeoptions.maxallowed`] = bounds ? bounds[1] : null;
  }
  return out;
}

// the extents of the points a graph was given (fitExtents), and how many corrections in a row syncBounds made for it
const EXTENTS = new WeakMap();
const SYNCS = new WeakMap();

/**
 * Keep the extents of the points a graph is fitted to (null: none, as in 3D), for syncBounds and resizeBounds, so no later call scans the points.
 * @param {HTMLElement} gd
 * @param {?{x: ?Object, y: ?Object}} extents
 */
export function noteExtent(gd, extents) {
  FOCUS.delete(gd);
  if (extents) EXTENTS.set(gd, extents); else EXTENTS.delete(gd);
}

/** The graph's points as an export's later steps read them (their extents, their number), kept as they are now. */
export function stillPoints(gd) {
  const points = { _drawnCount: gd._drawnCount, _pointCount: gd._pointCount };
  EXTENTS.set(points, extentsOf(gd));
  return points;
}

/**
 * The bounds of an export's copy, for the axis lengths IT has (a plot area under 220 px makes the margin depend on them, so the keys in the
 * layout it was copied from are the tile's, not the export's): the keys of `fitKeys` that the copy does not hold yet, drawn, at most 3
 * passes since a margin that moves with the bounds may move the lengths.
 * @param {HTMLElement} copy - the drawn copy
 * @param {HTMLElement} source - the live graph, which holds the points' extents
 * @param {(gd: HTMLElement, keys: Object) => Promise} draw - the page's one relayout of the fit (plot-make-helper.js drawKeys)
 */
export async function exportBounds(copy, source, draw) {
  const extents = extentsOf(source);
  const fl = copy && copy._fullLayout;
  if (!extents || !fl || !fl.xaxis || !fl.yaxis || fl.scene) return;
  for (let pass = 0; pass < 3; pass++) {
    const keys = undrawn(copy, fitKeys(extents, axisLengths(copy)));
    if (!Object.keys(keys).length) return;
    await draw(copy, keys);
  }
}

// the position of a focused cell the plot does not show (its ring), when it matters to the fit
const FOCUS = new WeakMap();

/**
 * The position of the ring of a focused cell outside the subset, or null. The fit takes it in (its POSITION, never its marker size) only where it lies
 * outside the extent of the plotted points, so the ring is on the plot; for a cell among the points it changes nothing.
 * @param {HTMLElement} gd
 * @param {?number} x
 * @param {?number} y
 */
export function noteFocusPoint(gd, x, y) {
  if (Number.isFinite(x) && Number.isFinite(y)) FOCUS.set(gd, [x, y]); else FOCUS.delete(gd);
}

/** The extents the graph is fitted to: those of the plotted points, widened to a ring outside them (a category axis is not). */
export function extentsOf(gd) {
  const own = gd && EXTENTS.get(gd);
  const at = gd && FOCUS.get(gd);
  if (!own || !at) return own;
  const widen = (e, v) => (e && !e.category ? { ...e, lo: Math.min(e.lo, v), hi: Math.max(e.hi, v) } : e);
  return { x: widen(own.x, at[0]), y: widen(own.y, at[1]) };
}

/**
 * One axis' range set alone under Equal aspect (a link, the agentic layer, our own code; a gesture sets both): the other axis is fitted between
 * exact bounds, so Plotly widened the range that was set back to the fit. As before the bounds, the axis that was set wins: the keys that set both
 * ranges, the other at the same centre and the scale the aspect asks, with its bounds. Null when the event is not such a range.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @param {Object} eventData - the plotly_relayout event
 * @returns {?Object} relayout keys
 */
export function loneRangeKeys(gd, settings, eventData) {
  const fl = gd && gd._fullLayout;
  if (settings.z || !fl || !fl.xaxis || !fl.yaxis || fl.yaxis.scaleanchor !== 'x') return null;
  const sets = (axis) => Object.keys(eventData).some(k => k === `${axis}.range` || k.startsWith(`${axis}.range[`));
  const asked = sets('xaxis') && !sets('yaxis') ? 'xaxis' : sets('yaxis') && !sets('xaxis') ? 'yaxis' : null;
  const other = asked === 'xaxis' ? 'yaxis' : 'xaxis';
  const bounds = asked && ['true', 'reversed'].includes(String(fl[other].autorange)) ? axisBoundsKeys(gd, other) : {};
  if (!Object.keys(bounds).length) return null;
  const r = eventData[`${asked}.range`] || [eventData[`${asked}.range[0]`], eventData[`${asked}.range[1]`]];
  const want = [r[0] === undefined ? fl[asked].range[0] : r[0], r[1] === undefined ? fl[asked].range[1] : r[1]];
  const centre = (fl[other].range[0] + fl[other].range[1]) / 2;
  const half = Math.abs(want[1] - want[0]) * fl[other]._length / fl[asked]._length / 2 * (fl[other].range[1] < fl[other].range[0] ? -1 : 1);
  return { [`${asked}.range`]: want, [`${other}.range`]: [centre - half, centre + half], ...bounds };
}

/** The relayout keys of one axis ('xaxis' or 'yaxis') bounds for the plot area the graph has now. */
function axisBoundsKeys(gd, axis) {
  const keys = fitKeys(extentsOf(gd), axisLengths(gd));
  return Object.fromEntries(Object.entries(keys).filter(([k]) => k.startsWith(axis + '.')));
}

/** The lengths (px) of a drawn graph's 2D axes, or undefined. */
export function axisLengths(gd) {
  const fl = gd && gd._fullLayout;
  return fl && fl.xaxis && fl.yaxis ? { x: fl.xaxis._length, y: fl.yaxis._length } : undefined;
}

/**
 * The axis lengths a resize to the graph's container size will give: the size the container has now less the margins the graph
 * has (as preFit works out the automatic point style). Plotly narrows a margin that no longer fits, and syncBounds corrects the
 * bounds then.
 * @param {HTMLElement} gd
 * @returns {?{x: number, y: number}}
 */
// export-unused-ok: held by the Node tests
export function predictedLengths(gd) {
  const s = gd && gd._fullLayout && gd._fullLayout._size;
  if (!s || typeof window === 'undefined' || !window.getComputedStyle) return null;
  const style = window.getComputedStyle(gd);
  const width = parseFloat(style.width) || gd.clientWidth || 0;
  const height = parseFloat(style.height) || gd.clientHeight || 0;
  return width > 0 && height > 0 ? { x: width - s.l - s.r, y: height - s.t - s.b } : null;
}

/**
 * Put the bounds of the points (fitBounds, for a plot area of unknown size: 5%) on the 2D axes of a layout.
 * @param {Object} layout - Plotly layout, changed
 * @param {Object} data - holds the series x and y
 */
export function setFitBounds(layout, data) {
  const extents = fitExtents(data);
  for (const axis of ['x', 'y']) {
    const bounds = extents[axis] && extents[axis].category ? null : fitBounds(extents[axis]);
    if (bounds) layout[`${axis}axis`] = { ...layout[`${axis}axis`], autorangeoptions: { minallowed: bounds[0], maxallowed: bounds[1] } };
  }
}

/**
 * Whether the graph already holds what the relayout keys say, so the relayout (a draw) can be skipped.
 * @param {HTMLElement} gd
 * @param {Object} update - relayout keys
 * @returns {boolean}
 */
export function isDrawn(gd, update) {
  // the layout as given and relayouted (gd.layout), not _fullLayout: Plotly drops autorangeoptions from a zoomed axis' resolved layout
  const given = gd && gd.layout;
  if (!given) return false;
  return Object.entries(update).every(([key, want]) => {
    const have = key.split('.').reduce((o, k) => (o == null ? o : o[k]), given);
    return JSON.stringify(have === undefined ? null : have) === JSON.stringify(want);
  });
}

/** The relayout keys of `update` the graph does not hold yet. */
// export-unused-ok: held by the Node tests
export function undrawn(gd, update) {
  return Object.fromEntries(Object.entries(update).filter(([k, v]) => !isDrawn(gd, { [k]: v })));
}

/**
 * The bounds for the plot area the graph has now, when they differ from the ones drawn (plot-make-helper.js syncBounds draws them). In the normal
 * case (22 R <= L on both axes) they never differ and this is null. It corrects a fresh draw (its layout was made before the plot area was known)
 * and a resize whose predicted area was off. At most 3 corrections in a row, so a margin that moves with the bounds cannot loop.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @returns {?Object} relayout keys, or null
 */
export function pendingBounds(gd, settings) {
  const fl = gd && gd._fullLayout;
  const extents = extentsOf(gd);
  if (!extents || settings.z || !fl || !fl.xaxis || !fl.yaxis) return null;
  const keys = undrawn(gd, fitKeys(extents, axisLengths(gd)));
  if (!Object.keys(keys).length) { SYNCS.set(gd, 0); return null; }
  SYNCS.set(gd, (SYNCS.get(gd) || 0) + 1);
  return SYNCS.get(gd) > 3 ? null : keys;
}

/**
 * The bounds that go into the relayout of a resize (listeners.js fitPlot), for the axis lengths it will give: nothing unless they
 * differ from the drawn ones, which in the normal case they never do.
 * @param {HTMLElement} gd
 * @returns {Object} relayout keys
 */
export function resizeBounds(gd) {
  const lengths = predictedLengths(gd);
  const extents = extentsOf(gd);
  return extents && lengths && !(gd.__azSettings && gd.__azSettings.z) ? undrawn(gd, fitKeys(extents, lengths)) : {};
}

/**
 * How many times wider than the fitted view a 2D plot is drawn, on the axis where that is least (a drag may have zoomed in on one alone, and its way
 * back is open); 0: not known. Under Equal aspect the fitted view of one axis is wider than its bounds: both have the scale of the one that needs more.
 * @param {HTMLElement} gd
 * @returns {number}
 */
// export-unused-ok: held by the Node tests
export function timesFitted(gd) {
  const fl = gd && gd._fullLayout, extents = extentsOf(gd), lengths = axisLengths(gd);
  if (!extents || !lengths || !(lengths.x > 0 && lengths.y > 0)) return 0;
  const fitted = { x: 0, y: 0 };
  for (const axis of ['x', 'y']) {
    const e = extents[axis], bounds = fitBounds(e, lengths[axis]);
    if (bounds) fitted[axis] = e.category ? e.hi - e.lo + 1 : bounds[1] - bounds[0];     // Plotly's own half-category margin (fitKeys)
  }
  if (fl.yaxis.scaleanchor === 'x') {
    const scale = Math.max(fitted.x / lengths.x, fitted.y / lengths.y);
    for (const axis of ['x', 'y']) fitted[axis] = scale * lengths[axis];
  }
  const times = (axis) => (fitted[axis] > 0 ? Math.abs(fl[`${axis}axis`].range[1] - fl[`${axis}axis`].range[0]) / fitted[axis] : Infinity);
  const least = Math.min(times('x'), times('y'));
  return least < Infinity ? least : 0;
}

const LIMITED = new WeakSet();     // the graphs whose button is listened to
const ZOOM_OUT = '.modebar-btn[data-attr="zoom"][data-val="out"]';

/** The toolbar's "Zoom out" doubles the view at each press: on a 2D plot twice as wide as the fitted view on both axes, or wider, it does nothing more. */
export function limitZoomOut(gd) {
  if (!gd || LIMITED.has(gd) || typeof gd.addEventListener !== 'function') return;
  LIMITED.add(gd);
  gd.addEventListener('click', (e) => {
    if (e.target && e.target.closest && e.target.closest(ZOOM_OUT) && timesFitted(gd) > 1.98) e.stopPropagation();      // a hair under 2: rounding
  }, true);
}

// the automatic point size and opacity read the extents and the margin (utils/covered-area.js)
registerAxisFit({ extentsOf, fitMargin });
