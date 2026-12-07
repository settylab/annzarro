/**
 * Moving a panel on the saved layout: where it can go, what the layout is after, and which drops change nothing.
 *
 * Run:  node --test annzarro/tests/js/layout-tree.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { placeTile, hasTile, arrangementKey } from '../../../static/js/utils/layout-tree.js';

const tile = (id) => ({ type: 'tile', id });
const split = (direction, a, b, shares = [50, 50]) => ({
    type: 'split', direction, children: [a, b], panes: shares.map((percentage) => ({ percentage }))
});
const chooser = () => ({ type: 'selector' });
const row = (node, height) => ({ ...node, height });
const bottom = chooser();

/** A | B in row 0, C alone in row 1, D alone in row 2 */
const layout = () => [
    row(split('horizontal', tile('A'), tile('B'), [30, 70]), 500),
    row(tile('C'), 400),
    row(tile('D'), 300),
    bottom
];
const ids = (h) => JSON.stringify(h, (k, v) => (k === 'panes' || k === 'height' ? undefined : v));

test('beside a panel: a side by side drop makes a split at 50 / 50, a drop above or below a full-width panel is a row', () => {
    const after = placeTile(layout(), 'C', { beside: 'D', side: 'right' });
    assert.deepEqual(after[1], row(split('horizontal', tile('D'), tile('C')), 300));
    assert.equal(after.length, 3, 'C left its row, the row is gone');
    assert.deepEqual(after[1].panes, [{ percentage: 50 }, { percentage: 50 }]);
    const above = placeTile(layout(), 'D', { beside: 'C', side: 'top' });
    assert.deepEqual(above.map((n) => n.id || n.type), ['split', 'D', 'C', 'selector'], 'a row above C, not a stack');
    assert.equal(above[1].height, 300, 'D keeps its row height');
    assert.equal(above[2].height, 400, 'C is untouched');
    const left = placeTile(layout(), 'D', { beside: 'C', side: 'left' });
    assert.deepEqual(left[1].children.map((c) => c.id), ['D', 'C']);
    assert.equal(left[1].direction, 'horizontal');
});

test('beside a panel in a split: a same direction drop is a sibling with an equal share, a cross drop halves the slot', () => {
    const sibling = placeTile(layout(), 'D', { beside: 'B', side: 'right' });
    assert.deepEqual(sibling[0].children.map((c) => c.id), ['A', 'B', 'D']);
    const shares = sibling[0].panes.map((p) => p.percentage);
    assert.ok(Math.abs(shares[2] - 100 / 3) < 1e-9, String(shares));
    assert.ok(Math.abs(shares[0] / shares[1] - 30 / 70) < 1e-9, 'the others keep their proportions');
    const cross = placeTile(layout(), 'D', { beside: 'A', side: 'bottom' });
    assert.equal(cross[0].children[0].type, 'split');
    assert.equal(cross[0].children[0].direction, 'vertical');
    assert.deepEqual(cross[0].children[0].children.map((c) => c.id), ['A', 'D']);
    assert.deepEqual(cross[0].panes.map((p) => p.percentage), [30, 70], 'the slot keeps its share');
});

test('the source leaves a split: its sibling takes the room and the split row\'s height; below a full-width panel is a row', () => {
    const after = placeTile(layout(), 'A', { beside: 'D', side: 'bottom' });
    assert.deepEqual(after.map((n) => n.id || n.type), ['B', 'C', 'D', 'A', 'selector']);
    assert.deepEqual(after[0], row(tile('B'), 500));
    assert.deepEqual(after[3], tile('A'), 'A was in a split: its row has no saved height');
});

test('a drop on a pane chooser replaces it and closes the old place', () => {
    const h = [row(split('horizontal', tile('A'), chooser()), 400), row(tile('C'), 300), bottom];
    const after = placeTile(h, 'C', { replace: [0, 1] });
    assert.deepEqual(after, [row(split('horizontal', tile('A'), tile('C')), 400), bottom]);
    // the chooser a panel sits beside: the panel is alone in the row afterwards
    const lone = placeTile(h, 'A', { replace: [0, 1] });
    assert.deepEqual(lone, [row(tile('A'), 400), row(tile('C'), 300), bottom]);
});

test('a chooser that is a row of its own is replaced and keeps the row height', () => {
    const h = [row(tile('A'), 400), row(chooser(), 350), bottom];
    assert.deepEqual(placeTile(h, 'A', { replace: [1] }), [row(tile('A'), 350), bottom]);
});

test('a new row: before a row, or at the end', () => {
    const first = placeTile(layout(), 'D', { row: 0 });
    assert.deepEqual(first.map((n) => n.id || n.type), ['D', 'split', 'C', 'selector']);
    assert.equal(first[0].id, 'D');
    assert.equal(first[0].height, 300, 'a panel that was a row by itself keeps its height');
    const end = placeTile(layout(), 'C', { row: 3 });
    assert.deepEqual(end.map((n) => n.id || n.type), ['split', 'D', 'C', 'selector']);
    // out of a split: its own row, no saved height (the page gives it the default)
    const out = placeTile(layout(), 'A', { row: 3 });
    assert.equal(out[out.length - 2].id, 'A');
    assert.equal(out[out.length - 2].height, undefined);
    assert.deepEqual(out[0], row(tile('B'), 500));
});

test('two panels of one split trade places along its direction and keep their shares', () => {
    const swapped = placeTile(layout(), 'A', { beside: 'B', side: 'right' });
    assert.deepEqual(swapped[0].children.map((c) => c.id), ['B', 'A']);
    assert.deepEqual(swapped[0].panes, [{ percentage: 70 }, { percentage: 30 }]);
    assert.equal(swapped[0].height, 500);
    // three in a row: A goes between B and C, every share kept
    const three = [row({ type: 'split', direction: 'horizontal', children: [tile('A'), tile('B'), tile('C')],
        panes: [{ percentage: 20 }, { percentage: 30 }, { percentage: 50 }] }, 600), bottom];
    const mid = placeTile(three, 'A', { beside: 'B', side: 'right' });
    assert.deepEqual(mid[0].children.map((c) => c.id), ['B', 'A', 'C']);
    assert.deepEqual(mid[0].panes.map((p) => p.percentage), [30, 20, 50]);
});

test('across a split\'s direction the panel leaves and lands as the normal form says', () => {
    // A leaves A | B: B is a row by itself again (500), and A goes below it as a row of its own
    const turned = placeTile(layout(), 'A', { beside: 'B', side: 'bottom' });
    assert.deepEqual(turned.map((n) => n.id || n.type), ['B', 'A', 'C', 'D', 'selector']);
    assert.equal(turned[0].height, 500);
    assert.equal(turned[1].height, undefined);
});

test('drops that change nothing are null', () => {
    const h = layout();
    assert.equal(placeTile(h, 'A', { beside: 'A', side: 'left' }), null, 'on itself');
    assert.equal(placeTile(h, 'A', { beside: 'B', side: 'left' }), null, 'on the side it already occupies');
    assert.equal(placeTile(h, 'B', { beside: 'A', side: 'right' }), null);
    assert.equal(placeTile(h, 'C', { row: 1 }), null, 'before its own single-panel row');
    assert.equal(placeTile(h, 'C', { row: 2 }), null, 'after its own single-panel row');
    assert.notEqual(placeTile(h, 'A', { row: 0 }), null, 'a panel of a split gets a row of its own, above the split');
    assert.equal(placeTile(h, 'C', { beside: 'nobody', side: 'left' }), null);
    assert.equal(placeTile(h, 'C', { row: 9 }), null);
    assert.equal(placeTile(h, 'C', { replace: [3] }), null, 'the bottom chooser is no place');
    assert.equal(placeTile(h, 'Z', { row: 0 }), null);
    assert.equal(placeTile(h, 'C', null), null);
});

test('a row left with choosers only is removed, from the middle too', () => {
    const h = [row(tile('A'), 400), row(split('horizontal', tile('B'), chooser()), 400), row(tile('C'), 400), bottom];
    const after = placeTile(h, 'B', { row: 3 });
    assert.deepEqual(after.map((n) => n.id || n.type), ['A', 'C', 'B', 'selector']);
    assert.ok(!hasTile(chooser()));
});

test('a nested split: the sibling subtree takes over, and a stack that is a row is rows', () => {
    const h = [row(split('horizontal', tile('A'), split('vertical', tile('B'), tile('C'))), 500), bottom];
    const after = placeTile(h, 'A', { beside: 'C', side: 'right' });
    // B above C | A would be a stack as a row: the stack is released into two rows of half the height
    assert.deepEqual(after.map((n) => n.id || n.type), ['B', 'split', 'selector']);
    assert.equal(after[0].height, 250);
    assert.deepEqual(after[1].children.map((c) => c.id), ['C', 'A']);
    assert.equal(after[1].direction, 'horizontal');
    assert.equal(after[1].height, 250);
});

test('the input is never changed', () => {
    const h = layout();
    const copy = JSON.stringify(h);
    placeTile(h, 'A', { beside: 'D', side: 'left' });
    placeTile(h, 'D', { row: 0 });
    assert.equal(JSON.stringify(h), copy);
});

test('every move keeps every panel exactly once', () => {
    const all = (h) => JSON.stringify(h.flatMap(function walk(n) { return n.type === 'tile' ? [n.id] : n.type === 'split' ? n.children.flatMap(walk) : []; }).sort());
    const h = layout();
    const places = [
        { beside: 'D', side: 'left' }, { beside: 'B', side: 'top' }, { beside: 'C', side: 'bottom' }, { row: 0 }, { row: 1 }, { row: 3 }
    ];
    for (const id of ['A', 'B', 'C', 'D']) {
        for (const place of places) {
            const after = placeTile(h, id, place);
            if (after) assert.equal(all(after), all(h), `${id} ${JSON.stringify(place)}`);
        }
    }
});
