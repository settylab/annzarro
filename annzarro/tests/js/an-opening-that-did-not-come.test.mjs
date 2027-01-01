/**
 * A dataset whose opening fails, is ended, or is overtaken (static/js/data-manager.js, utils/open-before.js): while it is under way a load that
 * begins waits for its end; after a failure the dataset of before is back, and that load reads it; one that was ended with none
 * after it leaves the page naming a dataset that never opened, of which nothing is to be read.
 *
 * Run:  node --test annzarro/tests/js/an-opening-that-did-not-come.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, getElementById: () => null, dispatchEvent() {} };
globalThis.CustomEvent = class { constructor(type, init) { this.type = type; this.detail = init?.detail; } };
console.error = () => {};

const { CacheManager } = await import('../../../static/js/cache-manager.js');
const { DataManager } = await import('../../../static/js/data-manager.js');

const BIG = '/data/atlas.zarr';
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const keyOf = (seed) => JSON.stringify({ n: 2, seed });
const turns = () => new Promise((done) => setTimeout(done, 5));
let calls = [], gates = {}, refused = '', mark = 'n.r';

/** Every answer of a path in `gates` waits for its gate; the first path that contains `refused` fails. */
globalThis.fetch = async (url) => {
    const u = new URL(url, 'http://localhost'), q = Object.fromEntries(u.searchParams), at = u.pathname.replace('/api/v1/data/', '');
    calls.push({ at, subset: q.subset });
    const gate = Object.keys(gates).find((key) => `${at} ${q.subset}`.includes(key));
    if (gate) await gates[gate].promise;                 // an answer that comes after the Cancel all the same
    if (refused && at === refused) return json({ error: 'made to fail' }, 500);
    if (at === 'dataset_structure') return json({ n_obs: 4 });
    if (at === 'subset') {
        if (q.subset === 'all') return json({ mark, subset: null, key: null, n: 4, n_total: 4, n_eligible: 4, defaults: { threshold: 3, size: 2, seed: 0 } });
        const seed = q.subset === 'auto' ? 0 : JSON.parse(q.subset).seed;
        return json({ mark, subset: { n: 2, seed }, key: keyOf(seed), n: 2, n_total: 4, n_eligible: 4, defaults: { threshold: 3, size: 2, seed: 0 } });
    }
    if (at === 'cells') return json({ cells: !q.subset ? ['c1', 'c2', 'c3', 'c4'] : JSON.parse(q.subset).seed ? [`a${JSON.parse(q.subset).seed}`, 'b'] : ['c1', 'c3'] });
    if (at === 'genes') return json({ genes: ['g0', 'g1'] });
    return json({ data: [] });
};
function gate(on) {
    let open;
    const promise = new Promise((done) => { open = done; });
    gates[on] = { promise };
    return () => { delete gates[on]; open(); };
}
async function opened() {
    CacheManager.clear();
    gates = {}; refused = '';
    DataManager.setSubsetRequest({ n: 2, seed: 0 });      // 'auto' would keep the cells of the case before
    await DataManager.setCurrentDataset(BIG, true);
    calls = [];
    return { number: DataManager.getDatasetGeneration(), cells: DataManager.getCells(), reply: DataManager.getSubsetReply() };
}
const OTHER = '/data/other.zarr';
/** [an opening is under way, its names are awaited, the dataset the page names]: with the first and not the second, no plot at rest begins a load. */
const state = () => [DataManager.isOpening(), DataManager.namesPending(), DataManager.getCurrentDataset()];
/** An opening whose genes are held; `open` lets them come, `ended.abort()` ends it. */
async function opening() {
    const open = gate('genes'), ended = new AbortController(), done = DataManager.setCurrentDataset(OTHER, true, ended.signal);
    done.catch(() => {});
    await turns();
    assert.deepEqual(state(), [true, true, OTHER], 'the case: it is under way');
    return { open, ended, done };
}

test('one that fails: the dataset of before is back, and a load begun meanwhile reads that one', async () => {
    const before = await opened(), { open, done } = await opening();
    let read = null;
    DataManager.whenNamesLoaded().then(() => { read = [DataManager.getCurrentDataset(), DataManager.getCells()]; });
    refused = 'genes';
    open();
    await assert.rejects(done);
    await turns();
    assert.deepEqual([state(), read], [[false, false, BIG], [BIG, before.cells]]);
    assert.notEqual(DataManager.getDatasetGeneration(), before.number, 'what was drawn before is not current: an option loads the plot');
});

test('one that is ended with none after it: the dataset of before is back with its cells', async () => {
    const before = await opened();
    const { open, ended, done } = await opening();
    ended.abort();
    open();
    await assert.rejects(done, { name: 'AbortError' });
    await turns();
    assert.deepEqual([state(), DataManager.getCells()], [[false, false, BIG], before.cells]);
    await DataManager.setCurrentDataset(BIG, true);
    assert.deepEqual(state(), [false, false, BIG], 'and it opens again');
});

for (const [how, end] of [['opens', '/data/third.zarr'], ['fails', BIG]]) {
    test(`one that is ended by a second, which ${how}: the second decides`, async () => {
        await opened();
        const { open, ended, done } = await opening();
        ended.abort();
        const second = DataManager.setCurrentDataset('/data/third.zarr', true);
        await turns();
        assert.deepEqual(state(), [true, true, '/data/third.zarr']);
        if (how === 'fails') refused = 'genes';
        open();
        await assert.rejects(done);
        await (how === 'fails' ? assert.rejects(second) : second);
        assert.deepEqual(state(), [false, false, end]);
    });
}

for (const [how, seed] of [['comes', 1], ['fails', 1], ['is ended', 1]]) {
    test(`the dataset on screen read again while other cells of it come: they are kept, and the reading ${how}`, async () => {
        await opened();
        const structure = gate('dataset_structure'), names = gate('cells');
        DataManager.setSubsetRequest({ n: 2, seed });
        const part = DataManager.reloadSubset();
        await turns();
        assert.deepEqual(calls.map((c) => c.at), ['subset', 'cells'], 'the case: the names of the part are on their way');
        DataManager.refreshCacheForDataset(BIG);
        const ended = new AbortController(), again = DataManager.setCurrentDataset(BIG, true, ended.signal);
        again.catch(() => {});
        await turns();
        names();
        await part;
        calls = [];
        if (how === 'fails') refused = 'genes';
        if (how === 'is ended') ended.abort();
        structure();
        if (how === 'comes') await again; else await assert.rejects(again);
        assert.deepEqual([state(), DataManager.getSubset().subset.seed, DataManager.getCells()], [[false, false, BIG], seed, ['a1', 'b']]);
        if (how === 'comes') assert.deepEqual(calls.map((c) => c.at).filter((at) => at !== 'dataset_structure'), ['subset', 'cells', 'genes'], 'read anew');
    });
}

test('an opening reads the dataset anew, also within the time its answers are kept, and what is held for its cells is forgotten with them', async () => {
    await opened();
    let forgotten = 0;
    DataManager.setReadAgainHandler(() => { forgotten += 1; }, null);
    await DataManager.setCurrentDataset(OTHER, true);
    calls = [];
    DataManager.setSubsetRequest({ n: 2, seed: 0 });
    await DataManager.setCurrentDataset(BIG, true);
    assert.deepEqual([forgotten, calls.map((c) => c.at)], [2, ['dataset_structure', 'subset', 'cells', 'genes']]);
});

test('other cells of the dataset on screen forget nothing, but after a reading of it that failed they do, once', async () => {
    await opened();
    let forgotten = 0;
    DataManager.setReadAgainHandler(() => { forgotten += 1; }, null);
    const part = async (seed) => { DataManager.setSubsetRequest({ n: 2, seed }); await DataManager.reloadSubset(); };
    await part(1);
    assert.equal(forgotten, 0);
    refused = 'dataset_structure';
    await assert.rejects(DataManager.setCurrentDataset(BIG, true));
    refused = '';
    assert.equal(forgotten, 0, 'the cells of before stand, and what is held for them');
    await part(2);
    assert.equal(forgotten, 1);
    await part(3);
    assert.equal(forgotten, 1);
});

test('where the server gives no mark of the cells, other cells of the dataset use nothing kept', async () => {
    for (const [given, times] of [['n.r', 0], [undefined, 1]]) {
        mark = given;
        await opened();
        let forgotten = 0;
        DataManager.setReadAgainHandler(() => { forgotten += 1; }, null);
        CacheManager.set(`/api/v1/data/obs?dataset_path=${encodeURIComponent(BIG)}&columns=kind`, { data: {} });
        DataManager.setSubsetRequest({ n: 2, seed: 1 });
        await DataManager.reloadSubset();
        assert.deepEqual([forgotten, CacheManager.keys().some((key) => key.includes('columns=kind'))], [times, !times], String(given));
    }
    mark = 'n.r';
});

test('from every cell to a part, where the server gives a mark: nothing kept is forgotten', async () => {
    await opened();
    DataManager.setSubsetRequest(null);
    await DataManager.setCurrentDataset(BIG, true);
    assert.deepEqual([DataManager.getSubset(), DataManager.getCells().length, DataManager.getSubsetReply().mark], [null, 4, 'n.r'], 'the case: every cell is shown');
    let forgotten = 0;
    DataManager.setReadAgainHandler(() => { forgotten += 1; }, null);
    CacheManager.set(`/api/v1/data/obs?dataset_path=${encodeURIComponent(BIG)}&columns=kind`, { data: {} });
    DataManager.setSubsetRequest({ n: 2, seed: 1 });
    await DataManager.reloadSubset();
    DataManager.setSubsetRequest(null);
    await DataManager.reloadSubset();
    assert.deepEqual([forgotten, DataManager.getCells().length, CacheManager.keys().some((key) => key.includes('columns=kind'))], [0, 4, true]);
});
