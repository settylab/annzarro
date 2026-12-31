/**
 * "Copy Python" sends the owner header of an unlocked page: where visitors may connect agents, only that page is told the dataset's path.
 *
 * Run:  node --test annzarro/tests/js/python-script-owner.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { pythonFile, setOwnerProof } from '../../../static/js/utils/python-script.js';
import { setRecipeProvider } from '../../../static/js/utils/plot-export.js';

test('the request of the file carries the owner header while the page holds the token', async () => {
    const sent = [];
    globalThis.fetch = async (url, options) => { sent.push(options.headers); return new Response(JSON.stringify({ error: 'enough' }), { status: 400 }); };
    setRecipeProvider(() => ({ panel: 'cell-plot-1', panel_set: { dataset: 'a.zarr', view: {} } }));
    const gd = { __exportOptions: () => ({ width: 1, height: 1, scale: 1 }) };
    let token = 'T1';
    setOwnerProof(() => (token ? { 'X-AnnZarro-Owner': token } : {}));
    await pythonFile(gd, 'copy');
    token = null;
    await pythonFile(gd, 'copy');
    const owner = sent.map((h) => new Headers(h).get('X-AnnZarro-Owner'));
    assert.deepEqual(owner, ['T1', null]);
});
