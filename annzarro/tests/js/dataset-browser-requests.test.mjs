// The requests of one showing of the dataset browser (static/js/utils/dataset-browser-requests.js).
//
// Run: `node --test annzarro/tests/js/dataset-browser-requests.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequestScope, timedOut } from '../../../static/js/utils/dataset-browser-requests.js';
import { abortAllLoads } from '../../../static/js/utils/load-scope.js';

test('asking for a kind again aborts the older request of that kind only', () => {
    const scope = createRequestScope();
    const folder = scope.signal('folder');
    const search = scope.signal('search');
    const newer = scope.signal('folder');
    assert.equal(folder.aborted, true);
    assert.equal(folder.reason.name, 'AbortError');
    assert.equal(search.aborted, false);
    assert.equal(newer.aborted, false);
});

test('abortAll aborts every kind and a signal asked for later is born aborted', () => {
    const scope = createRequestScope();
    const a = scope.signal('folder');
    const b = scope.capped('counts', 60000);
    scope.abortAll('Dataset browser closed');
    assert.equal(a.aborted && b.aborted, true);
    assert.equal(a.reason.message, 'Dataset browser closed');
    assert.equal(scope.signal('quick').aborted, true);
});

test('a dataset change (abortAllLoads) never reaches the scope', () => {
    const scope = createRequestScope();
    const folder = scope.signal('folder');
    abortAllLoads('Dataset changed');
    assert.equal(folder.aborted, false);
});

test('capped aborts at the cap, and timedOut is true only then', async () => {
    const scope = createRequestScope();
    const slow = scope.capped('choose', 5);
    const other = scope.capped('counts', 60000);
    await new Promise(resolve => slow.addEventListener('abort', resolve));
    assert.equal(timedOut(slow), true);
    assert.equal(timedOut(other), false);
    const superseded = scope.signal('counts');
    assert.equal(other.aborted, true);
    assert.equal(timedOut(other), false, 'a newer request is not a timeout');
    assert.equal(timedOut(superseded), false);
    scope.abortAll();
});

test('end forgets a finished request without aborting it, and leaves a newer one alone', () => {
    const scope = createRequestScope();
    const first = scope.signal('folder');
    scope.end('folder', first);
    assert.equal(first.aborted, false);
    const second = scope.signal('folder');
    scope.end('folder', first);               // the first one finished late: the second is still wanted
    scope.abortAll();
    assert.equal(second.aborted, true);
});

test('abort gives up one kind', () => {
    const scope = createRequestScope();
    const text = scope.signal('text');
    const folder = scope.signal('folder');
    scope.abort('text');
    assert.equal(text.aborted, true);
    assert.equal(folder.aborted, false);
});
