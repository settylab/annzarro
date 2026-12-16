// The drawing lane and the view upload hold the server's values: each assertion compares what the page types with `contract.json`.
// Server owners: drawHeartbeatS and imageSide are annzarro/server/agent/renders.py limits, viewResendS the view store's (views.py), claimKinds and
// drawPhases the render enums (renders.py), the claim header and the page pattern the contract's headers and patterns. A failure names the side to change.
// Run: `node --test annzarro/tests/js/agents-contract-draw.test.mjs`.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const { headers, patterns, enums, limits, ms, bodyOf, refusal } = await import('../../../static/js/agents/contract.js');
const { HEARTBEAT_MS, createDrawer } = await import('../../../static/js/agents/draw-run.js');
const { claimKind } = await import('../../../static/js/agents/draw-pick.js');
const { MAX_SIDE } = await import('../../../static/js/agents/draw-plan.js');
const { createDrawApi } = await import('../../../static/js/agents/draw-api.js');
const { viewBody, newPageId } = await import('../../../static/js/agents/view-upload.js');

test('S19: the heartbeat and the resend interval are the contract\'s', () => {
    assert.equal(HEARTBEAT_MS, ms('drawHeartbeatS'), 'draw-run.js HEARTBEAT_MS differs from limits.drawHeartbeatS: read the contract');
});

test('S20: claimKind answers members of claimKinds and every member is answered', () => {
    const render = { dataset: 'bm/aging.zarr' };
    const answers = new Set([
        claimKind(render, { visible: false, dataset: 'bm/aging.zarr' }),
        claimKind(render, { visible: true, dataset: '/data/bm/aging.zarr' }),
        claimKind(render, { visible: true, dataset: 'other.zarr' }),
    ]);
    for (const a of answers) assert.ok(enums.claimKinds.includes(a), `claimKind answers ${a}, which enums.claimKinds lacks: change draw-pick.js`);
    for (const m of enums.claimKinds) assert.ok(answers.has(m), `enums.claimKinds names ${m}, which claimKind never answers: change draw-pick.js`);
});

test('J19: the largest plot side is the upload limit', () => {
    assert.equal(MAX_SIDE, limits.imageSide, 'draw-plan.js MAX_SIDE differs from limits.imageSide: read the contract');
});

test('the claim header is the contract\'s', async () => {
    let sent;
    const api = createDrawApi({ fetchImpl: async (url, init) => { sent = init.headers; return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}), text: async () => '{}' }; }, url: (p) => p });
    await api.done('r1', 'tok').catch(() => {});
    assert.equal(sent && sent[headers.claim], 'tok', 'draw-api.js sends the claim token under a name other than headers.claim: read the contract');
});

test('the phases the heartbeat sends are exactly drawPhases', async () => {
    const seen = new Set();
    for (const immediate of [true, false]) {
        const api = { claim: async () => ({ claim: 'c', limits: { plot_s: 1 }, panels: [], dataset: 'a.zarr' }),
            heartbeat: async (id, claim, { phase }) => { seen.add(phase); return { stop: true }; } };
        const gate = { immediate, whenIdle: async () => false, release() {}, forget() {} };
        const draw = createDrawer({ api, host: { open: async () => ({}), close() {} }, gate, guard: {}, visible: () => true, openDataset: () => 'a.zarr',
            openCells: () => 0, version: '', isStopped: () => false, isRefusal: () => false });
        await draw({ id: 'r1', status: 'queued' });
    }
    assert.deepEqual([...seen].sort(), [...enums.drawPhases].sort(), 'the heartbeat phases differ from enums.drawPhases: change draw-run.js');
});

test('S18: the page id pattern and the body of PUT view are the contract\'s', () => {
    assert.ok(new RegExp(patterns.page).test(newPageId()), 'newPageId makes an id patterns.page refuses: change view-upload.js');
    const page = newPageId();
    const ids = ['cell-plot-1'];
    const body = viewBody({ v: 1 }, ids, null, 0, page, 'data/a.zarr');
    assert.equal(refusal(bodyOf('view_put'), body), null, 'viewBody builds a body the contract refuses');
    assert.equal(refusal(bodyOf('view_put'), viewBody({ v: 1 }, [], null, 0, page, 'data/a.zarr')), null, 'a body with no panels (null) is refused by the contract');
    // each hand check of viewBody has its key in the contract, so the contract refuses what viewBody throws for
    const base = { page, dataset: 'data/a.zarr', view: {}, panels: null, dormant: 0 };
    assert.equal(refusal(bodyOf('view_put'), { ...base, page: 'xyz' }), 'page');
    assert.equal(refusal(bodyOf('view_put'), { ...base, dataset: '' }), 'dataset');
    assert.equal(refusal(bodyOf('view_put'), { ...base, dormant: -1 }), 'dormant');
    assert.equal(refusal(bodyOf('view_put'), { ...base, dormant: 1.5 }), 'dormant');
    assert.throws(() => viewBody({ v: 1 }, ids, null, 0, 'xyz', 'data/a.zarr'), /the page id is 16 hex characters/);
});

test('no module retypes a value of the contract', () => {
    const read = (f) => fs.readFileSync(new URL(`../../../static/js/agents/${f}`, import.meta.url), 'utf8');
    assert.doesNotMatch(read('draw-run.js'), /\b10000\b/, 'draw-run.js retypes the heartbeat');
    assert.doesNotMatch(read('draw-api.js'), /'X-AnnZarro-Claim'/, 'draw-api.js retypes the claim header');
    assert.doesNotMatch(read('draw-plan.js'), /\b8192\b/, 'draw-plan.js retypes the image side');
    assert.doesNotMatch(read('view-upload.js'), /\{16\}|10 \* 60 \* 1000/, 'view-upload.js retypes the page pattern or the resend interval');
    assert.doesNotMatch(read('draw-pick.js') + read('draw-record.js'), /8192|'X-AnnZarro/, 'draw-pick.js or draw-record.js retypes a contract value');
});
