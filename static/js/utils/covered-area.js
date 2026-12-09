/**
 * The area the points of a 2D plot cover (design-091-auto-opacity.md 2a), for the automatic size and opacity.
 *
 * Under Equal aspect Plotly keeps the plot rectangle and widens one axis' range, so the cells fill only part of
 * w * h (square data in the 660 x 332 reference panel cover half of it). Size and opacity then underestimate the
 * density. The area is the share of the plot the points' bounding box covers, clipped to the plot:
 *
 *   share  = fx * fy,   fx = overlap([lo, hi], x range) / length(x range)   (same for y)
 *   A_cov  = w * h * min(1, share / FIT_SHARE)
 *
 * FIT_SHARE is the share of a fitted plot without Equal aspect (the axis fit shows the extent plus 5% on each side:
 * 1 / 1.1^2). Dividing by it keeps the calibration: a fitted plot, and a view zoomed inside the data, give exactly
 * w * h, so the sizes there do not move. What moves: Equal aspect, and a view that shows empty space past the data's
 * edge. No point is read: the extents are the ones the axis fit keeps.
 */

// What the axis fit knows (panels/plot-utilities/axis-fit.js registers it when it loads): the extents each graph is fitted to, and the margin
// the fit adds. utils/ may not import panels, so the module hands them over.
let AXIS_FIT = null;

/** Register the axis fit: {extentsOf(gd), fitMargin(span, length)}. */
export function registerAxisFit(fit) {
  AXIS_FIT = fit;
}

/** The extents of the points a graph is fitted to ({x, y}, each {lo, hi, category}), or undefined. */
export function extentsOf(gd) {
  return AXIS_FIT && gd ? AXIS_FIT.extentsOf(gd) : undefined;
}

/** The share of a fitted plot (the extent plus 5% each side) that the points cover: 1 / 1.1^2. */
// export-unused-ok: held by the Node tests
export const FIT_SHARE = 1 / (1.1 * 1.1);

/**
 * The fraction of an axis range an extent covers: 1 when nothing is known (no extent, a category or constant axis, a range
 * that is not a pair of numbers), else overlap / length, from 0 to 1.
 * @param {?{lo: number, hi: number, category?: boolean}} extent
 * @param {?number[]} range
 * @returns {number}
 */
// export-unused-ok: held by the Node tests
export function axisShare(extent, range) {
  if (!extent || extent.category || !Array.isArray(range)) return 1;
  const r0 = Math.min(range[0], range[1]);
  const r1 = Math.max(range[0], range[1]);
  const len = r1 - r0;
  if (!(len > 0) || !(extent.hi > extent.lo) || !Number.isFinite(extent.lo) || !Number.isFinite(extent.hi)) return 1;
  const overlap = Math.min(extent.hi, r1) - Math.max(extent.lo, r0);
  return Math.min(1, Math.max(0, overlap / len));
}

/**
 * The share of the plot rectangle the points' bounding box covers.
 * @param {?{x: ?Object, y: ?Object}} extents - as axis-fit.js fitExtents gives them
 * @param {?number[]} xrange
 * @param {?number[]} yrange
 * @returns {number} 0 to 1
 */
export function coveredShare(extents, xrange, yrange) {
  if (!extents) return 1;
  return axisShare(extents.x, xrange) * axisShare(extents.y, yrange);
}

/**
 * The area the points cover: the plot rectangle times min(1, share / FIT_SHARE).
 * @param {number} w - plot area width in CSS px
 * @param {number} h
 * @param {number} share - coveredShare, or a predicted one; not a number: the whole rectangle
 * @param {number} [fit] - the share a fitted plot of this size has (fittedShare); FIT_SHARE
 * @returns {number}
 */
export function coveredArea(w, h, share, fit = FIT_SHARE) {
  const rect = w * h;
  if (!(share > 0)) return rect;
  const ratio = share / fit;
  return ratio >= 1 - 1e-9 ? rect : rect * ratio;     // a fitted plot is the whole rectangle, whatever the float noise
}

/**
 * The share of a plot of `w` x `h` px that a fitted Equal-aspect view covers, before Plotly has drawn it (the resize about
 * to happen): FIT_SHARE * min(q, 1 / q), q = (w / h) / (dx / dy) of the padded extent. Null without a usable extent.
 * @param {?{x: ?Object, y: ?Object}} extents
 * @param {number} w
 * @param {number} h
 * @returns {?number}
 */
export function predictedEqualShare(extents, w, h) {
  const x = extents && extents.x, y = extents && extents.y;
  if (!x || !y || x.category || y.category || !(x.hi > x.lo) || !(y.hi > y.lo) || !(w > 0) || !(h > 0)) return null;
  const q = (w / h) / ((x.hi - x.lo) / (y.hi - y.lo));
  return FIT_SHARE * Math.min(q, 1 / q);
}

/**
 * The share a fitted plot of `w` x `h` px has: 1 / 1.1^2 where the axis fit adds 5% each side, a little less on an axis shorter
 * than the marker's room (axis-fit.js fitMargin gives it more). The share that is "the whole rectangle".
 * @param {?{x: ?Object, y: ?Object}} extents
 * @param {number} w
 * @param {number} h
 * @returns {number}
 */
export function fittedShare(extents, w, h) {
  const one = (e, length) => {
    if (!e || e.category || !(e.hi > e.lo)) return 1;
    const span = e.hi - e.lo;
    return span / (span + 2 * (AXIS_FIT ? AXIS_FIT.fitMargin(span, length) : 0.05 * span));
  };
  return extents ? one(extents.x, w) * one(extents.y, h) : FIT_SHARE;
}
