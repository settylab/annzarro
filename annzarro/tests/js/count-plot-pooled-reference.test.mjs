/**
 * H2 (aggregation-hover-082.md 2.3): "% of total" and "Mean, as z-score" are taken against the cells the GRID counted
 * (`grid.pooled`, utils/count-plot-model.js gridOf), which include a cell that sits in no bar (no value on a binned axis).
 * The definitions say "every cell the plot counts": this pins what that means, so the words and the code cannot part.
 *
 * Run:  node --test annzarro/tests/js/count-plot-pooled-reference.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const M = await import('../../../static/js/utils/count-plot-model.js');
const { definitionOf } = await import('../../../static/js/utils/definitions.js');

// one binned axis of two bins and the cells with no value (`@na`): counts 2, 3 and 4; moments are [n, sum, sumsq, n_above, sum_above]
const LEVELS = ['bin:0', 'bin:1', '@na'];
const MOMENTS = [[2, 10, 60, 0, 0], [3, 20, 150, 0, 0], [4, 30, 230, 0, 0]];
const table = () => {
    const config = M.normalizeCountPlot({ version: 1, mode: 'histogram', x: { source: { type: 'obs', key: 'a' }, binning: { method: 'equal_width', bins: 2 } },
        value: { kind: 'measure' }, measure: { stat: 'mean', source: { type: 'obs', key: 's' } } }).config;
    const reply = { axes: [{ levels: LEVELS, edges: [0, 5, 10], bins_made: 2, degenerate: false, n_outside: [0, 0] }], counts: [2, 3, 4], n_counted: 9, n_shown: 9 };
    return M.countTable(config, M.readGrid({ reply, counts: [2, 3, 4], measures: MOMENTS }), [{ input: 'x' }]);
};

test('the bars leave out the cells with no value, and the reference still holds them', () => {
    const t = table();
    assert.equal(t.rows, 2, 'two bars: the no-value cells are in none');
    assert.deepEqual({ ...t.pooled }, { n: 9, sum: 60, sumsq: 440 }, 'the reference is every cell of the grid, the dropped ones included');
});

test('% of total divides by that reference: the bars sum to under 100 when a cell sits in no bar', () => {
    const v = M.measureValues(table(), 'fraction_of_total');
    assert.ok(Math.abs(v[0] - (100 * 10) / 60) < 1e-12 && Math.abs(v[1] - (100 * 20) / 60) < 1e-12, Array.from(v));
    assert.ok(v[0] + v[1] < 100);
});

test('the z-score is the bar mean against that reference\'s mean and population SD', () => {
    const t = table();
    const mean = 60 / 9;
    const sd = Math.sqrt(440 / 9 - mean * mean);
    const v = M.measureValues(t, 'zscore');
    assert.ok(Math.abs(v[0] - (10 / 2 - mean) / sd) < 1e-12 && Math.abs(v[1] - (20 / 3 - mean) / sd) < 1e-12, Array.from(v));
});

test('the words say what the code does', () => {
    assert.match(definitionOf('count', 'fraction_of_total').notes, /also those in no bar/);
    assert.match(definitionOf('count', 'zscore').notes, /in no bar/);
    assert.match(definitionOf('count', 'fraction_of_total').short, /all cells this plot counts/);
    assert.match(definitionOf('count', 'zscore').short, /all cells this plot counts/);
    assert.match(definitionOf('count', 'zscore').notes, /cells this plot counts, not the dataset/);
});
