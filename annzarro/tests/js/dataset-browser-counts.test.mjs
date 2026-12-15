// Counts after names in the dataset browser (static/js/utils/dataset-browser-counts.js).
//
// Run: `node --test annzarro/tests/js/dataset-browser-counts.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
    pendingPaths, chunksOf, countCellText, countCellTitle, forCache, settle, fillCounts, NOT_COUNTED, COUNTS_CAP_MS
} from '../../../static/js/utils/dataset-browser-counts.js';
import { createRequestScope, timedOut } from '../../../static/js/utils/dataset-browser-requests.js';

const entry = (n, extra = {}) => ({ path: `/d/s${n}.zarr`, name: `s${n}.zarr`, kind: 'store', cells: null, genes: null, pending: true, ...extra });

test('pending paths are those of the entries waiting for counts; chunks are 8', () => {
    const rows = [entry(1), entry(2, { pending: undefined, cells: 5 }), { kind: 'folder', path: '/d/f' }, entry(3)];
    assert.deepEqual(pendingPaths(rows), ['/d/s1.zarr', '/d/s3.zarr']);
    assert.deepEqual(chunksOf([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]).map(c => c.length), [8, 2]);
    assert.deepEqual(chunksOf([]), []);
});

test('a pending cell is an ellipsis, a given-up one a dash, each with its reason; a count is a count', () => {
    assert.equal(countCellText(entry(1), null), '…');
    assert.equal(countCellTitle(entry(1)), 'Counting…');
    assert.equal(countCellText({ notCounted: true }, null), '—');
    assert.equal(countCellTitle({ notCounted: true }), NOT_COUNTED);
    assert.equal(countCellText({ cells: 12345 }, 12345), '12,345');
    assert.equal(countCellTitle({ cells: 12345 }), '');
    assert.equal(countCellText({}, null), '');
});

test('the listing cache keeps no placeholder: counts not known are none, and no flag', () => {
    const kept = forCache([entry(1), { ...entry(2), pending: undefined, notCounted: true }, { path: '/d/a', cells: 7, genes: 3 }]);
    assert.deepEqual(kept[0], { path: '/d/s1.zarr', name: 's1.zarr', kind: 'store', cells: null, genes: null });
    assert.equal('notCounted' in kept[1], false);
    assert.deepEqual(kept[2], { path: '/d/a', cells: 7, genes: 3 });
});

test('settle puts the reply on the pending entry and leaves the others; an unavailable one is not counted', () => {
    const rows = [entry(1), entry(2), { path: '/d/x', cells: 1, genes: 1 }];
    const done = settle(rows, { by: new Map([['/d/s1.zarr', { path: '/d/s1.zarr', cells: 10, genes: 4, format: 'zarr format 2' }], ['/d/s2.zarr', { path: '/d/s2.zarr', status: 'unavailable' }]]) });
    assert.equal(done[0].cells, 10); assert.equal(done[0].pending, undefined); assert.equal(done[0].format, 'zarr format 2');
    assert.equal(done[1].notCounted, true); assert.equal(done[1].pending, undefined);
    assert.equal(done[2], rows[2]);
    const gave = settle(rows, { paths: new Set(['/d/s1.zarr']) });
    assert.equal(gave[0].notCounted, true);
    assert.equal(gave[1].pending, true);
});

/** A fill over `n` pending entries with a lookup the test controls. */
function run(n, lookup, capMs = COUNTS_CAP_MS) {
    let entries = Array.from({ length: n }, (_, i) => entry(i));
    const scope = createRequestScope();
    const asked = [];
    let alive = true;
    const done = fillCounts({
        entries: () => entries,
        lookup: (paths, options) => { asked.push(paths); return lookup(paths, options); },
        capped: () => scope.capped('counts', capMs), timedOut, alive: () => alive,
        apply: results => { entries = settle(entries, { by: new Map(results.map(r => [r.path, r])) }); },
        giveUp: paths => { entries = settle(entries, { paths: new Set(paths) }); }
    });
    return { done, asked, scope, entries: () => entries, stop: () => { alive = false; } };
}

test('the cap is 20 seconds', () => assert.equal(COUNTS_CAP_MS, 20000));

test('the counts are asked 8 at a time, one request at a time, and each answer fills its rows', async () => {
    let inFlight = 0, most = 0;
    const r = run(20, async paths => {
        most = Math.max(most, ++inFlight);
        await null;
        inFlight--;
        return paths.map(path => ({ path, cells: 100, genes: 10 }));
    });
    assert.equal(await r.done, true);
    assert.deepEqual(r.asked.map(a => a.length), [8, 8, 4]);
    assert.equal(most, 1);
    assert.ok(r.entries().every(e => e.cells === 100 && !e.pending));
});

test('a request that fails ends the fill: this chunk and the rest read not counted, and nothing is asked again', async () => {
    let calls = 0;
    const r = run(20, async paths => {
        if (++calls === 2) throw new TypeError('Failed to fetch');
        return paths.map(path => ({ path, cells: 1, genes: 1 }));
    });
    assert.equal(await r.done, false);
    assert.equal(calls, 2, 'no retry');
    const rows = r.entries();
    assert.equal(rows.filter(e => e.cells === 1).length, 8);
    assert.equal(rows.filter(e => e.notCounted).length, 12);
    assert.equal(rows.filter(e => e.pending).length, 0, 'no row is left waiting without a request in flight');
});

test('a request that does not answer within the cap is given up: every row not counted, nothing left spinning', async () => {
    const r = run(20, (paths, { signal }) => new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason))), 10);
    assert.equal(await r.done, false);
    assert.equal(r.asked.length, 1, 'the second chunk is not asked after the first timed out');
    assert.equal(r.entries().filter(e => e.notCounted).length, 20);
    assert.equal(r.entries().filter(e => e.pending).length, 0);
});

test('a newer request of the same kind, or closing the dialog, stops the fill without a word', async () => {
    const r = run(10, (paths, { signal }) => new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason))));
    await new Promise(resolve => setImmediate(resolve));
    r.stop();
    r.scope.abort('counts');
    assert.equal(await r.done, false);
    assert.equal(r.entries().filter(e => e.notCounted).length, 0, 'nothing is marked: the folder changed or the dialog closed');
});
