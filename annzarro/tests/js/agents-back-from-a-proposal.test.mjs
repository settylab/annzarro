/**
 * The way back out of a proposal (app/proposal-host.js, `back`): a change of the user's that has no entry yet gets one right behind the view it was made
 * on, before the step reads the address; and no view is put over the one the user went back to.
 *
 * Run:  node --test annzarro/tests/js/agents-back-from-a-proposal.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const listeners = [];
let subscribed = null, applied = {};
const did = [];
globalThis.window = globalThis;
globalThis.location = new URL('http://127.0.0.1:1/?dataset_path=a.zarr#view=x');
globalThis.addEventListener = (type, fn) => { if (type === 'popstate') listeners.push(fn); };
globalThis.history = { state: null, go: (n) => did.push(`go ${n}`) };
const { createProposalHost, proposalHost } = await import('../../../static/js/app/proposal-host.js');
createProposalHost({
    history: { subscribe: (fn) => { subscribed = fn; }, push: (url, label) => { did.push(`entry ${globalThis.history.state.azIdx + 1}`); globalThis.history.state = { azIdx: globalThis.history.state.azIdx + 1 }; subscribed({}); assert.match(url, /view=/); assert.ok(label); } },
    labelOf: () => 'a.zarr', keptIntent: () => ({}), saveIntent() {}, panels: {},
    applyView: async (_target, { still }) => { did.push('shown'); applied = { still }; return { status: 'success' }; },
    notify: (title) => did.push(title),
});
const host = proposalHost();
const VIEW = () => ({ v: 1, layout: { v: 1, hierarchy: [], panelConfigs: {} } });
const at = (index) => { globalThis.history.state = { azIdx: index }; };
/** The browser lands on `index`; its view stands later (`stands`). */
const lands = (index) => { at(index); for (const fn of listeners) fn({ state: globalThis.history.state }); subscribed({}); };
const stands = () => subscribed({ said: null, failed: false, overtaken: false });
const asked = async () => { while (!did.includes('go -1')) await new Promise((resolve) => { setImmediate(resolve); }); };

test.beforeEach(() => { did.length = 0; at(2); });

test('a change gets its own entry as the step out lands, before its view is read', async () => {
    const back = host.back(2, VIEW(), true, 1);
    await asked();
    assert.deepEqual(did, ['go -1'], 'nothing is written before');
    lands(1);
    assert.deepEqual(did, ['go -1', 'entry 2']);
    stands();
    assert.equal(await back, true);
    lands(1); stands();
    assert.deepEqual(did, ['go -1', 'entry 2'], 'once');
});

test('without a change none is made', async () => {
    const back = host.back(2, VIEW(), false, 1);
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['go -1']);
});

test('the user leaves by their own Back before the step is asked for: the page steps no further, and the change stands', async () => {
    const back = host.back(2, VIEW(), true, 1);
    lands(1); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['entry 2', 'shown']);
});

test('they go further back before it: it is said, and nothing is written later', async () => {
    const back = host.back(2, VIEW(), true, 1);
    lands(0); stands();
    assert.equal(await back, true);
    assert.deepEqual(did, ['Change not kept']);
    lands(1); stands(); lands(0); stands(); lands(1); stands();
    assert.deepEqual(did, ['Change not kept'], 'no entry ahead is cut off');
});

test('a proposal that could not be left is never put over the entry the user went back to', async () => {
    const before = VIEW();
    at(1);
    assert.equal(await host.back(null, before, false, 1), true);
    assert.deepEqual(did, ['shown'], 'on its own entry it is');
    assert.equal(applied.still(), true);
    at(0);
    assert.equal(applied.still(), false, 'asked again as it arrives');
    assert.equal(await host.back(null, before, false, 1), true);
    assert.deepEqual(did, ['shown']);
});
