/**
 * The CSV of a Venn or UpSet (utils/set-csv.js): one row for each region, a column for each set named by the set, the regions drawn
 * first in the order shown and then those left out, and a second block with each set's cells.
 *
 * Run:  node --test annzarro/tests/js/set-csv.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });

const S = await import('../../../static/js/utils/set-plot-model.js');
const C = await import('../../../static/js/utils/set-csv.js');
const M = await import('../../../static/js/utils/count-plot-model.js');

function plotOf(config, counts, names, { noValue = [], states } = {}) {
    const k = config.sets.length;
    const axes = Array.from({ length: k }, (_, s) => ({ kind: 'member', levels: ['@in', '@out'], n_outside: [0, 0], ...(noValue[s] !== undefined ? { n_no_value: noValue[s] } : {}) }));
    const total = counts.reduce((a, b) => a + b, 0);
    const grid = M.readGrid({ reply: { n_shown: total + 10, n_counted: total, axes }, counts: Float64Array.from(counts), measures: null });
    const table = M.countTable(config, grid, config.sets.map((_, s) => ({ input: 'sets', set: s })));
    return S.setPlotModel(config, table, { names, states });
}
const sets = (k) => Array.from({ length: k }, (_, s) => ({ source: { type: 'obs', key: `c${s}` }, member: { op: '>', value: s } }));
// grid order: first axis slowest, @in before @out: index = sum over axes of (out ? 1 : 0) * 2^(k-1-axis)
const COUNTS3 = [5, 3, 2, 7, 1, 4, 6, 9];

test('an UpSet: a column for each set by name, the regions drawn in the order shown, then the ones left out', () => {
    const config = { version: 1, mode: 'upset', sets: sets(3), top: 3 };
    const rows = C.setsCsvRows(plotOf(config, COUNTS3, ['Old', 'Young', 'HSPC'], { noValue: [undefined, 4, undefined] }));
    assert.deepEqual(rows[0], ['Old', 'Young', 'HSPC', 'Degree', 'Cells', 'Fraction', 'Drawn']);
    const regions = rows.slice(1, 8);
    assert.equal(regions.length, 7, 'every region of cells, drawn or not');
    assert.deepEqual(regions.map((r) => r[6]), [1, 1, 1, 0, 0, 0, 0], 'drawn first');
    const drawnCounts = regions.slice(0, 3).map((r) => r[4]);
    assert.deepEqual(drawnCounts, [...drawnCounts].sort((a, b) => b - a));
    assert.ok(drawnCounts.every((n) => regions.slice(3).every((r) => n >= r[4])), 'the regions left out are the smaller ones');
    for (const r of regions) assert.equal(r[3], r[0] + r[1] + r[2], 'degree is the sum of the set columns');
    // the second block
    assert.deepEqual(rows[8], []);
    assert.deepEqual(rows[9], ['Set', 'Cells', 'Without a value']);
    assert.deepEqual(rows.slice(10, 13).map((r) => r[0]), ['Old', 'Young', 'HSPC']);
    assert.equal(rows[11][2], 4);
    assert.deepEqual(rows[13].slice(0, 2), ['In no set', 9]);
    assert.deepEqual(rows[14].slice(0, 2), ['Cells shown', 47]);
});

test('two sets with one name are told apart by their letters; a Venn lists every region, empty ones too, all drawn', () => {
    const config = { version: 1, mode: 'venn', sets: sets(2) };
    const rows = C.setsCsvRows(plotOf(config, [4, 0, 3, 8], ['same', 'same']));
    assert.deepEqual(rows[0].slice(0, 2), ['same (A)', 'same (B)']);
    assert.equal(rows.slice(1, 4).length, 3);
    assert.ok(rows.slice(1, 4).every((r) => r[r.length - 1] === 1));
    assert.deepEqual(rows.slice(1, 4).map((r) => r[3]).sort((x, y) => x - y), [0, 3, 4], 'the empty region is listed too');
});

test('the text is CSV: the blocks are told apart by an empty line and a statistic column appears when the bars are coloured', () => {
    const config = { version: 1, mode: 'upset', sets: sets(2), value: { kind: 'count' } };
    const plot = plotOf(config, [4, 0, 3, 8], ['a', 'b']);
    const lines = C.setsCsv(plot).split('\n');
    assert.equal(lines[0], 'a,b,Degree,Cells,Fraction,Count,Drawn');
    assert.ok(lines.includes(''), 'an empty line between the blocks');
    assert.equal(lines.filter((l) => l.startsWith('Set,')).length, 1);
});
