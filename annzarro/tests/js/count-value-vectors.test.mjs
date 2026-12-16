/**
 * The Cell Count Plot's own values as a shared vector file: the share of each base and each statistic of a measure, as the page computes
 * them (utils/count-plot-model.js shareValues and measureValues, through countTable). The Python reference
 * (annzarro/agent/plotspec/reference/stats.py count_share and count_measure) is held to annzarro/tests/data/count_value_vectors.json
 * by annzarro/tests/agent/plotspec/test_reference_stats.py, which also asserts that every base and every statistic is covered.
 *
 * One vector per case and base, and per case and statistic. A vector keeps what a function needs and nothing else: the table's counts and
 * axes (input and levels) for a share, its moments and pooled reference for a statistic. NaN is written as null.
 * Rewrite the file after a deliberate change with `UPDATE_VECTORS=1 node --test annzarro/tests/js/count-value-vectors.test.mjs`.
 *
 * Run:  node --test annzarro/tests/js/count-value-vectors.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { MEASURE_STATS, SHARE_BASES, readGrid, countTable, shareValues, measureValues } from '../../../static/js/utils/count-plot-model.js';

const FILE = new URL('../data/count_value_vectors.json', import.meta.url);
const obs = (key) => ({ source: { type: 'obs', key } });
const nums = (a) => Array.from(a, (v) => (Number.isNaN(v) ? null : v));

/** A grid as the group store holds it: the reply (axes with their levels), the counts block and the measure's five moments per cell. */
const gridOf = (axes, counts, measures = null) => readGrid({
    reply: { n_shown: counts.reduce((s, c) => s + c, 0), n_counted: counts.reduce((s, c) => s + c, 0), axes: axes.map((a) => ({ n_outside: [0, 0], ...a })) },
    counts, measures
});

/** The tables the shares are read from: two inputs on a bar, two on a heatmap, one input, and no cell at all. */
const SHARE_CASES = [
    { name: 'bar x by split, an x level and a split level with no cell', config: { version: 1, mode: 'bar', x: obs('k'), split: obs('c') },
        inputs: ['x', 'split'], axes: [{ levels: ['c:a', 'c:b', 'c:c'] }, { levels: ['s:u', 's:v'] }], counts: [3, 0, 0, 0, 5, 0] },
    { name: 'heatmap x by y, a y level with no cell', config: { version: 1, mode: 'heatmap', x: obs('k'), y: obs('c') },
        inputs: ['x', 'y'], axes: [{ levels: ['c:a', 'c:b'] }, { levels: ['s:u', 's:v', 's:w'] }], counts: [4, 0, 2, 1, 0, 6] },
    { name: 'bar x alone: a base on an input the table lacks is the total', config: { version: 1, mode: 'bar', x: obs('k') },
        inputs: ['x'], axes: [{ levels: ['c:a', 'c:b', 'c:c', 'c:d'] }], counts: [1, 2, 3, 4] },
    { name: 'bar x alone with no cell counted', config: { version: 1, mode: 'bar', x: obs('k') },
        inputs: ['x'], axes: [{ levels: ['c:a', 'c:b'] }], counts: [0, 0] }
];

/** Moments are [n, sum, sumsq, n_above, sum_above] per row. */
const EMPTY = [0, 0, 0, 0, 0];
const MEASURE_CASES = [
    { name: 'an empty row, one cell, a constant row, a negative mean, nothing above, a large offset',
        axes: [{ levels: ['c:a', 'c:b', 'c:c', 'c:d', 'c:e', 'c:f', 'c:g'] }], counts: [0, 1, 4, 5, 3, 2, 3],
        moments: [EMPTY, [1, 3, 9, 1, 3], [4, 8, 16, 0, 0], [5, 10, 30, 2, 7], [3, -6, 14, 0, 0], [2, 1, 1.5, 0, 0], [3, 3000003, 3000006000005, 3, 3000003]] },
    { name: 'a constant pool: every cell has one value, so the SD is 0',
        axes: [{ levels: ['c:a', 'c:b'] }], counts: [2, 3], moments: [[2, 4, 8, 1, 2], [3, 6, 12, 0, 0]] },
    { name: 'a pool that sums to 0',
        axes: [{ levels: ['c:a', 'c:b'] }], counts: [2, 2], moments: [[2, 1, 5, 1, 1], [2, -1, 5, 0, 0]] },
    { name: 'a level turned off leaves the pool',
        axes: [{ levels: ['c:a', 'c:b', 'c:c'], off: ['c:b'], offIn: 'g' }], counts: [2, 3, 4], moments: [[2, 4, 10, 1, 3], [3, 9, 40, 2, 9], [4, 8, 20, 1, 3]] },
    { name: 'the cells with no value stay in the pool and in no bar',
        axes: [{ levels: ['bin:0', 'bin:1', '@na'], edges: [0, 5, 10], bins_made: 2, degenerate: false }], counts: [2, 3, 4],
        moments: [[2, 10, 60, 0, 0], [3, 20, 150, 0, 0], [4, 30, 230, 0, 0]] },
    { name: 'a pool that is a spread at an offset: its SD is 1, not 0',
        axes: [{ levels: ['c:a', 'c:b'] }], counts: [1, 1], moments: [[1, 1e6, 1e12, 1, 1e6], [1, 1e6 + 1, (1e6 + 1) ** 2, 1, 1e6 + 1]] },
    { name: 'no row has a cell with a value',
        axes: [{ levels: ['c:a', 'c:b'] }], counts: [2, 3], moments: [EMPTY, EMPTY] }
];

const shareVectors = () => SHARE_CASES.flatMap((c) => SHARE_BASES.map((base) => {
    const table = countTable(c.config, gridOf(c.axes, c.counts), c.inputs.map((input) => ({ input })));
    return { kind: 'share', case: c.name, base, axes: table.axes.map((a, i) => ({ input: a.input, levels: table.dims[i] })),
        counts: nums(table.count), values: nums(shareValues(table, base)) };
}));

const measureVectors = () => MEASURE_CASES.flatMap((c) => MEASURE_STATS.map((stat) => {
    const table = countTable({ version: 1, mode: 'bar', x: obs('k') }, gridOf(c.axes, c.counts, c.moments), [{ input: 'x' }]);
    return { kind: 'measure', case: c.name, stat, moments: nums(table.moments), pooled: table.pooled && { ...table.pooled },
        values: nums(measureValues(table, stat)) };
}));

const compute = () => ({
    _comment: 'Written by annzarro/tests/js/count-value-vectors.test.mjs from the page\'s own shareValues and measureValues; do not edit.',
    share_bases: [...SHARE_BASES], measure_stats: [...MEASURE_STATS], shares: shareVectors(), measures: measureVectors()
});

test('the Cell Count value vectors are what the page computes', () => {
    const now = compute();
    if (process.env.UPDATE_VECTORS) fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + '\n');
    assert.deepEqual(JSON.parse(fs.readFileSync(FILE, 'utf8')), JSON.parse(JSON.stringify(now)));
});

test('every share base and every measure statistic has a vector', () => {
    const now = compute();
    for (const base of SHARE_BASES) assert.ok(now.shares.some((v) => v.base === base), `no vector for the share base ${base}`);
    for (const stat of MEASURE_STATS) assert.ok(now.measures.some((v) => v.stat === stat), `no vector for the statistic ${stat}`);
    assert.equal(new Set(now.shares.map((v) => v.base)).size, SHARE_BASES.length);
    assert.equal(new Set(now.measures.map((v) => v.stat)).size, MEASURE_STATS.length);
});

test('the vectors reach the edges the rules are about', () => {
    const now = compute();
    const of = (kind, key, value) => now[kind].filter((v) => v[key] === value);
    assert.ok(of('shares', 'base', 'x').some((v) => v.values.includes(null)), 'a share over an empty base is null (NaN)');
    assert.ok(of('measures', 'stat', 'zscore').some((v) => v.values.includes(0)), 'a z-score over a constant pool is 0');
    assert.ok(of('measures', 'stat', 'fraction_of_total').some((v) => v.values.every((x) => x === null) && v.pooled.n > 0), 'a pool that sums to 0 gives no % of total');
    assert.ok(of('measures', 'stat', 'sd').some((v) => v.values.includes(0)), 'a constant row has SD 0');
});
