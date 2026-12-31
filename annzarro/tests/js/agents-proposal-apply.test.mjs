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
const { beginPreview, closePreview, onUndecidedPreview, previewSettled, proposalCame, usersViewStands, viewBusyWhen, viewSettled } = await import('../../../static/js/app/preview-entry.js');
const { SessionManager } = await import('../../../static/js/session-manager.js');
const { DataManager } = await import('../../../static/js/data-manager.js');

const TEXT = JSON.stringify({ view: { layout: { hierarchy: [{ type: 'tile', id: 'cell-plot-P3' }], panelConfigs: { 'cell-plot-P3': { id: 'cell-plot-P3' } } } } });
const sha256 = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(TEXT))), (b) => b.toString(16).padStart(2, '0')).join('');
const PROPOSAL = { id: 'f'.repeat(32), sha256, dataset: 'a.zarr', is_open: true, held_against: 'a.zarr', mode: 'replace', agent: 'Claude Code' };
const refusal = (status, code, data = {}) => Object.assign(new Error(code), { status, code, data: { error: code, ...data } });
const LOST = new TypeError('Failed to fetch');      // no answer: an error without a status
const fails = (error) => async () => { throw error; };

/** The decisions on PROPOSAL with `api` and `host` over a server that agrees and a page that opens what it is given. */
function decisions(t, { api = {}, host = {} } = {}) {
    for (const name of ['warn', 'error']) t.mock.method(console, name, () => {});
    for (const name of ['captureView', 'saveToLocalStorage']) t.mock.method(SessionManager, name, () => ({}));      // they read the panels on screen
    t.mock.method(DataManager, 'getCurrentDataset', () => 'a.zarr');
    t.mock.method(DataManager, 'getDatasetStructure', async () => ({}));
    const seen = { said: [], sent: [], removed: [], back: 0, kept: 0 };
    const page = { dataset: () => 'a.zarr', position: () => 1, steps: () => 0, chosen: () => 0, recorded: () => true, turning: () => false, keptWhere: () => undefined, onStep: () => () => {}, notify: (_, words) => seen.said.push(words),
        open: async () => ({ status: 'ok', position: 1, losses: [], before: {} }), addPanels: async () => {}, keep: async () => { seen.kept += 1; }, back: async () => { seen.back += 1; }, setRight: (act) => act(), closeAsBefore() {}, onEntryOf: () => false, busy: () => false, removeClosed: (ids) => seen.removed.push(ids), ...host };
    // whose view is on screen, as the real page notes it: a proposal that opens, and the user's where the way back did not fail
    const { open, back } = page;
    page.open = async (document, given = {}) => { if (given.preview) proposalCame(); return open(document, given); };
    page.back = async (...at) => { const shown = await back(...at); if (shown !== false) usersViewStands(); return shown; };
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

test('without a press nothing is told as accepted that is not on screen: the proposal waits as a card', async (t) => {
    for (const [name, host, still, status, said] of [
        ['the view changed while the server answered', {}, () => false, 'changed', ''],
        ['opening it failed', { open: fails(new Error('test')) }, () => true, 'cancelled', 'not opened: opening it failed'],
        ['another view overtook it', { open: async () => ({ status: 'cancelled' }) }, () => true, 'cancelled', 'not opened: the view changed meanwhile'],
        ['it is on screen', {}, () => true, 'accepted', ''],
    ]) {
        const { proposals, seen } = decisions(t, { host });
        const done = await proposals.accept(PROPOSAL, { auto: true, still });
        assert.equal(done.status, status, name);
        assert.deepEqual([seen.sent[0].phase, seen.sent[0].page], [status === 'accepted' ? 'accepted' : 'discarded', 'p'], name);
        assert.ok(seen.said.join('|').includes(said) && !(said === '' && seen.said.length), `${name}: ${seen.said}`);
        assert.ok(!seen.said.join('|').includes('accepted but'), name);
    }
});

test('a change by a level that nobody pressed for does not open once its agent was stopped; one the user accepted does', async (t) => {
    const grant = { id: 'g1', paused: false, status: 'allowed' }, waits = { proposals: [], grants: [grant] };
    for (const [name, after] of [['paused', { ...waits, grants: [{ ...grant, paused: true }] }], ['all paused', { ...waits, paused: true }], ['revoked', { ...waits, grants: [{ ...grant, status: 'revoked' }] }], ['gone', { ...waits, grants: [] }], ['nothing', waits]]) {
        for (const auto of [true, false]) {
            let opened = 0;
            const made = decisions(t, { host: { open: async (_, { still }) => { await made.proposals.onState(after); opened += still(); return still() ? { status: 'ok', position: 1, losses: [], before: {} } : { status: 'cancelled' }; } } });
            await made.proposals.onState(waits);
            const done = await made.proposals.accept({ ...PROPOSAL, grant: 'g1' }, { auto });
            const stopped = auto && name !== 'nothing';
            assert.deepEqual([opened, done.status, made.seen.sent[0].phase], stopped ? [0, 'cancelled', 'discarded'] : [1, 'accepted', 'accepted'], `${name}, ${auto}`);
            assert.equal(/closed before it opened/.test(made.seen.said.join('|')), stopped, `${name}, ${auto}`);
        }
    }
});

test('a stop that was pressed while the server answers counts before its own answer; what the user accepted opens all the same', async (t) => {
    for (const auto of [true, false]) {
        let pressed = false;
        const { proposals, seen } = decisions(t, { api: { stopping: () => pressed, acceptProposal: async () => { pressed = true; return { status: 'accepted' }; } }, host: { open: async () => { seen.opened = true; return { status: 'ok', position: 1, losses: [], before: {} }; } } });
        const done = await proposals.accept({ ...PROPOSAL, grant: 'g1' }, { auto });
        assert.deepEqual([!!seen.opened, done.status, seen.sent[0].phase], auto ? [false, 'cancelled', 'discarded'] : [true, 'accepted', 'accepted']);
        assert.equal(/closed before it opened/.test(seen.said.join('|')), auto);
    }
});

test('a preview that is stopped is taken back, and is the proposal\u2019s until the view before is there', async (t) => {
    let there;
    const { proposals, seen, bar } = decisions(t, { host: { back: () => { seen.back += 1; return new Promise((done) => { there = done; }); } } });
    await proposals.preview(PROPOSAL);
    assert.deepEqual([bar(), onUndecidedPreview()], [true, true]);
    const stopped = proposals.stop();
    assert.deepEqual([seen.back, onUndecidedPreview()], [1, true], 'on its way back: not the user\u2019s yet');
    there(true);
    await stopped;
    assert.equal(onUndecidedPreview(), false);
});

test('panels of a proposal that cannot be taken away do not keep the page from saving: the view before is on screen', async (t) => {
    const { proposals } = decisions(t, { host: { back: async () => true, removeClosed: () => { throw new Error('test'); } } });
    await proposals.preview(PROPOSAL);
    assert.equal(onUndecidedPreview(), true);
    await proposals.discard().catch(() => {});
    assert.deepEqual([onUndecidedPreview(), proposals.previewing()], [false, null]);
});

test('without a press a change the page cannot compare is not asked of the server: the proposal waits as a card', async (t) => {
    const asked = [];
    const { proposals, seen } = decisions(t, { api: { acceptProposal: async () => { asked.push(1); return { status: 'pending' }; } } });
    t.mock.method(DataManager, 'getCurrentDataset', () => { throw new Error('test'); });
    assert.equal((await proposals.accept(PROPOSAL, { auto: true, still: () => true })).status, 'not_compared');
    assert.deepEqual([asked, seen.sent, seen.said], [[], [], []]);
});

test('a preview that fails to open says so, and the view before it comes back', async (t) => {
    const { proposals, seen, bar } = decisions(t, { host: { open: fails(new Error('test')) } });
    await proposals.preview(PROPOSAL);
    assert.match(seen.said.join('|'), /could not be opened/);
    assert.deepEqual([proposals.previewing(), bar(), seen.back], [null, false, 1]);
});

test('a proposal counts as previewed until its Discard is over: its card takes no decision that would be passed over', async (t) => {
    let shown;
    const { proposals, bar } = decisions(t, { host: { back: () => new Promise((resolve) => { shown = resolve; }) } });
    await proposals.preview(PROPOSAL);
    const over = proposals.discard();
    assert.deepEqual([proposals.previewing(), bar()], [PROPOSAL.id, true]);      // the bar as well
    shown(true);
    await over;
    assert.deepEqual([proposals.previewing(), bar()], [null, false]);
    await proposals.preview(PROPOSAL);
    assert.deepEqual([proposals.previewing(), bar()], [PROPOSAL.id, true]);
    const last = proposals.discard();
    shown(true);
    await last;
});

test('the panels a proposal brought go once the view before is back, not while it is awaited or has failed, and never at Keep', async (t) => {
    const views = [false, true];
    const { proposals, seen, bar } = decisions(t, { host: { back: async () => views.shift(),
        open: async (_, { brought }) => { brought.push('cell-plot-P3'); return { status: 'ok', position: 1, losses: [], before: {} }; } } });
    await proposals.preview(PROPOSAL);
    await proposals.discard();
    assert.deepEqual([seen.removed, bar()], [[], true]);
    await proposals.discard();
    assert.deepEqual(seen.removed, [['cell-plot-P3']]);
    await proposals.preview(PROPOSAL);
    doc.getElementById('agents-preview-bar').querySelectorAll('button').find((b) => b.textContent === 'Keep').click();
    while (!seen.kept) await new Promise((r) => setTimeout(r));
    assert.deepEqual(seen.removed, [['cell-plot-P3']]);
});

test('a Discard whose view does not come back leaves the proposal previewed, and the next Discard ends it', async (t) => {
    const views = [false, true];
    const { proposals, bar } = decisions(t, { host: { back: async () => views.shift() } });
    await proposals.preview(PROPOSAL);
    await proposals.discard();
    assert.deepEqual([proposals.previewing(), bar()], [PROPOSAL.id, true]);
    await proposals.discard();
    assert.deepEqual([proposals.previewing(), bar()], [null, false]);
});

test('Keep without an answer leaves the preview up and says that it is not known; a second Keep that hears "accepted" keeps it', async (t) => {
    const { proposals, seen, server, bar } = decisions(t, { api: { acceptProposal: fails(LOST) } });
    await proposals.preview(PROPOSAL);
    await proposals.keep();
    assert.match(seen.said.join('|'), /did not answer/);
    assert.deepEqual([proposals.previewing(), bar(), seen.back], [PROPOSAL.id, true, 0]);
    server.acceptProposal = fails(refusal(409, 'not_pending', { status: 'accepted' }));
    await proposals.keep();
    assert.deepEqual([proposals.previewing(), bar(), seen.back, seen.kept], [null, false, 0, 1]);
});

test('Keep on the entry of another proposal first gives this one its own, while it is still a proposal\u2019s', async (t) => {
    const { history } = globalThis.window;
    t.after(() => { globalThis.window.history = history; });
    const order = [];
    const { proposals, seen } = decisions(t, { host: { putState: () => order.push('mark off'), written: async () => {
        order.push(onUndecidedPreview() ? 'written as the proposal' : 'written');
        globalThis.window.history = { state: { azIdx: 3 } };
    } } });
    await proposals.preview(PROPOSAL);
    globalThis.window.history = { state: { azIdx: 2, azPreview: { id: 'another', back: 1, path: null } } };
    await proposals.keep();
    assert.deepEqual([order, seen.kept], [['written as the proposal'], 1]);
});

test('a step out that lands while Keep waits for that entry has ended the preview: accepted, and said not to be open', async (t) => {
    const { history } = globalThis.window;
    t.after(() => { globalThis.window.history = history; });
    let landed, at = 1, steps = 0;
    const { proposals, seen } = decisions(t, { host: { position: () => at, steps: () => steps, onStep: (fn) => { landed = fn; return () => {}; }, written: async () => {
        globalThis.window.history = { state: { azIdx: 0 } };
        at = 0; steps = 1;
        usersViewStands();
        landed({ said: null });
    } } });
    await proposals.preview(PROPOSAL);
    globalThis.window.history = { state: { azIdx: 2, azPreview: { id: 'another', back: 1, path: null } } };
    await proposals.keep();
    assert.equal(seen.kept, 0, 'no filter of it is taken over');
    assert.doesNotMatch(seen.said.join('|'), /Undo returns to the view you had/);
    assert.match(seen.said.join('|'), /accepted but/);
});

test('Keep over a view of the user\u2019s own accepts nothing: the bar goes, the agent hears that it was left, and the proposal waits as a card', async (t) => {
    const asked = [];
    const { proposals, seen, bar } = decisions(t, { api: { acceptProposal: async () => { asked.push(1); return { status: 'accepted' }; } } });
    await proposals.preview(PROPOSAL);
    const before = seen.sent.length;
    usersViewStands();      // a step's view came on screen, and the bar did not go
    await proposals.keep();
    assert.deepEqual([asked, seen.sent.slice(before).map((b) => b.phase), seen.kept, seen.back], [[], ['discarded'], 0, 0]);
    assert.deepEqual([bar(), proposals.previewing(), onUndecidedPreview()], [false, null, false]);
    assert.match(seen.said.join('|'), /Not kept: your own view was on screen/);
    assert.doesNotMatch(seen.said.join('|'), /accepted/);
});

test('Preview is refused while the page still loads and has written no entry; not on a page that has loaded and writes none', async (t) => {
    for (const [recorded, loads, opens] of [[false, true, false], [false, false, true], [true, true, true]]) {
        const { proposals, seen, bar } = decisions(t, { host: { recorded: () => recorded, busy: () => loads } });
        await proposals.preview(PROPOSAL);
        assert.deepEqual([bar(), !!proposals.previewing()], [opens, opens], `${recorded} ${loads}`);
        assert.equal(/The page is still loading/.test(seen.said.join('|')), !opens);
        if (opens) await proposals.discard();
    }
});

test('a step of the user\u2019s that lands while a preview opens has won: no bar stands, and a preview that was told of is told as left', async (t) => {
    for (const [name, position, landed, there] of [
        ['without an entry of its own', null, 0, false], ['back past its entry', 2, 1, false], ['no step at all', 2, 2, true]]) {
        let steps = 0, at = 2;
        const { proposals, seen, bar } = decisions(t, { host: { steps: () => steps, position: () => at,
            open: async () => { if (!there) { steps += 1; at = landed; usersViewStands(); } return { status: 'ok', position, losses: [], before: {} }; } } });
        await proposals.preview(PROPOSAL);
        assert.deepEqual([bar(), !!proposals.previewing(), onUndecidedPreview()], [there, there, there], name);
        assert.deepEqual(seen.sent.filter((b) => b.phase === 'discarded').length, there ? 0 : 1, name);
        if (there) await proposals.discard();
    }
    let steps = 0;
    const opened = [];
    const { proposals, bar } = decisions(t, { host: { steps: () => steps, open: async () => { opened.push(1); return { status: 'ok', position: 2, losses: [], before: {} }; } },
        api: { proposal: async () => { steps += 1; return { document: TEXT, status: 'pending' }; } } });
    await proposals.preview(PROPOSAL);
    assert.deepEqual([opened, bar(), onUndecidedPreview()], [[], false, false], 'a step while the document is read: nothing opens');
});

test('a preview without an entry of its own is left by a step to the user\u2019s entry, not by one between the entries of what they changed in it', async (t) => {
    let steps = 0, stepped, id;
    const { proposals, seen, bar } = decisions(t, { host: { steps: () => steps, onStep: (fn) => { stepped = fn; return () => {}; },
        open: async (_, given) => { id = given.preview; return { status: 'ok', position: null, losses: [], before: {} }; } } });
    await proposals.preview(PROPOSAL);
    const { history } = globalThis.window;
    t.after(() => { globalThis.window.history = history; });
    globalThis.window.history = { state: { azPreview: { id } } };
    steps += 1;
    stepped();
    const left = () => seen.sent.filter((b) => b.phase === 'discarded').length;
    assert.deepEqual([bar(), !!proposals.previewing(), left()], [true, true, 0], 'an Undo inside it');
    globalThis.window.history = { state: {} };
    steps += 1;
    usersViewStands();
    stepped();
    assert.deepEqual([bar(), !!proposals.previewing(), left()], [false, false, 1], 'the Undo that leaves it');
});

test('a Keep whose answer was lost is kept once the server says that the proposal is accepted', async (t) => {
    const { proposals, seen, server } = decisions(t, { api: { acceptProposal: fails(LOST) } });
    await proposals.preview(PROPOSAL);
    await proposals.keep();
    server.proposal = async () => ({ status: 'accepted' });
    server.acceptProposal = fails(refusal(409, 'not_pending', { status: 'accepted' }));
    await proposals.onState({ proposals: [] });
    assert.deepEqual([seen.back, seen.kept, proposals.previewing()], [0, 1, null]);
    assert.doesNotMatch(seen.said.join('|'), /another tab/);
});

test('Accept without an answer does not say that it was not accepted', async (t) => {
    const { proposals, seen } = decisions(t, { api: { acceptProposal: fails(LOST) } });
    await proposals.accept(PROPOSAL);
    assert.match(seen.said.join('|'), /did not answer/);
    assert.doesNotMatch(seen.said.join('|'), /Not accepted/);
});

test('a refusal is said in the words the server gives for what to do next, of Accept and of Decline', async (t) => {
    const refused = fails(refusal(409, 'other', { next: 'Do this next.' }));
    const { proposals, seen } = decisions(t, { api: { acceptProposal: refused, declineProposal: refused } });
    await proposals.accept(PROPOSAL);
    await proposals.decline(PROPOSAL);
    assert.deepEqual(seen.said, ['Do this next.', 'Do this next.']);
});

test('a Decline that fails is said', async (t) => {
    const { proposals, seen, server } = decisions(t, { api: { declineProposal: fails(refusal(409, 'not_pending', { status: 'accepted' })) } });
    await proposals.decline(PROPOSAL);
    server.declineProposal = fails(LOST);
    await proposals.decline(PROPOSAL);
    assert.match(seen.said[0], /Not declined: the proposal was accepted\./);
    assert.match(seen.said[1], /did not answer/);
});

test('a Decline of the proposal on screen asks the server first, before the step back ends', async (t) => {
    let letGo = null;
    const asked = [];
    const { proposals, bar } = decisions(t, { api: { declineProposal: async (id) => { asked.push(id); } }, host: { back: () => new Promise((resolve) => { letGo = resolve; }) } });
    await proposals.preview(PROPOSAL);
    assert.ok(bar());
    proposals.decline(PROPOSAL);
    assert.deepEqual(asked, [PROPOSAL.id], 'in the press itself');
    letGo();
});

for (const [name, wait] of [['is opening', 'open'], ['has a Keep that is never answered', 'acceptProposal']]) {
    test(`a page locked while a preview ${name} does not stay on it`, async (t) => {
        let go = null, begun = null;
        const opening = new Promise((resolve) => { begun = resolve; });
        const held = new Promise((resolve, reject) => { go = wait === 'open' ? () => resolve({ status: 'ok', position: 1, losses: [], before: {} }) : () => reject(LOST); });
        const { proposals, seen, bar } = decisions(t, wait === 'open' ? { host: { open: () => { begun(); return held; } } } : { api: { acceptProposal: () => held } });
        let step = proposals.preview(PROPOSAL);
        if (wait === 'open') await opening;
        else { await step; step = proposals.keep(); }
        await proposals.discard({ tell: false });      // what a lock does (controller.js `forget`)
        go();
        await step;
        assert.deepEqual([proposals.previewing(), bar(), seen.back], [null, false, 1]);
    });
}

for (const mode of ['replace', 'add']) {
    test(`a proposal (${mode}) is not accepted while another is still being left, and is once that is over`, async (t) => {
        const asked = [];
        const { proposals, seen } = decisions(t, { api: { acceptProposal: async () => { asked.push(1); return { status: 'accepted' }; } } });
        beginPreview();
        closePreview();
        assert.equal((await proposals.accept({ ...PROPOSAL, mode }, { auto: true })).status, 'busy');
        assert.deepEqual([asked, seen.said], [[], []], 'nobody pressed: no words');
        assert.equal((await proposals.accept({ ...PROPOSAL, mode })).status, 'busy');
        assert.deepEqual([asked, seen.said], [[], ['Your view is changing. Try again in a moment.']]);
        previewSettled();
        assert.equal((await proposals.accept({ ...PROPOSAL, mode })).status, 'accepted');
        assert.deepEqual(asked, [1]);
    });
}

test('a view of the user\u2019s own that is still drawn keeps no proposal from being accepted', async (t) => {
    const { proposals } = decisions(t);
    const { location } = globalThis.window;
    globalThis.window.location = { href: 'http://127.0.0.1:1/' };
    viewBusyWhen(() => true);
    t.after(() => { viewBusyWhen(() => false); globalThis.window.location = location; });
    assert.equal(viewSettled(), false);
    assert.equal((await proposals.accept(PROPOSAL)).status, 'accepted');
});

test('a Back that only took back a change not yet written does not leave the proposal: Discard brings the user\u2019s view', async (t) => {
    let at = 1, turning = false, step = null;
    const { proposals, seen, bar } = decisions(t, { host: { position: () => at, turning: () => turning, onStep: (fn) => { step = fn; return () => { step = null; }; } } });
    await proposals.preview(PROPOSAL);
    [at, turning] = [0, true];
    step();
    assert.deepEqual([proposals.previewing(), bar(), seen.sent.some((b) => b.phase === 'discarded')], [PROPOSAL.id, true, false], 'the page steps forward again');
    await proposals.discard();
    assert.deepEqual([proposals.previewing(), bar(), seen.back], [null, false, 1]);
});

test('a Back past the proposal\u2019s entry leaves it', async (t) => {
    let at = 1, step = null;
    const { proposals, seen } = decisions(t, { host: { position: () => at, onStep: (fn) => { step = fn; return () => {}; } } });
    await proposals.preview(PROPOSAL);
    at = 0;
    step();
    assert.deepEqual([seen.sent.filter((b) => b.phase === 'discarded').length, seen.back], [1, 0], 'by the step, not by Discard');
    usersViewStands();
    assert.equal(proposals.previewing(), null);
});
