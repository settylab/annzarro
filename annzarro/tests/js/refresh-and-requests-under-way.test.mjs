/**
 * A dataset is read again (static/js/data-manager.js, clearDatasetCache: the header's Refresh, a panel's own) while requests for it are under way:
 * who waits for one has its answer, and nobody who asks afterwards is given it, neither by the request itself nor out of the cache.
 *
 * Run:  node --test annzarro/tests/js/refresh-and-requests-under-way.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null, dispatchEvent() {} };
globalThis.CustomEvent = class { constructor(type, init) { this.type = type; this.detail = init?.detail; } };
console.log = () => {};

const { CacheManager } = await import('../../../static/js/cache-manager.js');
const { DataManager } = await import('../../../static/js/data-manager.js');

const A = '/data/a.zarr', B = '/data/b.zarr';
const turns = () => new Promise((done) => setTimeout(done, 5));
let asked = [], file = 1, held = null;

/** What the file holds as the request arrives; the answer waits while `held` is a list. */
globalThis.fetch = async (url, init = {}) => {
    const u = new URL(url, 'http://localhost'), of = file, columns = (u.searchParams.get('cols') || '').split(',');
    asked.push(`${u.pathname.split('/data/')[1]} ${u.searchParams.get('dataset_path')}`);
    if (held) await new Promise((open, fail) => { held.push(open); init.signal?.addEventListener('abort', () => fail(new DOMException('ended', 'AbortError'))); });
    if (u.searchParams.get('format') === 'f32' && u.pathname.includes('/obsm/')) {
        return new Response(new Float32Array(columns.length > 1 ? [of, of * 10, of, of * 10] : [of, of]).buffer, { status: 200, headers: { 'Content-Type': 'application/octet-stream',
            'X-AnnZarro-Shape': columns.length > 1 ? '2,2' : '2', 'X-AnnZarro-Dtype': 'float32', 'X-AnnZarro-Encoding': 'dense' } });
    }
    return new Response(JSON.stringify({ data: { kind: [`file ${of}`] } }), { status: 200, headers: { 'Content-Type': 'application/json' } });
};
const WAYS = {
    'a column': (path, signal) => DataManager.loadObs({ datasetPath: path, columns: ['kind', 'other'], signal }).then((body) => body.data.kind[0]),
    'the codes of a column': (path, signal) => DataManager.loadCategoryCodes(path, 'kind', { signal }).then((codes) => codes.categories[0])
};
const land = async () => { const open = held || []; held = null; open.forEach((go) => go()); await turns(); };
/** Nothing is left of the case before; from here on every answer waits. */
async function begun() { await land(); CacheManager.clear(); asked = []; file = 1; held = []; }

for (const [what, load] of Object.entries(WAYS)) {
    test(`${what}: asked for before, wanted after`, async () => {
        await begun();
        const before = load(A);
        await turns();
        file = 2;
        DataManager.clearDatasetCache(A);
        const after = load(A);
        await turns();
        assert.equal(asked.length, 2, 'a request of its own');
        await land();
        assert.deepEqual(await Promise.all([before, after]), ['file 1', 'file 2'], 'who waited has an answer, who asks afterwards the new one');
        assert.equal(await load(A), 'file 2');
        assert.equal(asked.length, 2, 'and the new one is kept');
    });

    test(`${what}: the old answer lands with nobody asking, and is not kept`, async () => {
        await begun();
        const before = load(A);
        await turns();
        file = 2;
        DataManager.clearDatasetCache(A);
        await land();
        assert.equal(await before, 'file 1');
        assert.equal(await load(A), 'file 2');
    });

    test(`${what}: twice in a row, and only the last is kept`, async () => {
        await begun();
        const all = [];
        for (file = 1; file < 4; file++) { all.push(load(A)); await turns(); if (file < 3) DataManager.clearDatasetCache(A); }
        await land();
        assert.deepEqual(await Promise.all(all), ['file 1', 'file 2', 'file 3']);
        assert.equal(await load(A), 'file 3');
        assert.equal(asked.length, 3);
    });

    test(`${what}: a request of another dataset is joined and kept as before`, async () => {
        await begun();
        const one = load(B);
        await turns();
        DataManager.clearDatasetCache(A);
        const two = load(B);
        await land();
        assert.deepEqual(await Promise.all([one, two]), ['file 1', 'file 1']);
        await load(B);
        assert.equal(asked.length, 1);
    });

    test(`${what}: with nothing under way there is one request, and its answer is kept`, async () => {
        await begun();
        await land();
        await load(A);
        DataManager.clearDatasetCache(A);
        await load(A);
        await load(A);
        assert.equal(asked.length, 2);
    });

    test(`${what}: a load that is ended afterwards still ends its request`, async () => {
        await begun();
        const ends = new AbortController(), before = load(A, ends.signal);
        await turns();
        DataManager.clearDatasetCache(A);
        ends.abort();
        await assert.rejects(before, { name: 'AbortError' });
        await new Promise((done) => setTimeout(done, 400));      // the moment another caller has to join
        await land();
        assert.equal(await load(A), 'file 1');
        assert.equal(asked.length, 2);
    });
}

test('the two columns read together: not kept once the dataset was read again', async () => {
    await begun();
    const both = DataManager.prefetchObsmColumns({ datasetPath: A, obsmKey: 'X_umap', columns: [0, 1] });
    await turns();
    DataManager.clearDatasetCache(A);
    await land();
    await both;
    assert.deepEqual(CacheManager.keys().filter((key) => key.includes('X_umap')), []);
    await DataManager.prefetchObsmColumns({ datasetPath: A, obsmKey: 'X_umap', columns: [0, 1] });
    assert.equal(CacheManager.keys().filter((key) => key.includes('X_umap')).length, 2, 'the case: they are kept otherwise');
});
