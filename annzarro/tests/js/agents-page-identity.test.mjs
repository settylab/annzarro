// Which page this is (contract 0.10.0, 3.3): a reload keeps the id, a duplicated tab gets its own; and the goodbye with its count.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPageIdentity } from '../../../static/js/agents/page-identity.js';
import { createPageLife } from '../../../static/js/agents/page-life.js';

const INSTANCE = '3f9c21ab6d0e4c57a1b2c3d4e5f60718';
const KEY = `annzarro-agent-page:${INSTANCE}`;
const ID = /^[0-9a-f]{16}$/;

function storage(from = {}) {
    const held = { ...from };
    return { held, getItem: (k) => (k in held ? held[k] : null), setItem: (k, v) => { held[k] = String(v); } };
}

// the browser's channel: a message reaches every other open channel of that name, later
function browser() {
    const open = new Set();
    const queue = [];
    class Channel {
        constructor(name) { this.name = name; open.add(this); }
        postMessage(data) { for (const c of open) if (c !== this && c.name === this.name) queue.push([c, data]); }
        close() { open.delete(this); }
    }
    const timers = [];
    const deliver = () => { while (queue.length) { const [c, data] = queue.shift(); if (open.has(c)) c.onmessage({ data }); } };
    return {
        Channel, open, timers, deliver,
        tab(store, load, more = {}) {
            return createPageIdentity({ storage: store, instance: INSTANCE, load, Channel,
                setTimer: (fn, ms) => { const t = { fn, ms, live: true }; timers.push(t); return t; }, clearTimer: (t) => { t.live = false; }, ...more });
        },
        pass() { deliver(); for (const t of timers.splice(0)) if (t.live) t.fn(); },
    };
}
const load = (n) => String(n).padStart(16, '0');

test('a first load makes an id at once and keeps it in the tab; a reload finds it after 300 ms without an answer', async () => {
    const b = browser();
    const store = storage();
    const first = b.tab(store, load(1));
    const id = await first.settle();
    assert.match(id, ID);
    assert.equal(store.held[KEY], id);
    assert.equal(b.timers.length, 0, 'a new id is nobody else\'s: no wait');
    first.rest();
    const second = b.tab(store, load(2));
    const settled = second.settle();
    assert.equal(b.timers[0].ms, 300);
    b.pass();
    assert.equal(await settled, id);
});

test('a duplicated tab finds its id in use and makes a new one; the first keeps its own', async () => {
    const b = browser();
    const store = storage();
    const first = b.tab(store, load(5));
    const id = await first.settle();
    for (const n of [1, 9]) {          // whichever load id the duplicate draws
        const copy = storage(store.held);
        const second = b.tab(copy, load(n));
        const settled = second.settle();
        b.deliver();
        const other = await settled;
        assert.match(other, ID);
        assert.notEqual(other, id);
        assert.equal(copy.held[KEY], other, 'a reload of the duplicate keeps the new one');
        assert.equal(first.id(), id);
    }
});

test('two tabs that ask at once: exactly one keeps the id', async () => {
    for (const [a, c] of [[1, 2], [2, 1]]) {
        const b = browser();
        const from = { [KEY]: 'a'.repeat(16) };
        const tabs = [b.tab(storage(from), load(a)), b.tab(storage(from), load(c))];
        const settled = tabs.map((t) => t.settle());
        b.pass();
        await Promise.all(settled);
        assert.deepEqual(tabs.map((t) => t.id() === 'a'.repeat(16)), [a < c, c < a]);
    }
});

test('a tab that slept through the question of its duplicate takes a new id when it wakes, and says which it left', async () => {
    const b = browser();
    const store = storage();
    const left = [];
    const first = b.tab(store, load(1), { onChange: (old) => left.push(old) });
    const id = await first.settle();
    first.rest();                                   // Back: the page sleeps with its channel closed
    const second = b.tab(storage(store.held), load(2));
    const settled = second.settle();
    b.pass();
    assert.equal(await settled, id, 'nobody answered');
    const woke = first.wake();
    b.pass();
    assert.equal(await woke, true);
    assert.notEqual(first.id(), id);
    assert.equal(second.id(), id);
    assert.deepEqual(left, [id]);
});

test('a tab that wakes beside a duplicate that is just asking keeps its id', async () => {
    const b = browser();
    const store = storage();
    const first = b.tab(store, load(9));
    const id = await first.settle();
    const second = b.tab(storage(store.held), load(1));
    const settled = second.settle();
    const woke = first.wake();
    b.pass();
    assert.equal(await woke, false);
    assert.notEqual(await settled, id);
    assert.equal(first.id(), id);
});

test('without a channel both keep the id; without a storage the id lasts for the load; a spoiled one is replaced', async () => {
    const from = { [KEY]: 'b'.repeat(16) };
    const bare = createPageIdentity({ storage: storage(from), instance: INSTANCE, Channel: null });
    assert.equal(await bare.settle(), 'b'.repeat(16));
    assert.equal(await bare.wake(), false);
    const refusing = { getItem() { throw new Error('no'); }, setItem() { throw new Error('no'); } };
    for (const store of [null, refusing, storage({ [KEY]: 'x' })]) assert.match(await createPageIdentity({ storage: store, instance: INSTANCE, Channel: null }).settle(), ID);
});

// ---- the goodbye
function page({ known = true } = {}) {
    const win = new EventTarget();
    const doc = Object.assign(new EventTarget(), { visibilityState: 'visible' });
    const log = [];
    const state = { known, moved: false };
    const identity = { id: () => 'page', load: 'load', wake: async () => { log.push('wake'); return state.moved; }, rest: () => log.push('rest') };
    const life = createPageLife({ identity, bye: async (...a) => { log.push(['bye', ...a]); }, ask: () => log.push('ask'), known: () => state.known, win, doc });
    const fire = async (target, type, more = {}) => { target.dispatchEvent(Object.assign(new Event(type), more)); await new Promise((r) => setImmediate(r)); };
    return { win, doc, log, state, life, fire };
}

test('a page that is left says goodbye once; one that came back by Back asks at once and says a new goodbye when it is left again', async () => {
    const p = page();
    await p.fire(p.win, 'pagehide');
    await p.fire(p.win, 'pagehide');
    assert.deepEqual(p.log.splice(0), [['bye', 'page', 'load', 1], 'rest']);
    await p.fire(p.doc, 'visibilitychange');
    assert.deepEqual(p.log.splice(0), [], 'a page that is away does not ask');
    await p.fire(p.win, 'pageshow', { persisted: true });
    assert.deepEqual(p.log.splice(0), ['ask', 'wake']);
    await p.fire(p.win, 'pagehide');
    assert.deepEqual(p.log, [['bye', 'page', 'load', 2], 'rest']);
});

test('a page asks at once when it becomes visible or thaws, not when it is hidden or first shown', async () => {
    const p = page();
    await p.fire(p.win, 'pageshow', { persisted: false });
    p.doc.visibilityState = 'hidden';
    await p.fire(p.doc, 'visibilitychange');
    assert.deepEqual(p.log, []);
    p.doc.visibilityState = 'visible';
    await p.fire(p.doc, 'visibilitychange');
    await p.fire(p.doc, 'resume');
    assert.deepEqual(p.log, ['ask', 'wake', 'ask', 'wake']);
    p.state.moved = true;
    p.log.length = 0;
    await p.fire(p.doc, 'resume');
    assert.deepEqual(p.log, ['ask', 'wake', 'ask'], 'a page with a new id says so at once');
});

test('the goodbye for the id a page left goes out after the question that still named it', async () => {
    const win = new EventTarget(), doc = Object.assign(new EventTarget(), { visibilityState: 'visible' }), log = [];
    let answer;
    const life = createPageLife({ identity: { id: () => 'new', load: 'load', wake: async () => false, rest() {} }, bye: async (...a) => { log.push(a); }, known: () => true, win, doc,
        ask: () => new Promise((resolve) => { answer = resolve; }) });
    doc.dispatchEvent(new Event('resume'));
    life.left('old');
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(log, []);
    answer();
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(log, [['old', 'load', 1]]);
});

test('a locked page says nothing to the server', async () => {
    const p = page({ known: false });
    await p.fire(p.doc, 'visibilitychange');
    await p.fire(p.win, 'pagehide');
    p.life.left('old');
    assert.deepEqual(p.log, ['wake', 'rest']);
});
