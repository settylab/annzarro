// The page shows no answer older than what it shows, says why a choice did not count, and holds a level only where the shown answer says so.
// The order of the decisions is the server's (M3-CONTRACT 8.1). Run: `node --test annzarro/tests/js/agents-answers.test.mjs`.
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const HERE = { hostname: '127.0.0.1', protocol: 'http:', origin: 'http://127.0.0.1:8000', port: '8000' };
const { createController } = await import('../../../static/js/agents/controller.js');
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
const MOVED = /Something changed before this choice arrived, so nothing more was allowed\. This is how it stands now/;
let open = null;

beforeEach(() => {
    const doc = install();
    globalThis.location = HERE;
    globalThis.window = new EventTarget();
    doc.visibilityState = 'visible';
    // the small DOM knows no attribute selectors; the panel finds its rows by two of them
    const proto = Object.getPrototypeOf(doc.body), plain = proto.querySelectorAll;
    if (!proto.byData) {
        proto.byData = true;
        proto.querySelectorAll = function all(sel) {
            return sel === '[data-grant], [data-render]' || sel === '[data-grant]' ? this.all().filter((n) => n.dataset.grant || (sel.includes('render') && n.dataset.render)) : plain.call(this, sel);
        };
    }
});
// a page that goes holds no level, so no renewal is due
afterEach(() => { if (open) { open.poller.stop(); open.panel.close(); } open = null; globalThis.window.dispatchEvent(new Event('pagehide')); delete globalThis.window; delete globalThis.document; delete globalThis.bootstrap; delete globalThis.location; });

const grant = (over = {}) => ({ id: 'g1', name: 'Claude', status: 'allowed', created: '2026-12-11T14:00:00Z', datasets: ['a.zarr'], level: 'ask', level_page: null, max_level: 'change',
    see_view: false, scopes: { 'a.zarr': { images: 'ask', values: false } }, paused: false, version: 'v1',
    images: { now: { datasets: { 'a.zarr': 'ask' }, others: null }, by_level: { datasets: { 'a.zarr': 'level' }, others: null }, lifted: false }, ...over });
const refusal = (status, code, data) => Object.assign(new Error(code), { status, code, data });

/** A controller on a server of one's own: every call waits in `out` until it is answered by hand; `GET state` answers `now` at once unless `slow`. */
async function page(first = grant(), more = {}) {
    const w = { now: { login: true, version: 'u1', paused: false, grants: [first], renders: [], drawn: [], proposals: [], activity_tail: [], policy: { images: 'on', reach: {} } }, out: [], slow: false, states: 0, locks: 0 };
    const call = (name) => (...args) => new Promise((resolve, reject) => { w.out.push({ name, args, resolve, reject }); });
    const state = () => { w.states += 1; const reply = { status: 'changed', etag: `"${w.states}"`, state: structuredClone(w.now) }; return w.slow ? new Promise((resolve) => { w.out.push({ name: 'state', resolve: () => resolve(reply) }); }) : Promise.resolve(reply); };
    const api = { state, me: async () => null, putView: async () => {}, makePrompt: async () => { throw new Error('no prompt here'); }, activity: async () => ({ records: [] }) };
    for (const name of ['level', 'scope', 'seeView', 'pause', 'resume', 'deny', 'revoke', 'pauseAll', 'allow', 'lockOwner']) api[name] = call(name);
    const button = { lock() { w.locks += 1; }, hide() {}, show() {}, isLocked: () => false, onOpen(fn) { w.unlock = fn; }, setExpanded() {} };
    const real = console.error;
    console.error = () => {};
    open = w.c = createController({ api, button, ownerStore: { get: () => null, clear() {}, watch() {} }, instance: '3f9c21ab6d0e4c57a1b2c3d4e5f60718',
        location: HERE, openDatasets: () => [], later: () => {}, ...more });
    console.error = real;
    await w.c.start();
    w.c.openPanel();
    await settle();
    w.text = () => w.c.panel.el.textContent;
    w.press = (label) => w.c.panel.el.all().find((n) => n.tagName === 'BUTTON' && n.textContent.replace(' \u00b7 now', '') === label).click();
    w.level = () => (w.c.panel.el.all().find((n) => n.className === 'agents-level') || { dataset: {} }).dataset.level;
    w.answer = async (name, ok, value) => { const i = w.out.findIndex((o) => o.name === name); w.out.splice(i, 1)[0][ok ? 'resolve' : 'reject'](value); await settle(); };
    return w;
}

async function raise(w, label) {
    w.press(label);
    await settle();
    w.press('Allow until this tab closes');
    await settle();
}

test('every press is sent once, with the version that was painted, and the level shown is sent too', async () => {
    const w = await page();
    w.slow = true;
    await raise(w, 'draw images and change my view');
    w.press('nothing');
    w.press('nothing');
    await settle();
    assert.deepEqual(w.out.filter((o) => o.name === 'level').map((o) => [o.args[1], o.args[3]]), [['change', { version: 'v1', images: true }], ['ask', { version: 'v1', images: false }], ['ask', { version: 'v1', images: false }]], 'and none is a renewal');
});

test('a reply is painted before the state is asked again, and the next choice carries its version', async () => {
    const w = await page();
    w.slow = true;
    await raise(w, 'draw images and add panels');
    const mine = w.out[0].args[2];
    await w.answer('level', true, grant({ level: 'add', level_page: mine, version: 'v2' }));
    assert.equal(w.level(), 'add');
    await raise(w, 'draw images and change my view');
    assert.equal(w.out.find((o) => o.name === 'level').args[3].version, 'v2');
});

test('a reply that comes after a later one was shown is not shown; the state is asked again', async () => {
    const w = await page();
    w.slow = true;
    await raise(w, 'draw images and change my view');
    const mine = w.out[0].args[2];
    w.press('nothing');
    const [first, second] = w.out.splice(0);
    second.resolve(grant({ version: 'v3' }));
    await settle();
    first.resolve(grant({ level: 'change', level_page: mine, version: 'v2' }));
    await settle();
    assert.equal(w.level(), 'ask');
    assert.ok(w.states > 1);
});

test('a state asked for before a decision was answered is dropped, and asked again', async () => {
    const w = await page();
    w.slow = true;
    const kicked = w.c.poller.kick();                 // holds the state as it is before the pause
    w.press('Pause');
    w.now.grants = [grant({ paused: true, version: 'v2' })];
    await w.answer('pause', true, w.now.grants[0]);
    assert.match(w.text(), /Paused: its requests are refused/);
    const asked = w.states;
    await w.answer('state', true);
    assert.match(w.text(), /Paused: its requests are refused/, 'the old state is not shown');
    assert.equal(w.states, asked + 1);
    await w.answer('state', true);
    await kicked;
    assert.match(w.text(), /Paused: its requests are refused/);
});

/** Resume takes a press only once its word has stood (pause-button.js). */
const RESUME_COUNTS = () => new Promise((resolve) => { setTimeout(resolve, 1550); });

test('a refused choice shows the new state at once and one sentence, which stays through a repaint and goes with the next choice', async () => {
    const w = await page();
    w.slow = true;
    await raise(w, 'draw images and change my view');
    w.now.grants = [grant({ version: 'v2', paused: true, last_used: '2026-12-11T14:00:00Z' })];
    await w.answer('level', false, refusal(409, 'state_moved', { error: 'state_moved', grant: grant({ version: 'v2', paused: true }) }));
    assert.match(w.text(), /Paused: its requests are refused/, 'the new state, before the next one is read');
    assert.equal(w.text().match(new RegExp(MOVED, 'g')).length, 1);
    await w.answer('state', true);
    assert.equal(w.text().match(new RegExp(MOVED, 'g')).length, 1);
    await RESUME_COUNTS();
    w.press('Resume');
    assert.deepEqual(w.out.find((o) => o.name === 'resume').args, ['g1', 'v2']);
    assert.doesNotMatch(w.text(), MOVED);
});

test('resume all carries the version of all agents; refused, it shows every agent as it is and says so once', async () => {
    const w = await page();
    w.now = { ...w.now, paused: true, version: 'u2', grants: [grant({ paused: true, version: 'v2' })] };
    await w.c.poller.kick();
    w.slow = true;
    await RESUME_COUNTS();
    w.press('Resume all agents');
    assert.deepEqual(w.out[0].args, [false, 'u2']);
    await w.answer('pauseAll', false, refusal(409, 'state_moved', { error: 'state_moved', paused: false, version: 'u3', grants: [grant({ status: 'revoked', version: 'v3' })] }));
    assert.match(w.text(), /No agent is connected yet/);
    assert.match(w.text(), /Pause all agents/);
    assert.equal(w.text().match(new RegExp(MOVED, 'g')).length, 1);
    w.press('Pause all agents');
    assert.equal(w.out.find((o) => o.name === 'pauseAll').args[1], undefined, 'a pause needs no version');
});

test('without an answer the page does not say that nothing was done', async () => {
    const w = await page();
    w.press('Pause');
    await w.answer('pause', false, new TypeError('Failed to fetch'));
    assert.match(w.text(), /did not answer, so this choice may or may not have arrived/);
    assert.doesNotMatch(w.text(), /did not work/);
    w.press('Pause');
    await w.answer('pause', false, refusal(500, null, null));
    assert.match(w.text(), /did not answer, so this choice may or may not have arrived/, 'an error without a word of AnnZarro may be of a proxy before it');
    w.press('Pause');
    await w.answer('pause', false, refusal(500, 'broken'));
    assert.match(w.text(), /That did not work\. Try again\./);
});

test('an answer that comes after Lock shows nothing and ends no later unlock', async () => {
    for (const late of [[true, grant({ level: 'change', version: 'v2' })], [false, refusal(409, 'state_moved', { grant: grant({ version: 'v2' }) })], [false, refusal(403, 'locked')], [false, new TypeError('x')]]) {
        const w = await page();
        await raise(w, 'draw images and change my view');
        w.press('Lock');
        await settle();
        await w.answer('lockOwner', true, { locked: true });
        const was = w.text(), locks = w.locks;
        await w.answer('level', ...late);
        assert.deepEqual([w.c.mode(), w.text(), w.locks], ['locked', was, locks]);
        w.c.poller.stop();
    }
});

test('the button stops saying that an agent is connected once it has been quiet for 5 minutes, though the answers do not change', async () => {
    let at = Date.parse('2026-12-11T14:00:00Z');
    let label = null;
    const state = { login: true, version: 'u1', grants: [grant({ last_used: '2026-12-11T14:00:00Z' })], renders: [], drawn: [], proposals: [], activity_tail: [], policy: { reach: {} } };
    const api = { state: async (etag) => (etag ? { status: 'unchanged' } : { status: 'changed', etag: '"1"', state }), me: async () => null, putView: async () => {}, makePrompt: async () => { throw new Error('no prompt here'); }, activity: async () => ({ records: [] }) };
    const button = { lock() {}, hide() {}, show(s) { label = s.label; }, isLocked: () => false, onOpen() {}, setExpanded() {} };
    open = createController({ api, button, now: () => at, ownerStore: { get: () => null, clear() {}, watch() {} }, instance: '3f9c21ab6d0e4c57a1b2c3d4e5f60718', location: HERE, openDatasets: () => [], later: () => {} });
    await open.start();
    assert.match(label, /is connected/);
    at += 6 * 60 * 1000;
    await open.poller.kick();
    assert.match(label, /1 allowed, none active/);
});

test('a row that an answer brings has its name at once, and so has every older row, before the state is asked again', async () => {
    const one = '/d/north/x.zarr', two = '/d/south/x.zarr';
    const said = { [one]: 'north/x.zarr', [two]: 'south/x.zarr' };
    const added = grant({ datasets: [one, two], scopes: {}, version: 'v2' });
    const ways = {
        'an answer with one agent': ['Pause', 'pause', true, { ...added, dataset_names: said }],
        'an answer with all': ['Pause all agents', 'pauseAll', true, { paused: true, version: 'u2', grants: [added], dataset_names: said }],
        'a refusal with the agent': ['Pause', 'pause', false, refusal(409, 'state_moved', { error: 'state_moved', grant: added, dataset_names: said })],
    };
    for (const [way, [label, name, ok, value]] of Object.entries(ways)) {
        const w = await page(grant({ datasets: [one], scopes: {} }));
        w.now.dataset_names = { [one]: 'x.zarr', '/d/old.zarr': 'old.zarr' };
        await w.c.poller.kick();
        const names = () => w.c.panel.el.all().filter((n) => n.className === 'agents-scope-name').map((n) => n.textContent);
        assert.deepEqual(names(), ['x.zarr']);
        w.slow = true;
        w.press(label);
        await settle();
        await w.answer(name, ok, value);
        assert.deepEqual(names(), ['north/x.zarr', 'south/x.zarr'], way);
        w.c.poller.stop();
        w.c.panel.close();
    }
});

/** A page whose way back from a preview never ends, with a key of its own. */
async function previewing(at = {}) {
    const steps = [], key = { held: 'azown_1' };
    const w = await page(grant(), {
        ownerStore: { get: () => key.held, clear() { key.held = null; }, set(value) { key.held = value; }, dropOthers() {}, watch() {} },
        proposalPage: { proposalHost: () => null, proposalCard: () => null, createWaitingNotice: () => ({ onState() {}, paint() {}, panelTurned() {}, clear() {} }),
            createProposals: () => ({ previewing: () => null, onState() { steps.push('state'); }, discard: () => { steps.push(`discard after ${w0.out.map((o) => o.name)}`); return new Promise(() => {}); } }) },
        ...at });
    return Object.assign(w, { steps, key });
}
let w0 = null;

test('Lock asks the server before the page does anything else, and says that it is locking until the answer', async () => {
    const w = w0 = await previewing();
    w.steps.length = 0;
    w.press('Lock');
    assert.deepEqual([w.out.map((o) => o.name), w.steps], [['lockOwner'], ['discard after lockOwner']], 'in the press itself');
    assert.deepEqual([w.c.mode(), w.text().includes('Locking\u2026')], ['ready', true], 'not said to be locked before it is');
    w.press('Locking\u2026');
    assert.equal(w.out.length, 1, 'a second press asks nothing more');
    w.c.poller.kick();
    await settle();
    assert.ok(!w.steps.includes('state'), 'no answer about the agents is acted on any more');
    await w.answer('lockOwner', true, { locked: true });
    assert.deepEqual([w.c.mode(), w.key.held, w.locks, w.text().includes('Locking')], ['locked', null, 1, false]);
    w.unlock();
    await settle();
    assert.match(globalThis.document.body.textContent, /Every page of yours is locked, and “Without asking, this agent may…” has ended for all your agents\. Agents you allowed can still read, and images set to Always stay so: Pause all or Revoke stops them\./);
    globalThis.document.querySelector('.agents-dialog')?.remove();
});

test('a Lock without an answer ends, and one that is refused is not said to have worked', async (t) => {
    const asks = async (w) => { w.unlock(); await settle(); return globalThis.document.body.textContent; };
    for (const [answer, words] of [[null, /AnnZarro did not answer\. The key/], ...[500, 502, 503, 504].map((status) => [refusal(status, null, null), /AnnZarro did not answer\. The key/]),
        [refusal(500, 'broken'), /AnnZarro could not end this page's access\. The key/], [refusal(503, 'busy'), /AnnZarro could not end this page's access\. The key/], [refusal(403, 'locked'), /This page was locked already\./]]) {
        const w = w0 = await previewing();
        const real = globalThis.setTimeout;
        if (!answer) t.mock.method(globalThis, 'setTimeout', (run, ms, ...args) => real(run, ms >= 5000 ? 1 : ms, ...args));
        w.press('Lock');
        await settle();
        if (answer) await w.answer('lockOwner', false, answer);
        t.mock.restoreAll();
        assert.deepEqual([w.c.mode(), w.key.held], ['locked', null]);
        const said = await asks(w);
        assert.match(said, words);
        assert.doesNotMatch(said, /Every page of yours is locked/, 'only where the server has locked: a key that ran out ended no level');
        globalThis.document.querySelector('.agents-dialog')?.remove();
        w.c.poller.stop();
        w.c.panel.close();
    }
});

test('a second Pause all is sent, whatever became of the first and of the sentence about it, before any state has come', async () => {
    const asked = [];
    const api = { state: () => new Promise(() => {}), me: async () => null, putView: async () => {}, activity: async () => ({ records: [] }), pauseAll: (paused) => new Promise((_, reject) => { asked.push({ paused, reject }); }) };
    const button = { lock() {}, hide() {}, show() {}, isLocked: () => false, onOpen() {}, setExpanded() {} };
    open = createController({ api, button, ownerStore: { get: () => null, clear() {}, watch() {} }, instance: '3f9c21ab6d0e4c57a1b2c3d4e5f60718', location: HERE, openDatasets: () => [], later: () => {} });
    open.start();
    open.panel.el.hidden = true;      // the page opens no panel yet; this small DOM does not read the attribute
    const pause = () => open.panel.el.all().find((n) => n.tagName === 'BUTTON' && n.dataset.focusKey === 'pause-all');
    pause().click();
    await settle();
    asked[0].reject(new TypeError('Failed to fetch'));
    await settle();
    assert.match(open.panel.el.textContent, /did not answer, so this choice may or may not have arrived/);
    pause().click();
    await settle();
    assert.deepEqual(asked.map((it) => it.paused), [true, true]);
});
