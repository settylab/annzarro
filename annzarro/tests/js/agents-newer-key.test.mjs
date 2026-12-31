// An answer that refuses a proof speaks of the one its request carried: a key stored since then stays, and the page goes on with it.
// Run: `node --test annzarro/tests/js/agents-newer-key.test.mjs`.
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const { createController } = await import('../../../static/js/agents/controller.js');
const { createAgentApi } = await import('../../../static/js/agents/api.js');
const { createOwnerStore } = await import('../../../static/js/agents/owner.js');
const { createVisitorStore } = await import('../../../static/js/agents/visitor.js');
const { setAgentHook } = await import('../../../static/js/agents/hooks.js');

const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const LOOPBACK = { hostname: '127.0.0.1', protocol: 'http:', origin: 'http://127.0.0.1:8000', port: '8000' };
const settle = () => new Promise((resolve) => setTimeout(resolve, 10));
const GRANT = { id: 'g1', name: 'Claude', status: 'allowed', created: '2026-12-11T14:00:00Z', datasets: ['a.zarr'], level: 'ask', level_page: null, max_level: 'change',
    see_view: false, scopes: { 'a.zarr': { images: 'ask', values: false } }, paused: false, version: 'v1' };
const CODE = 'AZA1-3R2D-ZG3B-9E67-MV38-RBPH-V47C-EXM4-FFN6-99A6-KEXC-JK';
let tabs = [];

/** The storage of one browser: what a tab writes, the others hear of. `late` holds the events back. */
class Browser {
    constructor() { this.map = new Map(); this.targets = []; this.late = null; }
    tell(from, key, newValue) {
        const send = () => { for (const t of this.targets) if (t !== from) t.dispatchEvent(Object.assign(new Event('storage'), { key, newValue })); };
        if (this.late) this.late.push(send); else send();
    }
    area(target) {
        this.targets.push(target);
        const { map } = this;
        return {
            get length() { return map.size; },
            key: (i) => [...map.keys()][i],
            getItem: (k) => (map.has(k) ? map.get(k) : null),
            setItem: (k, v) => { map.set(k, v); this.tell(target, k, v); },
            removeItem: (k) => { if (map.delete(k)) this.tell(target, k, null); },
        };
    }
}

beforeEach(() => { install(); globalThis.window = new EventTarget(); globalThis.document.visibilityState = 'visible'; globalThis.location = LOOPBACK; });
afterEach(() => { for (const t of tabs) t.c.poller.stop(); tabs = []; for (const name of ['window', 'document', 'bootstrap', 'location']) delete globalThis[name]; });

/** A tab of `browser` on a server that knows the proofs in `known` ('owner' or 'visitor'). While `t.hold`, a request waits in `t.out`; whom it is from is judged when it is answered. */
async function tab(browser, known, { visitors = false, datasets = [] } = {}) {
    const target = new EventTarget(), storage = browser.area(target);
    const listening = (store) => ({ ...store, watch: (fn) => store.watch(fn, target) });
    const t = { asked: [], out: [], hold: false, shown: [] };
    const owner = listening(createOwnerStore(storage, INSTANCE)), visitor = visitors ? createVisitorStore(storage, INSTANCE) : null;
    const reply = (status, body, tag = null) => ({ status, ok: status < 300, headers: { get: (n) => (n === 'ETag' ? tag : null) }, json: async () => body, text: async () => JSON.stringify(body) });
    const answer = (url, init) => {
        const proof = init.headers['X-AnnZarro-Owner'] || init.headers['X-AnnZarro-Visitor'] || null, who = known[proof];
        t.asked.push([init.method, proof, init.headers['If-None-Match'] || null]);
        if (!who) return reply(403, { error: 'locked' });
        if (init.method === 'DELETE') { delete known[proof]; return reply(200, {}); }
        if (init.method !== 'GET') return reply(200, { ...GRANT, paused: true, version: 'v2' });
        return reply(200, { login: false, owner_warning: false, ...(who === 'visitor' ? { visitor: true } : {}), version: 'u1', paused: false, grants: [GRANT], renders: [], drawn: [], proposals: [], activity_tail: [],
            policy: { images: 'on', reach: {}, ...(visitors ? { visitors: true } : {}) } }, '"one"');
    };
    const fetchImpl = async (url, init) => {
        if (t.slow) { const done = answer(url, init); await new Promise((resolve) => { t.out.push(resolve); }); return done; }      // the server has acted, and its answer is on its way
        if (t.hold) await new Promise((resolve) => { t.out.push(resolve); });
        return answer(url, init);
    };
    const api = Object.assign(createAgentApi({ fetchImpl, getOwner: () => owner.get(), getVisitor: () => (visitor ? visitor.get() : null), url: (path) => path }), { me: async () => null, putView: async () => {}, makePrompt: async () => { throw new Error('no prompt here'); }, activity: async () => ({ records: [] }) });
    const button = { lock() { t.shown.push('lock'); }, hide() { t.shown.push('hidden'); }, show() {}, isLocked: () => false, onOpen(fn) { t.open = fn; }, setExpanded() {} };
    const real = console.error;
    console.error = () => {};
    t.c = createController({ api, button, ownerStore: owner, visitorStore: visitor, instance: INSTANCE, location: LOOPBACK, openDatasets: () => datasets, later: (fn) => fn() });
    console.error = real;
    tabs.push(t);
    await t.c.start();
    Object.assign(t, { owner, visitor });
    t.press = (label) => t.c.panel.el.all().find((n) => n.tagName === 'BUTTON' && n.textContent === label).click();
    t.answer = async () => { t.hold = false; for (const go of t.out.splice(0)) go(); await settle(); };
    return t;
}

const kept = (browser, make, value) => make(browser.area(new EventTarget()), INSTANCE).set(value);

test('a question of an old key that is refused after a new one was stored leaves the new one, and the page goes on with it', async () => {
    const browser = new Browser(), known = { azown_old: 'owner' };
    kept(browser, createOwnerStore, 'azown_old');
    const t = await tab(browser, known);
    t.hold = true;
    t.c.poller.kick();
    delete known.azown_old;                        // the server was started again, and the user unlocks in another tab
    known.azown_new = 'owner';
    kept(browser, createOwnerStore, 'azown_new');
    await t.answer();
    assert.deepEqual([t.owner.get(), t.c.mode(), t.shown], ['azown_new', 'ready', []]);
    assert.deepEqual(t.asked.at(-1), ['GET', 'azown_new', null], 'the whole answer is asked for');
    assert.equal(t.c.poller.armed(), true, 'and the next one is due');
});

test('a decision sent with the old key did not count and says so; the panel stays, with the new key', async () => {
    const browser = new Browser(), known = { azown_old: 'owner' };
    kept(browser, createOwnerStore, 'azown_old');
    const t = await tab(browser, known);
    t.c.openPanel();
    await settle();
    t.hold = true;
    t.press('Pause');
    delete known.azown_old;
    known.azown_new = 'owner';
    kept(browser, createOwnerStore, 'azown_new');
    await t.answer();
    assert.deepEqual([t.owner.get(), t.c.mode(), t.shown, t.c.panel.isOpen()], ['azown_new', 'ready', [], true]);
    assert.match(t.c.panel.el.textContent, /That did not work\. Try again\./);
    assert.doesNotMatch(t.c.panel.el.textContent, /its requests are refused/);
});

test('it says so too where the page has gone on with the new key before the decision is refused', async () => {
    for (const heard of ['its own question', 'another tab']) {
        const browser = new Browser(), known = { azown_old: 'owner' };
        kept(browser, createOwnerStore, 'azown_old');
        const t = await tab(browser, known);
        t.c.openPanel();
        await settle();
        t.hold = true;
        if (heard === 'its own question') { t.c.poller.kick(); await settle(); }
        t.press('Pause');
        await settle();
        delete known.azown_old;
        known.azown_new = 'owner';
        const decision = t.out.pop();
        browser.late = [];
        if (heard === 'another tab') createOwnerStore(browser.area(new EventTarget()), INSTANCE).clear();
        kept(browser, createOwnerStore, 'azown_new');
        t.hold = false;
        for (const send of browser.late.splice(0)) send();
        await t.answer();
        assert.equal(t.c.mode(), 'ready', heard);
        decision();
        await settle();
        assert.deepEqual([t.owner.get(), t.c.mode()], ['azown_new', 'ready'], heard);
        assert.match(t.c.panel.el.textContent, /That did not work\. Try again\./, heard);
    }
});

test('a pasted code that is refused after the page has gone on says so too', async () => {
    const fire = (el, type) => { for (const heard of el.listeners[type] || []) heard({ defaultPrevented: false }); };
    globalThis.bootstrap = { ...globalThis.bootstrap, Modal: class { constructor(el) { this.el = el; } show() { fire(this.el, 'shown.bs.modal'); } hide() { fire(this.el, 'hide.bs.modal'); fire(this.el, 'hidden.bs.modal'); } dispose() {} } };
    const proto = Object.getPrototypeOf(globalThis.document.body);
    if (!('checked' in proto)) Object.defineProperty(proto, 'checked', { get() { return 'checked' in this.attrs; } });      // a box is ticked where its attribute says so
    const browser = new Browser(), known = { azown_old: 'owner' };
    kept(browser, createOwnerStore, 'azown_old');
    const t = await tab(browser, known, { datasets: [{ path: 'a.zarr', label: 'a' }] });
    t.c.openPanel();
    await settle();
    t.c.panel.el.all().find((n) => n.tagName === 'TEXTAREA').value = CODE;
    t.press('Continue\u2026');
    await settle();
    t.hold = true;
    t.c.poller.kick();
    await settle();
    globalThis.document.body.all().find((n) => String(n.className).includes('agents-dialog')).all().find((n) => n.tagName === 'BUTTON' && n.textContent === 'Allow').click();
    await settle();
    assert.equal(t.out.length, 2, 'the question and the paste are out');
    delete known.azown_old;
    known.azown_new = 'owner';
    kept(browser, createOwnerStore, 'azown_new');
    const paste = t.out.pop();
    await t.answer();
    paste();
    await settle();
    assert.deepEqual([t.asked.filter(([method]) => method === 'POST'), t.c.mode()], [[['POST', 'azown_old', null]], 'ready']);
    assert.match(t.c.panel.el.textContent, /That did not work\. Try again\./);
});

test('the same with a visitor\u2019s secret, and where the owner\u2019s key was stored since', async () => {
    for (const [make, proof, who] of [[createVisitorStore, 'azvis_new', 'visitor'], [createOwnerStore, 'azown_new', 'owner']]) {
        const browser = new Browser(), known = { azvis_old: 'visitor' };
        kept(browser, createVisitorStore, 'azvis_old');
        const t = await tab(browser, known, { visitors: true });
        t.hold = true;
        t.c.poller.kick();
        delete known.azvis_old;
        known[proof] = who;
        kept(browser, make, proof);
        await t.answer();
        assert.deepEqual([t.c.mode(), t.shown, t.asked.at(-1)[1]], ['ready', [], proof]);
        assert.deepEqual([t.owner.get(), t.visitor.get()], who === 'owner' ? [proof, null] : [null, proof], 'the secret that was refused is gone');
    }
});

test('a key that is refused itself is taken away and the page locks; a new one that is refused too locks it as well', async () => {
    for (const next of [null, 'azown_new']) {
        const browser = new Browser(), known = { azown_old: 'owner' };
        kept(browser, createOwnerStore, 'azown_old');
        const t = await tab(browser, known);
        t.hold = true;
        t.c.poller.kick();
        delete known.azown_old;
        if (next) kept(browser, createOwnerStore, next);
        await t.answer();
        assert.deepEqual([t.owner.get(), t.c.mode(), t.shown], [null, 'locked', ['lock']]);
    }
});

test('two tabs: the refusal of one\u2019s old key locks neither once the other has unlocked', async () => {
    const browser = new Browser(), known = { azown_old: 'owner' };
    kept(browser, createOwnerStore, 'azown_old');
    const a = await tab(browser, known), b = await tab(browser, known);
    a.hold = b.hold = true;
    a.c.poller.kick();
    b.c.poller.kick();
    delete known.azown_old;
    known.azown_new = 'owner';
    kept(browser, createOwnerStore, 'azown_new');
    await b.answer();
    await a.answer();
    assert.deepEqual([a.owner.get(), a.c.mode(), b.c.mode(), a.shown, b.shown], ['azown_new', 'ready', 'ready', [], []]);
});

test('word of a key taken away that comes after a new one was stored takes nothing; without a new one the tab locks', async () => {
    for (const next of ['azown_new', null]) {
        const browser = new Browser(), known = { azown_old: 'owner', azown_new: 'owner' };
        kept(browser, createOwnerStore, 'azown_old');
        const t = await tab(browser, known);
        browser.late = [];
        createOwnerStore(browser.area(new EventTarget()), INSTANCE).clear();
        if (next) kept(browser, createOwnerStore, next);
        for (const send of browser.late.splice(0)) send();
        await settle();
        assert.deepEqual([t.owner.get(), t.c.mode(), t.shown], next ? [next, 'ready', []] : [null, 'locked', ['lock']]);
    }
});

test('Lock takes away whatever is stored', async () => {
    const browser = new Browser(), known = { azown_old: 'owner', azown_new: 'owner' };
    kept(browser, createOwnerStore, 'azown_old');
    const t = await tab(browser, known);
    t.c.openPanel();
    await settle();
    t.hold = true;
    t.press('Lock');
    await settle();
    kept(browser, createOwnerStore, 'azown_new');
    await t.answer();
    assert.deepEqual([t.owner.get(), t.c.mode(), t.shown], [null, 'locked', ['lock']]);
});

test('after Lock nothing is asked any more, also where an old question was out and a newer key was stored', async () => {
    const browser = new Browser(), known = { azown_old: 'owner', azown_new: 'owner' };
    kept(browser, createOwnerStore, 'azown_old');
    const t = await tab(browser, known);
    t.c.openPanel();
    await settle();
    t.hold = true;
    t.c.poller.kick();
    await settle();
    t.press('Lock');
    await settle();
    delete known.azown_old;
    kept(browser, createOwnerStore, 'azown_new');
    const [question, lock] = t.out.splice(0);
    t.hold = false;
    question();                       // refused: the page goes on with the newer key, while Lock is still out
    await settle();
    lock();
    await settle();
    assert.deepEqual([t.owner.get(), t.c.mode(), t.c.poller.armed()], [null, 'locked', false]);
});

/** A page that draws for an agent, on which Lock is pressed; `lane.env.turned()` is what a drawing says as it ends, and one that is broken off says it too. */
async function drawing() {
    const browser = new Browser(), lane = {};
    kept(browser, createOwnerStore, 'azown_old');
    setAgentHook('stage', (env) => { lane.env = env; return () => queueMicrotask(() => env.turned()); });
    const t = await tab(browser, { azown_old: 'owner' }).finally(() => setAgentHook('stage', null));
    t.c.openPanel();
    await settle();
    t.asked.length = 0;
    return { t, lane };
}
const questions = (t) => t.asked.filter(([method]) => method === 'GET').length;

test('Lock while the page draws: the drawing that is broken off asks for no state', async () => {
    const { t } = await drawing();
    t.press('Lock');
    await settle();
    await settle();
    assert.equal(t.c.mode(), 'locked');
    assert.equal(questions(t), 0);
});

test('a drawing that ends while Lock has no answer yet asks for no state, and Lock says what it did', async () => {
    const { t, lane } = await drawing();
    t.slow = true;
    t.press('Lock');
    await settle();
    assert.deepEqual(t.asked.map(([method]) => method), ['DELETE'], 'the server has locked');
    lane.env.turned();
    await settle();
    const [locked, ...others] = t.out.splice(0);
    t.slow = false;
    for (const go of others) go();      // what came after it is answered first
    await settle();
    locked();
    await settle();
    t.open();
    await settle();
    assert.equal(questions(t), 0);
    assert.match(globalThis.document.body.all().filter((n) => String(n.className).includes('agents-dialog')).map((n) => n.textContent).join(), /Every page of yours is locked/);
});
