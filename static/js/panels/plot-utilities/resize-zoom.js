/**
 * A zoomed plot under Equal aspect keeps its centre and its data units per pixel while it is resized (plot-make-helper.js
 * rangesForSize). The ranges for the new plot area go into the fit's own relayout (resizeKeys), so a resize step is one relayout
 * and not a fit followed by a second one that restores the zoom. If the plot area came out other than predicted, keepZoom makes
 * the second relayout after all.
 */
import { predictedLengths, resizeBounds } from './axis-fit.js';
import { rangesForSize } from './plot-make-helper.js';

const BEFORE = new WeakMap();   // graph -> the zoom it had when the fit was asked for, until keepZoom has checked it

/**
 * The relayout keys of a resize fit: the axes' bounds (axis-fit.js resizeBounds) and, for a zoom under Equal aspect, the ranges that
 * show it at the plot area the fit will give.
 * @param {HTMLElement} gd
 * @returns {Object} relayout keys
 */
export function resizeKeys(gd) {
    const keys = resizeBounds(gd);
    const fl = gd._fullLayout;
    const lengths = predictedLengths(gd);
    if (!gd.__azZoom || !lengths || !fl || !fl.yaxis) return keys;
    const kept = rangesForSize(gd.__azZoom, { xaxis: { _length: lengths.x }, yaxis: { _length: lengths.y, scaleanchor: fl.yaxis.scaleanchor } });
    if (kept) BEFORE.set(gd, gd.__azZoom);
    return { ...keys, ...kept };
}

/**
 * After the fit: when the plot area is not the one predicted, show the zoom at the one it has.
 * @param {HTMLElement} gd
 */
export function keepZoom(gd) {
    const zoom = BEFORE.get(gd);
    if (!zoom) return;
    BEFORE.delete(gd);
    const fl = gd._fullLayout;
    const kept = rangesForSize(zoom, fl);
    const off = kept && ['x', 'y'].some((a, i) => Math.abs(kept[`${a}axis.range`][0] - fl[`${a}axis`].range[0]) > Math.abs(zoom.perPixel[i]) / 100);
    if (off) Promise.resolve(Plotly.relayout(gd, kept)).catch(() => {});
}
