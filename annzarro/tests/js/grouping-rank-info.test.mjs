import test from 'node:test';
import assert from 'node:assert/strict';
import { groupingRankInfo } from '../../../static/js/utils/grouping-rank-info.js';
import { entryTableFor } from '../../../static/js/utils/colour-entries-table.js';

const names = Array.from({ length: 70 }, (_, i) => `g${i}`);
const own = names.map((_, i) => '#' + ((i % 64) * 3 + 10).toString(16).padStart(2, '0') + '40a0');   // repeats every 64, as the default palette
const MISSING = 255;
const codes = Uint8Array.from([...names.keys(), 0, 0, 5, MISSING]);

test('ranks are the group order; cells are counted from the codes, a cell in no group is not', () => {
    const info = groupingRankInfo(codes, MISSING, names, own);
    assert.equal(info.used, 70);
    assert.deepEqual(Array.from(info.codes.slice(0, 3)), [0, 1, 2]);
    assert.deepEqual([info.counts[0], info.counts[5], info.counts[6]], [3, 2, 1]);
    assert.equal(groupingRankInfo(codes, MISSING, names, own), info, 'once per codes, names and colours');
});

test('a grouping with its own colours goes through the table whatever the plot palette: identical colours join, a lone group keeps its colour', () => {
    const info = groupingRankInfo(codes, MISSING, names, own);
    const table = entryTableFor(info, 70, { past: undefined, palette: 'viridis', stored: null });
    assert.equal(table.choice, 'similar');
    assert.equal(table.entries.length, 64);
    assert.equal(table.entryIndex(0), table.entryIndex(64));
    assert.equal(table.entries[table.entryIndex(10)].colour, own[10]);
    assert.equal(table.entries[table.entryIndex(10)].members.length, 1);
});

test('a group with no cell does not make the join cost undefined', () => {
    const info = groupingRankInfo(Uint8Array.from([0, 1]), MISSING, names, own);
    const table = entryTableFor(info, 70, { past: 'similar', palette: 'uns', stored: null });
    assert.equal(table.entries.length, 64);
});

test('repeat is rank mod 64', () => {
    const info = groupingRankInfo(codes, MISSING, names, own);
    const table = entryTableFor(info, 70, { past: 'repeat', palette: 'uns', stored: null });
    assert.equal(table.entryIndex(66), 2);
});
