/**
 * Choose levels of a Count Plot input (panels/cell-count/levels.js, category-order UX 4.2; UX section 10 findings 1 and 2).
 * Run:  node --test annzarro/tests/js/cell-count-levels.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.PanelManager = { getPanel: () => null, getAllPanels: () => [], getActivePanels: () => [] };
const L = await import('../../../static/js/panels/cell-count/levels.js');

const column = { levels: ['c:A', 'c:B', 'c:C', 'c:D'], categories: ['c:A', 'c:B', 'c:C', 'c:D'], counts: [4, 3, 2, 1] };
const labels = new Map();

test('a re-ticked level of a plain column returns to its place in the column order, not to the end (finding 1)', () => {
    let p = { source: { type: 'obs', key: 'k' } };
    p = L.countTick(p, column, 'c:B', false);
    assert.deepEqual(p.levels, ['c:A', 'c:C', 'c:D']);
    p = L.countTick(p, column, 'c:B', true);
    assert.deepEqual(p.levels, ['c:A', 'c:B', 'c:C', 'c:D']);
    // the first and the last, and one in the middle of a shorter list
    p = L.countTick({ source: p.source, levels: ['c:B', 'c:D'] }, column, 'c:A', true);
    assert.deepEqual(p.levels, ['c:A', 'c:B', 'c:D']);
    p = L.countTick({ source: p.source, levels: ['c:A', 'c:B'] }, column, 'c:D', true);
    assert.deepEqual(p.levels, ['c:A', 'c:B', 'c:D']);
    p = L.countTick({ source: p.source, levels: ['c:A', 'c:D'] }, column, 'c:C', true);
    assert.deepEqual(p.levels, ['c:A', 'c:C', 'c:D']);
});

test('a stored list of an older link keeps its order on an edit that does not touch it', () => {
    const p = L.countTick({ source: { type: 'obs', key: 'k' }, levels: ['c:D', 'c:A', 'c:B'] }, column, 'c:B', false);
    assert.deepEqual(p.levels, ['c:D', 'c:A']);
    const q = L.countTick(p, column, 'c:C', true);
    assert.deepEqual(q.levels, ['c:C', 'c:D', 'c:A'], 'before the first kept level that follows it in the column order');
});

const grouping = { levels: ['g:C', 'g:A'], counts: [5, 9], order: ['g:A', 'g:E', 'g:B', 'g:C'] };

test('a grouping input lists its groups in the grouping\'s order with the empty ones at 0, ticked by default (UX 4.2)', () => {
    const rows = L.countLevelRows({ source: { type: 'cell-group', key: 'G' } }, grouping, labels);
    assert.deepEqual(rows.map((r) => [r.id, r.ticked, r.n, r.empty]), [['g:A', true, 9, false], ['g:E', true, 0, true], ['g:B', true, 0, true], ['g:C', true, 5, false]]);
    assert.equal(L.emptyTicked(rows), 2);
});

test('the kept list of a grouping stays in the grouping\'s order whatever order it was stored in (finding 2)', () => {
    const base = { source: { type: 'cell-group', key: 'G' }, levels: ['g:C', 'g:A', 'g:E'] };
    const rows = L.countLevelRows(base, grouping, labels);
    assert.deepEqual(rows.map((r) => r.id), ['g:A', 'g:E', 'g:B', 'g:C']);
    assert.deepEqual(rows.map((r) => r.ticked), [true, true, false, true]);
    // untick then tick again: the list is the grouping's order, so no bar moves
    const off = L.countTick(base, grouping, 'g:A', false);
    assert.deepEqual(off.levels, ['g:E', 'g:C']);
    const on = L.countTick(off, grouping, 'g:A', true);
    assert.deepEqual(on.levels, ['g:A', 'g:E', 'g:C']);
    // every group ticked: nothing stored
    assert.equal(L.countTick(on, grouping, 'g:B', true).levels, undefined);
});

test('Untick empty groups writes the kept list without them and adds nothing else', () => {
    const p = L.untickEmpty({ source: { type: 'cell-group', key: 'G' } }, grouping);
    assert.deepEqual(p.levels, ['g:A', 'g:C']);
    const again = L.countLevelRows(p, grouping, labels);
    assert.equal(L.emptyTicked(again), 0);
});

test('more than 200 levels: 200 rows and a search that finds the rest', () => {
    const rows = Array.from({ length: 250 }, (_, i) => ({ id: `g:${i}`, label: `Group ${i}`, tickable: true, ticked: true, n: 1 }));
    const shown = L.visibleLevelRows(rows, '');
    assert.equal(shown.rows.length, 200);
    assert.ok(shown.limited && shown.total === 250);
    const hit = L.visibleLevelRows(rows, 'group 249');
    assert.deepEqual(hit.rows.map((r) => r.id), ['g:249']);
    assert.ok(!hit.limited);
});

const withOff = { levels: ['g:C', 'g:A', 'g:B'], counts: [5, 9, 3], order: ['g:A', 'g:E', 'g:B', 'g:C'], off: ['g:B'], offIn: 'Cell types' };

test('a group that is off is not tickable: it comes last under its own heading with its cells, and the others keep their order', () => {
    const rows = L.countLevelRows({ source: { type: 'cell-group', key: 'G' } }, withOff, labels);
    assert.deepEqual(rows.map((r) => [r.id, r.tickable, r.ticked, r.n, !!r.off]),
        [['g:A', true, true, 9, false], ['g:E', true, true, 0, false], ['g:C', true, true, 5, false], ['g:B', false, null, 3, true]]);
    assert.equal(rows[3].offIn, 'Cell types');
    assert.equal(L.emptyTicked(rows), 1, 'only the group that is on and has 0 cells');
});

test('ticking never writes a group that is off into the kept list, and a stored list that holds one keeps it', () => {
    const p = { source: { type: 'cell-group', key: 'G' } };
    assert.deepEqual(L.countTick(p, withOff, 'g:E', false).levels, ['g:A', 'g:C'], 'the off group is not in the list it writes');
    assert.equal(L.countTick(L.countTick(p, withOff, 'g:E', false), withOff, 'g:E', true).levels, undefined, 'all that can be ticked: no list at all');
    const stored = { ...p, levels: ['g:A', 'g:B', 'g:C'] };
    assert.deepEqual(L.countTick(stored, withOff, 'g:C', false).levels, ['g:A', 'g:B'], 'a stored one stays: it applies again when the group is turned on');
    assert.deepEqual(L.countTick(stored, withOff, 'g:E', true).levels, ['g:A', 'g:E', 'g:B', 'g:C']);
});
