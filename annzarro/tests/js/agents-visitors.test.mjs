// The page of a visitor (contract 0.10.0, 3.2): which proof it sends, how a locked page goes on as a visitor's, and what a visitor is not shown.
// Run: `node --test annzarro/tests/js/agents-visitors.test.mjs`.
import assert from 'node:assert/strict';
import test, { beforeEach, afterEach } from 'node:test';
import { install } from './agents-minidom.mjs';

const { createController } = await import('../../../static/js/agents/controller.js');
const { createAgentApi } = await import('../../../static/js/agents/api.js');
const { createDrawApi } = await import('../../../static/js/agents/draw-api.js');
const { createOwnerStore } = await import('../../../static/js/agents/owner.js');
const { createVisitorStore } = await import('../../../static/js/agents/visitor.js');

const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const LOOPBACK = { hostname: '127.0.0.1', protocol: 'http:', origin: 'http://127.0.0.1:8000', port: '8000' };
const FAR = { hostname: 'lab.example.org', protocol: 'http:', origin: 'http://lab.example.org:8000', port: '8000' };
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
let open = null;

class Kept {
    constructor() { this.map = new Map(); }
    get length() { return this.map.size; }
    key(i) { return [...this.map.keys()][i]; }
    getItem(k) { return this.map.has(k) ? this.map.get(k) : null; }
    setItem(k, v) { this.map.set(k, v); }
    removeItem(k) { this.map.delete(k); }
}

beforeEach(() => { install(); globalThis.window = new EventTarget(); globalThis.document.visibilityState = 'visible'; });
afterEach(() => { if (open) open.poller.stop(); open = null; for (const name of ['window', 'document', 'bootstrap', 'location']) delete globalThis[name]; });

/** A page on a server that knows the proofs in `known`: 'visitor' or 'owner' for each. It answers 304 where the tag fits, as the real one does. */
async function page({ loc = LOOPBACK, visitors = true, kept = new Kept(), known = {}, full = false, unlockOff = false } = {}) {
    globalThis.location = loc;
    const w = { known, made: 0, full, asked: [], kept };
    const owner = { ...createOwnerStore(kept, INSTANCE), watch() {} };      // no other tab here
    const visitor = visitors ? createVisitorStore(kept, INSTANCE) : null;
    const api = {
        state: async (etag) => {
            const proof = owner.get() || (visitor && visitor.get());
            const who = w.known[proof];
            w.asked.push([proof, etag]);
            if (!who) return { status: 'locked' };
            if (etag === who) return { status: 'unchanged' };
            return { status: 'changed', etag: who, state: { login: false, owner_warning: who === 'owner', ...(who === 'visitor' ? { visitor: true } : {}), version: 'v', ...(who === 'owner' && w.theirs !== undefined ? { visitors_agents: w.theirs } : {}), grants: [], renders: [], drawn: [], proposals: [],
                activity_tail: [], policy: { images: 'on', reach: {}, ...(visitors ? { visitors: true } : {}) } } };
        },
        makeVisitor: async () => {
            if (w.full) throw Object.assign(new Error('refused'), { status: 403, code: 'too_many_visitors' });
            w.known[`azvis_${++w.made}`] = 'visitor';
            return `azvis_${w.made}`;
        },
        exchangeKey: async () => { w.known.azown_1 = 'owner'; return { token: 'azown_1' }; },
        makePrompt: async () => ({}), revokeVisitors: async () => { w.stopped = (w.stopped || 0) + 1; return { revoked: w.theirs }; },
        me: async () => null, putView: async () => {}, activity: async () => ({ records: [] }),
    };
    w.button = { state: null, lock() { this.state = 'lock'; }, hide() { this.state = 'hidden'; }, show() { this.state = 'shown'; }, isLocked: () => false, onOpen(fn) { this.open = fn; }, setExpanded() {} };
    const real = console.error;
    console.error = () => {};
    open = w.c = createController({ api, button: w.button, ownerStore: owner, visitorStore: visitor, unlockOff, instance: INSTANCE, location: loc, openDatasets: () => [], later: (fn) => fn() });
    console.error = real;
    await w.c.start();
    w.owner = owner;
    w.visitor = visitor;
    w.dialog = () => { for (const old of globalThis.document.body.querySelectorAll('.agents-dialog')) old.remove(); w.button.open(); return globalThis.document.querySelector('.agents-dialog'); };
    w.labels = (el) => el.all().filter((n) => n.tagName === 'BUTTON' && !n.hidden).map((n) => n.textContent);
    w.press = async (el, label) => { el.all().find((n) => n.tagName === 'BUTTON' && n.textContent === label).click(); await settle(); };
    return w;
}

test('a request carries one proof: the owner token where there is one, else the visitor\u2019s secret', async () => {
    for (const [owner, visitor, sent] of [[null, null, {}], [null, 'azvis_1', { 'X-AnnZarro-Visitor': 'azvis_1' }], ['azown_1', 'azvis_1', { 'X-AnnZarro-Owner': 'azown_1' }]]) {
        const seen = [];
        const fetchImpl = async (url, init) => { seen.push(init.headers); return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}), text: async () => '{}' }; };
        const env = { fetchImpl, getOwner: () => owner, getVisitor: () => visitor, url: (p) => p };
        await createAgentApi(env).state(null).catch(() => {});
        assert.equal(seen.length, 1);
        assert.deepEqual(Object.fromEntries(Object.entries(seen[0]).filter(([k]) => /AnnZarro-(Owner|Visitor)/.test(k))), sent);
        assert.equal(typeof createDrawApi(env), 'object');
    }
});

test('a locked page is a visitor\u2019s only once its user says so, and the panel follows', async () => {
    const w = await page({ loc: FAR });
    assert.deepEqual([w.c.mode(), w.button.state, w.made], ['locked', 'lock', 0]);
    await w.press(w.dialog(), 'Go on as a visitor');
    assert.deepEqual([w.c.mode(), w.visitor.get(), w.c.panel.isOpen()], ['ready', 'azvis_1', true]);
    const text = w.c.panel.el.textContent;
    assert.match(text, /Your agents here belong to this browser\. They end 12 hours after you close AnnZarro\./);
    assert.deepEqual(w.labels(w.c.panel.el).filter((l) => /^(Lock|New key|Unlock)/.test(l)), [], 'no Lock, no new key, and no unlock over plain http');
    assert.equal(w.c.panel.el.querySelector('.agents-older').hidden, true);
});

test('on the computer itself a visitor can still unlock the page, and is the owner from then on', async () => {
    const w = await page({ kept: new Kept(), known: {} });
    await w.press(w.dialog(), 'Go on as a visitor');
    assert.ok(w.labels(w.c.panel.el).includes('Unlock\u2026'));
    await w.c.unlock('k'.repeat(32));
    assert.deepEqual(w.asked.at(-1)[0], 'azown_1');
    const shown = w.labels(w.c.panel.el);
    assert.ok(shown.includes('Lock') && !shown.includes('Unlock\u2026'));
    assert.match(w.c.panel.el.textContent, /Every visitor of this AnnZarro can connect agents \(agent\.visitors\)\./);
});

test('an unlock key is never asked for where the connection is open to everyone on the way', async () => {
    const w = await page({ loc: FAR });
    const far = w.dialog();
    assert.deepEqual([far.querySelectorAll('input').length, w.labels(far).includes('Unlock')], [0, false]);
    assert.match(far.textContent, /through an SSH tunnel, or over HTTPS/);
    w.c.poller.stop();
    const near = await page({ loc: { ...FAR, protocol: 'https:' } });
    assert.deepEqual([near.dialog().querySelectorAll('input').length, near.labels(near.dialog()).includes('Unlock')], [1, true]);
});

test('a secret that ended is forgotten, and going on makes a new one though the answer looks the same', async () => {
    const kept = new Kept();
    createVisitorStore(kept, INSTANCE).set('azvis_old');
    const w = await page({ kept, known: { azvis_old: 'visitor' } });
    assert.equal(w.c.mode(), 'ready');
    delete w.known.azvis_old;
    await w.c.poller.kick();
    assert.deepEqual([w.c.mode(), w.visitor.get()], ['locked', null]);
    await w.press(w.dialog(), 'Go on as a visitor');
    assert.deepEqual([w.c.mode(), w.visitor.get(), w.asked.find(([proof]) => proof === 'azvis_1')], ['ready', 'azvis_1', ['azvis_1', null]]);
});

test('an owner whose token ended keeps the visitor\u2019s secret; one press goes on, also where that secret ended meanwhile', async () => {
    for (const ended of [false, true]) {
        const kept = new Kept();
        createVisitorStore(kept, INSTANCE).set('azvis_old');
        createOwnerStore(kept, INSTANCE).set('azown_0');
        const w = await page({ kept, known: ended ? {} : { azvis_old: 'visitor' } });
        assert.deepEqual([w.c.mode(), w.owner.get(), w.visitor.get()], ['locked', null, 'azvis_old']);
        await w.press(w.dialog(), 'Go on as a visitor');
        assert.deepEqual([w.c.mode(), w.visitor.get()], ['ready', ended ? 'azvis_1' : 'azvis_old']);
        w.c.poller.stop();
    }
});

test('where the places are taken the dialog says so and the page stays locked', async () => {
    const w = await page({ full: true });
    const dialog = w.dialog();
    await w.press(dialog, 'Go on as a visitor');
    assert.match(dialog.textContent, /Too many visitors have agents here just now\. Try again later, or ask the administrator of this AnnZarro\./);
    assert.deepEqual([w.c.mode(), w.visitor.get()], ['locked', null]);
});

test('where no command gives a key, the locked page says what does and asks for none', async () => {
    const w = await page({ visitors: false, unlockOff: true });
    const dialog = w.dialog();
    assert.deepEqual([dialog.querySelectorAll('input').length, w.labels(dialog).includes('Unlock')], [0, false]);
    assert.match(dialog.textContent, /does not work while the setting agent\.entrance is off: only the browser tab that “annzarro start” opens is unlocked\./);
    assert.doesNotMatch(dialog.textContent, /They unlock this page/);
});

test('where visitors may have none, nothing is offered: away from the computer no button, on it whose agents they are', async () => {
    const far = await page({ loc: FAR, visitors: false });
    assert.equal(far.button.state, 'hidden');
    const near = await page({ visitors: false });
    const dialog = near.dialog();
    assert.equal(near.button.state, 'lock');
    assert.match(dialog.textContent, /Agents are for the person who started this AnnZarro\./);
    assert.equal(dialog.textContent.split('annzarro agent unlock').length - 1, 1, 'the command stands once');
    assert.deepEqual(near.labels(dialog).filter((l) => /visitor/.test(l)), []);
});

test('the owner is told whom the stops reach, and ends the visitors\u2019 agents after one question', async () => {
    const kept = new Kept();
    createOwnerStore(kept, INSTANCE).set('azown_0');
    const w = await page({ kept, known: { azown_0: 'owner' } });
    const foot = () => w.c.panel.el.querySelector('.agents-foot');
    const stop = () => foot().all().find((n) => n.tagName === 'BUTTON' && /^Revoke visitors/.test(n.textContent));
    assert.equal(stop(), undefined, 'no visitors, no word of them');
    for (const [n, disabled] of [[0, false], [3, false]]) {
        w.theirs = n;
        w.c.panel.refresh({ login: false, owner_warning: true, version: 'v', grants: [], requests: [], renders: [], drawn: [], proposals: [], guides: [], activity_tail: [], visitors_agents: n, policy: { images: 'on', reach: {}, visitors: true } });
        assert.deepEqual([stop().textContent, !!stop().disabled, stop().getAttribute('data-stops') !== null], [`Revoke visitors\u2019 agents (${n})`, disabled, true]);
    }
    assert.match(foot().textContent, /Lock, Pause all and Revoke all reach your own agents, not those of visitors\./);
    stop().click();
    await settle();
    assert.match(foot().textContent, /Revoke the agents that visitors have connected here\? They are disconnected at once\. Yours stay\. While agent\.visitors is on, visitors can connect new ones at any time\./);
    assert.equal(w.stopped, undefined, 'asked first');
    foot().all().filter((n) => n.tagName === 'BUTTON' && n.textContent === 'Revoke visitors\u2019 agents').at(-1).click();
    await settle();
    assert.equal(w.stopped, 1);
});
