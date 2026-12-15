/**
 * The CSV of a Venn or UpSet (design-sets-order-ux.md 4, item 5): one row for each region, not the raw grid. A column for each set, named
 * by the set (1 in it, 0 out of it), then the degree, the cells, the fraction of the cells shown and, when the bars are coloured by a
 * statistic, that statistic; a last column says whether the region is drawn (an UpSet draws the largest). The regions drawn come first,
 * in the order shown, then those the minimum size and Show top left out. A second block names each set with its cells and the cells it
 * counts as out because they have no value, and the cells in no set.
 *
 * Pure, so Node tests cover it. The words come from utils/vocabulary-set-order.js.
 */
import { tableCsv } from './count-plot-model.js';
import { SET_CSV } from './vocabulary-set-order.js';

/** A set's column title: its name, with its letter when two sets read the same. */
function titles(sets) {
    const count = new Map();
    for (const s of sets) count.set(s.name, (count.get(s.name) || 0) + 1);
    return sets.map((s) => (count.get(s.name) > 1 ? `${s.name} (${s.letter})` : s.name));
}

/**
 * @param {Object} plot - the SetPlot (utils/set-plot-model.js `setPlotModel`)
 * @returns {Array<Array<string|number|null>>} the first block, headers first, then an empty row, then the second block
 */
// export-unused-ok: the rows of the CSV; Node tests read them
export function setsCsvRows(plot) {
    const names = titles(plot.sets);
    const colored = !!plot.color;
    const drawn = new Set(plot.shown);
    const rest = plot.regions.map((_, i) => i).filter((i) => !drawn.has(i)).sort((a, b) => plot.regions[b].count - plot.regions[a].count || a - b);
    const rows = [[...names, SET_CSV.degree, SET_CSV.cells, SET_CSV.share, ...(colored ? [plot.color.label] : []), SET_CSV.drawn]];
    for (const [i, isDrawn] of [...plot.shown.map((i) => [i, 1]), ...rest.map((i) => [i, 0])]) {
        const r = plot.regions[i];
        rows.push([...Array.from(r.key, (v) => (v ? 1 : 0)), r.degree, r.count, r.share, ...(colored ? [r.color] : []), isDrawn]);
    }
    rows.push([], [SET_CSV.set, SET_CSV.cells, SET_CSV.noValue]);
    plot.sets.forEach((s, j) => rows.push([names[j], s.size, s.noValue]));
    rows.push([SET_CSV.inNone, plot.inNone, null], [SET_CSV.shown, plot.universe, null]);
    return rows;
}

/** The CSV text of a SetPlot: the blocks as `setsCsvRows` has them, the gap between them an empty line. */
export function setsCsv(plot) {
    return tableCsv(setsCsvRows(plot));
}
