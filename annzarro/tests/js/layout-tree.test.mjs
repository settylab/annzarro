/**
 * Moving a panel on the saved layout: where it can go, what the layout is after, and which drops change nothing.
 *
 * Run:  node --test annzarro/tests/js/layout-tree.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { placeTile, hasTile, arrangementKey } from '../../../static/js/utils/layout-tree.js';
import { replaceNextWrite, takeReplaceHint } from '../../../static/js/utils/history-hint.js';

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

test('beside a panel: the target becomes a split, the moved panel takes the side at 50%', () => {
    const after = placeTile(layout(), 'C', { beside: 'D', side: 'right' });
    assert.deepEqual(after[1], row(split('horizontal', tile('D'), tile('C')), 300));
    assert.equal(after.length, 3, 'C left its row, the row is gone');
    assert.deepEqual(after[1].panes, [{ percentage: 50 }, { percentage: 50 }]);
    const above = placeTile(layout(), 'D', { beside: 'C', side: 'top' });
    assert.equal(above[1].direction, 'vertical');
    assert.deepEqual(above[1].children.map((c) => c.id), ['D', 'C']);
    const left = placeTile(layout(), 'D', { beside: 'C', side: 'left' });
    assert.deepEqual(left[1].children.map((c) => c.id), ['D', 'C']);
    assert.equal(left[1].direction, 'horizontal');
});

test('the source leaves a split: its sibling takes the room and the split row\'s height', () => {
    const after = placeTile(layout(), 'A', { beside: 'D', side: 'bottom' });
    assert.deepEqual(after[0], row(tile('B'), 500));
    assert.deepEqual(after[2], row(split('vertical', tile('D'), tile('A')), 300));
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

test('two panels of one split trade places and keep their shares; the side sets the direction', () => {
    const swapped = placeTile(layout(), 'A', { beside: 'B', side: 'right' });
    assert.deepEqual(swapped[0].children.map((c) => c.id), ['B', 'A']);
    assert.deepEqual(swapped[0].panes, [{ percentage: 70 }, { percentage: 30 }]);
    assert.equal(swapped[0].height, 500);
    const turned = placeTile(layout(), 'A', { beside: 'B', side: 'bottom' });
    assert.equal(turned[0].direction, 'vertical');
    assert.deepEqual(turned[0].children.map((c) => c.id), ['B', 'A']);
    assert.deepEqual(turned[0].panes, [{ percentage: 70 }, { percentage: 30 }]);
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

test('a nested split: the sibling subtree takes over', () => {
    const h = [row(split('horizontal', tile('A'), split('vertical', tile('B'), tile('C'))), 500), bottom];
    const after = placeTile(h, 'A', { beside: 'C', side: 'right' });
    assert.deepEqual(after[0].children[0], tile('B'));
    assert.equal(after[0].direction, 'vertical');
    assert.deepEqual(ids(after[0]), ids(row(split('vertical', tile('B'), split('horizontal', tile('C'), tile('A'))), 500)));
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

test('the history hint is for the arrangement the move made, once', () => {
    const after = placeTile(layout(), 'C', { beside: 'D', side: 'right' });
    replaceNextWrite(after, 1000);
    // a write of another arrangement leaves it
    assert.equal(takeReplaceHint({ layout: { hierarchy: layout() } }, 1500), false);
    // row heights and shares do not matter
    const resized = JSON.parse(JSON.stringify(after));
    resized[0].height = 999;
    assert.equal(takeReplaceHint({ layout: { hierarchy: resized } }, 2000), true);
    assert.equal(takeReplaceHint({ layout: { hierarchy: resized } }, 2001), false, 'taken once');
    replaceNextWrite(after, 1000);
    assert.equal(takeReplaceHint({ layout: { hierarchy: after } }, 20000), false, 'expired');
    assert.notEqual(arrangementKey(after), arrangementKey(layout()));
});
