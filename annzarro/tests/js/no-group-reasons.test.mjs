/**
 * Why cells are in no group of a grouping (utils/no-group-reasons.js), shared by the Cell Grouping's status and the Cell Count
 * Plot's strip, and a gap's notes in the breakdown (design "one binning editor" B3).
 *
 * Run:  node --test annzarro/tests/js/no-group-reasons.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, status: 404, statusText: 'offline in test' });
const R = await import('../../../static/js/utils/no-group-reasons.js');
const S = await import('../../../static/js/panels/cell-grouping/status.js');
const { normalizeGrouping } = await import('../../../static/js/utils/cell-grouping.js');
const { Coverage, GAP, breakdown } = await import('../../../static/js/utils/coverage.js');

const recipe = normalizeGrouping({ partitionings: [{ source: { type: 'obs', key: 'cell_type' }, levels: ['c:B cell'], rest: 'exclude' }], small: { mode: 'hide' } }).recipe;
const reply = (small) => ({ n_shown: 1000, n_grouped: 600, small, partitionings: [{ levels: ['c:B cell'], counts: [900] }] });

test('the grouping panel and the plot read one function', () => {
    assert.equal(S.noGroupReasons, R.noGroupReasons);
    assert.deepEqual(R.noGroupReasons(recipe, reply({ threshold: 10, mode: 'hide', n_small: 2 }), () => 'cell_type'),
        ['100 are in no ticked level of cell_type', '2 small groups (under 10 cells) are hidden']);
});

test('the hidden small groups say their cells when the reply does', () => {
    assert.deepEqual(R.noGroupReasons(recipe, reply({ threshold: 10, mode: 'hide', n_small: 2, n_cells: 104 }), () => 'cell_type'),
        ['100 are in no ticked level of cell_type', '2 small groups (under 10 cells) are hidden: 104 cells']);
    assert.equal(S.smallLine({ small: { threshold: 10, mode: 'hide', n_small: 2, n_cells: 1104 } }), '2 small groups (under 10 cells), hidden: their 1,104 cells are in no group');
});

test('a gap\'s notes reach its row, and a gap with none has none', () => {
    const cov = new Coverage({ shown: 60, total: 100, unit: 'cells', gaps: [
        { reason: GAP.FILTERED, kind: 'no-group', detail: "in no group of 'G'", source: 'X', count: 40, notes: ['Of the cells shown, in that grouping:', '40 are in no ticked level of a'] },
        { reason: GAP.FILTERED, kind: 'no-value', detail: 'without a value for b', source: 'Color by', count: 0 }] });
    const rows = breakdown(cov).rows;
    assert.equal(rows.length, 1);
    assert.deepEqual([rows[0].label, rows[0].chip, rows[0].count], ["X: in no group of 'G'", "in no group of 'G'", 40]);
    assert.deepEqual(rows[0].notes, ['Of the cells shown, in that grouping:', '40 are in no ticked level of a']);
});
