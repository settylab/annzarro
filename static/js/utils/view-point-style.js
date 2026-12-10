/**
 * Automatic point size and opacity for the points in view (issue #85).
 *
 * The automatic values (point-style.js) follow the number of points a
 * panel draws. Zoomed in, only some of them are on screen: at 95.6M cells
 * the automatic 0.78 px at opacity 0.16 left a zoomed view almost blank.
 * In a zoomed or panned 2D view the count is the points inside the visible
 * x/y ranges; back at the full view (autorange), every point drawn.
 *
 * Counting reads the drawn traces' x/y (no refetch); above SAMPLE points it
 * reads every k-th point and scales up, which is far finer than the curve's
 * two significant digits need.
 */

import { applyAutoPointStyle, pointStyleBase } from './point-style.js';
import { followBlendFallback } from './blend-fallback.js';
import { coveredArea3D } from './covered-area-3d.js';
import { notifySettle } from './settle-bus.js';
import { coveredShare, coveredArea, extentsOf, fittedShare, predictedEqualShare } from './covered-area.js';

/** Points read per count at most. */
export const SAMPLE = 2000000;
/** Wait after the last zoom or pan before counting, in ms. */
export const VIEW_STYLE_DELAY = 150;

const isArrayLike = (v) => Array.isArray(v) || (ArrayBuffer.isView(v) && !(v instanceof DataView));

const ordered = (r) => (r[0] <= r[1] ? [r[0], r[1]] : [r[1], r[0]]);

/**
 * Points of `gd`'s shown 2D traces inside the axis ranges it shows now, or
 * null when that is not a plain count: no graph, a 3D scene, or an axis
 * that is not linear (category and date ranges are not in data units).
 * @param {HTMLElement} gd - The Plotly graph div.
 * @param {(trace: Object) => boolean} [skip] - Traces that are not points (legend proxies).
 * @returns {number|null}
 */
export function pointsInView(gd, skip = () => false) {
  const fl = gd && gd._fullLayout;
  if (!fl || !Array.isArray(gd.data) || fl.scene) return null;
  const xa = fl.xaxis, ya = fl.yaxis;
  if (!xa || !ya || xa.type !== 'linear' || ya.type !== 'linear'
      || !Array.isArray(xa.range) || !Array.isArray(ya.range)) return null;
  const [x0, x1] = ordered(xa.range);
  const [y0, y1] = ordered(ya.range);
  const traces = gd.data.filter(t => t && t.type === 'scattergl' && t.visible !== false
    && t.visible !== 'legendonly' && !skip(t) && isArrayLike(t.x) && isArrayLike(t.y));
  let total = 0;
  for (const t of traces) total += Math.min(t.x.length, t.y.length);
  const stride = Math.max(1, Math.ceil(total / SAMPLE));
  let count = 0;
  let at = 0;   // index into all traces' points end to end
  for (const t of traces) {
    const x = t.x, y = t.y, len = Math.min(x.length, y.length);
    let i = at;
    for (; i < len; i += stride) {
      const xv = x[i], yv = y[i];
      if (xv >= x0 && xv <= x1 && yv >= y0 && yv <= y1) count++;
    }
    at = i - len;
  }
  return count * stride;
}

/**
 * The count automatic values follow: in a zoomed or panned 2D view the
 * points in it, else every point drawn (`gd._drawnCount`: the subset's points less
 * those the plot's filters hide; `gd._pointCount` before that is known). `gd` is the graph whose ranges are read: an export's copy,
 * counted in ITS ranges; `source` is the live graph that holds the counts (the copy has none of its own).
 */
export function autoPointCount(gd, settings, skip, source = gd) {
  const inView = settings && settings.viewport2D && !settings.z ? pointsInView(gd, skip) : null;
  return inView === null ? (source._drawnCount ?? source._pointCount) : inView;
}

// the part of the plot rectangle the points covered when each graph was last measured (plotArea), for the resize that is about to change it
const FRACTIONS = new WeakMap();

// the part of the plot rectangle the points cover, from the extents the axis fit keeps and the ranges shown; 1 when that is not known
// (a 3D scene, an axis that is not linear: its range is not in data units)
function viewArea(gd, source, w, h) {
  const fl = gd && gd._fullLayout;
  if (fl && fl.scene) return coveredArea3D(w, h, fl.scene.aspectratio);
  if (!fl || !fl.xaxis || !fl.yaxis || fl.xaxis.type !== 'linear' || fl.yaxis.type !== 'linear') return w * h;
  const extents = extentsOf(source);
  return coveredArea(w, h, coveredShare(extents, fl.xaxis.range, fl.yaxis.range), fittedShare(extents, w, h));
}

/**
 * The area automatic values follow (point-style.js), in CSS px^2: the area the points cover (covered-area.js), the share of
 * the axes' area of the graph drawn (`_fullLayout._size`) that its points' bounding box fills, or before the first draw the
 * container less the margins of `settings` (the legend's width is not known yet, nor the axes' ranges; the graph is styled
 * again once drawn). Undefined when neither is known.
 * @param {HTMLElement} gd - The Plotly graph div.
 * @param {Object} [settings] - The panel's settings (margins).
 * @param {HTMLElement} [source] - The graph whose points' extents are used (an export's copy has none of its own): `gd`.
 * @returns {number|undefined}
 */
export function plotArea(gd, settings, source = gd) {
  const size = gd && gd._fullLayout && gd._fullLayout._size;
  if (size && size.w > 0 && size.h > 0) {
    const area = viewArea(gd, source, size.w, size.h);
    if (source === gd) FRACTIONS.set(gd, area / (size.w * size.h));
    return area;
  }
  const m = (settings && settings.margins) || {};
  const w = ((gd && gd.clientWidth) || 0) - (m.l || 0) - (m.r || 0);
  const h = ((gd && gd.clientHeight) || 0) - (m.t || 0) - (m.b || 0);
  return w > 0 && h > 0 ? w * h : undefined;
}

/**
 * The area for a graph about to be resized to a plot area of `w` x `h` CSS px (before Plotly has drawn it, so its ranges are not
 * known yet): a fitted plot with Equal aspect covers FIT_SHARE * min(q, 1 / q) of it (covered-area.js); otherwise the part
 * as last measured. The follow pass after the redraw corrects it.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @param {number} w
 * @param {number} h
 * @returns {number} NaN when the plot area is empty
 */
export function prefitArea(gd, settings, w, h) {
  if (!(w > 0 && h > 0)) return NaN;
  const fl = gd._fullLayout;
  if (fl && fl.scene) return coveredArea3D(w, h, fl.scene.aspectratio);
  const equal = !!(fl && fl.yaxis && fl.yaxis.scaleanchor) && !settings.viewport2D;
  const share = equal ? predictedEqualShare(extentsOf(gd), w, h) : null;
  if (share) return coveredArea(w, h, share);
  const last = FRACTIONS.get(gd);
  return w * h * (last > 0 ? last : 1);
}

/**
 * A size the user set (slider or number box): the automatic opacity reads it, also while the slider is dragged.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @param {Function} [skip] - traces that are not points (autoPointCount)
 */
export function followManualSize(gd, settings, skip) {
  if (settings.autoPointOpacity) applyAutoPointStyle(settings, autoPointCount(gd, settings, skip), pointStyleBase(), plotArea(gd, settings));
}

/**
 * The graph is drawn: follow the depth-blending status of a 3D scene (blend-fallback.js), then style for the area it has now.
 * @param {HTMLElement} gd
 * @param {Object} settings
 * @param {Function} followView - the debounced style pass
 */
export function startFollowing(gd, settings, followView) {
  followBlendFallback(gd, settings, followView);
  followView();
}

/** An automatic size or opacity restyle of `gd` has ended (gd.__azRestyling counts those running): a waiting export looks again. */
export function restyleDone(gd) {
  gd.__azRestyling -= 1;
  notifySettle();
}

/**
 * A trailing debounce: `run` once, `delay` ms after the last call.
 * @param {Function} run
 * @param {number} [delay]
 * @returns {Function & {cancel: Function}}
 */
export function debounced(run, delay = VIEW_STYLE_DELAY) {
  let timer = null;
  const call = () => {
    if (timer !== null) clearTimeout(timer);
    timer = setTimeout(() => { timer = null; try { run(); } finally { notifySettle(); } }, delay);
  };
  call.cancel = () => { const was = timer !== null; if (was) clearTimeout(timer); timer = null; if (was) notifySettle(); };
  call.pending = () => timer !== null;      // a call is waiting out its delay (the export waits for none)
  // run the waiting call now, without the rest of its delay (a resize wants the style of the area it was fitted to at once)
  call.flush = () => { if (timer === null) return; clearTimeout(timer); timer = null; try { run(); } finally { notifySettle(); } };
  return call;
}
