import test from 'node:test';
import assert from 'node:assert/strict';
import { groupingRankInfo } from '../../../static/js/utils/grouping-rank-info.js';
import { entryTableFor } from '../../../static/js/utils/colour-entries-table.js';
import { groupingColours } from '../../../static/js/utils/grouping-colours.js';

const names = Array.from({ length: 70 }, (_, i) => `g${i}`);
const groups = names.map((_, i) => '#' + ((i % 64) * 3 + 10).toString(16).padStart(2, '0') + '40a0');   // repeats every 64, as the default palette
const MISSING = 255;
const codes = Uint8Array.from([...names.keys(), 0, 0, 5, MISSING]);
const chosenAll = { groups, chosen: names.map(() => true) };
const chosenNone = { groups, chosen: names.map(() => false) };

test('ranks are the group order; cells are counted from the codes, a cell in no group is not', () => {
    const info = groupingRankInfo(codes, MISSING, names, chosenAll);
    assert.equal(info.used, 70);
    assert.deepEqual(Array.from(info.codes.slice(0, 3)), [0, 1, 2]);
    assert.deepEqual([info.counts[0], info.counts[5], info.counts[6]], [3, 2, 1]);
    assert.equal(groupingRankInfo(codes, MISSING, names, chosenAll), info, 'once per codes, names and colours');
});

test('chosen colours go through the table whatever the plot palette: identical join, a lone group keeps its colour', () => {
    const table = entryTableFor(groupingRankInfo(codes, MISSING, names, chosenAll), 70, { past: undefined, palette: 'viridis', stored: null });
    assert.equal(table.choice, 'similar');
    assert.equal(table.entries.length, 64);
    assert.equal(table.entryIndex(0), table.entryIndex(64));
    assert.equal(table.entries[table.entryIndex(10)].colour, groups[10]);
    assert.equal(table.entries[table.entryIndex(10)].members.length, 1);
});

test('colours that are only the default palette by position are not chosen: other, as a column with no stored colours', () => {
    const info = groupingRankInfo(codes, MISSING, names, chosenNone);
    assert.equal(info.own, null);
    const table = entryTableFor(info, 70, { past: undefined, palette: 'uns', stored: null });
    assert.equal(table.choice, 'other');
    assert.equal(table.entries.length, 64);
    assert.equal(table.entries[63].kind, 'other');
    assert.equal(table.entries[63].members.length, 7);
    assert.notEqual(table.entryIndex(0), table.entryIndex(64));
});

test('half or more groups with a chosen colour keep the grouping on its colours', () => {
    const half = { groups, chosen: names.map((_, i) => i < 35) };
    assert.deepEqual(groupingRankInfo(codes, MISSING, names, half).own, groups);
    const fewer = { groups, chosen: names.map((_, i) => i < 34) };
    assert.equal(groupingRankInfo(codes, MISSING, names, fewer).own, null);
});

test('a group with no cell does not make the join cost undefined', () => {
    const info = groupingRankInfo(Uint8Array.from([0, 1]), MISSING, names, chosenAll);
    assert.equal(entryTableFor(info, 70, { past: 'similar', palette: 'uns', stored: null }).entries.length, 64);
});

test('repeat is rank mod 64', () => {
    const table = entryTableFor(groupingRankInfo(codes, MISSING, names, chosenNone), 70, { past: 'repeat', palette: 'uns', stored: null });
    assert.equal(table.entryIndex(66), 2);
});

// which colours were chosen (grouping-colours.js `chosen`)
const reply = (colors, n = 3) => ({ partitionings: [{ levels: ['c:a', 'c:b', 'c:c'].slice(0, n), colors }],
    groups: ['c:a', 'c:b', 'c:c'].slice(0, n).map((id) => ({ key: [id] })) });
const recipe = (extra = {}) => ({ partitionings: [{ source: { type: 'obs', key: 'x' }, ...extra }] });

test('chosen: the dataset colours, a palette, an override; not the default by position', () => {
    const none = groupingColours(recipe(), reply(undefined), ['a', 'b', 'c']);
    assert.deepEqual(none.chosen, [false, false, false]);
    const stored = groupingColours(recipe(), reply({ 'c:a': '#111111', 'c:b': '#222222', 'c:c': '#333333' }), ['a', 'b', 'c']);
    assert.deepEqual(stored.chosen, [true, true, true]);
    const palette = groupingColours(recipe({ colors: { palette: 'viridis' } }), reply(undefined), ['a', 'b', 'c']);
    assert.deepEqual(palette.chosen, [true, true, true]);
    const override = groupingColours(recipe({ colors: { overrides: { 'c:b': '#abcdef' } } }), reply(undefined), ['a', 'b', 'c']);
    assert.deepEqual(override.chosen, [false, true, false]);
});
