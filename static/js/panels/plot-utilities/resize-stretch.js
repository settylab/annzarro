/**
 * A large plot follows a continuous resize by stretching the picture it has (a CSS scale of Plotly's
 * .plot-container), not by a relayout per step: a relayout of a size change is a full layout replot
 * (about 24 ms), the stretch costs nothing. listeners.js fits once, when the size has been still for
 * SETTLE_MS, and clears the stretch after that fit. Under Equal aspect the scale is uniform (the
 * picture fitted into the new box, as object-fit: contain), as its axes keep one scale.
 */

export const SETTLE_MS = 130;

const _overflow = new WeakMap();   // graph -> its overflow before the stretch, while one is on screen

/** The element that holds the drawn picture. */
function picture(gd) {
    return gd.querySelector(':scope > .plot-container');
}

/**
 * Whether this graph follows a resize by stretching: a drawn large 2D plot.
 * @param {HTMLElement} gd
 * @returns {boolean}
 */
export function stretches(gd) {
    return !!(gd && gd.__isLarge && gd._fullLayout && gd._fullLayout.width && gd._fullLayout.height && !gd._fullLayout.scene);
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
