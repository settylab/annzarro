/**
 * The Cell Count's page math as a shared vector file: what the page computes for the table of a grid, a bar's height, the order of
 * its levels, a colour scale's range, the regions of a set plot, a density's bandwidth and smoothing, and a pie's thin slices.
 * The Python reference (annzarro/agent/plotspec/reference/counts.py) is held to annzarro/tests/data/reference_counts_vectors.json by
 * annzarro/tests/agent/plotspec/test_reference_counts.py, which also asserts that every edge named below is reached.
 *
 * Every number here is written by the page's own pure code:
 *   utils/count-plot-model.js (countTable, heightValues, heightChoiceValues, axisOrder, baseOrder),
 *   utils/set-plot-model.js (setPlotModel) and utils/set-order.js (displayOrder),
 *   utils/cell-gene-order.js (createCellGeneOrder, with a clustering stand-in that is never asked: groups are ordered by size, not clustered),
 *   panels/cell-count/colour.js (scaleKeys, scaleFallbackOf), utils/kde.js (bandwidthOf, smooth1, smooth2), utils/pie-slices.js (pieMarks).
 * No stand-in replaces the page's functions that compute a number; the one stand-in is the `never` clustering above, which the code is never
 * asked. The derivations made here, not by the page (writer glue):
 *   - `cells` of a top-level vector: the cells of the grid that reach the table, found by looking each level up in the table's own levels
 *     (the page walks them with its level maps);
 *   - the rank of a set's name (`name_rank`): the page's own `displayOrder` is asked about each pair of names (forward and reversed) and the
 *     distinct names are numbered in the order it gives; the collator itself is never reimplemented, in Node it is ICU's, as in the browser;
 *   - the density axes (`density_axes`): n, the sample SD and the step of the vector's values, the glue that feeds the page's `bandwidthOf`
 *     (the bandwidth, its floor and Scott's number are the page's).
 * NaN is written as null. Rewrite the file after a deliberate change with
 *   UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-counts-vectors.test.mjs
 *
 * Run:  node --test annzarro/tests/js/reference-counts-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { MEASURE_STATS, SHARE_BASES, readGrid, countTable, heightValues, heightChoiceValues, axisOrder, measureValues, arrangementShown } from '../../../static/js/utils/count-plot-model.js';
import { setPlotModel } from '../../../static/js/utils/set-plot-model.js';
import { displayOrder } from '../../../static/js/utils/set-order.js';
import { createCellGeneOrder } from '../../../static/js/utils/cell-gene-order.js';
import { scaleKeys, scaleFallbackOf } from '../../../static/js/panels/cell-count/colour.js';
import { bandwidthOf, smooth1, smooth2 } from '../../../static/js/utils/kde.js';
import { pieMarks, pieCollect } from '../../../static/js/utils/pie-slices.js';

const FILE = new URL('../data/reference_counts_vectors.json', import.meta.url);
const nums = (a) => (a === null || a === undefined ? null : Array.from(a, (v) => (Number.isNaN(v) ? null : v)));
/** Heights that may be infinite: JSON holds no infinity, so it is written as the string the reader turns back into one. */
const heights = (a) => (a === null || a === undefined ? null : Array.from(a, (v) => (Number.isNaN(v) ? null : v === Infinity ? 'Infinity' : v === -Infinity ? '-Infinity' : v)));
const obs = (key, extra = {}) => ({ source: { type: 'obs', key }, ...extra });

// --- the grids ----------------------------------------------------------------------------------------------------------------------

const axis = (levels, extra = {}) => ({ n_outside: [0, 0], levels, ...extra });
const binnedAxis = (levels, extra = {}) => axis(levels, { edges: [0, 1, 2, 3, 4], bins_made: levels.filter((l) => l.startsWith('bin:')).length, degenerate: false, ...extra });
const E = [0, 0, 0, 0, 0];
/** The five moments of a list of values, the threshold 1 (the cells with a value above it). */
const mo = (values) => {
    const m = [0, 0, 0, 0, 0];
    for (const v of values) { m[0] += 1; m[1] += v; m[2] += v * v; if (v > 1) { m[3] += 1; m[4] += v; } }
    return m;
};

const TABLES = [
    { name: 'bar x by split: ties of the tallest, an empty x level', config: { mode: 'bar', x: obs('k'), split: obs('c'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }, { input: 'split' }], axes: [axis(['c:a', 'c:b', 'c:c']), axis(['s:u', 's:v'])], counts: [3, 3, 0, 0, 5, 1],
        measures: [mo([1, 2, 3]), mo([2, 2, 2]), E, E, mo([0, 5, 9, 1, 1]), mo([4])] },
    { name: 'bar x alone, one level', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } }, inputs: [{ input: 'x' }], axes: [axis(['c:a'])], counts: [7], measures: [mo([1, 2, 4])] },
    { name: 'bar x alone, no cell at all', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } }, inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b'])], counts: [0, 0], measures: [E, E] },
    { name: 'bar x alone, no level at all (an empty table)', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } }, inputs: [{ input: 'x' }], axes: [axis([])], counts: [] },
    { name: 'a binned x: the zero bin stays a level, the cells with no value are counted apart', config: { mode: 'bar', x: obs('k', { binning: { method: 'equal_width' } }), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [binnedAxis(['@zero', 'bin:0', 'bin:1', 'bin:2', '@na'])], counts: [2, 5, 0, 5, 4], measures: [E, mo([1, 3]), E, mo([2, 2, 9]), E] },
    { name: 'a categorical x: @na is a level of the plot', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', '@na'])], counts: [4, 6], measures: [mo([1, 2]), mo([3])] },
    { name: 'absent levels: a remembered level the source lacks has no bar', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c'], { absent: ['c:b'] })], counts: [1, 9, 2] },
    { name: 'absent levels of an older link (levels stored) are drawn', config: { mode: 'bar', x: obs('k', { levels: ['c:a', 'c:b'] }), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c'], { absent: ['c:b'] })], counts: [1, 9, 2] },
    { name: 'groups turned off on two inputs: the cells leave the table and the pool', config: { mode: 'bar', x: obs('k'), split: obs('c'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }, { input: 'split' }], axes: [axis(['c:a', 'c:b', 'c:c'], { off: ['c:b'], offIn: 'g' }), axis(['s:u', 's:v'], { off: ['s:v'], offIn: 'h' })],
        counts: [6, 2, 3, 4, 5, 1], measures: [mo([1, 2]), mo([3]), mo([2, 2]), mo([5]), mo([0, 4]), mo([1])], counted: 21 },
    { name: 'a bar pads the groups of the grouping with no cell shown (order), not an off group', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:c'], { off: ['c:y'], order: ['c:z', 'c:a', 'c:b', 'c:c', 'c:y'] })], counts: [4, 1] },
    { name: 'padding keeps the ticked groups only: an unticked group is not padded', config: { mode: 'bar', x: obs('k', { unticked: ['c:b'] }), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:c'], { order: ['c:z', 'c:a', 'c:b', 'c:c', 'c:y'] })], counts: [4, 1] },
    { name: 'padding in a fixed list pads the ticked groups only', config: { mode: 'bar', x: obs('k', { fixed: true, ticked: ['c:a', 'c:z'] }), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:c'], { order: ['c:z', 'c:a', 'c:b', 'c:c', 'c:y'] })], counts: [4, 1] },
    { name: 'padding of an older link (levels stored) is a fixed list', config: { mode: 'bar', x: obs('k', { levels: ['c:a', 'c:b'] }), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:c'], { order: ['c:z', 'c:a', 'c:b', 'c:c'] })], counts: [4, 1] },
    { name: 'a heatmap pads both inputs', config: { mode: 'heatmap', x: obs('k'), y: obs('c'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }, { input: 'y' }], axes: [axis(['c:a', 'c:b'], { order: ['c:a', 'c:n', 'c:b'] }), axis(['s:u'], { order: ['s:m', 's:u'] })], counts: [2, 3] },
    { name: 'a 2D histogram pads nothing', config: { mode: 'hist2d', x: obs('k'), y: obs('c'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }, { input: 'y' }], axes: [axis(['c:a', 'c:b'], { order: ['c:a', 'c:n', 'c:b'] }), axis(['s:u'], { order: ['s:m', 's:u'] })], counts: [2, 3] },
    { name: 'a pie collects the thin slices (under 0.5%) in @other, last', config: { mode: 'pie', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c', 'c:d', 'c:e', 'c:f', 'c:g', 'c:h'])], counts: [1000, 500, 300, 100, 5, 3, 2, 1] },
    { name: 'a pie: a lone thin slice stays a slice', config: { mode: 'pie', x: obs('k'), sliceMin: 0.1, value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c', 'c:d', 'c:e', 'c:f', 'c:g', 'c:h'])], counts: [1000, 500, 300, 100, 5, 3, 2, 1] },
    { name: 'a pie: smallest slice 0 collects nothing', config: { mode: 'pie', x: obs('k'), sliceMin: 0, value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c', 'c:d', 'c:e', 'c:f', 'c:g', 'c:h'])], counts: [1000, 500, 300, 100, 5, 3, 2, 1] },
    { name: 'a pie: at most 3 slices collects the smallest beyond them', config: { mode: 'pie', x: obs('k'), slicesMax: 3, value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c', 'c:d', 'c:e', 'c:f', 'c:g', 'c:h'])], counts: [1000, 500, 300, 100, 5, 3, 2, 1] },
    { name: 'a pie: at most 2 slices keeps the two largest levels, ties to the first', config: { mode: 'pie', x: obs('k'), slicesMax: 2, sliceMin: 0, value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c', 'c:d', 'c:e'])], counts: [5, 9, 9, 5, 0] },
    { name: 'a pie of exactly the smallest share collects nothing (the share is not below it)', config: { mode: 'pie', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c'])], counts: [990, 5, 5] },
    { name: 'a pie of bins is never collected', config: { mode: 'pie', x: obs('k', { binning: { method: 'equal_width' } }), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [binnedAxis(['bin:0', 'bin:1', 'bin:2', 'bin:3', '@na'])], counts: [1000, 1, 1, 1000, 3] },
    { name: 'a pie of rings (two factors) is not collected', config: { mode: 'pie', rings: { by: 'factors' }, x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c'], { factors: [{}, {}] })], counts: [1000, 1, 2] },
    { name: 'a pie with a level off and an absent one', config: { mode: 'pie', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c', 'c:d', 'c:e'], { off: ['c:b'], absent: ['c:c'] })], counts: [1000, 50, 50, 3, 2] },
    { name: 'top level: a tie goes to the first level, an empty row has none, a level off is not held', config: { mode: 'hist2d', x: obs('k'), y: obs('c'), value: { kind: 'top_level', factor: obs('f') } },
        inputs: [{ input: 'x' }, { input: 'y' }, { input: 'factor' }],
        axes: [axis(['c:a', 'c:b', 'c:c']), axis(['s:u', 's:v']), axis(['f:p', 'f:q', 'f:r', 'f:s'], { off: ['f:s'], offIn: 'g' })],
        counts: [4, 4, 1, 0, /* a v */ 0, 0, 0, 0, /* b u */ 2, 5, 0, 0, /* b v */ 3, 0, 3, 9, /* c u */ 0, 0, 0, 0, /* c v */ 0, 7, 0, 0] },
    { name: 'top level with the factor first, a binned x with cells of no value', config: { mode: 'heatmap', x: obs('k', { binning: { method: 'equal_width' } }), value: { kind: 'top_level', factor: obs('f') } },
        inputs: [{ input: 'factor' }, { input: 'x' }], axes: [axis(['f:p', 'f:q']), binnedAxis(['bin:0', 'bin:1', 'bin:2', '@na'])], counts: [3, 0, 2, 8, 3, 1, 2, 8] },
    { name: 'top level of a table of one row, all counts equal', config: { mode: 'heatmap', x: obs('k'), value: { kind: 'top_level', factor: obs('f') } },
        inputs: [{ input: 'x' }, { input: 'factor' }], axes: [axis(['c:a']), axis(['f:p', 'f:q', 'f:r'])], counts: [2, 2, 2] },
    { name: 'a heatmap with a measure: a level with no moment, the pool counts the cells in no bar', config: { mode: 'heatmap', x: obs('k'), y: obs('c'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }, { input: 'y' }], axes: [axis(['c:a', 'c:b']), binnedAxis(['bin:0', 'bin:1', '@na'])], counts: [2, 3, 1, 4, 4, 2],
        measures: [mo([1, 2]), mo([3, 4, 5]), mo([2]), mo([2, 2, 3, 5]), mo([0, 9, 1, 1]), E] },
    { name: 'top level: a factor level whose cells are all 0 is not held', config: { mode: 'heatmap', x: obs('k'), value: { kind: 'top_level', factor: obs('f') } },
        inputs: [{ input: 'x' }, { input: 'factor' }], axes: [axis(['c:a', 'c:b']), axis(['f:p', 'f:q', 'f:r'])], counts: [2, 0, 3, 1, 0, 4] },
    { name: 'a measure of equal values: the pool has SD 0, so every z-score is 0', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c'])], counts: [3, 2, 0], measures: [mo([2, 2, 2]), mo([2, 2]), E] },
    { name: 'a measure with some rows with no value above the threshold: mean of those expressing is 0', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b', 'c:c'])], counts: [2, 2, 0], measures: [mo([0, 0.5]), mo([3, 0.5]), E] },
    { name: 'a measure with no value above the threshold anywhere', config: { mode: 'bar', x: obs('k'), value: { kind: 'count' } },
        inputs: [{ input: 'x' }], axes: [axis(['c:a', 'c:b'])], counts: [3, 1], measures: [mo([0, 1, 0.5]), mo([1])] }
];

const partitioningOf = (config, input) => (input.input === 'sets' ? { source: config.sets[input.set].source }
    : input.input === 'factor' ? config.value.factor : config[input.input]);

const gridOf = (c) => {
    const counted = c.counted !== undefined ? c.counted : c.counts.reduce((s, n) => s + n, 0);
    return readGrid({ reply: { n_shown: counted + 1, n_counted: counted, axes: c.axes }, counts: c.counts, measures: c.measures || null });
};

const tableVector = (c) => {
    const grid = gridOf(c);
    const table = countTable(c.config, grid, c.inputs);
    const out = {
        name: c.name, mode: c.config.mode, value_kind: c.config.value ? c.config.value.kind : null, rings: !!(c.config.rings && c.config.rings.by === 'factors'),
        slice_min: c.config.sliceMin === undefined ? null : c.config.sliceMin, slices_max: c.config.slicesMax === undefined ? null : c.config.slicesMax,
        inputs: c.inputs.map((i) => ({ ...i, partitioning: partitioningOf(c.config, i) })),
        grid: { n_counted: grid.counted, n_shown: grid.shown, axes: c.axes, counts: Array.from(c.counts), measures: c.measures ? c.measures.flat() : null },
        table: {
            rows: table.rows, axes: table.axes.map((a) => ({ input: a.input, set: a.set === undefined ? null : a.set, levels: a.levels })), dims: table.dims, stride: table.stride,
            count: nums(table.count), moments: nums(table.moments), total: table.total, counted: table.counted, no_value: table.noValue,
            pooled: table.pooled ? { ...table.pooled } : null, off: table.off || null,
            top: table.top ? { levels: table.top.levels, level: Array.from(table.top.level), share: nums(table.top.share), held: Array.from(table.top.held) } : null
        }
    };
    if (table.top) out.top_cells = topCells(c, table);
    return { out, table };
};

/**
 * The cells of the grid that reach the table, as [table row, factor level, count] in the grid's order: each level looked up in the
 * table's own levels (not through the page's level maps), a cell with a level that is off on any input left out.
 */
function topCells(c, table) {
    const factor = c.inputs.findIndex((i) => i.input === 'factor');
    const dims = c.axes.map((a) => a.levels.length);
    const cells = [];
    const at = dims.map(() => 0);
    for (let k = 0; k < c.counts.length; k++) {
        const off = c.axes.some((a, i) => (a.off || []).includes(a.levels[at[i]]));
        let row = 0;
        let found = !off;
        c.inputs.forEach((input, i) => {
            if (i === factor) return;
            const kept = table.axes.findIndex((t) => t.input === input.input && t.set === input.set);
            const l = table.axes[kept].levels.indexOf(c.axes[i].levels[at[i]]);
            if (l < 0) found = false; else row += l * table.stride[kept];
        });
        if (found) cells.push([row, at[factor], c.counts[k]]);
        for (let i = dims.length - 1; i >= 0; i--) { if (++at[i] < dims[i]) break; at[i] = 0; }
    }
    return cells;
}

// --- bar heights: each vector names its table (`case`), whose counts, axes, moments and pool it is read from --------------------------------------------------------------------------------------------------------------------

/** The configs a table is read through: the count, each share base, each statistic, a top level, a measure not asked for, and the 3D height choices. */
const valueConfigs = (hasMoments) => [
    { label: 'count', config: { mode: 'bar', value: { kind: 'count' } } },
    { label: 'no value stored', config: { mode: 'bar' } },
    ...SHARE_BASES.map((b) => ({ label: `share:${b}`, config: { mode: 'bar', value: { kind: 'share', of: b } } })),
    { label: 'share without a base', config: { mode: 'bar', value: { kind: 'share' } } },
    { label: 'top level', config: { mode: 'bar', value: { kind: 'top_level' } } },
    { label: 'measure without a measure config', config: { mode: 'bar', value: { kind: 'measure' } } },
    ...(hasMoments ? MEASURE_STATS.map((s) => ({ label: `measure:${s}`, config: { mode: 'bar', value: { kind: 'measure' }, measure: { stat: s, above: 1 } } })) : [])
];
/** (`share:nothing` is not here: HEIGHT_CHOICE refuses it, the page's heightChoiceValues would read it as the total, and the reference raises on a base that is no base, as stats.py does.) */
const HEIGHT_CHOICES = ['count', 'share:x', 'share:row', 'share:total', 'stat:mean', 'stat:zscore', 'stat:fraction_of_total', 'stat:sd', 'stat:nothing', 'volume'];

function heightVectors(table, name) {
    const out = [];
    for (const { label, config } of valueConfigs(!!table.moments)) {
        out.push({ case: name, label, kind: (config.value || { kind: 'count' }).kind, of: (config.value && config.value.of) || null, stat: config.measure ? config.measure.stat : null, height: null,
            values: nums(heightValues(config, table)) });
    }
    for (const choice of HEIGHT_CHOICES) {
        let values;
        try { const got = heightChoiceValues({ mode: 'bar', height: choice }, table); values = got ? nums(got.values) : null; } catch { values = 'throws'; }
        if (values === 'throws') continue;
        out.push({ case: name, label: `height ${choice}`, kind: null, of: null, stat: null, height: choice, values });
    }
    return out;
}

// --- the order of an axis -------------------------------------------------------------------------------------------------------------

const AXIS_BASE = [
    { name: 'the engine\'s order', info: {}, levels: ['c:a', 'c:b', 'c:c', 'c:d'] },
    { name: 'a listed order with a level it lacks, one listed twice and an unlisted level', info: { order: ['c:c', 'c:z', 'c:a', 'c:c'] }, levels: ['c:a', 'c:b', 'c:c', 'c:d'] },
    { name: 'one level', info: {}, levels: ['c:a'] },
    { name: 'no level', info: {}, levels: [] }
];

function orderVectors(name, table) {
    const out = [];
    table.axes.forEach((ax, a) => {
        const tallies = [['none', null], ['count', table.count]];
        if (table.moments) tallies.push(['mean', measureValues(table, 'mean')]);
        for (const [what, values] of tallies) {
            for (const sort of [undefined, 'height']) {
                for (const reverse of [false, true]) {
                    out.push({ case: name, axis: a, levels: ax.levels, listed: ax.info && Array.isArray(ax.info.order) ? ax.info.order : null, dims: table.dims[a], stride: table.stride[a], rows: table.rows,
                        values_of: what, values: nums(values), sort: sort === undefined ? null : sort, reverse,
                        order: Array.from(axisOrder(table, a, values, { sort, reverse })) });
                }
            }
        }
    });
    return out;
}

/** A table made only to be ordered: the levels of one axis and a list of rows' heights. */
function plainOrder(name, levels, info, values, options) {
    const table = { axes: [{ levels, info }], dims: [levels.length], stride: [1], rows: levels.length };
    return { case: name, axis: 0, levels, listed: Array.isArray(info.order) ? info.order : null, dims: levels.length, stride: 1, rows: levels.length, values_of: 'given', values: heights(values),
        sort: options.sort || null, reverse: !!options.reverse, order: Array.from(axisOrder(table, 0, values, options)) };
}

const PLAIN_ORDERS = [
    ['a tie of the tallest keeps the engine\'s order', ['c:a', 'c:b', 'c:c', 'c:d'], {}, [3, 5, 5, 3], { sort: 'height' }],
    ['a tie keeps the grouping\'s order, not the engine\'s', ['c:a', 'c:b', 'c:c', 'c:d'], { order: ['c:d', 'c:c', 'c:b', 'c:a'] }, [3, 5, 5, 3], { sort: 'height' }],
    ['a tie reversed', ['c:a', 'c:b', 'c:c', 'c:d'], {}, [3, 5, 5, 3], { sort: 'height', reverse: true }],
    ['a level with no finite height goes last, those among themselves in order', ['c:a', 'c:b', 'c:c', 'c:d', 'c:e'], {}, [NaN, 2, NaN, 7, NaN], { sort: 'height' }],
    ['negative heights', ['c:a', 'c:b', 'c:c'], {}, [-3, -1, -2], { sort: 'height' }],
    ['negative heights, an infinite one each way', ['c:a', 'c:b', 'c:c', 'c:d'], {}, [-3, Infinity, -2, -Infinity], { sort: 'height' }],
    ['infinite heights tie with each other, reversed', ['c:a', 'c:b', 'c:c', 'c:d'], {}, [Infinity, 5, Infinity, -Infinity], { sort: 'height', reverse: true }],
    ['every height is -Infinity (never taller than the start: the base order)', ['c:a', 'c:b', 'c:c'], { order: ['c:c', 'c:b'] }, [-Infinity, -Infinity, -Infinity], { sort: 'height' }],
    ['a sort that is not height leaves the order', ['c:a', 'c:b', 'c:c'], {}, [1, 2, 3], { sort: 'name' }],
    ['no heights given for a height sort', ['c:a', 'c:b', 'c:c'], { order: ['c:c', 'c:a'] }, null, { sort: 'height', reverse: true }]
].map(([name, levels, info, values, options]) => plainOrder(name, levels, info, values, options));

// --- the order of the groups of a Cell-Gene plot, and of the sets of a Venn or UpSet ----------------------------------------------------------

const never = () => { throw new Error('no clustering is asked for'); };

async function groupOrder({ name, sizes, small = false, sortBySize, base }) {
    const groups = sizes.map((n, g) => ({ key: small && g === sizes.length - 1 ? ['@small'] : [`c:${g}`], n }));
    const input = { values: new Float64Array(sizes.length).fill(0), sections: [{ kind: 'set' }], bars: [{ rows: [0], lo: 0, hi: 1 }], groups, partitionings: 1,
        sortBySize, cluster: { genes: 'off', groups: 'off', linkage: 'average', distance: 'euclidean' }, ...(base ? { base } : {}) };
    const answer = await createCellGeneOrder({ cluster: never }).order(input);
    return { case: name, sizes, small, names: groups.map((g) => g.key[0]), sort_groups: sortBySize, base: base || null, order: Array.from(answer.groups) };
}

const GROUP_ORDERS = [
    { name: 'the reply\'s order', sizes: [5, 9, 9, 2], sortBySize: false },
    { name: 'by size, ties in the reply\'s order', sizes: [5, 9, 9, 2, 5], sortBySize: true },
    { name: 'by size with a collected small group, which stays last', sizes: [2, 9, 4, 11, 3], small: true, sortBySize: true },
    { name: 'the grouping\'s base order', sizes: [5, 9, 9, 2], sortBySize: false, base: [2, 0, 3, 1] },
    { name: 'by size, ties in the grouping\'s base order', sizes: [5, 9, 9, 2], sortBySize: true, base: [2, 0, 3, 1] },
    { name: 'a base that is no permutation is ignored', sizes: [5, 9, 9, 2], sortBySize: true, base: [2, 2, 3, 1] },
    { name: 'the identity base', sizes: [5, 9, 9, 2], sortBySize: true, base: [0, 1, 2, 3] },
    { name: 'one group', sizes: [4], sortBySize: true },
    { name: 'only the small group', sizes: [4], small: true, sortBySize: true },
    { name: 'no group', sizes: [], sortBySize: true }
];

/** Two names compared by the page's own displayOrder: 1 when the first sorts after the second, -1 before, 0 when the collator tells them apart no further. */
function compareNames(a, b) {
    const sets = [{}, {}];
    if (displayOrder({ sets, setOrder: { by: 'name' } }, { names: [a, b] })[0] === 1) return 1;
    return displayOrder({ sets, setOrder: { by: 'name', reverse: true } }, { names: [a, b] })[0] === 1 ? -1 : 0;
}

/** The rank of each name among the distinct names the page's order tells apart (0-based; names it compares equal share a rank). */
function nameRank(names) {
    const order = displayOrder({ sets: names.map(() => ({})), setOrder: { by: 'name' } }, { names });
    const rank = new Array(names.length).fill(0);
    let r = -1;
    order.forEach((i, k) => {
        if (k === 0 || compareNames(names[order[k - 1]], names[i]) !== 0) r++;
        rank[i] = r;
    });
    return rank;
}

const setOrderOf = (name, n, setOrder, ctx) => ({ case: name, n, set_order: setOrder || null, names: ctx.names || null, name_rank: ctx.names ? nameRank(ctx.names) : null,
    states: ctx.states || null, sizes: ctx.sizes || null,
    order: displayOrder({ sets: Array.from({ length: n }, () => ({})), ...(setOrder ? { setOrder } : {}) }, ctx) });

/** Name lists whose order the page decides: the pairs the first reference ordered the other way, then digits, case, accents, punctuation, empty names, ties. */
const NAME_LISTS = [
    ['B2 against B cells', ['B2', 'B cells']], ['B cells against B2', ['B cells', 'B2']],
    ['CD4 T against CD 8', ['CD4 T', 'CD 8']], ['set1 against set 1', ['set1', 'set 1']],
    ['the three pairs among others', ['set1', 'B2', 'CD 8', 'set 1', 'CD4 T', 'B cells', 'a']],
    ['digit runs by value, leading zeros, equal numbers', ['a10', 'a9', 'a2', 'a02', 'a2', 'a1', 'a100']],
    ['digits and letters', ['2', '10', '1', 'a', 'A1', 'a1', '1a', '1A', 'a-1']],
    ['long digit runs', ['x100', 'x20', 'x3', 'X1000', 'x007', 'x7', 'x0']],
    ['case is no difference, ties keep the array order', ['b', 'B', 'a', 'A', 'c', 'b']],
    ['accents are no difference', ['\u00e9', 'e', 'f', 'E', '\u00e8', 'd', 'e\u0301']],
    ['punctuation and spaces', ['a-b', 'a b', 'a_b', 'ab', 'a.b', 'a,b', 'a/b', 'a(b)', '-a', '_a', '.a', ' a']],
    ['empty names and none', ['', 'a', null, 'B', '', '1']],
    ['other scripts and symbols', ['\u00e4', 'z', '\u03b1', '\u4e2d', '1', '\u2460', '#', 'A']],
    ['names that tie by case: reversed ties keep the array order', ['B cells', 'b cells', 'A', 'a', 'B Cells']]
];

const SET_ORDERS = [
    setOrderOf('manual', 4, null, {}),
    setOrderOf('by size, most cells first, ties in the array order', 5, { by: 'size' }, { sizes: [4, 9, 4, 9, 1] }),
    setOrderOf('by size reversed', 5, { by: 'size', reverse: true }, { sizes: [4, 9, 4, 9, 1] }),
    setOrderOf('by size with a set whose size is not known, and one off', 5, { by: 'size' }, { sizes: [4, null, 7, 9, 1], states: ['ok', 'ok', 'off', 'ok', 'ok'] }),
    setOrderOf('by size without sizes is the manual order', 3, { by: 'size' }, {}),
    setOrderOf('by name, natural order, no case', 6, { by: 'name' }, { names: ['T10', 't2', 'B cells', 'a cells', 'T1', 'B cells'] }),
    setOrderOf('by name reversed, a set off last', 5, { by: 'name', reverse: true }, { names: ['c2', 'C10', 'a', 'b', 'c1'], states: ['ok', 'ok', 'ok', 'off', 'ok'] }),
    setOrderOf('a rule that is not understood is manual', 3, { by: 'colour' }, { names: ['x', 'y', 'z'] }),
    ...NAME_LISTS.flatMap(([what, names]) => [
        setOrderOf(`by name: ${what}`, names.length, { by: 'name' }, { names }),
        setOrderOf(`by name reversed: ${what}`, names.length, { by: 'name', reverse: true }, { names }),
        setOrderOf(`by name, the last one off: ${what}`, names.length, { by: 'name', reverse: true }, { names, states: names.map((_, i) => (i === names.length - 1 ? 'off' : 'ok')) })
    ])
];

// --- the regions of a set plot ----------------------------------------------------------------------------------------------------------

/** A sets grid (an axis per set, @in and @out, the first axis slowest) of the given cells' exclusive regions: `region[code]` cells in the region whose bit s is set s. */
function setsCase(name, k, region, { mode = 'upset', shown, names, states, extra = {}, axisOrderOf, levelsOf } = {}) {
    const counted = Object.values(region).reduce((sum, n) => sum + n, 0);
    return { name, k, mode, region, shown: shown === undefined ? counted : shown, names: names || Array.from({ length: k }, (_, s) => `set ${s}`), states, extra, axisOrderOf, levelsOf };
}

const SET_CASES = [
    setsCase('an upset of 3 sets, the default sort (size, then degree, then set order)', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 0, 7: 10 }),
    setsCase('sort by degree, tie by count', 3, { 1: 5, 2: 5, 3: 4, 4: 2, 5: 5, 6: 4, 7: 10 }, { extra: { sort: 'degree' } }),
    setsCase('sort by degree reversed', 3, { 1: 5, 2: 5, 3: 4, 4: 2, 5: 5, 6: 4, 7: 10 }, { extra: { sort: 'degree', sortReverse: true } }),
    setsCase('sort by sets (membership read down the matrix)', 3, { 1: 5, 2: 5, 3: 4, 4: 2, 5: 5, 6: 4, 7: 10 }, { extra: { sort: 'sets' } }),
    setsCase('sort by sets reversed', 3, { 1: 5, 2: 5, 3: 4, 4: 2, 5: 5, 6: 4, 7: 10 }, { extra: { sort: 'sets', sortReverse: true } }),
    setsCase('size reversed, ties of count and degree go by code', 3, { 1: 4, 2: 4, 3: 4, 4: 4, 5: 1, 6: 1, 7: 1 }, { extra: { sortReverse: true } }),
    setsCase('a minimum size of 4 with the bars left out counted', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 0, 7: 10 }, { extra: { minSize: 4 } }),
    setsCase('the top 2 bars, the rest hidden', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 0, 7: 10 }, { extra: { top: 2 } }),
    setsCase('a minimum size nobody meets', 3, { 1: 5, 2: 3, 3: 4 }, { extra: { minSize: 100 } }),
    setsCase('cells in no set and cells shown beyond the counted', 3, { 0: 12, 1: 5, 3: 1 }, { shown: 40 }),
    setsCase('a set with no member (its size is 0)', 3, { 1: 5, 4: 6, 5: 2 }),
    setsCase('no cell at all', 3, {}),
    setsCase('a set that is off is left out: its regions are summed', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 0, 7: 10 }, { states: ['ok', 'off', 'ok'] }),
    setsCase('a set off, a minimum size', 4, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 1, 7: 10, 8: 6, 9: 1, 15: 2 }, { states: ['ok', 'ok', 'off', 'ok'], extra: { minSize: 3 } }),
    setsCase('sets ordered by size reorder the bits of the regions', 3, { 1: 1, 2: 8, 3: 4, 4: 3, 5: 7, 6: 2, 7: 10 }, { extra: { setOrder: { by: 'size' } } }),
    setsCase('sets ordered by name, reversed', 3, { 1: 1, 2: 8, 3: 4, 4: 3, 5: 7, 6: 2, 7: 10 }, { names: ['b', 'c', 'a'], extra: { setOrder: { by: 'name', reverse: true } } }),
    setsCase('sets ordered by name: B2 and B cells', 3, { 1: 1, 2: 8, 3: 4, 4: 3, 5: 7, 6: 2, 7: 10 }, { names: ['B2', 'B cells', 'a'], extra: { setOrder: { by: 'name' } } }),
    setsCase('sets ordered by name: CD 8 and CD4 T, reversed', 3, { 1: 1, 2: 8, 3: 4, 4: 3, 5: 7, 6: 2, 7: 10 }, { names: ['CD4 T', 'CD 8', 'cd8'], extra: { setOrder: { by: 'name', reverse: true } } }),
    setsCase('sets ordered by name: set1, set 1, case ties', 4, { 1: 1, 2: 8, 3: 4, 4: 3, 5: 7, 6: 2, 7: 10, 8: 9, 12: 5 }, { names: ['set1', 'Set 1', 'SET1', 'set 1'], extra: { setOrder: { by: 'name' }, sort: 'sets' } }),
    setsCase('a degree sort with the top 2 and a minimum size of 4: the minimum size first', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 0, 7: 10 }, { extra: { sort: 'degree', top: 2, minSize: 4 } }),
    setsCase('the default sort with the top 3 and a minimum size of 5', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 6: 6, 7: 10 }, { extra: { top: 3, minSize: 5 } }),
    setsCase('a sets sort with the top 2 and a minimum size of 3, reversed', 3, { 1: 5, 2: 3, 3: 1, 4: 2, 5: 7, 6: 6, 7: 10 }, { extra: { sort: 'sets', sortReverse: true, top: 2, minSize: 3 } }),
    setsCase('sets ordered by size and one off', 4, { 1: 1, 2: 8, 3: 4, 4: 3, 5: 7, 6: 2, 7: 10, 8: 3, 9: 5 }, { states: ['ok', 'ok', 'ok', 'off'], extra: { setOrder: { by: 'size' }, sort: 'sets' } }),
    setsCase('a Venn lists every region, those with no cell too', 3, { 1: 5, 3: 4, 7: 2 }, { mode: 'venn' }),
    setsCase('a Venn with a set off', 3, { 1: 5, 3: 4, 7: 2, 4: 1 }, { mode: 'venn', states: ['ok', 'ok', 'off'] }),
    setsCase('the table\'s axes in another order than the config\'s sets, and @out before @in', 3, { 1: 5, 2: 3, 3: 4, 4: 2, 5: 7, 7: 10 }, { axisOrderOf: [2, 0, 1], levelsOf: () => ['@out', '@in'] }),
    setsCase('two sets', 2, { 1: 6, 2: 6, 3: 6 }, { extra: { top: 40 } }),
    setsCase('four sets, a handful of regions', 4, { 1: 9, 6: 3, 15: 3, 8: 9, 0: 4 }, { extra: { top: 3 } })
];

function setVector(c) {
    const config = { mode: c.mode, sets: Array.from({ length: c.k }, (_, s) => ({ source: { type: 'obs', key: `c${s}` }, member: { op: '>', value: s } })), ...c.extra };
    // the grid, built directly: axis a is set axisOrderOf[a] (the order the request was made in), its levels as `levelsOf`
    const k = c.k;
    const order = c.axisOrderOf || Array.from({ length: k }, (_, s) => s);
    const levels = (a) => (c.levelsOf ? c.levelsOf(a) : ['@in', '@out']);
    const counts = new Array(2 ** k).fill(0);
    for (let code = 0; code < 2 ** k; code++) {
        let at = 0;
        for (let a = 0; a < k; a++) at = at * 2 + (((code >> order[a]) & 1) ? levels(a).indexOf('@in') : levels(a).indexOf('@out'));
        counts[at] += c.region[code] || 0;
    }
    const axes = Array.from({ length: k }, (_, a) => ({ kind: 'member', levels: levels(a), n_outside: [0, 0] }));
    const grid = readGrid({ reply: { n_shown: c.shown, n_counted: counts.reduce((s, n) => s + n, 0), axes }, counts, measures: null });
    const inputs = Array.from({ length: k }, (_, a) => ({ input: 'sets', set: order[a] }));
    const table = countTable(config, grid, inputs);
    const plot = setPlotModel(config, table, { names: c.names, ...(c.states ? { states: c.states } : {}) });
    return {
        name: c.name, mode: c.mode, extra: c.extra, names: c.names, name_rank: nameRank(c.names), states: c.states || null, n_sets: k,
        table: { counts: nums(table.count), axes: table.axes.map((a) => ({ set: a.set, levels: a.levels })), shown: table.shown },
        plot: {
            universe: plot.universe, in_no_set: plot.inNone, order: plot.order, set_index: plot.sets.map((s) => s.index), set_size: plot.sets.map((s) => s.size),
            regions: plot.regions.map((r) => ({ key: Array.from(r.key), degree: r.degree, count: r.count, share: r.share })), shown: plot.shown, hidden: plot.hidden,
            region_sizes: plot.shown.map((i) => plot.regions[i].count)
        }
    };
}

// --- a colour scale's range ------------------------------------------------------------------------------------------------------------------

/** The configs of each drawing a colour scale belongs to: `scaleFallbackOf` reads `mode` and `view` (a 3D bar plot is `view: '3d'`). */
const RANGE_MODES = { heatmap: { mode: 'heatmap' }, hist2d: { mode: 'hist2d' }, '3d': { mode: 'bar', view: '3d' }, density: { mode: 'density' }, upset: { mode: 'upset' }, pie: { mode: 'pie' }, bar: { mode: 'bar' } };

const RANGES = [
    ['unset: the scale is automatic', {}, null, null],
    ['unset with a range known', {}, [0, 10], null],
    ['fixed min and max', { min: 2, max: 8 }, [0, 10], null],
    ['fixed min and max with no range', { min: 2, max: 8 }, null, null],
    ['min equal to max', { min: 3, max: 3 }, [0, 10], null],
    ['a lone min takes the data\'s maximum', { min: 2 }, [0, 10], null],
    ['a lone max takes the data\'s minimum', { max: 8 }, [0, 10], null],
    ['a lone min past the data\'s end takes the other with it', { min: 15 }, [0, 10], null],
    ['a lone max below the data\'s start takes the other with it', { max: -5 }, [0, 10], null],
    ['a lone min at the data\'s end', { min: 10 }, [0, 10], null],
    ['a lone min with no range is written alone', { min: 2 }, null, null],
    ['a lone max with no range is written alone', { max: 8 }, null, null],
    ['a lone min with a range that is not finite', { min: 2 }, [Number.NaN, 10], null],
    ['a lone limit that is not finite is unset', { min: Number.NaN, max: 8 }, [0, 10], null],
    ['a numeric centre is the midpoint', { center: 3 }, [0, 10], null],
    ['a centre of 0', { center: 0 }, [-4, 10], null],
    ['a centre with both limits', { min: 0, max: 20, center: 5 }, [0, 10], null],
    ['a centre with a lone min', { min: 1, center: 5 }, [0, 10], null],
    ['a centre that is not finite is unset', { center: Number.NaN }, [0, 10], null],
    ['a z-score colour with no centre has the midpoint 0', {}, [-2, 3], 'zscore'],
    ['a z-score colour with a centre keeps it', { center: 0.5 }, [-2, 3], 'zscore'],
    ['a z-score colour with limits', { min: -1, max: 4 }, [-2, 3], 'zscore'],
    ['a z-score colour with a lone max', { max: 1 }, [-2, 3], 'zscore'],
    ['a z-score colour with a non-finite centre falls back to 0', { center: Number.NaN }, [-2, 3], 'zscore'],
    ['a measure that is not a z-score has no fallback', {}, [-2, 3], 'mean'],
    // the mode gate (scaleFallbackOf): a 2D histogram, a heatmap and 3D bars take the fallback; a density, an UpSet, a pie and a flat bar draw none
    ...['heatmap', 'hist2d', '3d', 'density', 'upset', 'pie', 'bar'].flatMap((m) => [
        [`a z-score colour in ${m}: the midpoint 0 only where the mode takes the fallback`, {}, [-2, 3], 'zscore', m],
        [`a z-score colour in ${m} with a centre keeps it`, { center: 0.5 }, [-2, 3], 'zscore', m],
        [`a z-score colour in ${m} with a lone max`, { max: 1 }, [-2, 3], 'zscore', m]
    ]),
    ['a mean colour in a heatmap has no fallback', {}, [-2, 3], 'mean', 'heatmap'],
    ['a count colour in 3D bars has no fallback', {}, [0, 3], null, '3d']
].map(([name, colour, range, stat, modeName = 'heatmap']) => {
    const config = { ...RANGE_MODES[modeName], ...(stat ? { value: { kind: 'measure' }, measure: { stat } } : {}) };
    const keys = scaleKeys({ colour }, 'z', scaleFallbackOf(config), range);
    const given = (v) => (Number.isFinite(v) ? v : null);
    return { name, mode: modeName, min: given(colour.min), max: given(colour.max), center: given(colour.center), diverging: stat === 'zscore', range: range ? range.map(given) : null,
        lo: keys.zmin === undefined ? null : keys.zmin, hi: keys.zmax === undefined ? null : keys.zmax, mid: keys.zmid === undefined ? null : keys.zmid };
});

// --- a density ------------------------------------------------------------------------------------------------------------------------------

const BANDWIDTHS = [
    { sigma: 2, n: 10000, dims: 1, adjust: 1, step: 0.01 }, { sigma: 2, n: 10000, dims: 2, adjust: 1, step: 0.01 }, { sigma: 2, n: 10000, dims: 1, adjust: 0.5, step: 0.01 },
    { sigma: 2, n: 10000, dims: 1, adjust: 3, step: 0.01 }, { sigma: 0.01, n: 100, dims: 1, adjust: 1, step: 0.5 }, { sigma: 3, n: 1, dims: 1, adjust: 1, step: 0.2 },
    { sigma: 0, n: 50, dims: 1, adjust: 1, step: 0.2 }, { sigma: 3, n: 0, dims: 1, adjust: 1, step: 0.2 }, { sigma: 1.5, n: 2, dims: 2, adjust: 1, step: 1e-3 },
    { sigma: 1, n: 1000, dims: 1, step: 0.01 }, { sigma: 1, n: 1000, dims: 1, adjust: 0, step: 0.01 },
    { sigma: 1, n: 100, dims: 1, adjust: 1, step: 0.5 }
].map((p) => ({ ...p, adjust: p.adjust === undefined ? null : p.adjust, result: bandwidthOf(p) }));

const lcg = (seed) => { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; };
const randomCounts = (n, seed, hole = 0.3) => { const r = lcg(seed); return Array.from({ length: n }, () => (r() < hole ? 0 : Math.floor(r() * 50))); };

/**
 * Density axes the page's bandwidth is asked about, with an adjust other than 1. The values and the stored range are given; the glue made here is n,
 * the sample SD (ddof 1, plain loops) and the step `(hi - lo) / bins` (a stored range, so no quantile is computed here); `bandwidth`, `scott` and
 * `floored` are the page's `bandwidthOf` of those.
 */
const DENSITY_AXES = [
    { name: 'adjust 0.5, 1D', seed: 21, n: 300, dims: 1, adjust: 0.5, bins: 64, range: [0, 6] },
    { name: 'adjust 3, 1D', seed: 22, n: 300, dims: 1, adjust: 3, bins: 64, range: [0, 6] },
    { name: 'adjust 1.7, 2D', seed: 23, n: 500, dims: 2, adjust: 1.7, bins: 32, range: [-1, 7] },
    { name: 'adjust 0.2, 2D', seed: 24, n: 500, dims: 2, adjust: 0.2, bins: 32, range: [-1, 7] },
    { name: 'adjust 0.01: the floor of 1.5 steps bites', seed: 25, n: 300, dims: 1, adjust: 0.01, bins: 64, range: [0, 6] },
    { name: 'adjust 1 for contrast', seed: 26, n: 300, dims: 1, adjust: 1, bins: 64, range: [0, 6] },
    { name: 'adjust 2.5 on few values', seed: 27, n: 7, dims: 1, adjust: 2.5, bins: 16, range: [0, 6] }
].map((c) => {
    const r = lcg(c.seed);
    const values = Array.from({ length: c.n }, () => (r() + r() + r()) * 2);
    let mean = 0;
    for (const v of values) mean += v;
    mean /= values.length;
    let ss = 0;
    for (const v of values) ss += (v - mean) * (v - mean);
    const sigma = Math.sqrt(ss / (values.length - 1));
    const step = (c.range[1] - c.range[0]) / c.bins;
    const page = bandwidthOf({ sigma, n: values.length, dims: c.dims, adjust: c.adjust, step });
    return { name: c.name, values, dims: c.dims, adjust: c.adjust, bins: c.bins, stored_range: c.range, n: values.length, sigma, scott: page.scott, step, bandwidth: page.h, floored: page.floored };
});

const SMOOTH1 = [
    { name: 'a narrow kernel (direct)', counts: randomCounts(40, 1), step: 0.1, h: 0.15 },
    { name: 'a kernel at its floor, 1.5 steps', counts: randomCounts(40, 2), step: 0.2, h: 0.3 },
    { name: 'a wide kernel (by transform)', counts: randomCounts(200, 3), step: 0.1, h: 1.0 },
    { name: 'a kernel wider than the grid', counts: randomCounts(30, 4), step: 0.1, h: 8 },
    { name: 'no cell counted leaves zeros', counts: new Array(20).fill(0), step: 0.1, h: 0.2 },
    { name: 'one bin', counts: [7], step: 0.1, h: 0.2 },
    { name: 'a single spike', counts: [0, 0, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0], step: 1, h: 1.5 }
].flatMap((c) => [{ ...c, method: null, density: nums(smooth1(c.counts, c.step, c.h)) }, { ...c, name: `${c.name}, forced direct`, method: 'direct', density: nums(smooth1(c.counts, c.step, c.h, { method: 'direct' })) },
    { ...c, name: `${c.name}, forced transform`, method: 'fft', density: nums(smooth1(c.counts, c.step, c.h, { method: 'fft' })) }]);

const SMOOTH2 = [
    { name: 'a narrow kernel on a plane', nx: 12, ny: 9, stepX: 0.1, stepY: 0.2, hx: 0.15, hy: 0.3 },
    { name: 'unequal bandwidths', nx: 14, ny: 10, stepX: 0.5, stepY: 0.1, hx: 1.2, hy: 0.15 },
    { name: 'a wide kernel on a plane (by transform)', nx: 40, ny: 36, stepX: 0.1, stepY: 0.1, hx: 0.6, hy: 0.8 }
].flatMap((c, i) => {
    const counts = randomCounts(c.nx * c.ny, 10 + i);
    const flat = { counts, ...c };
    return [{ ...flat, method: null, density: nums(smooth2(counts, c)) }, { ...flat, name: `${c.name}, forced transform`, method: 'fft', density: nums(smooth2(counts, { ...c, method: 'fft' })) }];
});

// --- a pie's thin slices --------------------------------------------------------------------------------------------------------------------

const PIES = [
    ['thin slices under 0.5%', ['c:a', 'c:b', 'c:c', 'c:d', 'c:e', 'c:f'], [1000, 500, 100, 4, 3, 2], {}, false],
    ['a lone thin slice is not collected', ['c:a', 'c:b', 'c:c'], [1000, 500, 4], {}, false],
    ['exactly the smallest share is not thin', ['c:a', 'c:b', 'c:c'], [990, 5, 5], {}, false],
    ['a level with no cell is no slice', ['c:a', 'c:b', 'c:c', 'c:d'], [1000, 0, 3, 2], {}, false],
    ['@na is no slice and not in the whole; a reserved level is never collected', ['c:a', '@other', 'c:b', '@na', 'c:c', 'c:d'], [1000, 1, 600, 50, 3, 2], {}, false],
    ['Most slices 3 collects the smallest beyond', ['c:a', 'c:b', 'c:c', 'c:d', 'c:e'], [50, 40, 30, 20, 10], { slicesMax: 3 }, false],
    ['Most slices with ties goes to the first', ['c:a', 'c:b', 'c:c', 'c:d', 'c:e'], [30, 30, 30, 30, 30], { slicesMax: 3 }, false],
    ['Most slices 3 on thin slices that already leave 3', ['c:a', 'c:b', 'c:c', 'c:d', 'c:e'], [1000, 900, 800, 2, 1], { slicesMax: 3 }, false],
    ['Most slices that leaves one collected is no collection', ['c:a', 'c:b', 'c:c'], [50, 40, 30], { slicesMax: 2 }, false],
    ['smallest slice 2%', ['c:a', 'c:b', 'c:c', 'c:d'], [900, 60, 30, 10], { sliceMin: 2 }, false],
    ['smallest slice 0 collects nothing', ['c:a', 'c:b', 'c:c'], [1000, 4, 3], { sliceMin: 0 }, false],
    ['smallest slice out of its limits is the default', ['c:a', 'c:b', 'c:c', 'c:d'], [1000, 500, 4, 3], { sliceMin: 9 }, false],
    ['Most slices out of its limits is no cap', ['c:a', 'c:b', 'c:c', 'c:d'], [50, 40, 30, 20], { slicesMax: 1 }, false],
    ['no cell at all', ['c:a', 'c:b'], [0, 0], {}, false],
    ['bins: a run of thin neighbours is one slice, a lone thin bin is not', ['bin:0', 'bin:1', 'bin:2', 'bin:3', 'bin:4', 'bin:5'], [1000, 1, 1, 1000, 1, 1000], {}, true],
    ['bins: the zero bin and @na end a run', ['@zero', 'bin:0', 'bin:1', '@na', 'bin:2', 'bin:3'], [1, 1, 1, 7, 1, 1], {}, true],
    ['bins with a thin run at each end', ['bin:0', 'bin:1', 'bin:2', 'bin:3', 'bin:4'], [1, 1, 1000, 1, 1], {}, true],
    ['bins with a larger smallest slice', ['bin:0', 'bin:1', 'bin:2', 'bin:3'], [50, 60, 1000, 70], { sliceMin: 5 }, true],
    ['bins, none thin', ['bin:0', 'bin:1'], [10, 10], {}, true]
].map(([name, levels, counts, config, bins]) => {
    const marks = pieMarks(levels, counts, pieCollect(config), bins);
    return { name, levels, counts, slice_min: config.sliceMin === undefined ? null : config.sliceMin, slices_max: config.slicesMax === undefined ? null : config.slicesMax, bins,
        marks: { total: marks.total, runs: marks.runs, other: [...marks.other].sort((a, b) => a - b) } };
});

// --- the file ---------------------------------------------------------------------------------------------------------------------------------

async function compute() {
    const made = TABLES.map(tableVector);
    const tables = made.map((m) => m.out);
    const heights = made.flatMap((m, i) => heightVectors(m.table, TABLES[i].name));
    const axisOrders = [...made.flatMap((m, i) => orderVectors(TABLES[i].name, m.table)), ...PLAIN_ORDERS,
        ...AXIS_BASE.map((b) => plainOrder(`base: ${b.name}`, b.levels, b.info, b.levels.map((_, i) => (i * 7) % 5), { sort: 'height', reverse: true })),
        ...AXIS_BASE.map((b) => plainOrder(`base: ${b.name}, no sort`, b.levels, b.info, null, {}))];
    // the arrangement the figure draws: only the stored `fill` is the page's own (the share itself is Plotly's `barnorm`)
    const arrangements = [['bar', undefined], ['bar', 'fill'], ['histogram', 'fill'], ['histogram', 'dodge'], ['bar', 'overlay'], ['histogram', 'overlay'], ['bar', 'dodge'], ['heatmap', 'fill']]
        .map(([mode, stored]) => ({ mode, stored: stored || null, shown: arrangementShown({ mode, ...(stored ? { arrangement: stored } : {}) }) }));
    return {
        _comment: 'Written by annzarro/tests/js/reference-counts-vectors.test.mjs from the page\'s own code; do not edit.',
        share_bases: [...SHARE_BASES], measure_stats: [...MEASURE_STATS],
        tables, heights, axis_orders: axisOrders, group_orders: await Promise.all(GROUP_ORDERS.map(groupOrder)), set_orders: SET_ORDERS,
        sets: SET_CASES.map(setVector), ranges: RANGES, bandwidths: BANDWIDTHS, density_axes: DENSITY_AXES, smooth1: SMOOTH1, smooth2: SMOOTH2, pies: PIES, arrangements
    };
}

test('the Cell Count reference vectors are what the page computes', async () => {
    const now = await compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

test('the vectors reach the edges the rules are about', async () => {
    const now = await compute();
    const table = (name) => now.tables.find((t) => t.name.startsWith(name)).table;
    assert.ok(table('top level: a tie').top.level.includes(-1), 'a row with no top level');
    assert.ok(table('top level: a tie').top.share.includes(null), 'the share of an empty row is NaN');
    assert.ok(table('top level: a tie').top.held.includes(0), 'a factor level held by no cell');
    assert.ok(now.tables.some((t) => t.table.off), 'a table with cells of a group turned off');
    assert.ok(now.tables.some((t) => Object.values(t.table.no_value).some((n) => n > 0)), 'cells with no value counted apart');
    assert.ok(now.tables.some((t) => t.table.axes.some((a) => a.levels.includes('@other'))), '@other level');
    assert.ok(now.tables.some((t) => t.table.axes.some((a) => a.levels.includes('@na'))), '@na level');
    assert.ok(now.tables.some((t) => t.table.rows === 0), 'an empty table');
    assert.ok(now.tables.some((t) => t.table.axes.some((a) => a.levels.length === 1)), 'one level');
    assert.equal(table('a bar pads the groups').axes[0].levels.join(), 'c:a,c:c,c:z,c:b');
    assert.equal(table('padding keeps the ticked').axes[0].levels.join(), 'c:a,c:c,c:z,c:y');
    assert.equal(table('padding in a fixed list').axes[0].levels.join(), 'c:a,c:c,c:z');
    assert.equal(table('a 2D histogram pads nothing').axes[0].levels.join(), 'c:a,c:b');
    assert.ok(table('a pie: a lone thin slice').axes[0].levels.every((l) => l !== '@other'), 'a lone thin slice is kept');
    assert.ok(table('a pie collects').axes[0].levels.includes('@other'));
    assert.equal(table('a pie: at most 2 slices').axes[0].levels.join(), 'c:b,c:c,@other');
    assert.ok(!table('a pie of exactly').axes[0].levels.includes('@other'));
    assert.ok(!table('a pie of rings').axes[0].levels.includes('@other'));
    assert.ok(!table('a pie of bins').axes[0].levels.includes('@other'));
    const heights = (label) => now.heights.filter((h) => h.label === label);
    assert.ok(heights('top level').every((h) => h.values === null), 'a top level has no height');
    assert.ok(heights('measure without a measure config').every((h) => h.values === null));
    assert.ok(now.heights.some((h) => h.height && h.values === null), 'a height choice with no numbers');
    for (const s of SHARE_BASES) assert.ok(now.heights.some((h) => h.of === s || h.height === `share:${s}`), `share ${s}`);
    for (const s of MEASURE_STATS) assert.ok(now.heights.some((h) => h.stat === s), `stat ${s}`);
    const ties = now.axis_orders.find((o) => o.case.startsWith('a tie of the tallest') && !o.reverse);
    assert.deepEqual(ties.order, [1, 2, 0, 3]);
    assert.deepEqual(now.axis_orders.find((o) => o.case.startsWith('a tie keeps the grouping') && !o.reverse && o.sort === 'height').order, [2, 1, 3, 0]);
    assert.ok(now.axis_orders.some((o) => o.listed && o.listed.length && o.sort === 'height'), 'a grouping\'s order under a height sort');
    assert.ok(now.axis_orders.some((o) => o.values && o.values.includes(null) && o.sort === 'height'), 'a height that is NaN');
    assert.ok(now.group_orders.some((o) => o.small && o.sort_groups), 'the small group under a size sort');
    assert.ok(now.group_orders.some((o) => o.base && o.sort_groups), 'a base under a size sort');
    assert.ok(now.set_orders.some((o) => o.set_order && o.set_order.by === 'name'), 'sets by name');
    assert.ok(now.set_orders.some((o) => o.states && o.states.includes('off')), 'a set off');
    assert.ok(now.sets.some((s) => s.plot.hidden.regions > 0), 'regions hidden by top or minSize');
    assert.ok(now.sets.some((s) => s.plot.in_no_set > 0), 'cells in no set');
    assert.ok(now.sets.some((s) => s.plot.set_size.includes(0)), 'a set with no cell');
    assert.ok(now.sets.some((s) => s.mode === 'venn' && s.plot.regions.some((r) => r.count === 0)), 'a Venn region with no cell');
    assert.ok(now.sets.some((s) => s.n_sets === 4 && s.states && s.states.includes('off')), 'a set off among four');
    for (const m of ['hist2d', 'heatmap', '3d']) assert.ok(now.ranges.some((r) => r.mode === m && r.diverging && r.mid === 0), `a z-score colour in ${m} has the midpoint 0`);
    for (const m of ['density', 'upset', 'pie', 'bar']) assert.ok(now.ranges.some((r) => r.mode === m && r.diverging && r.mid === null), `a z-score colour in ${m} has none`);
    const pairs = (a, b) => now.set_orders.some((o) => o.case.startsWith('by name: ') && o.names.join() === [a, b].join() && o.order[0] === 1);
    assert.ok(pairs('B2', 'B cells') && now.set_orders.find((o) => o.case === 'by name: CD4 T against CD 8').order[0] === 1 && now.set_orders.find((o) => o.case === 'by name: set1 against set 1').order[0] === 1, 'the pairs the first reference ordered the wrong way');
    assert.ok(now.set_orders.some((o) => o.name_rank && new Set(o.name_rank).size < o.name_rank.length), 'names the collator ties');
    assert.ok(now.axis_orders.some((o) => o.values && o.values.includes('Infinity')) && now.axis_orders.some((o) => o.values && o.values.includes('-Infinity')), 'an infinite height each way');
    const held = now.tables.find((t) => t.name.startsWith('top level: a factor level whose')).table.top.held;
    assert.deepEqual(held, [1, 0, 1], 'a factor level of cells all 0 is not held');
    assert.ok(now.sets.some((s) => s.extra.top && s.extra.minSize && s.plot.hidden.regions > 0), 'top with a minimum size');
    assert.ok(now.ranges.some((r) => r.lo !== null && r.hi === null), 'a lone limit written alone');
    assert.ok(now.ranges.some((r) => r.name.includes('past') && r.hi === 15), 'a lone limit past the data\'s end');
    assert.ok(now.ranges.some((r) => r.diverging && r.mid === 0), 'a z-score colour with the midpoint 0');
    assert.ok(now.ranges.some((r) => r.lo === null && r.hi === null && r.mid === null), 'automatic');
    assert.ok(now.density_axes.some((d) => d.adjust !== 1 && d.floored) && now.density_axes.some((d) => d.adjust !== 1 && !d.floored), 'an adjust other than 1, the floor biting and not');
    assert.ok(now.bandwidths.some((b) => b.result.floored) && now.bandwidths.some((b) => !b.result.floored), 'the floor bites and does not');
    assert.ok(now.smooth1.some((s) => s.method === null && s.counts.length > 100), 'a kernel by transform');
    assert.ok(now.pies.some((p) => p.marks.runs.length) && now.pies.some((p) => p.marks.other.length), 'runs of bins and collected levels');
    assert.ok(now.pies.some((p) => p.slices_max !== null && p.marks.other.length), 'Most slices collects');
    assert.ok(now.arrangements.some((a) => a.shown === 'fill') && now.arrangements.some((a) => a.mode === 'histogram' && a.stored === 'dodge' && a.shown === 'overlay'));
});
