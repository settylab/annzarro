/**
 * A plot that is costly to redraw follows a continuous resize by stretching the picture it has (a CSS scale of Plotly's
 * .plot-container), not by a relayout per step: a relayout of a size change is a full layout replot (about 14 ms for 8,000
 * points, 24 ms and more for a large plot), the stretch costs nothing. Two such plots side by side exceed a frame, and the second
 * lands at the frame's edge, so one of them looks choppy. listeners.js fits once, when the size has been still for SETTLE_MS, and
 * clears the stretch after that fit; resize-zoom.js measures each fit (noteFitCost). Under Equal aspect the scale is uniform, as
 * its axes keep one scale, and the picture is shown where the fit will draw it (stretchPlace). A cheap plot keeps its live fit.
 */
import { extentsOf } from '../../utils/covered-area.js';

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
 * Where the picture drawn at `full`'s size goes in a box of width x height until the fit: a scale and a shift. Under Equal aspect
 * the middle of the plot area goes to the middle of the plot area the fit will give (the margins do not scale), at the scale the
 * fit will give: 1 for a zoom, which keeps its data units per pixel; for a whole view the one that fits the data's extents.
 * @param {Object} full - the graph's _fullLayout
 * @param {number} width
 * @param {number} height
 * @param {{zoomed: boolean, extents: ({x: Object, y: Object}|undefined)}} view
 * @returns {{sx: number, sy: number, tx: number, ty: number}}
 */
// export-unused-ok: held by the Node tests
export function stretchPlace(full, width, height, { zoomed, extents }) {
    const box = stretchScale(full, width, height);
    const size = full._size;
    if (!(full.yaxis && full.yaxis.scaleanchor === 'x') || !size) return { ...box, tx: 0, ty: 0 };
    const w = width - size.l - size.r, h = height - size.t - size.b;          // the plot area the fit will have
    if (!(w > 0 && h > 0 && size.w > 0 && size.h > 0)) return { ...box, tx: 0, ty: 0 };
    const span = (e) => (e && !e.category && e.hi > e.lo ? e.hi - e.lo : 0);
    const dx = span(extents && extents.x), dy = span(extents && extents.y);
    let s = 1;
    if (!zoomed) s = dx && dy ? Math.min(w / dx, h / dy) / Math.min(size.w / dx, size.h / dy) : Math.min(w / size.w, h / size.h);
    return { sx: s, sy: s, tx: size.l + w / 2 - s * (size.l + size.w / 2), ty: size.t + h / 2 - s * (size.t + size.h / 2) };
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
    const { sx, sy, tx, ty } = stretchPlace(full, width, height, { zoomed: !!gd.__azZoom, extents: extentsOf(gd) });
    if (!_overflow.has(gd)) _overflow.set(gd, gd.style.overflow);
    pausePointer(gd);
    gd.style.overflow = 'hidden';
    el.style.transformOrigin = '0 0';
    el.style.transform = `${tx || ty ? `translate(${tx}px, ${ty}px) ` : ''}scale(${sx}, ${sy})`;
    return true;
}

/** Remove the stretch: the picture is drawn at the size it has. */
export function unstretch(gd) {
    resumePointer(gd);
    if (!_overflow.has(gd)) return;
    const el = picture(gd);
    if (el) { el.style.transform = ''; el.style.transformOrigin = ''; }
    gd.style.overflow = _overflow.get(gd);
    _overflow.delete(gd);
}

const _paused = new WeakMap();     // graph -> its latest pause, while it takes nothing from the pointer
const _pausedAt = new WeakMap();   // graph -> when a pause began last

/**
 * From here the graph takes nothing from the pointer. Plotly, and the search for the point under it, work out the place by the axes as they
 * were laid out last, which is not the picture on screen: a click or a label would be of another point. `az-refitting` (styles.css) takes
 * the picture out of the pointer's reach and shows that it waits; a press under way ends as no click, zoom or pan, and a label goes.
 * Not for a 3D plot, which is not stretched and finds its points itself.
 */
function pausePointer(gd) {
    if (!gd.classList || !gd._fullLayout || gd._fullLayout.scene) return;
    const first = !_paused.has(gd);
    _paused.set(gd, {});
    if (!first) return;
    _pausedAt.set(gd, performance.now());
    gd.classList.add('az-refitting');
    if (gd._dragging) {                 // Plotly's own end of a press, with nothing pressed
        gd._dragging = false;
        document.dispatchEvent(new MouseEvent('mouseup'));
        for (const el of gd.querySelectorAll('.zoombox, .zoombox-corners')) el.remove();
    }
    gd.dispatchEvent(new Event('az-refitting'));
    gd.dispatchEvent(new MouseEvent('mouseleave'));      // a large plot's own label goes, as when the pointer leaves
    if (typeof Plotly !== 'undefined' && Plotly.Fx) Plotly.Fx.unhover(gd, { target: gd });
}

/**
 * The pointer counts again once the page has shown what is drawn now: after the second frame, so a click made while the page stood still,
 * at the picture before, is not taken for a place in the new one. It waits for no fit: one that fails leaves no plot without its pointer.
 */
function resumePointer(gd) {
    const pause = _paused.get(gd);
    if (!pause) return;
    requestAnimationFrame(() => requestAnimationFrame(() => {
        if (_paused.get(gd) !== pause) return;      // the next resize has begun
        _paused.delete(gd);
        gd.classList.remove('az-refitting');
    }));
}

/** A fit begins now (it draws at once): nothing from the pointer until its picture is on screen. */
export function pauseForFit(gd) {
    pausePointer(gd);
    resumePointer(gd);
}

/** Whether a pause has begun since `time` (an event's timeStamp): a press from before it is no click. */
export function pausedSince(gd, time) {
    return _pausedAt.get(gd) >= time;
}

/** Whether the graph takes nothing from the pointer now. */
export function pointerPaused(gd) {
    return _paused.has(gd);
}

/** Whether a stretch is on screen: the picture is scaled to a size the graph has not been laid out at yet. */
export function isStretched(gd) {
    return _overflow.has(gd);
}
