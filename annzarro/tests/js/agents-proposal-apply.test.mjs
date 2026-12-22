/**
 * What the user is told, and what becomes of the proposal, when a step of a decision does not work (static/js/agents/proposal-apply.js):
 * the real module and the real marks of a preview, with a page and a server that do as each test says.
 *
 * Run:  node --test annzarro/tests/js/agents-proposal-apply.test.mjs
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { install } from './agents-minidom.mjs';

const doc = install();
doc.querySelectorAll = () => [];
globalThis.window ??= { addEventListener() {}, removeEventListener() {}, history: { state: null } };
globalThis.fetch = () => new Promise(() => {}); // config.js asks the server at load; nothing answers
globalThis.location ??= { origin: 'http://127.0.0.1:1', hostname: '127.0.0.1', pathname: '/', protocol: 'http:', search: '', hash: '' };
const { createProposals } = await import('../../../static/js/agents/proposal-apply.js');
const { SessionManager } = await import('../../../static/js/session-manager.js');

const TEXT = JSON.stringify({ view: { layout: { hierarchy: [{ type: 'tile', id: 'cell-plot-P3' }], panelConfigs: { 'cell-plot-P3': { id: 'cell-plot-P3' } } } } });
const sha256 = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(TEXT))), (b) => b.toString(16).padStart(2, '0')).join('');
const PROPOSAL = { id: 'f'.repeat(32), sha256, dataset: 'a.zarr', mode: 'replace', agent: 'Claude Code' };
const fails = (error) => async () => { throw error; };

/** The decisions on PROPOSAL with `api` and `host` over a server that agrees and a page that opens what it is given. */
function decisions(t, { api = {}, host = {} } = {}) {
    for (const name of ['warn', 'error']) t.mock.method(console, name, () => {});
    for (const name of ['captureView', 'saveToLocalStorage']) t.mock.method(SessionManager, name, () => ({}));      // they read the panels on screen
    const seen = { said: [], sent: [], back: 0, kept: 0 };
    const page = { dataset: () => 'a.zarr', position: () => 1, keptWhere: () => undefined, onStep: () => () => {}, notify: (_, words) => seen.said.push(words),
        open: async () => ({ status: 'ok', position: 1, losses: [], before: {} }), addPanels: async () => {}, keep: async () => { seen.kept += 1; }, back: async () => { seen.back += 1; }, ...host };
    const server = { proposal: async () => ({ document: TEXT, status: 'pending' }), acceptProposal: async () => ({ status: 'accepted' }), declineProposal: async () => ({}),
        proposalResult: async (_, body) => { seen.sent.push(body); }, ...api };
    const proposals = createProposals({ api: server, page: 'p', host: () => page, changed() {}, closePanel() {} });
    t.after(() => proposals.stop());
    return { proposals, seen, server, bar: () => !!doc.getElementById('agents-preview-bar') };
}

for (const [mode, step] of [['replace', 'open'], ['add', 'addPanels']]) {
    test(`an accepted proposal (${mode}) that the page fails to open is said to the user and to the agent`, async (t) => {
        const { proposals, seen } = decisions(t, { host: { [step]: fails(new Error('test')) } });
        const done = await proposals.accept({ ...PROPOSAL, mode });
        assert.equal(done.status, 'cancelled');
        assert.match(seen.said.join('|'), /accepted but not opened: opening it failed/);
        assert.deepEqual(seen.sent.map((b) => [b.phase, b.panels['cell-plot-P3'].state]), [['accepted', 'error']]);
    });
}

test('a preview that fails to open says so, and the view before it comes back', async (t) => {
    const { proposals, seen, bar } = decisions(t, { host: { open: fails(new Error('test')) } });
    await proposals.preview(PROPOSAL);
    assert.match(seen.said.join('|'), /could not be opened/);
    assert.deepEqual([proposals.previewing(), bar(), seen.back], [null, false, 1]);
});
