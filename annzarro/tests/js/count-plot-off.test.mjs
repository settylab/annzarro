/**
 * A group that is turned off in a grouping a Count Plot uses is not drawn or counted (group-off-rev3-082.md 4): the one function
 * is `project()` of utils/count-plot-model.js, so what is drawn and what is counted are the same cells by construction.
 *
 * Run:  node --test annzarro/tests/js/count-plot-off.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const M = await import('../../../static/js/utils/count-plot-model.js');

const obs = (key) => ({ source: { type: 'obs', key } });
const grouping = (key) => ({ source: { type: 'cell-group', key } });

const withContract = ({ counts, measure, ...reply }) => ({
    reply: { ...reply, n_shown: reply.n_counted, axes: reply.axes.map((a) => ({ ...a, n_outside: [0, 0] })) }, counts, measures: measure || null });

/**
 * A grouping on x (levels g:B, g:T, g:NK, with orders and the off list) by a column on the split (c:a, c:b): counts in row-major
 * order, x slowest. B 10 and 6, T 4 and 3, NK 7 and 5: 35 cells.
 */
const COUNTS = [10, 6, 4, 3, 7, 5];
const reply = (off, extra = {}) => withContract({
    axes: [{ levels: ['g:B', 'g:T', 'g:NK'], order: ['g:B', 'g:T', 'g:NK', 'g:Z'], ...(off ? { off, offIn: 'Cell types' } : {}) }, { levels: ['c:a', 'c:b'] }],
    counts: COUNTS, n_counted: 35, ...extra });
const config = { version: 1, mode: 'bar', x: grouping('G'), split: obs('c') };
const inputs = [{ input: 'x' }, { input: 'split' }];
const tableOf = (off, cfg = config, ins = inputs, extra) => M.countTable(cfg, M.readGrid(reply(off, extra)), ins);

test('with nothing off the table is today\'s: no `off` key, the counts and the total as they come', () => {
    const t = tableOf(null);
    assert.equal('off' in t, false);
    assert.deepEqual(Array.from(t.count), [...COUNTS, 0, 0], 'the empty group g:Z is padded as before');
    assert.deepEqual([t.total, t.counted], [35, 35]);
});

test('a level that is off has no row, and total and counted are less by exactly its cells', () => {
    const t = tableOf(['g:T']);
    assert.deepEqual(t.axes[0].levels, ['g:B', 'g:NK', 'g:Z'], 'no row for it; the group with no cell is padded, the one that is off is not');
    assert.deepEqual(Array.from(t.count), [10, 6, 7, 5, 0, 0]);
    assert.deepEqual([t.total, t.counted], [35 - 7, 35 - 7]);
    assert.deepEqual(t.off, { cells: 7, groups: 1, by: [{ input: 'x', title: 'Cell types', levels: [{ id: 'g:T', n: 7 }] }] });
    assert.equal(t.shown, 35, 'the cells shown are what they were: the strip accounts for the difference');
});

test('every share of every base is over the cells left: n / (N - n_off), and sums to 1 over the rows', () => {
    const t = tableOf(['g:T']);
    const left = 35 - 7;
    const share = M.shareValues(t, 'total');
    [10, 6, 7, 5].forEach((n, r) => assert.ok(Math.abs(share[r] - n / left) < 1e-12, `row ${r}`));
    let sum = 0;
    for (let r = 0; r < t.rows; r++) sum += share[r] || 0;
    assert.ok(Math.abs(sum - 1) < 1e-12, 'the drawn bars sum to 1 again');
    // Filled bars: each x level's split shares sum to 1
    const filled = M.shareValues(t, 'x');
    assert.ok(Math.abs(filled[0] + filled[1] - 1) < 1e-12 && Math.abs(filled[2] + filled[3] - 1) < 1e-12);
});

test('an off level on the summed-away factor is not counted and cannot be the most frequent level', () => {
    const cfg = { version: 1, mode: 'hist2d', x: obs('a'), y: obs('b'), value: { kind: 'top_level', factor: grouping('G') } };
    const ins = [{ input: 'x' }, { input: 'y' }, { input: 'factor' }];
    // x (2 levels) by y (1 level) by the grouping (g:B 10 / 3, g:T 4 / 9 per x level)
    const make = (off) => M.countTable(cfg, M.readGrid(withContract({
        axes: [{ levels: ['c:p', 'c:q'] }, { levels: ['c:y'] }, { levels: ['g:B', 'g:T'], order: ['g:B', 'g:T'], ...(off ? { off, offIn: 'Cell types' } : {}) }],
        counts: [10, 4, 3, 9], n_counted: 26 })), ins);
    const all = make(null);
    assert.deepEqual(Array.from(all.top.level), [0, 1], 'p: B is the most frequent (10 over 4); q: T (9 over 3)');
    const off = make(['g:B']);
    assert.deepEqual(Array.from(off.count), [4, 9], 'the cells of g:B are in no rectangle');
    assert.deepEqual(Array.from(off.top.level), [1, 1], 'g:B cannot be the most frequent level: T is');
    assert.deepEqual([off.total, off.off.cells], [13, 13]);
});

test('a cell that is off on two inputs is counted once', () => {
    const cfg = { version: 1, mode: 'heatmap', x: grouping('G'), y: grouping('H') };
    const t = M.countTable(cfg, M.readGrid(withContract({
        axes: [{ levels: ['g:A', 'g:B'], order: ['g:A', 'g:B'], off: ['g:A'], offIn: 'One' }, { levels: ['g:C', 'g:D'], order: ['g:C', 'g:D'], off: ['g:C'], offIn: 'Two' }],
        counts: [1, 10, 100, 1000], n_counted: 1111 })), [{ input: 'x' }, { input: 'y' }]);
    assert.deepEqual(Array.from(t.count), [1000], 'only B x D is left');
    assert.equal(t.off.cells, 1 + 10 + 100, 'A x C, A x D and B x C: each once');
    assert.equal(t.off.groups, 2);
    assert.deepEqual([t.total, t.counted], [1000, 1000]);
});

test('pooled is the moments summed over the kept cells; an off group with 0 cells is not padded and costs nothing', () => {
    const measure = new Float64Array(6 * 5);
    // each cell: n, sum, sumsq (the first three of the five moments)
    COUNTS.forEach((n, c) => { measure[c * 5] = n; measure[c * 5 + 1] = n * (c + 1); measure[c * 5 + 2] = n * (c + 1) ** 2; });
    const cfg = { ...config, measure: { stat: 'mean', source: { type: 'obs', key: 'v' } } };
    const t = M.countTable(cfg, M.readGrid(withContract({ axes: reply(['g:T']).reply.axes, counts: COUNTS, n_counted: 35, measure })), inputs);
    // g:T is cells 2 and 3: left cells 0, 1, 4, 5
    const keep = [0, 1, 4, 5];
    assert.equal(t.pooled.n, keep.reduce((s, c) => s + measure[c * 5], 0));
    assert.equal(t.pooled.sum, keep.reduce((s, c) => s + measure[c * 5 + 1], 0));
    assert.equal(t.pooled.sumsq, keep.reduce((s, c) => s + measure[c * 5 + 2], 0));
    const z = tableOf(['g:Z']);
    assert.deepEqual(z.axes[0].levels, ['g:B', 'g:T', 'g:NK'], 'g:Z has no cell and is off: not padded');
    assert.equal('off' in z, false, 'nothing of it was counted: no strip sentence');
});

test('Cell points: a cell of a group that is off maps to no level of the split, so no point is drawn for it', async () => {
    const { pointsForFigure } = await import('../../../static/js/panels/cell-count/density-points-load.js');
    const { pointTraces } = await import('../../../static/js/panels/cell-count/density-points.js');
    const cfg = { version: 1, mode: 'density2d', x: obs('a'), y: obs('b'), split: grouping('G') };
    const t = M.countTable(cfg, M.readGrid(withContract({
        axes: [{ levels: ['c:p'] }, { levels: ['c:q'] }, { levels: ['g:B', 'g:T', 'g:NK'], order: ['g:B', 'g:T', 'g:NK'], off: ['g:T'], offIn: 'Cell types' }],
        counts: [5, 4, 6], n_counted: 15 })), [{ input: 'x' }, { input: 'y' }, { input: 'split' }]);
    assert.deepEqual(t.axes[2].levels, ['g:B', 'g:NK']);
    // the loaded cells: codes into the grouping's ids, one cell of each of B, T, NK and one in no group
    const loaded = { x: Float64Array.of(0, 1, 2, 3), y: Float64Array.of(0, 1, 2, 3), codes: Uint8Array.of(0, 1, 2, 255), MISSING: 255,
        groupIds: ['g:B', 'g:T', 'g:NK'], total: 4 };
    const pts = pointsForFigure(loaded, t.axes[2].levels, t.axes[2].info);
    assert.deepEqual(Array.from(pts.level), [0, -1, 1, -1], 'the cell of g:T (off) is at no level, like a cell in no group');
    const smooth = [new Float64Array(4).fill(1), new Float64Array(4).fill(1)];
    const traces = pointTraces(pts, { gx: Float64Array.of(0, 3), gy: Float64Array.of(0, 3), smooth, peak: 1, colors: ['#111111', '#222222'], size: 3 });
    assert.equal(traces.reduce((n, tr) => n + tr.x.length, 0) <= 2, true, 'at most the two cells of the levels that are on');
});
