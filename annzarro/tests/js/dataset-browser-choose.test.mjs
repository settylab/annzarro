// What a click on a dataset does in the dataset browser (static/js/utils/dataset-browser-choose.js).
//
// Run: `node --test annzarro/tests/js/dataset-browser-choose.test.mjs` (node >= 18).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createChooser } from '../../../static/js/utils/dataset-browser-choose.js';
import { createRequestScope, timedOut } from '../../../static/js/utils/dataset-browser-requests.js';

/** A chooser on a real request scope, with a lookup the test answers (or never answers). */
function setup({ answer = null, timeoutMs = 20 } = {}) {
    const calls = [];
    const log = [];
    const scope = createRequestScope();
    const chooser = createChooser({
        lookup: (paths, { signal }) => new Promise((resolve, reject) => {
            calls.push({ paths, signal, resolve });
            signal.addEventListener('abort', () => reject(signal.reason));
            if (answer) resolve(answer(paths));
        }),
        capped: ms => scope.capped('choose', ms),
        timedOut, timeoutMs,
        onBusy: path => log.push(['busy', path, calls.length]),
        onIdle: path => log.push(['idle', path]),
        onUnavailable: path => log.push(['unavailable', path]),
        proceed: path => { log.push(['proceed', path]); return path; }
    });
    return { chooser, calls, log, scope };
}

test('the click is shown as received before the lookup is called', async () => {
    const { chooser, log, calls } = setup({ answer: () => [{ status: 'ok' }] });
    const done = chooser.choose('/d/a.zarr', { needsCheck: true });
    assert.deepEqual(log[0], ['busy', '/d/a.zarr', 0], 'busy was reported with no request made yet');
    assert.equal(calls.length, 1);
    assert.equal(await done, '/d/a.zarr');
    assert.deepEqual(log.map(e => e[0]), ['busy', 'idle', 'proceed']);
});

test('a path the server confirmed asks nothing and opens at once', async () => {
    const { chooser, log, calls } = setup();
    assert.equal(await chooser.choose('/d/a.zarr', { needsCheck: false }), '/d/a.zarr');
    assert.equal(calls.length, 0);
    assert.deepEqual(log, [['proceed', '/d/a.zarr']]);
});

test('a second click on the same row sends nothing', async () => {
    const { chooser, calls, log } = setup();
    chooser.choose('/d/a.zarr', { needsCheck: true });
    assert.equal(await chooser.choose('/d/a.zarr', { needsCheck: true }), null);
    assert.equal(await chooser.choose('/d/a.zarr', { needsCheck: true }), null);
    assert.equal(calls.length, 1);
    assert.equal(log.filter(e => e[0] === 'busy').length, 1);
    chooser.cancel();
});

test('a click on another row aborts the first check and starts that row\'s', async () => {
    const { chooser, calls, log } = setup();
    const first = chooser.choose('/d/a.zarr', { needsCheck: true });
    const second = chooser.choose('/d/b.zarr', { needsCheck: true });
    assert.equal(calls[0].signal.aborted, true);
    assert.equal(calls[1].signal.aborted, false);
    assert.equal(await first, null, 'the replaced choice opens nothing');
    calls[1].resolve([{ status: 'ok' }]);
    assert.equal(await second, '/d/b.zarr');
    assert.deepEqual(log.filter(e => e[0] === 'proceed'), [['proceed', '/d/b.zarr']]);
});

test('unavailable: the row is reported gone and nothing opens', async () => {
    const { chooser, log } = setup({ answer: paths => [{ path: paths[0], status: 'unavailable' }] });
    assert.equal(await chooser.choose('/d/a.zarr', { needsCheck: true }), null);
    assert.deepEqual(log.map(e => e[0]), ['busy', 'idle', 'unavailable']);
});

test('without a cap of its own the check waits 2 seconds', () => {
    const capped = [];
    const chooser = createChooser({
        lookup: () => new Promise(() => {}), capped: ms => { capped.push(ms); return new AbortController().signal; }, timedOut: () => false,
        onBusy() {}, onIdle() {}, onUnavailable() {}, proceed() {}
    });
    chooser.choose('/d/a.zarr', { needsCheck: true });
    assert.deepEqual(capped, [2000]);
});

test('a lookup that never answers is given up at the cap and the dataset opens anyway', async () => {
    const { chooser, log, calls } = setup({ timeoutMs: 10 });
    assert.equal(await chooser.choose('/d/a.zarr', { needsCheck: true }), '/d/a.zarr');
    assert.equal(timedOut(calls[0].signal), true);
    assert.deepEqual(log.map(e => e[0]), ['busy', 'idle', 'proceed']);
});

test('a network error opens the dataset anyway', async () => {
    const log = [];
    const chooser = createChooser({
        lookup: async () => { throw new TypeError('Failed to fetch'); },
        capped: () => new AbortController().signal, timedOut: () => false,
        onBusy: () => log.push('busy'), onIdle: () => log.push('idle'), onUnavailable: () => log.push('unavailable'),
        proceed: path => { log.push('proceed'); return path; }
    });
    assert.equal(await chooser.choose('/d/a.zarr', { needsCheck: true }), '/d/a.zarr');
    assert.deepEqual(log, ['busy', 'idle', 'proceed']);
});

test('the dialog closing aborts the check and nothing opens', async () => {
    const { chooser, scope, log } = setup({ timeoutMs: 60000 });
    const done = chooser.choose('/d/a.zarr', { needsCheck: true });
    chooser.cancel();
    scope.abortAll('Dataset browser closed');
    assert.equal(await done, null);
    assert.deepEqual(log.map(e => e[0]), ['busy', 'idle']);
});

test('the dialog\'s scope aborting without a cancel opens nothing either', async () => {
    const { chooser, scope, log } = setup({ timeoutMs: 60000 });
    const done = chooser.choose('/d/a.zarr', { needsCheck: true });
    scope.abortAll('Dataset browser closed');
    assert.equal(await done, null);
    assert.equal(log.some(e => e[0] === 'proceed'), false);
});
