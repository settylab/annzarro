/**
 * The rows of a Cell Plot's Choose groups / Choose levels list (plot-utilities/level-chooser.js, 0.8.2 T3).
 *
 * Run:  node --test annzarro/tests/js/level-chooser.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { levelRowsOf, visibleRows, tickRows, LEVEL_ROWS_MAX: ROWS_MAX } = await import('../../../static/js/panels/plot-utilities/level-chooser.js');

const ENTRIES = { ids: ['a', 'b', 'c'], names: ['A', 'B', 'C'], colours: ['#111', '#222', null], counts: [5, 0, 2], order: [2, 0, 1] };

test('rows come in the legend order with a tick unless the id is hidden, the swatch and the cells', () => {
    const rows = levelRowsOf(ENTRIES, ['c']);
    assert.deepEqual(rows.map((r) => r.id), ['b', 'c', 'a']);
    assert.deepEqual(rows.map((r) => r.ticked), [true, false, true]);
    assert.deepEqual(rows.map((r) => r.colour), ['#222', null, '#111']);
    assert.deepEqual(rows.map((r) => r.n), [0, 2, 5]);
    assert.deepEqual(rows.map((r) => r.empty), [true, false, false], 'a group with 0 cells is muted');
});

test('without an order or counts the rows keep the entries order and say nothing of cells', () => {
    const rows = levelRowsOf({ ids: ['x', 'y'], names: ['X', 'Y'] }, []);
    assert.deepEqual(rows.map((r) => [r.id, r.n, r.colour, r.empty]), [['x', null, null, false], ['y', null, null, false]]);
});

test('a search keeps the rows whose name holds it; at most ROWS_MAX are drawn and the rest is said', () => {
    const rows = levelRowsOf(ENTRIES, []);
    assert.deepEqual(visibleRows(rows, 'a').rows.map((r) => r.id).sort(), ['a']);
    assert.equal(visibleRows(rows, '').total, 3);
    const many = levelRowsOf({ ids: Array.from({ length: 300 }, (_, i) => `g${i}`), names: Array.from({ length: 300 }, (_, i) => `G${i}`) }, []);
    const v = visibleRows(many);
    assert.equal(v.rows.length, ROWS_MAX);
    assert.equal(v.limited, true);
    assert.equal(visibleRows(many, 'g29').limited, false);
});

test('ticking and unticking write the hidden list, and an id that is no entry stays', () => {
    assert.deepEqual(tickRows(['gone', 'a'], ['a'], true), ['gone']);
    assert.deepEqual(tickRows(['gone'], ['a', 'b'], false), ['gone', 'a', 'b']);
});

test('groups that are off come last, apart, not tickable, and a search by id is the Count Plot rule only', () => {
    const rows = levelRowsOf({ ...ENTRIES, off: [{ id: 'kz', label: 'Omega', n: 9 }] }, []);
    assert.deepEqual(rows.map((r) => [r.id, r.off === true, r.ticked]), [['b', false, true], ['c', false, true], ['a', false, true], ['kz', true, null]]);
    assert.equal(rows[3].n, 9);
    assert.equal(visibleRows(rows, 'kz').rows.length, 0, 'by name only: "kz" is in no name');
    assert.equal(visibleRows(rows, 'kz', { byId: true }).rows.length, 1);
});
