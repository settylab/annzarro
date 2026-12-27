/**
 * The figure of an image export of a Cell or Gene Plot: the first draw of the panel's saved view at the export's size, not the tile it
 * lives in (design-091-headless-export.md, Amendment 4, D1 to D3). `gd.__azExportFigure()` is what `fullImage` (utils/plot-export.js)
 * draws; `gd.__azExportRanges(copy)` puts the saved view's ranges on the copy again once a legend or the bounds moved its axes.
 *
 * The figure is the live graph's data and its layout minus what the tile and its window left in it (`exportLayout`, the stopgap for a
 * type whose first-draw builder is not separable from its panel; plot-make-helper.js generateLayout is the builder of the layout, and
 * every setting the menus add after it is in gd.layout):
 *   W1  the ranges: the saved rectangle of `settings.viewport2D` as saved, never the ranges Plotly drew on the tile (under Equal aspect
 *       the tile's widening of it); a fitted plot is fitted. Plotly's own constraint widens the rectangle for the copy: the saved
 *       rectangle whole, centred, at the export's aspect (`equalAspectRanges` is the formula, held against Plotly by the tests).
 *   W4  a legend below the plot starts at its position's base `legend.y` (settleBelowLegend then finds the fixed point for the copy).
 *   W5  what the legend columns left on the tile: the margins they set and their record, `meta.azColPlaced`, the other legends,
 *       the traces' `legend` and cut `name`: the copy is planned again from the full names and its own width.
 * W2 (the fit bounds) and W3 (automatic size and opacity) are derived on the drawn copy (utils/export-figure.js).
 */
import { copyObjects, copyLayout } from '../../utils/plot-export.js';
import { LEGEND_POSITIONS } from '../../utils/legend-options.js';
import { isBelowLegend } from '../../utils/legend-below.js';
import { viewportFitsAxes, orientRange, isFlipped, autorangeValue, drawKeys } from './plot-make-helper.js';

/**
 * W1: the ranges Plotly gives a saved rectangle on a `w` x `h` px plot area under Equal aspect: the rectangle shown whole, centred, at
 * the plot's aspect, widened on one axis only as far as that needs; an axis keeps the direction it runs (flipped or not).
 * @param {number[]} xrange - [x0, x1]
 * @param {number[]} yrange - [y0, y1]
 * @param {number} w - the x axis' length in px
 * @param {number} h - the y axis' length in px
 * @returns {{x: number[], y: number[]}}
 */
export function equalAspectRanges(xrange, yrange, w, h) { // export-unused-ok: the formula Plotly's constraint is held to (Node and browser tests)
    const [x0, x1] = xrange, [y0, y1] = yrange;
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const u = Math.max(Math.abs(x1 - x0) / w, Math.abs(y1 - y0) / h);          // data units per px
    const sx = x1 < x0 ? -1 : 1, sy = y1 < y0 ? -1 : 1;
    return { x: [cx - sx * u * w / 2, cx + sx * u * w / 2], y: [cy - sy * u * h / 2, cy + sy * u * h / 2] };
}

/** The axes' ranges the saved view asks for: keys of a layout (or of a relayout, with `prefix`), or null when the view is fitted. */
export function savedRanges(settings) {
    if (!settings || settings.z || !viewportFitsAxes(settings)) return null;
    const v = settings.viewport2D;
    const out = {};
    if (Array.isArray(v.xrange)) out.x = orientRange(v.xrange, isFlipped(settings, 'x'));
    if (Array.isArray(v.yrange)) out.y = orientRange(v.yrange, isFlipped(settings, 'y'));
    return out;
}

/**
 * A copy of `layout` from which the tile and its window have gone (W1, W4, W5 above). The input is not changed.
 * @param {Object} layout - the live graph's layout
 * @param {Object} settings - the panel's settings
 * @returns {Object}
 */
export function exportLayout(layout, settings) { // export-unused-ok: exportFigure uses it; the Node tests hold its rules
    const out = copyLayout(layout);
    // W1
    if (!(settings && settings.z)) {
        const saved = savedRanges(settings);
        for (const axis of ['x', 'y']) {
            const ax = out[`${axis}axis`];
            if (!ax) continue;
            if (saved && saved[axis]) { ax.range = saved[axis]; ax.autorange = false; }
            else { delete ax.range; ax.autorange = autorangeValue(settings, axis); }
        }
    }
    // W5: the columns' margins, their record and the legends after the first
    const meta = out.meta ? { ...out.meta } : null;
    const placed = !!(meta && meta.azColPlaced);
    if (meta && meta.azColMargin) {
        const margin = { ...(out.margin || {}) };
        for (const [side, was] of Object.entries(meta.azColMargin)) if (was && margin[side] === was.set) margin[side] = was.base;
        out.margin = margin;
    }
    if (meta) { delete meta.azColMargin; delete meta.azColPlaced; out.meta = meta; }
    for (const key of Object.keys(out)) if (/^legend[2-9]\d*$/.test(key)) delete out[key];
    // W4, and the first legend's place where the columns had moved it
    const pos = (meta && meta.azLegendPosition) || 'right';
    const base = LEGEND_POSITIONS[pos] || LEGEND_POSITIONS.right;
    if (out.legend && (placed || isBelowLegend(layout))) {
        out.legend = { ...out.legend, ...(placed ? { x: base.x, xanchor: base.xanchor, yanchor: base.yanchor, orientation: base.orientation } : {}) };
        if (pos === 'bottom' || (placed && pos !== 'bottom')) out.legend.y = base.y;
    }
    return out;
}

/**
 * The first draw of the saved view: the data of the live graph (the arrays are shared, as an export always did) with the legend
 * columns' cut names and places taken off, and the layout of `exportLayout`.
 * @param {HTMLElement} gd - the live graph
 * @param {Object} settings - the panel's settings
 * @returns {{data: Object[], layout: Object}}
 */
export function exportFigure(gd, settings) {
    const data = (gd.data || []).map((trace) => {
        const t = copyObjects(trace);
        if (t && t.azName !== undefined && t.azName !== t.name) t.name = t.azName;
        if (t && t.legend !== undefined) delete t.legend;
        return t;
    });
    return { data, layout: exportLayout(gd.layout, settings) };
}

/**
 * Put the saved view's ranges on the copy again (W1): a legend or the bounds changed the axes' lengths, and under Equal aspect Plotly
 * widens the saved rectangle for the lengths the copy has now.
 * @param {HTMLElement} copy - the drawn copy
 * @param {Object} settings
 */
export async function exportRanges(copy, settings) {
    const saved = savedRanges(settings);
    const fl = copy && copy._fullLayout;
    if (!saved || !saved.x || !saved.y || !fl || !fl.yaxis || fl.yaxis.scaleanchor !== 'x') return;
    await drawKeys(copy, { 'xaxis.range': saved.x, 'yaxis.range': saved.y });
}
