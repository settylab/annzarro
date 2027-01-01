/**
 * The figure of an image export, settled in a fixed order (design-091-headless-export.md, Amendment 4, D2): what a first draw of the
 * panel's saved view at the export's size comes to. Run on the copy a FULL export draws off screen (utils/plot-export.js fullImage) and,
 * for the headless export, on the graph it stages: one function, so the two cannot differ.
 *
 * After the `newPlot` of the copy at `width` x `height`, each step awaited, none read from the window:
 *   1. the legends: columns to their fixed point (legend-options.js), then a legend below the plot to its fixed point (legend-below.js);
 *      both again when the second moved the first, at most 3 rounds;
 *   2. the saved view's ranges again when the legends moved the axes (`gd.__azExportRanges`, W1), then the fit bounds for the axis lengths
 *      the copy has now (axis-fit.js, `gd.__azExportBounds`, at most 3 passes), and the ranges again if they moved the axes;
 *   3. the scale bar for the copy's x range (`gd.__azExportScaleBar`);
 *   4. the automatic point size and opacity for the copy's plot area and ranges (`gd.__azExportMarkers`).
 * The legend goes first because it changes the plot area; the bounds follow because they depend on the axis lengths; the markers go last
 * because they depend on area and ranges and change neither.
 *
 * A hook that throws is a warning: the figure is made without that step, as an export always was.
 */
import { syncLegendColumns } from './legend-options.js';
import { settleBelowLegend } from './legend-below.js';

/** Rounds of columns then below-legend: the second can move the first (the legend's height moves the axes). */
const LEGEND_ROUNDS = 3;

const lengths = (graph) => {
    const fl = graph && graph._fullLayout;
    return fl && fl.xaxis && fl.yaxis ? [fl.xaxis._length, fl.yaxis._length] : [0, 0];
};

async function step(source, hook, graph, what, still) {
    if (!source || typeof source[hook] !== 'function') return;
    try { await source[hook](graph, still); } catch (err) { console.warn(`Export ${what} not updated:`, err && err.message); }
}

/**
 * Settle the figure `graph` (drawn at the export's size) in the fixed order.
 * @param {HTMLElement} graph - the copy, or the staged graph
 * @param {HTMLElement} source - the live graph: it holds the panel's hooks and the extents of its points
 * @param {{settings: Object, points: Object}} [still] - what the hooks read of the live graph, kept as the figure's data were copied (`__azExportStill`): the user goes on while the copy is drawn
 */
export async function settleExportFigure(graph, source, still) {
    // the saved view's ranges again when a step moved the axes by a pixel or more: the saved rectangle is the input each time
    let seen = lengths(graph);
    const ranges = async () => {
        const now = lengths(graph);
        if (Math.abs(now[0] - seen[0]) < 1 && Math.abs(now[1] - seen[1]) < 1) return;
        await step(source, '__azExportRanges', graph, 'ranges', still);
        seen = lengths(graph);
    };
    for (let round = 0; round < LEGEND_ROUNDS; round++) {
        await syncLegendColumns(graph);
        if (!await settleBelowLegend(graph)) break;      // the columns again only when the legend below moved
    }
    await ranges();
    await step(source, '__azExportBounds', graph, 'bounds', still);
    await ranges();
    await step(source, '__azExportScaleBar', graph, 'scale bar', still);
    await step(source, '__azExportMarkers', graph, 'point size and opacity', still);
}
