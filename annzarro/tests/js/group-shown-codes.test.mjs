/**
 * The codes a plot, a table column and the export of cells read when a group is turned off (static/js/utils/group-shown-codes.js).
 *
 * Run:  node --test annzarro/tests/js/group-shown-codes.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { shownCodes, hiddenCells, offIndexes } = await import('../../../static/js/utils/group-shown-codes.js');

const ord = (...flags) => ({ all: flags.map(([index, off, small = false]) => ({ index, off, small })) });

test('no group off: the codes themselves, not a copy', () => {
    const codes = Uint8Array.from([0, 1, 2, 255]);
    assert.equal(shownCodes(codes, ord([0, false], [1, false], [2, false]), 255), codes);
    assert.equal(shownCodes(codes, null, 255), codes);
});

test('a group off: its cells are cells in no group in a copy; the codes themselves are never changed', () => {
    const codes = Uint8Array.from([0, 1, 2, 1, 255, 0]);
    const o = ord([0, false], [1, true], [2, false]);
    const out = shownCodes(codes, o, 255);
    assert.deepEqual([...out], [0, 255, 2, 255, 255, 0]);
    assert.deepEqual([...codes], [0, 1, 2, 1, 255, 0], 'the grouping\'s codes are shared and stay as they are');
    assert.equal(shownCodes(codes, o, 255), out, 'one copy per codes and order');
    assert.notEqual(shownCodes(codes, ord([0, false], [1, true], [2, true]), 255), out, 'another order, another copy');
});

test('two bytes wide codes, an empty off group and the collected group', () => {
    const codes = Uint16Array.from([300, 1, 65535, 300]);
    const out = shownCodes(codes, ord([300, true], [1, false]), 65535);
    assert.deepEqual([...out], [65535, 1, 65535, 65535]);
    assert.ok(out instanceof Uint16Array);
    assert.deepEqual(offIndexes(ord([-1, true], [4, true, true], [5, true])), [5], 'a group with no cells and the collected group have no codes to hide');
});

test('hiddenCells: null with no group off; marks exactly the cells of the groups that are off; a cell in no group stays 0; cached per codes and order', () => {
    const codes = Uint8Array.from([0, 1, 2, 1, 255, 0]);
    assert.equal(hiddenCells(codes, ord([0, false], [1, false], [2, false]), 255), null);
    assert.equal(hiddenCells(codes, null, 255), null);
    const o = ord([0, false], [1, true], [2, false]);
    const hide = hiddenCells(codes, o, 255);
    assert.ok(hide instanceof Uint8Array);
    assert.deepEqual([...hide], [0, 1, 0, 1, 0, 0], 'the cell in no group (255) is not hidden: it keeps its gray trace');
    assert.deepEqual([...codes], [0, 1, 2, 1, 255, 0], 'the codes are not touched');
    assert.equal(hiddenCells(codes, o, 255), hide, 'one mask per codes and order');
    assert.notEqual(hiddenCells(codes, ord([0, true], [1, true]), 255), hide);
    const wide = Uint16Array.from([300, 1, 65535, 300]);
    assert.deepEqual([...hiddenCells(wide, ord([300, true]), 65535)], [1, 0, 0, 1]);
});
