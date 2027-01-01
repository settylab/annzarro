/**
 * A change of the cells shown that is canceled, refused or superseded (static/js/data-manager.js, reloadSubset): the cells of before never left, so the
 * number of the dataset stays, and what is drawn of them is current. What is read while the change is under way is of the cells of before.
 *
 * Run:  node --test annzarro/tests/js/cells-change-given-up.test.mjs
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
let calls = [], gates = {}, refused = '';

/** Every answer of a path in `gates` waits for its gate; the first path that contains `refused` fails. */
globalThis.fetch = async (url) => {
    const u = new URL(url, 'http://localhost'), q = Object.fromEntries(u.searchParams), at = u.pathname.replace('/api/v1/data/', '');
    calls.push({ at, subset: q.subset });
    const gate = Object.keys(gates).find((key) => `${at} ${q.subset}`.includes(key));
    if (gate) await gates[gate].promise;                 // an answer that comes after the Cancel all the same
    if (refused && at === refused) return json({ error: 'made to fail' }, 500);
    if (at === 'dataset_structure') return json({ n_obs: 4 });
    if (at === 'subset') {
        const seed = q.subset === 'auto' ? 0 : JSON.parse(q.subset).seed;
        return json({ subset: { n: 2, seed }, key: keyOf(seed), n: 2, n_total: 4, n_eligible: 4, defaults: { threshold: 3, size: 2, seed: 0 } });
    }
    if (at === 'cells') return json({ cells: JSON.parse(q.subset).seed ? [`a${JSON.parse(q.subset).seed}`, 'b'] : ['c1', 'c3'] });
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
function asBefore(before) {
    assert.equal(DataManager.getDatasetGeneration(), before.number, 'the number');
    assert.deepEqual(DataManager.getCells(), before.cells);
    assert.equal(DataManager.getSubsetParam(), keyOf(0));
    assert.deepEqual(DataManager.getSubsetReply(), before.reply);
}
const change = (seed, signal) => { DataManager.setSubsetRequest({ n: 2, seed }); return DataManager.reloadSubset(signal); };

for (const held of ['subset', 'cells']) {
    test(`canceled as /data/${held} is read: a load that began meanwhile has read the cells of before, and a late answer changes nothing`, async () => {
        const before = await opened(), cancel = new AbortController(), open = gate(`${held} ${keyOf(1)}`);
        const ended = assert.rejects(change(1, cancel.signal), { name: 'AbortError' });
        await turns();
        assert.ok(calls.some((c) => c.at === held && c.subset === keyOf(1)), 'the case: they are being read');
        await DataManager.loadObs({ columns: ['cluster'] });
        assert.deepEqual(calls.filter((c) => c.at === 'obs').map((c) => c.subset), [keyOf(0)]);
        assert.equal(DataManager.getDatasetGeneration(), before.number, 'the same number at its beginning');
        cancel.abort();
        open();
        await ended;
        await turns();
        asBefore(before);
    });
}

for (const refusal of ['subset', 'cells']) {
    test(`refused at /data/${refusal}: as before, and the next change goes through`, async () => {
        const before = await opened();
        refused = refusal;
        await assert.rejects(change(1));
        asBefore(before);
        refused = '';
        await change(1);
        assert.equal(DataManager.getDatasetGeneration(), before.number + 1);
        assert.deepEqual(DataManager.getCells(), ['a1', 'b']);
    });
}

test('two changes, the second begun before the first has ended: canceled or not, the first takes nothing from the second', async () => {
    const before = await opened(), cancel = new AbortController(), open = gate(`cells ${keyOf(1)}`);
    const first = assert.rejects(change(1, cancel.signal), { name: 'AbortError' });
    await turns();
    const second = change(2);
    cancel.abort();
    await second;
    open();
    await first;
    await turns();
    assert.equal(DataManager.getDatasetGeneration(), before.number + 1);
    assert.deepEqual([DataManager.getCells(), DataManager.getSubsetParam(), DataManager.getSubsetReply().key], [['a2', 'b'], keyOf(2), keyOf(2)]);
});

test('the first ends as canceled while the second still reads: the second goes through', async () => {
    const before = await opened(), cancel = new AbortController(), open = gate(`cells ${keyOf(2)}`);
    const openFirst = gate(`cells ${keyOf(1)}`);
    const first = assert.rejects(change(1, cancel.signal), { name: 'AbortError' });
    await turns();
    const second = change(2);
    await turns();
    cancel.abort(); openFirst();
    await first;
    open();
    await second;
    assert.equal(DataManager.getDatasetGeneration(), before.number + 1);
    assert.deepEqual([DataManager.getCells(), DataManager.getSubsetParam(), DataManager.getSubsetReply().key], [['a2', 'b'], keyOf(2), keyOf(2)]);
});
