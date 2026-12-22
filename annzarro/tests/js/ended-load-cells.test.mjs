/**
 * A dataset load that was ended (Back while a view still loads) leaves the cells it was reading out of the state: they are not those on screen.
 *
 * Run:  node --test annzarro/tests/js/ended-load-cells.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = { addEventListener() {}, location: { href: 'http://localhost/' }, Config: {} };
globalThis.document = { addEventListener() {}, dispatchEvent() {}, getElementById: () => null, querySelectorAll: () => [] };
const { DataManager } = await import('../../../static/js/data-manager.js');

const reply = (body) => ({
    ok: true, status: 200, headers: { get: k => (k.toLowerCase() === 'content-type' ? 'application/json' : null) },
    text: async () => JSON.stringify(body), json: async () => body,
});

test('the cells of an ended load are not taken, even when their answer came', async () => {
    const ended = new AbortController();
    globalThis.fetch = async (url) => {
        const u = String(url);
        if (u.includes('/data/subset')) {
            return reply({ subset: { n: 2, seed: 0 }, key: 'k', n: 2, n_total: 4, n_eligible: 4, defaults: { size: 100, seed: 0, threshold: 1000 } });
        }
        if (u.includes('/data/cells')) {
            const answer = reply({ cells: ['c1', 'c2'] });
            return { ...answer, text: async () => { ended.abort(); return answer.text(); }, json: async () => { ended.abort(); return answer.json(); } };
        }
        return reply({ n_obs: 4, n_vars: 1, n_var: 1, obs_columns: [], var_columns: [], layers: [], embeddings: [], genes: ['g'], duplicates: 0 });
    };
    DataManager.setSubsetRequest({ n: 2, seed: 0 });
    await assert.rejects(DataManager.setCurrentDataset('/data/proj-x/a.zarr', true, ended.signal), { name: 'AbortError' });
    assert.ok(ended.signal.aborted, 'the case: the cells were asked for');
    assert.equal(DataManager.getSubset(), null);
    assert.deepEqual(DataManager.getCells(), []);
});

test('a load that fails goes back to the dataset that was open, not to one whose load was ended', async () => {
    let failing = '';
    let ended = null;
    globalThis.fetch = async (url) => {
        const u = decodeURIComponent(String(url));
        if (failing && u.includes(failing)) return { ...reply({ error: 'unreadable' }), ok: false, status: 500 };
        if (u.includes('/data/subset')) return reply({ subset: null, n: 2, n_total: 2, defaults: { size: 100, seed: 0, threshold: 1000 } });
        if (u.includes('/data/cells')) { if (ended) ended.abort(); return reply({ cells: ['c1', 'c2'] }); }
        return reply({ n_obs: 2, n_vars: 1, n_var: 1, obs_columns: [], var_columns: [], layers: [], embeddings: [], genes: ['g'], duplicates: 0 });
    };
    DataManager.setSubsetRequest('auto');
    await DataManager.setCurrentDataset('/data/proj-x/open.zarr', true);
    const cells = [...DataManager.getCells()];
    ended = new AbortController();
    await assert.rejects(DataManager.setCurrentDataset('/data/proj-x/left.zarr', true, ended.signal), { name: 'AbortError' });
    ended = null;
    failing = 'fails.zarr';
    await assert.rejects(DataManager.setCurrentDataset('/data/proj-x/fails.zarr', true));
    assert.equal(DataManager.getCurrentDataset(), '/data/proj-x/open.zarr');
    assert.deepEqual([...DataManager.getCells()], cells);
});
