/**
 * The wait before the one retry of a 503 `read_busy` ends when the load is aborted: a load nobody wants any more does
 * not sleep out Retry-After (up to 10 s) and does not ask the server again.
 *
 * Run:  node --test annzarro/tests/js/busy-retry-abort.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null };

const { CacheManager } = await import('../../../static/js/cache-manager.js');
const { DataManager } = await import('../../../static/js/data-manager.js');

const busy = () => ({
    ok: false, status: 503,
    headers: { get: k => (k === 'Retry-After' ? '1' : k.toLowerCase() === 'content-type' ? 'application/json' : null) },
    text: async () => JSON.stringify({ reason: 'read_busy', error: 'busy' }),
});

test('an abort during the wait ends the load at once and asks no second time', async () => {
    CacheManager.clear();
    let calls = 0;
    globalThis.fetch = async () => { calls += 1; return busy(); };
    const controller = new AbortController();
    const load = DataManager.loadObsp({ datasetPath: '/d/c.zarr', obspKey: 'k', rows: [3], signal: controller.signal });
    load.catch(() => {});
    await new Promise(resolve => setTimeout(resolve, 100));      // the first answer (503) is in, the wait has begun
    assert.equal(calls, 1);
    controller.abort();
    await assert.rejects(load, error => error.name === 'AbortError');
    // the shared request stops 300 ms after its last reader left, well inside the 1 s wait: it never asks again
    await new Promise(resolve => setTimeout(resolve, 1500));
    assert.equal(calls, 1);
});
