// M3 levels-owner, the page's side of the levels above Ask (M3-CONTRACT 8.1, 8.2, 8.4).
// Run: `node --test annzarro/tests/js/agents-levels.test.mjs`.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const load = (rel) => import(new URL(`../../../static/js/${rel}`, import.meta.url));
const PAGE = 'a'.repeat(16);
const OTHER = 'b'.repeat(16);
const tick = () => new Promise((resolve) => setImmediate(resolve));

beforeEach(() => { install(); });
afterEach(() => { delete globalThis.document; delete globalThis.bootstrap; });

function fakeApi(answer = (grant, level, page) => ({ id: grant, level, level_page: level === 'ask' ? null : page })) {
    const calls = [];
    return { calls, level: async (grant, level, page, options = {}) => { calls.push({ grant, level, page, ...options }); return answer(grant, level, page, options); } };
}

function timers() {
    const due = [];
    return { due, set: (fn, ms) => { due.push({ fn, ms }); return due.length; }, clear: () => {}, fire: async () => { const t = due.pop(); if (t) await t.fn(); } };
}

async function holder(api, t = timers()) {
    const { createLevelHolder, RENEW_MS } = await load('agents/levels-hold.js');
    const target = new EventTarget();
    return { t, target, RENEW_MS, h: createLevelHolder({ api, page: PAGE, target, setTimer: t.set, clearTimer: t.clear }) };
}

test('a held level is renewed every 30 seconds with renew, and the choice itself is not a renewal', async () => {
    const api = fakeApi();
    const { h, t, RENEW_MS } = await holder(api);
    await h.choose('g1', 'change');
    assert.deepEqual(api.calls[0], { grant: 'g1', level: 'change', page: PAGE });
    assert.equal(RENEW_MS, 30000);
    assert.equal(t.due.at(-1).ms, 30000);
    await t.fire();
    assert.deepEqual(api.calls[1], { grant: 'g1', level: 'change', page: PAGE, renew: true });
    assert.equal(h.holds('g1'), 'change');
});

test('a renewal the server answers with another page or ask ends the holding here', async () => {
    for (const lost of [{ level: 'ask', level_page: null }, { level: 'change', level_page: OTHER }]) {
        let renews = 0;
        const api = fakeApi((grant, level, page, options) => (options.renew ? (renews += 1, lost) : { level, level_page: page }));
        const { h, t } = await holder(api);
        await h.choose('g1', 'change');
        await t.fire();
        assert.equal(h.holds('g1'), undefined);
        await t.fire();
        assert.equal(renews, 1, 'and nothing is renewed again');
    }
});

test('a page that goes gives its levels back with keepalive; choosing ask stops the renewals', async () => {
    const api = fakeApi();
    const { h, target } = await holder(api);
    await h.choose('g1', 'add');
    await h.choose('g2', 'change');
    await h.choose('g2', 'ask');
    api.calls.length = 0;
    target.dispatchEvent(new Event('pagehide'));
    assert.deepEqual(api.calls, [{ grant: 'g1', level: 'ask', page: PAGE, keepalive: true }]);
    assert.equal(h.holds('g1'), undefined);
});

// ---- applying unasked -----------------------------------------------------------------------------------------------------

async function world(over = {}) {
    const { createAutoApply } = await load('agents/proposal-auto.js');
    const w = {
        state: { paused: false, grants: [{ id: 'g1', level: 'change', level_page: PAGE, paused: false }], proposals: [], renders: [] },
        visible: true, blocked: false, dataset: 'a.zarr', idle: true, accepted: [], chosen: [], notices: [], asked: [], position: 3, steps: [], removed: [], ids: ['cell-plot-a'],
        now: 1000, choice: new Promise(() => {}),
    };
    const host = {
        dataset: () => w.dataset, position: () => w.position, onStep: (fn) => { w.steps.push(fn); return () => {}; },
        notify: (title, message) => w.notices.push(message),
        ask: (title, message, choices, options) => { w.asked.push({ message, choices: choices.map((c) => c.key), options }); return w.choice; },
        back: async (at) => { w.position = at - 1; for (const fn of w.steps) fn({ said: '' }); },
        panelIds: () => [...w.ids], removePanels: (ids) => { w.removed.push(...ids); w.ids = w.ids.filter((i) => !ids.includes(i)); },
    };
    const released = [];
    const gate = { whenIdle: async (stopped) => { while (!w.idle) { if (stopped()) return false; await new Promise((r) => released.push(r)); } return !stopped(); } };
    w.goIdle = () => { w.idle = true; released.splice(0).forEach((r) => r()); };
    const holder = { holds: () => 'change', choose: async (grant, level) => w.chosen.push([grant, level]) };
    w.auto = createAutoApply({
        api: {}, page: PAGE, holder, gate, state: () => w.state, host: () => host, visible: () => w.visible, blocked: () => w.blocked,
        changed: () => {}, now: () => w.now, setTimer: () => {},
        accept: async (proposal, options) => {
            w.accepted.push({ id: proposal.id, ...options });
            if (w.result) return w.result;
            if (proposal.mode === 'add') { w.ids.push('cell-plot-new'); return { status: 'accepted', position: null }; }
            w.position += 1;
            return { status: 'accepted', position: w.position };
        },
    });
    Object.assign(w, over);
    w.propose = async (id = 'p1', mode = 'replace', extra = {}) => {
        const proposal = { id, grant: 'g1', agent: 'Claude', description: 'bigger points', mode, dataset: 'a.zarr', ...extra };
        w.state.proposals = [proposal];
        w.auto.arrived(proposal);
        await tick();
        return proposal;
    };
    return w;
}

test('a proposal under a level of this page is accepted with auto, announced with Undo and Review, and the button says so for 3 s', async () => {
    const w = await world();
    await w.propose();
    await w.auto.settled();
    assert.deepEqual(w.accepted, [{ id: 'p1', auto: true }]);
    assert.match(w.asked[0].message, /changed this view: “bigger points”/);
    assert.deepEqual(w.asked[0].choices, ['undo', 'review']);
    assert.equal(w.asked[0].options.focus, '', 'the notice takes no focus: the next Enter is not its Undo');
    assert.equal(w.auto.acting(), 'Claude');
    w.now += 3001;
    assert.equal(w.auto.acting(), null);
});

test('nothing is tried in a hidden tab, on another dataset, under a question, without the holding page, or above the level', async () => {
    const cases = {
        hidden: { visible: false }, 'other dataset': { dataset: 'b.zarr' }, asking: { blocked: true },
        'another page holds it': { state: { grants: [{ id: 'g1', level: 'change', level_page: OTHER }], proposals: [] } },
        'level ask': { state: { grants: [{ id: 'g1', level: 'ask', level_page: null }], proposals: [] } },
        'all paused': { state: { paused: true, grants: [{ id: 'g1', level: 'change', level_page: PAGE }], proposals: [] } },
    };
    for (const [name, over] of Object.entries(cases)) {
        const w = await world(over);
        await w.propose();
        await w.auto.settled();
        assert.deepEqual(w.accepted, [], name);
    }
    const w = await world();
    w.state.grants[0].level = 'add';
    await w.propose('p1', 'replace');
    await w.auto.settled();
    assert.deepEqual(w.accepted, [], 'add does not replace');
    await w.propose('p2', 'add');
    await w.auto.settled();
    assert.deepEqual(w.accepted.map((a) => a.id), ['p2']);
});

test('a page with input waits until idle, and applies nothing if the tab was hidden or the proposal ended while it waited', async () => {
    for (const change of [null, (w) => { w.visible = false; }, (w) => { w.state.proposals = []; }]) {
        const w = await world({ idle: false });
        await w.propose();
        assert.deepEqual(w.accepted, [], 'not while the user is at work');
        if (change) change(w);
        w.goIdle();
        await w.auto.settled();
        assert.equal(w.accepted.length, change ? 0 : 1);
    }
});

test('a refused accept leaves the card and says nothing', async () => {
    const w = await world({ result: { status: 'level', why: 'subset' } });
    await w.propose();
    await w.auto.settled();
    assert.equal(w.asked.length, 0);
    assert.equal(w.auto.acting(), null);
});

test('one at a time: the second waits for the first', async () => {
    const w = await world({ idle: false });
    const one = await w.propose('p1');
    const two = { ...one, id: 'p2' };
    w.state.proposals = [one, two];
    w.auto.arrived(two);
    w.goIdle();
    await w.auto.settled();
    assert.deepEqual(w.accepted.map((a) => a.id), ['p1', 'p2']);
});

test('three Undos within an hour set that agent to ask and say so; Undos an hour apart do not', async () => {
    for (const [gap, lowered] of [[60, true], [31 * 60, false]]) {
        const w = await world();
        for (let i = 1; i <= 3; i++) {
            await w.propose(`p${i}`);
            await w.auto.settled();
            w.now += gap * 1000;
            w.position -= 1;                         // the user's Undo, by whatever control
            for (const fn of w.steps) fn({ said: '' });
            for (const fn of w.steps) fn({ said: '' });       // counted once
            await tick();
        }
        assert.deepEqual(w.chosen, lowered ? [['g1', 'ask']] : [], `${gap}`);
        assert.equal(w.notices.some((m) => /asks again: you undid its last 3 changes/.test(m)), lowered);
    }
});

test('the notice’s Undo of added panels removes exactly the ids that arrived', async () => {
    let answer;
    const w = await world({ choice: new Promise((resolve) => { answer = resolve; }) });
    await w.propose('p1', 'add');
    await w.auto.settled();
    assert.match(w.asked[0].message, /added 1 panel, closed/);
    answer('undo');
    await tick();
    assert.deepEqual(w.removed, ['cell-plot-new']);
    assert.deepEqual(w.ids, ['cell-plot-a']);
});

test('the notice’s Undo of a change steps back to before it, and not further once the user has gone there', async () => {
    let answer;
    const w = await world({ choice: new Promise((resolve) => { answer = resolve; }) });
    await w.propose();
    await w.auto.settled();
    w.position = 1;                                  // the user went back past it themselves
    answer('undo');
    await tick();
    assert.equal(w.position, 1);
});

// ---- the button, the row, the imports ---------------------------------------------------------------------------------------

test('the button says which agent changed the view, over waiting and paused, and nothing when none did', async () => {
    const { buttonState } = await load('agents/button-state.js');
    const state = { grants: [{ status: 'allowed', name: 'x', paused: true }] };
    assert.equal(buttonState(state, 0, 'Claude').label, 'Agents: “Claude” changed this view');
    assert.equal(buttonState(state, 0).state, 'paused');
});

test('the row offers the levels under the cap, the other tab its Stop, and Add this dataset only outside the grant', async () => {
    const { levelLines } = await load('agents/panel-levels.js');
    const ctx = { pageId: PAGE, openPath: '/data/proj-x/b.zarr', policy: { images: 'on' } };
    const grant = { id: 'g1', name: 'Claude', datasets: ['/data/proj-x/a.zarr'], level: 'ask', level_page: null, max_level: 'add' };
    const draw = (g, c = ctx) => { const host = globalThis.document.createElement('div'); host.append(...levelLines(g, c, host)); return host; };
    const values = (host) => host.all().filter((n) => n.tagName === 'BUTTON' && n.dataset.level).map((n) => n.dataset.level);
    assert.equal(draw(grant).all().filter((n) => n.tagName === 'SELECT').length, 0, 'the row\'s only selects are its datasets\' image scopes');
    assert.deepEqual(values(draw(grant)), ['ask', 'add']);
    assert.deepEqual(values(draw({ ...grant, max_level: 'change' })), ['ask', 'add', 'change']);
    assert.deepEqual(values(draw({ ...grant, max_level: 'ask' })), []);
    const elsewhere = draw({ ...grant, level: 'change', level_page: OTHER, max_level: 'change' });
    assert.match(elsewhere.textContent, /changes the view without asking, in another tab/);
    assert.ok(elsewhere.all().some((n) => n.tagName === 'BUTTON' && n.textContent === 'Stop'));
    assert.ok(!/another tab/.test(draw({ ...grant, level: 'change', level_page: PAGE, max_level: 'change' }).textContent));
    assert.match(draw(grant).textContent, /Add this dataset/);
    assert.ok(!/Add this dataset/.test(draw(grant, { ...ctx, openPath: '/data/proj-x/a.zarr' }).textContent));
    assert.ok(!/Add this dataset/.test(draw(grant, { ...ctx, openPath: null }).textContent));
});

test('no agents module saves, deletes or renames, or reaches Settings or the administrator (contract 8.4)', () => {
    const dir = new URL('../../../static/js/agents/', import.meta.url);
    const forbidden = /save|delete|write-flag|session-manager-dialog|inline-rename|admin|account|panelset-load-ui/i;
    const calls = /\b(savePanelSet|deletePanelSet|renamePanelSet|saveDatasetPanelSet|setDefaultPanelSet|saveSession|deleteSession)\b/;
    for (const name of fs.readdirSync(dir).filter((f) => f.endsWith('.js'))) {
        const source = fs.readFileSync(new URL(name, dir), 'utf8');
        const imported = [...source.matchAll(/^import[^;]*?from\s+'([^']+)'/gms)].map((m) => m[1]);
        assert.deepEqual(imported.filter((p) => forbidden.test(p)), [], name);
        assert.ok(!calls.test(source), name);
    }
});
