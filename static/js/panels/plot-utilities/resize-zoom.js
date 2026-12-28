/**
 * A zoomed plot under Equal aspect keeps its centre and its data units per pixel while it is resized (zoom-for-size.js
 * rangesForSize). The ranges for the new plot area go into the fit's own relayout (resizeKeys), so a resize step is one relayout
 * and not a fit followed by a second one that restores the zoom. If the plot area came out other than predicted, afterFit makes
 * the second relayout after all.
 */
import { predictedLengths, resizeBounds } from './axis-fit.js';
import { drawKeys } from './plot-make-helper.js';
import { rangesForSize, askForSize } from './zoom-for-size.js';
import { noteFitCost } from './resize-stretch.js';

const STARTED = new WeakMap();  // graph -> when its fit was asked for (resizeKeys), until afterFit has timed it
const BEFORE = new WeakMap();   // graph -> the zoom it had when the fit was asked for, until afterFit has checked it

/**
 * The relayout keys of a resize fit: the axes' bounds (axis-fit.js resizeBounds) and, for a zoom under Equal aspect, the ranges that
 * show it at the plot area the fit will give.
 * @param {HTMLElement} gd
 * @returns {Object} relayout keys
 */
export function resizeKeys(gd) {
    STARTED.set(gd, performance.now());
    const keys = resizeBounds(gd);
    const fl = gd._fullLayout;
    const lengths = predictedLengths(gd);
    if (!gd.__azZoom || !lengths || !fl || !fl.yaxis) return keys;
    const kept = rangesForSize(gd.__azZoom, { xaxis: { _length: lengths.x }, yaxis: { _length: lengths.y, scaleanchor: fl.yaxis.scaleanchor } });
    if (kept) BEFORE.set(gd, gd.__azZoom);
    return { ...keys, ...askForSize(gd, kept) };
}

/**
 * After the fit: how long it took (resize-stretch.js decides on it), and, when the plot area is not the one predicted, the zoom shown at
 * the one it has.
 * @param {HTMLElement} gd
 */
export function afterFit(gd) {
    if (STARTED.has(gd)) { noteFitCost(gd, performance.now() - STARTED.get(gd)); STARTED.delete(gd); }
    const zoom = BEFORE.get(gd);
    if (!zoom) return;
    BEFORE.delete(gd);
    const fl = gd._fullLayout;
    const kept = rangesForSize(zoom, fl);
    const off = kept && ['x', 'y'].some((a, i) => Math.abs(kept[`${a}axis.range`][0] - fl[`${a}axis`].range[0]) > Math.abs(zoom.perPixel[i]) / 100);
    if (off) drawKeys(gd, askForSize(gd, kept));
}
