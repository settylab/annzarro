/**
 * A legend below the plot sits below the x-axis tick labels and title.
 *
 * Plotly places a legend as a fraction of the plot's height from the axes'
 * bottom edge, but the tick labels and the axis title below the axes take a
 * fixed number of pixels, so no fraction clears them at every panel height:
 * -15% of a short plot is less than the labels and the title, and the legend
 * lands on them. This turns the pixel offset of the axis text's bottom into the
 * fraction for the plot as drawn, after every Plotly draw (`plotly_afterplot`,
 * which a resize also ends in). The offset comes from where Plotly drew the
 * x-axis title; without one, from a fixed estimate. The legend's own height is
 * room Plotly's automargin makes below it.
 *
 * Plotly 2.20 has no `legend.yref: 'container'` (the schema lists it for
 * another object), hence the px-to-fraction step.
 *
 * `isBelowLegend` and `belowLegendY` are pure;
 * annzarro/tests/js/legend-below.test.mjs runs them in Node.
 */

/** Room (px) the x-axis tick labels and title take when none is measurable, and the gap left under them. */
export const AXIS_TEXT_ESTIMATE = 60;
export const GAP = 8;

/**
 * Whether a layout's legend is the one hanging below the axes (a bottom legend): the horizontal one, or the
 * first of several columns (legend-options.js), whose other legends follow its y.
 */
export function isBelowLegend(layout) {
    const lg = layout && layout.legend;
    const columns = !!(layout && layout.meta && layout.meta.azLegendColumns > 1);
    return !!lg && (lg.orientation === 'h' || columns) && lg.yanchor === 'top' && typeof lg.y === 'number' && lg.y <= 0.5;
}

/** The `legend.y` (paper fraction, negative) that puts the legend's top `offsetPx` below the axes of a plot `plotH` px high. */
export function belowLegendY(offsetPx, plotH) {
    if (!Number.isFinite(offsetPx) || !Number.isFinite(plotH) || plotH <= 0) return null;
    return Math.round((-offsetPx / plotH) * 10000) / 10000;
}

/** Px from the axes' bottom edge to the bottom of what is drawn under them (the x-axis title, else an estimate). */
function axisTextDepth(gd, size) {
    const title = gd.querySelector && gd.querySelector('.g-xtitle');
    if (title && title.getBoundingClientRect) {
        const g = gd.getBoundingClientRect(), t = title.getBoundingClientRect();
        const depth = t.bottom - g.top - (size.t + size.h);
        if (Number.isFinite(depth) && depth > 0) return depth;
    }
    return AXIS_TEXT_ESTIMATE;
}

let _setting = new WeakSet();

/** The one relayout of the legend's place. */
const putLegendY = (gd, want) => Promise.resolve(Plotly.relayout(gd, { 'legend.y': want }));

/** Passes after one relayout until the legend stops moving (each pass moves the axes, which moves the fraction). */
const MAX_PASSES = 10;

/**
 * Put a bottom legend below the axis text, as drawn. Relayouts only when the fraction changes, and looks
 * again once the relayout is done: its own draw ends before it resolves, while the flag below still holds,
 * so that draw's check was skipped and the legend stayed where the axes were before they moved.
 */
export function syncBelowLegend(gd, pass = 0, depth = null) {
    const L = gd && gd._fullLayout;
    if (!L || !L._size || !isBelowLegend(gd.layout) || _setting.has(gd) || typeof Plotly === 'undefined') return;
    // The depth of the axis text is measured once, when the draw is fresh. A relayout of the legend moves the axes (automargin) but
    // Plotly leaves the tick labels and the title where they were drawn, so a measure after it (title bottom less axes bottom)
    // grows by the axes' move each pass and the loop chased it to its cap, ending where a first draw does not (at some plot
    // heights 27 px lower, in the live path of Plot Options). The text itself does not change size in the loop.
    const measured = depth === null ? axisTextDepth(gd, L._size) : depth;
    const want = belowLegendY(measured + GAP, L._size.h);
    // to the fixed point itself (want is rounded to 1e-4): stopping within 0.002 left the legend, and with it the
    // automargin and an Equal aspect range, where the path of edits had brought it, not where a fresh draw puts it
    if (want === null || Math.abs(want - gd.layout.legend.y) < 1e-6) return;
    _setting.add(gd);
    putLegendY(gd, want).catch(() => {}).finally(() => {
        _setting.delete(gd);
        if (pass + 1 < MAX_PASSES) syncBelowLegend(gd, pass + 1, measured);
    });
}

/**
 * The same placing, awaited, for a graph nobody watches (an export's copy, which starts where a first draw starts): to the fixed point
 * of `legend.y`, at most MAX_PASSES relayouts, the depth of the axis text measured once. Resolves whether the legend moved.
 * @param {HTMLElement} gd
 * @returns {Promise<boolean>}
 */
export async function settleBelowLegend(gd) {
    if (!gd || !gd._fullLayout || !gd._fullLayout._size || !isBelowLegend(gd.layout) || typeof Plotly === 'undefined') return false;
    const depth = axisTextDepth(gd, gd._fullLayout._size);
    let moved = false;
    for (let pass = 0; pass < MAX_PASSES; pass++) {
        const want = belowLegendY(depth + GAP, gd._fullLayout._size.h);
        if (want === null || Math.abs(want - gd.layout.legend.y) < 1e-6) break;
        await putLegendY(gd, want);
        moved = true;
    }
    return moved;
}

/** Per graph, its redraw listener (Plotly.purge drops listeners, so each draw sets it afresh). */
const _listeners = new WeakMap();

/** Place a bottom legend now and after every redraw of the graph. */
export function watchBelowLegend(gd) {
    if (!gd) return;
    syncBelowLegend(gd);
    if (typeof gd.on !== 'function') return;
    let fn = _listeners.get(gd);
    if (fn && typeof gd.removeListener === 'function') gd.removeListener('plotly_afterplot', fn);
    fn = () => syncBelowLegend(gd);
    _listeners.set(gd, fn);
    gd.on('plotly_afterplot', fn);
}
