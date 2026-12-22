// A formula column's stored shape: not a drawn line's (an older reader, which knows only `expr`, leaves it alone), and never removed
// with the last condition that read it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { isDerived, isFormula, orphanedDerived } from '../../../static/js/utils/line-select.js';

const line = { type: 'derived', key: 'y - x', column: '', expr: { y: {}, x: {}, m: 1 } };
const formula = { type: 'derived', key: 'a + 1', column: '', formula: { f: '$0 + 1', of: [{ type: 'obs', key: 'a', column: '' }], text: 'a + 1' } };

test('a formula column is no drawn line', () => {
    assert.deepEqual([isDerived(line), isFormula(line), isDerived(formula), isFormula(formula)], [true, false, false, true]);
});

test('only a line column nobody named goes with its condition', () => {
    const named = { ...line, key: 'kept', name: 'mine' };
    assert.deepEqual(orphanedDerived([line, named, formula], new Set(), (c) => c.key), [line]);
});
