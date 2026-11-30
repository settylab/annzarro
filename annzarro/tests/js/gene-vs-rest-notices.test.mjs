/**
 * What the strip says of a Gene Plot's "Mean difference vs. rest" (A5 P2b): the counts of the group and of its rest with what was
 * left out of it, Few cells, No rest (nothing is drawn), and the reading of the groups that are off.
 *
 * Run:  node --test annzarro/tests/js/gene-vs-rest-notices.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

await import('../../../static/js/utils/group-stat-source.js');
const R = await import('../../../static/js/utils/source-registry.js');

const describe = (snap, ctx = { sharers: 1 }) => R.getSource('group-stat').table.describe({ title: 'Cell types', layer: 'logged', groupName: 'B cell', ...snap }, ctx);
const rest = (over = {}) => ({ form: 'subtract', n: 1204, rest: 6674, threshold: 10, offCells: 0, offGroups: 0, otherGroups: 5, factors: 1, ...over });

test('a drawn "vs. rest" says the group\'s cells and its rest\'s in the strip, as a tag only', () => {
    const n = describe({ state: 'ready', rest: rest() });
    assert.equal(n.state, 'restcounts');
    assert.equal(n.tagOnly, true);
    assert.equal(n.blocksAxis, false);
    assert.equal(n.tag.text, 'B cell: 1,204 cells · rest: 6,674 cells');
});

test('with several factors the rest is named by its groups, those that are on when some are off, as in the Cell-Gene Plot', () => {
    const V = rest({ factors: 2, otherGroups: 5 });
    assert.match(describe({ state: 'ready', rest: V }).tag.title, /The rest is all 5 other groups of 'Cell types', not only the other levels of one factor\./);
    const off = describe({ state: 'ready', rest: { ...V, offCells: 212, offGroups: 2 } }).tag.title;
    assert.match(off, /The rest is all 5 other groups of 'Cell types' that are on, not only the other levels of one factor\./);
    assert.doesNotMatch(off, /turned off/);
});

test('what was left out of the rest is said, with its cells and groups', () => {
    const one = describe({ state: 'ready', rest: rest({ offCells: 200, offGroups: 1 }) });
    assert.match(one.tag.title, /The rest leaves out the group that is turned off \(200 cells\)\./);
    const two = describe({ state: 'ready', rest: rest({ offCells: 212, offGroups: 2 }) });
    assert.match(two.tag.title, /The rest leaves out the 2 groups that are turned off \(212 cells\)\./);
});

test('a grouping of several factors says the rest is all the other groups', () => {
    const n = describe({ state: 'ready', rest: rest({ factors: 2, otherGroups: 58 }) });
    assert.match(n.tag.title, /The rest is all 58 other groups of 'Cell types', not only the other levels of one factor\./);
    assert.doesNotMatch(describe({ state: 'ready', rest: rest() }).tag.title, /not only the other levels/);
});

test('Few cells, for the group or for its rest, stays in the strip', () => {
    const small = describe({ state: 'ready', rest: rest({ n: 3 }) });
    assert.deepEqual([small.state, small.severity, small.tag.text, small.tagOnly], ['few', 'warning', 'Few cells', true]);
    assert.match(small.headline, /'B cell' has 3 cells\./);
    const poor = describe({ state: 'ready', rest: rest({ rest: 4 }) });
    assert.match(poor.headline, /The rest of 'B cell' has 4 cells\./);
    assert.equal(describe({ state: 'ready', rest: rest({ n: 10, rest: 10 }) }).state, 'restcounts', 'the threshold itself is not few');
});

test('No rest: nothing is drawn, and the sentence says why', () => {
    const n = describe({ state: 'ready', rest: rest({ rest: 0 }) });
    assert.deepEqual([n.state, n.tag.text, n.blocksAxis], ['norest', 'No rest', true]);
    assert.equal(n.headline, "'B cell' holds every grouped cell, so there is nothing to compare it with.");
});

test('a table\'s cells say the rest is every other cell shown', () => {
    const n = describe({ state: 'ready', groupName: 'Table 1', rest: rest({ table: true, otherGroups: 0, factors: 1 }) });
    assert.match(n.tag.title, /The rest is all other cells shown\./);
    const none = describe({ state: 'ready', groupName: 'Table 1', rest: rest({ table: true, rest: 0 }) });
    assert.equal(none.headline, "'Table 1' holds every cell shown, so there is nothing to compare it with.");
});

test('while the groups that are off are read, the notice says how many (and one other group for a merge)', () => {
    const off = describe({ state: 'computing', reading: { done: 1, total: 2, merge: false } });
    assert.equal(off.headline, 'Reading 2 groups that are turned off, to leave them out of the rest (1 of 2).');
    assert.deepEqual(off.actions.map(([id]) => id), ['score-cancel']);
    assert.equal(describe({ state: 'computing', reading: { done: 1, total: 1, merge: false } }).headline, 'Reading 1 group that is turned off, to leave it out of the rest (1 of 1).');
    assert.equal(describe({ state: 'computing', reading: { done: 2, total: 3, merge: true } }).headline, 'Reading 3 other groups for the rest (2 of 3).');
});

test('the dataset-changing notice names this statistic, and the first use asks in the words of the rest', () => {
    const changing = describe({ state: 'failed', reason: 'store_changing', vsRest: true, layer: 'logged' });
    assert.equal(changing.headline, "'logged' is being written to. Mean difference vs. rest is drawn when writing has stopped.");
    const asks = describe({ state: 'awaiting', vsRest: true, layer: 'logged', estimate: { seconds: 360, reference: { state: 'build', blocks: 9, stale: 9, entries: 10_500_473_009, seconds: 350 } } });
    assert.match(asks.headline, /^Mean difference vs\. rest compares the group with all other cells\. Computing each gene's mean and SD over all cells of 'logged' takes about 6 minutes, once; they are kept for later plots\./);
});
