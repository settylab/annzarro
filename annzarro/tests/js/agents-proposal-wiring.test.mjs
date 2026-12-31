/**
 * A controller that was not handed the proposal modules (`env.proposalPage`, boot.js) says so, loudly: an error on the console, and a
 * card in place of each proposal. It never just shows nothing (M3 page review round 3, M1-inject).
 *
 * Run:  node --test annzarro/tests/js/agents-proposal-wiring.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { install } from './agents-minidom.mjs';

const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';

/** The proposal modules, with a page that has `dataset()` open. */
const modules = (dataset) => ({
    proposalHost: () => ({ dataset, position: () => 0, turning: () => false, seen: () => ({ view: '', position: 0, still: true }), keptWhere: () => undefined, onStep: () => () => {} }), proposalCard: () => null,
    createProposals: () => ({ previewing: () => null, onState() {}, discard: async () => {} }),
    createWaitingNotice: () => ({ onState() {}, paint() {}, panelTurned() {}, clear() {} }),
});

async function controllerFor(proposals, env = {}) {
    globalThis.location = { origin: 'http://127.0.0.1:39487', hostname: '127.0.0.1', pathname: '/', protocol: 'http:' };
    install();
    const { createController } = await import('../../../static/js/agents/controller.js');
    const state = { login: false, grants: [], renders: [], drawn: [], proposals, activity_tail: [], policy: { reach: { desktop: true } } };
    const button = { lock() {}, hide() {}, show() {}, isLocked: () => false, onOpen: (fn) => { button.open = fn; }, setExpanded() {} };
    const controller = createController({
        api: { state: async () => ({ status: 'changed', etag: null, state }), me: async () => null, putView: async () => {}, makePrompt: async () => { throw new Error('no prompt here'); }, activity: async () => ({ records: [] }) },
        button, ownerStore: { get: () => null, clear() {}, watch() {} }, instance: INSTANCE, location: globalThis.location, openDatasets: () => [],
        desktop: true, later: () => {}, ...env,
    });
    await controller.start();
    await new Promise((resolve) => setTimeout(resolve, 20));
    controller.openPanel();
    return controller;
}

function watchErrors(t) {
    const said = [];
    const real = console.error;
    console.error = (...args) => { said.push(args.join(' ')); };
    t.after(() => { console.error = real; delete globalThis.document; delete globalThis.bootstrap; });
    return said;
}

test('without the proposal modules the console has an error and each proposal a card that says so', async (t) => {
    const said = watchErrors(t);
    const controller = await controllerFor([{ id: 'a'.repeat(32), agent: 'Claude Code', dataset: 'a.zarr' }]);
    t.after(() => controller.poller.stop());
    assert.ok(said.some((line) => line.includes('env.proposalPage')), said.join('|'));
    const text = globalThis.document.body.textContent;
    assert.match(text, /An agent proposed a change, but this page cannot show it/);
    assert.doesNotMatch(text, /Nothing is waiting/);
});

test('with the modules there is no error', async (t) => {
    const said = watchErrors(t);
    const proposalPage = {
        proposalHost: () => null, proposalCard: () => null,
        createProposals: () => ({ previewing: () => null, onState() {}, discard: async () => {} }),
        createWaitingNotice: () => ({ onState() {}, paint() {}, panelTurned() {}, clear() {} }),
    };
    const controller = await controllerFor([], { proposalPage });
    t.after(() => controller.poller.stop());
    assert.deepEqual(said.filter((line) => line.includes('proposalPage')), []);
});

test('another dataset opened is asked about at once: the rows say nothing of it yet', async (t) => {
    watchErrors(t);
    let open = 'a.zarr';
    let changed = null;
    const asked = [];
    const answer = { login: false, grants: [], renders: [], drawn: [], proposals: [], activity_tail: [], policy: { reach: { desktop: true } } };
    const controller = await controllerFor([], { proposalPage: modules(() => open), openDatasets: () => [{ path: open, label: open }], onDataset: (fn) => { changed = fn; },
        api: { state: async () => { asked.push(open); return { status: 'changed', etag: null, state: answer }; }, me: async () => null, putView: async () => {}, makePrompt: async () => { throw new Error('none'); }, activity: async () => ({ records: [] }) } });
    t.after(() => controller.poller.stop());
    await controller.poller.settled();
    asked.length = 0;
    changed();
    await controller.poller.settled();
    assert.deepEqual(asked, [], 'the same dataset is not asked about again');
    open = 'b.zarr';
    changed();
    await controller.poller.settled();
    assert.deepEqual(asked, ['b.zarr']);
});

test('a card with a filter its agent has not seen is drawn before the panels stand too, without the name of the table', async (t) => {
    watchErrors(t);
    globalThis.window = Object.assign(new EventTarget(), { location: { origin: 'http://127.0.0.1:39487', pathname: '/', search: '', hash: '' }, history: { state: null } });
    t.after(() => { delete globalThis.window; });
    globalThis.location = { origin: 'http://127.0.0.1:39487', hostname: '127.0.0.1', pathname: '/', protocol: 'http:' };
    install();
    const { proposalCard } = await import('../../../static/js/agents/proposal-card.js');
    const { PanelManager } = await import('../../../static/js/panel-manager.js');
    assert.equal(PanelManager.isReady(), false);
    const proposal = { id: 'b'.repeat(32), agent: 'Claude', dataset: 'a.zarr', is_open: true, held_against: 'a.zarr', mode: 'replace', description: 'one', reason: 'two', created: '2026-12-26T10:00:00Z',
        unseen_filters: ['cell-table-a'] };
    const card = proposalCard(proposal, { proposals: { previewing: () => null, opening: () => false, load: () => new Promise(() => {}) }, openDataset: () => 'a.zarr', keptWhere: () => undefined, names: {},
        cache: new Map(), key: 'k', moved: () => false });
    assert.match(card.textContent, /Accept/);
    assert.equal(card.querySelectorAll('.agents-unseen-filter').length, 0);
});
