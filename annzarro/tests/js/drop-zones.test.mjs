/**
 * The drop zones of a panel move: which zone lies under a point, how the sides hold against jitter, and the
 * order the arrow keys walk the places in.
 *
 * Run:  node --test annzarro/tests/js/drop-zones.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
    zoneAt, allZones, nextZone, sideOf, halfOf, offeredSides, barRect, describeZone, MIN_SPLIT_WIDTH, ROW_BAND
} from '../../../static/js/utils/drop-zones.js';
import { placeTile } from '../../../static/js/utils/layout-tree.js';

const R = (left, top, width, height) => ({ left, top, width, height });

/**
 * 1000 px wide. Row 0 (y 0 to 600): A on the left, B and a chooser stacked on the right. Row 1 (600 to 1000): C alone.
 * The bottom chooser from 1010.
 */
const targets = {
    bounds: R(0, 0, 1000, 1400),
    rows: [{ index: 0, ...R(0, 0, 1000, 600) }, { index: 1, ...R(0, 610, 1000, 400) }],
    tiles: [
        { id: 'A', ...R(0, 0, 500, 600) },
        { id: 'B', ...R(500, 0, 500, 300) },
        { id: 'C', ...R(0, 610, 1000, 400) }
    ],
    choosers: [{ path: [0, 1, 1], ...R(500, 300, 500, 300) }],
    bottom: R(0, 1020, 1000, 380)
};
const hierarchy = [
    { type: 'split', direction: 'horizontal', children: [{ type: 'tile', id: 'A' }, { type: 'split', direction: 'vertical', children: [{ type: 'tile', id: 'B' }, { type: 'selector' }] }] },
    { type: 'tile', id: 'C' },
    { type: 'selector' }
];
const allowedFor = (id) => (place) => placeTile(hierarchy, id, place) !== null;
const at = (x, y, options = {}) => zoneAt({ x, y }, targets, { sourceId: 'C', allowed: allowedFor('C'), ...options });

test('a panel: the nearest edge by the diagonals', () => {
    assert.equal(at(120, 300).side, 'left');
    assert.equal(at(480, 300).side, 'right');
    assert.equal(at(250, 120).side, 'top');
    assert.equal(at(250, 480).side, 'bottom');
    assert.deepEqual(at(120, 300).place, { beside: 'A', side: 'left' });
});

test('the rectangle shown is the half, inset', () => {
    const zone = at(120, 300);
    assert.deepEqual(zone.rect, R(4, 4, 242, 592));
    assert.deepEqual(halfOf(R(0, 0, 100, 60), 'bottom'), R(0, 30, 100, 30));
});

test('the pane chooser is replaced as a whole', () => {
    const zone = at(750, 450);
    assert.deepEqual(zone.place, { replace: [0, 1, 1] });
    assert.deepEqual(zone.rect, R(504, 304, 492, 292));
});

test('the band at a row edge means a new row, over any panel', () => {
    assert.deepEqual(at(250, 10).place, { row: 0 });
    assert.deepEqual(at(750, 10).place, { row: 0 });
    assert.deepEqual(at(250, 595, { sourceId: 'A', allowed: allowedFor('A') }).place, { row: 1 }, 'the bottom edge of row 0 is the boundary before row 1');
    assert.equal(at(250, 595), null, 'for C, the boundary before its own row changes nothing');
    assert.deepEqual(at(250, 615, { sourceId: 'A', allowed: allowedFor('A') }).place, { row: 1 });
    assert.equal(at(250, 615), null, 'C is the source: the edge of its own row changes nothing');
    assert.equal(at(250, ROW_BAND + 1).place.beside, 'A', 'inside the band is a panel again');
    assert.equal(at(250, 605, { sourceId: 'A', allowed: allowedFor('A') }).place.row, 1, 'the gap and handle between rows');
    const bar = at(250, 10).rect;
    assert.equal(bar.height, 6);
    assert.deepEqual(barRect(targets, 1), R(4, 607, 992, 6));
});

test('the bottom chooser adds a row at the end', () => {
    const own = { sourceId: 'A', allowed: allowedFor('A') };
    assert.deepEqual(at(500, 1100, own).place, { row: 2 });
    assert.deepEqual(at(500, 1100, own).rect, barRect(targets, 2));
    assert.equal(at(500, 1100), null, 'for a panel that is the last row by itself it changes nothing');
});

test('no zone on the source, outside the area, or where nothing would change', () => {
    assert.equal(at(500, 800), null, 'over the source');
    assert.equal(at(-5, 100), null);
    assert.equal(at(500, 2000), null);
    // B beside A on A's side of the split it shares with the chooser: a move that changes nothing is never shown
    const noop = zoneAt({ x: 380, y: 300 }, targets, { sourceId: 'A', allowed: allowedFor('A') });
    assert.equal(noop, null, 'dropping A on A');
});

test('too narrow for a half: left and right are not offered, the pointer gets top or bottom', () => {
    const narrow = {
        ...targets,
        tiles: [{ id: 'N', ...R(0, 0, 2 * MIN_SPLIT_WIDTH - 2, 600) }, { id: 'S', ...R(2000, 0, 100, 100) }],
        rows: [{ index: 0, ...R(0, 0, 1000, 600) }], choosers: [], bottom: null
    };
    assert.deepEqual(offeredSides(narrow.tiles[0]), ['top', 'bottom']);
    assert.deepEqual(offeredSides({ width: 2 * MIN_SPLIT_WIDTH }), ['left', 'right', 'top', 'bottom']);
    const low = zoneAt({ x: 20, y: 400 }, narrow, { sourceId: 'S' });
    assert.equal(low.side, 'bottom');
    const high = zoneAt({ x: 20, y: 200 }, narrow, { sourceId: 'S' });
    assert.equal(high.side, 'top');
});

test('hysteresis: the side holds until the pointer is clear of the diagonal', () => {
    const tile = { left: 0, top: 0, width: 400, height: 400 };
    const seen = sideOf(tile, 130, 100);
    assert.equal(seen.side, 'top');
    // just across the diagonal into the left zone: still top while shown
    const prev = at(250, 120);
    assert.equal(prev.side, 'top');
    const t = { ...targets, tiles: [{ id: 'A', ...R(0, 0, 500, 600) }, ...targets.tiles.slice(1)] };
    const justLeft = zoneAt({ x: 150, y: 200 }, t, { sourceId: 'C', allowed: allowedFor('C'), prev: { target: 'tile:A', side: 'top', key: 'x' } });
    assert.equal(sideOf(t.tiles[0], 150, 200).side, 'left');
    assert.equal(justLeft.side, 'top', 'held');
    const clearly = zoneAt({ x: 60, y: 300 }, t, { sourceId: 'C', allowed: allowedFor('C'), prev: { target: 'tile:A', side: 'top', key: 'x' } });
    assert.equal(clearly.side, 'left', 'clear of the diagonal: it changes');
    // another panel: no memory
    const other = zoneAt({ x: 560, y: 150 }, t, { sourceId: 'C', allowed: allowedFor('C'), prev: { target: 'tile:A', side: 'top', key: 'x' } });
    assert.equal(other.place.beside, 'B');
});

test('the keyboard: zones in reading order from the panel, nearest in that direction', () => {
    const zones = allZones(targets, { sourceId: 'C', allowed: allowedFor('C') });
    const keys = zones.map((z) => z.key);
    assert.ok(keys.includes('beside:A:left') && keys.includes('replace:0.1.1') && keys.includes('row:0'));
    assert.ok(!keys.some((k) => k.startsWith('beside:C:')), 'never the panel itself');
    assert.ok(!keys.includes('row:1') && !keys.includes('row:2'), 'C is alone in row 1: the boundaries next to it change nothing');
    const own = R(0, 610, 1000, 400);
    // Up from C: the boundary above it is no place (it changes nothing), so the nearest is a bottom half above
    const first = nextZone(zones, null, own, 'up');
    assert.ok(first, 'a place above');
    assert.ok(first.rect.top + first.rect.height <= 610);
    // Up again goes further up, never back down
    const second = nextZone(zones, first, own, 'up');
    assert.ok(second.rect.top < first.rect.top || second.rect.top + second.rect.height < first.rect.top + first.rect.height);
    // Down from there returns toward C
    const back = nextZone(zones, second, own, 'down');
    assert.ok(back.rect.top + back.rect.height / 2 > second.rect.top + second.rect.height / 2);
    // nothing below C: its own row is the last one
    assert.equal(nextZone(zones, null, own, 'down'), null);
});

test('the keyboard: sideways steps stay in the row and stop at its end', () => {
    const zones = allZones(targets, { sourceId: 'C', allowed: allowedFor('C') });
    const a = zones.find((z) => z.key === 'beside:A:right');
    const right = nextZone(zones, a, R(0, 610, 1000, 400), 'right');
    assert.ok(right.rect.left >= a.rect.left);
    assert.equal(nextZone(zones, zones.find((z) => z.key === 'beside:B:right'), R(0, 610, 1000, 400), 'right'), null);
});

test('words for a zone', () => {
    const titles = { A: 'Cell Plot 1' };
    assert.equal(describeZone({ place: { beside: 'A', side: 'left' } }, titles), 'Left of Cell Plot 1');
    assert.equal(describeZone({ place: { beside: 'A', side: 'bottom' } }, titles), 'Below Cell Plot 1');
    assert.equal(describeZone({ place: { row: 0 } }), 'A new row at the top');
    assert.equal(describeZone({ place: { row: 2 } }, {}, 2), 'A new row at the bottom');
    assert.equal(describeZone({ place: { row: 1 } }, {}, 3), 'A new row before row 2');
    assert.equal(describeZone({ place: { replace: [0] } }), 'In the empty panel');
    assert.equal(describeZone(null), 'No place there');
});
