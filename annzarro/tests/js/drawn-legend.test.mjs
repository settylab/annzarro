/**
 * What a legend lists (0.9.1): the levels and groups the plot draws, in the order and with the colours the full list has.
 *
 * Run:  node --test annzarro/tests/js/drawn-legend.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { drawnIndexes, levelsDrawn } from '../../../static/js/utils/grouping-colours.js';
import { presentLevels } from '../../../static/js/panels/cell-count/colour.js';

test('presentLevels flags the levels of an axis that hold a cell, whatever the other axes', () => {
    // dims [2 conditions, 3 types], stride [3, 1]: row = condition * 3 + type
    const table = { dims: [2, 3], stride: [3, 1], count: Float64Array.from([4, 0, 0, 2, 0, 0]) };
    assert.deepEqual(Array.from(presentLevels(table, 1)), [1, 0, 0]);
    assert.deepEqual(Array.from(presentLevels(table, 0)), [1, 1]);
});

test('presentLevels is read once per table and axis', () => {
    const table = { dims: [3], stride: [1], count: Float64Array.from([1, 0, 1]) };
    assert.equal(presentLevels(table, 0), presentLevels(table, 0));
});

test('drawnIndexes keeps the groups drawn, in the reply order', () => {
    assert.deepEqual(drawnIndexes(5, Int32Array.from([3, 0, 4])), [0, 3, 4]);
    assert.deepEqual(drawnIndexes(3, []), []);
});

test('levelsDrawn lists the levels some drawn group has, in the factor order', () => {
    const reply = { groups: [{ key: ['c:B'] }, { key: ['c:T'] }, { key: ['c:NK'] }, { key: ['@small'] }] };
    const levels = ['c:B', 'c:T', 'c:NK', 'c:M'];
    assert.deepEqual(levelsDrawn(reply, [2, 0], 0, levels), ['c:B', 'c:NK']);
    assert.deepEqual(levelsDrawn(reply, [0, 1, 2], 0, levels), ['c:B', 'c:T', 'c:NK']);
    assert.deepEqual(levelsDrawn(reply, [], 0, levels), []);
});
