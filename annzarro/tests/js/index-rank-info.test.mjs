/**
 * The obs index as a colour column (utils/index-rank-info.js): its rank info has the shape of `loadRankInfo`'s, so the colour
 * entries treat it like any column, and Other and Repeat both work on it.
 *
 * Run:  node --test annzarro/tests/js/index-rank-info.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { documentElement: { dataset: {}, getAttribute: () => null }, addEventListener() {}, getElementById: () => null };
globalThis.fetch = async () => ({ ok: false, statusText: 'test' });

const { indexColumnRanks, indexRanksOfCells } = await import('../../../static/js/utils/index-rank-info.js');
const { entryTableFor, entriesStatusTag } = await import('../../../static/js/utils/colour-entries-table.js');

const names = (n) => Array.from({ length: n }, (_, i) => `c${i}`);

test('a unique index: counts are 1, ranks follow the cell order, one category per cell', () => {
    const { rankOf, info } = indexColumnRanks(names(300));
    assert.equal(info.used, 300);
    assert.equal(rankOf.get('c0'), 0);
    assert.equal(rankOf.get('c299'), 299);
    assert.deepEqual([...info.counts.slice(0, 3)], [1, 1, 1]);
    assert.equal(info.labels[5], 'c5');
    assert.equal(info.codes[7], 7);
});

test('a repeated name ranks first by its cells', () => {
    const { rankOf, info } = indexColumnRanks(['a', 'b', 'b', 'c']);
    assert.equal(rankOf.get('b'), 0);
    assert.equal(rankOf.get('a'), 1);
    assert.equal(info.used, 3);
    assert.deepEqual([...info.counts], [2, 1, 1]);
});

test('past 2,048 names only the largest 63 are read, as for any column', () => {
    const { info } = indexColumnRanks(names(5000));
    assert.equal(info.used, 5000);
    assert.equal(info.codes.length, 2049);
    assert.equal(info.counts, null);
    assert.equal(info.labels.length, 63);
});

test('the large path: each cell is its own rank, names from the cells', () => {
    const { codes, info } = indexRanksOfCells(500, (i) => `n${i}`);
    assert.equal(codes[499], 499);
    assert.equal(info.labels[2], 'n2');
    assert.equal(info.used, 500);
});

test('the index draws with Other and with Repeat, and the strip says so', () => {
    const { info } = indexColumnRanks(names(300));
    const other = entryTableFor(info, 300, { palette: 'default', stored: null });
    assert.equal(other.bare, false);
    assert.equal(entriesStatusTag(other).text, 'Other: 237 categories');
    const repeat = entryTableFor(info, 300, { past: 'repeat', palette: 'default', stored: null });
    assert.equal(entriesStatusTag(repeat).text, 'Colors repeat: 300 categories in 64 colors');
    assert.equal(entriesStatusTag(repeat).pop.actions.length, 3);
});
