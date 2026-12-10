/**
 * A plot that is costly to redraw follows a continuous resize by stretching the picture it has (a CSS scale of Plotly's
 * .plot-container), not by a relayout per step: a relayout of a size change is a full layout replot (about 14 ms for 8,000
 * points, 24 ms and more for a large plot), the stretch costs nothing. Two such plots side by side exceed a frame, and the second
 * lands at the frame's edge, so one of them looks choppy. listeners.js fits once, when the size has been still for SETTLE_MS, and
 * clears the stretch after that fit; resize-zoom.js measures each fit (noteFitCost). Under Equal aspect the scale is uniform
 * (the picture fitted into the new box, as object-fit: contain), as its axes keep one scale. A cheap plot keeps its live fit.
 */

export const SETTLE_MS = 130;

const _overflow = new WeakMap();   // graph -> its overflow before the stretch, while one is on screen

/** The element that holds the drawn picture. */
function picture(gd) {
    return gd.querySelector(':scope > .plot-container');
}

// export-unused-ok: held by the Node tests
export const COST_LIMIT_MS = 8;   // a fit that took longer than this is stretched through the next resize
// export-unused-ok: held by the Node tests
export const POINT_FLOOR = 1000;  // below this many points a fit is Plotly's fixed layout work, which the stretch would only delay

const _cost = new WeakMap();      // graph -> how long its last fit took (ms)

/** Remember how long the graph's last fit took. */
export function noteFitCost(gd, ms) {
    _cost.set(gd, ms);
}

/**
 * Whether a resize is followed by a stretch: always for a large plot, never for a 3D or an undrawn one, and for the rest by the cost
 * of the last fit (by the number of points before there was one), unless there are too few points for the stretch to matter.
 * @param {{drawn: boolean, flat: boolean, large: boolean, points: number, cost: (number|undefined)}} state
 * @returns {boolean}
 */
// export-unused-ok: held by the Node tests
export function stretchDecision({ drawn, flat, large, points, cost }) {
    if (!drawn || !flat) return false;
    if (large) return true;
    if (points < POINT_FLOOR) return false;
    return cost === undefined ? true : cost > COST_LIMIT_MS;
}

/**
 * Whether this graph follows the resize it is in by stretching.
 * @param {HTMLElement} gd
 * @returns {boolean}
 */
export function stretches(gd) {
    const full = gd && gd._fullLayout;
    if (!full) return false;
    const points = (gd.data || []).reduce((n, t) => n + ((t && t.x && t.x.length) || 0), 0);
    return stretchDecision({ drawn: !!(full.width && full.height), flat: !full.scene, large: !!gd.__isLarge, points, cost: _cost.get(gd) });
}

/**
 * The scale that takes the picture drawn at `full`'s size to a box of width x height: each side by its own ratio,
 * both by the smaller one under Equal aspect (the axes keep one scale, so the picture is fitted into the box).
 * @param {{width: number, height: number, yaxis?: {scaleanchor?: string}}} full - the graph's _fullLayout
 * @returns {{sx: number, sy: number}}
 */
// export-unused-ok: held by the Node tests
export function stretchScale(full, width, height) {
    const sx = width / full.width;
    const sy = height / full.height;
    if (full.yaxis && full.yaxis.scaleanchor === 'x') { const s = Math.min(sx, sy); return { sx: s, sy: s }; }
    return { sx, sy };
}

/**
 * Scale the picture to the container's size now.
 * @param {HTMLElement} gd
 * @returns {boolean} Whether a stretch is on screen.
 */
export function stretch(gd) {
    const el = picture(gd);
    const full = gd._fullLayout;
    if (!el || !full) return false;
    const width = gd.clientWidth;
    const height = gd.clientHeight;
    if (!(width > 0 && height > 0)) return false;
    const { sx, sy } = stretchScale(full, width, height);
    if (!_overflow.has(gd)) _overflow.set(gd, gd.style.overflow);
    gd.style.overflow = 'hidden';
    el.style.transformOrigin = '0 0';
    el.style.transform = `scale(${sx}, ${sy})`;
    return true;
}

/** Remove the stretch: the picture is drawn at the size it has. */
export function unstretch(gd) {
    if (!_overflow.has(gd)) return;
    const el = picture(gd);
    if (el) { el.style.transform = ''; el.style.transformOrigin = ''; }
    gd.style.overflow = _overflow.get(gd);
    _overflow.delete(gd);
}

/** Whether a stretch is on screen: the picture is scaled to a size the graph has not been laid out at yet. */
export function isStretched(gd) {
    return _overflow.has(gd);
}
