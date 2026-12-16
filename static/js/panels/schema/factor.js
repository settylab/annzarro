/**
 * The structure of a factor, once: the keys a Cell Grouping's factor and a Cell Count Plot's input (x, y, Color by, a value's factor) share.
 * A factor is a column the cells are grouped by: its `source` (a data reference), which levels are kept, how the rest is treated, and, for a
 * number, how it is binned. The Cell Grouping declares it as an object of its own (its `source` is the reference itself); the Cell Count Plot
 * declares each input as kind `factor` with these `keys` (design-0100-one-source.md section 4, rows C7, S5, E10).
 * Pure: no DOM.
 */
import { string, number, boolean, enumOf, list, object } from './vocabulary.js';
import { BINNING_METHODS, BINS_MIN, BINS_MAX, DEFAULT_BINS, DEFAULT_METHOD, EDGES_FROM, EDGES_WITHIN } from '../../utils/binning.js';
import { REST_VALUES } from '../../utils/cell-grouping.js';

/**
 * How a numeric source is cut into bins.
 * @param {{outside: string[], outsideDefault?: string, outsideDoc: string, edgesFrom: string, maxBins?: number}} where - `maxBins`: the most bins the owner takes (a grouping 1,000; a count plot the grid's limit); what the owner accepts beyond the shared part:
 *   the `outside` values (a grouping takes `clamp` only) and their default (the first), the sentence for it, and the default population of the edges
 */
export const binningOf = ({ outside, outsideDefault = outside[0], outsideDoc, edgesFrom, maxBins = BINS_MAX }) => object('How a numeric source is cut into bins. A field at its default is left out when stored.', {
    method: enumOf('How the bins are made: equal_count (equal numbers of cells), equal_width, log, manual (thresholds), categories (one bin per distinct value).', BINNING_METHODS, { default: DEFAULT_METHOD, family: 'binning' }),
    bins: number('Number of bins for equal_count (default 4), equal_width (10) or log (10).' + (maxBins > BINS_MAX ? ` ${maxBins} is the outer bound only: the page and Python bound each mode and axis by its own limit (modeLimits in count-plot-model.js, grid_limits in annzarro/core/cell_grid.py).` : ''), { integer: true, min: BINS_MIN, max: maxBins, defaultNote: `${Object.entries(DEFAULT_BINS).map(([m, n]) => `${m} ${n}`).join(', ')}`, plots: 'data', rule: ['bin.equal_width', 'bin.equal_count', 'bin.log'], param: 'bins' }),
    thresholds: list('For method manual: the bin edges, sorted ascending without duplicates (required for manual, at least one).', number('One edge.'), { plots: 'data', rule: 'bin.manual', param: 'thresholds' }),
    zero_bin: boolean('Put exact zeros in their own first bin (level @zero); under log-spaced bins it takes every value at or below 0. Ignored for categories.', { default: false , plots: 'data', rule: ['bin.equal_width', 'bin.equal_count', 'bin.log', 'bin.manual'], param: 'zero_bin' }),
    range: list('For equal_width and log: [low, high] with either side null for automatic. Low must be below high, and above 0 for log.', number('A bound, or null for automatic.', { nullable: true }), { plots: 'data', rule: ['bin.equal_width', 'bin.log'], param: 'range' }),
    outside: enumOf(outsideDoc, outside, { default: outsideDefault , plots: 'data', rule: ['bin.equal_width', 'bin.equal_count', 'bin.log'], param: 'outside' }),
    edges_from: enumOf('Compute the edges from all cells or from the cells shown (the cell subset). Not for manual.', EDGES_FROM, { default: edgesFrom , plots: 'data', rule: ['bin.equal_width', 'bin.equal_count', 'bin.log'], param: 'edges_from' }),
    edges_within: enumOf('kept: take the edges only among the cells that the factors above this one keep. For equal_count, equal_width and log.', EDGES_WITHIN, { default: EDGES_WITHIN[0] , plots: 'data', rule: ['bin.equal_width', 'bin.equal_count', 'bin.log'], param: 'edges_within' })
});

const FACTOR_COLORS = object('How the factor is coloured; the colours of the groups are drawn from these.', {
    palette: string('Name of a palette (a built-in one or one stored with the dataset).', { plots: 'look' }),
    overrides: object('Level id to CSS colour, for single levels.', {}, { open: true }),
    start: number('The colour of the default palette that the first level takes, so that factors do not repeat each other’s colours. Chosen by the app when a factor is added.', { integer: true, min: 0, max: 63, default: 0 , plots: 'look' })
});

/**
 * The keys of a factor other than its `source` (which is the owner's: a Cell Grouping's own kind, a Cell Count input's data reference).
 * @param {Object} binning - `binningOf(...)` of the owner
 */
export const factorKeys = (binning) => ({
    unticked: list('Level ids the user turned off for this factor; every other level, a later one too, is on.', string('A level id.'), { plots: 'data', rule: ['groups.build', 'grid.counts'], param: 'unticked' }),
    ticked: list('Level ids the user turned on; with `fixed` true the levels in neither list are off, otherwise on. Beside `levels` it wins.', string('A level id.'), { plots: 'data', rule: ['groups.build', 'grid.counts'], param: 'ticked' }),
    fixed: boolean('True: levels in neither `ticked` nor `unticked` start off (a fixed list). Written only when true.', { default: false , plots: 'data', rule: ['groups.build', 'grid.counts'], param: 'fixed' }),
    levels: list('An older link’s kept list of level ids, read as a fixed list of ticked levels. Prefer `ticked` with `fixed`.', string('A level id.'), { plots: 'data', rule: ['groups.build', 'grid.counts'], param: 'levels' }),
    rest: enumOf('What the levels that are not kept become: other (one group @other) or exclude (their cells are left out).', REST_VALUES, { default: 'other' , plots: 'data', rule: ['groups.build', 'grid.counts'], param: 'rest' }),
    labels: object('Level id to the display name the user gave that level.', {}, { open: true }),
    binning,
    colors: FACTOR_COLORS
});
