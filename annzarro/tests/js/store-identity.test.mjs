/**
 * probeStore (static/js/utils/store-identity.js): a request that was given up while its body was being read is an
 * abort, never an empty answer.
 *
 * Run:  node --test annzarro/tests/js/store-identity.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const { probeStore } = await import('../../../static/js/utils/store-identity.js');

test('probeStore rejects with the abort when the body read is given up', async (t) => {
    const controller = new AbortController();
    const reason = new DOMException('Superseded', 'AbortError');
    t.mock.method(globalThis, 'fetch', async () => ({ ok: true, json: async () => { controller.abort(reason); throw reason; } }));
    await assert.rejects(probeStore('/s.zarr', { signal: controller.signal }), (error) => error === reason);
});

test('probeStore: a body that fails to parse is still an empty one, and a bad status reads as a failure', async (t) => {
    t.mock.method(globalThis, 'fetch', async () => ({ ok: false, status: 500, statusText: 'Boom', json: async () => { throw new SyntaxError('x'); } }));
    const result = await probeStore('/s.zarr', { signal: new AbortController().signal });
    assert.equal(result.ok, false);
    assert.equal(result.reason, 'read_failed');
    assert.equal(result.httpStatus, 500);
});
