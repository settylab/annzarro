/**
 * Per-window autosave slots (static/js/utils/window-slots.js): the slot key, which
 * slots are dead, the window id when a duplicated tab copies it, and the sweep of
 * dead slots and of the single key earlier versions wrote into the history.
 *
 * Run:  node --test annzarro/tests/js/window-slots.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const W = await import('../../../static/js/utils/window-slots.js');
const { HISTORY_KEY } = await import('../../../static/js/utils/last-sessions.js');

const BASE = 'annzarro_autosave';

function area(init = {}) {
    const m = new Map(Object.entries(init));
    return {
        get length() { return m.size; },
        key: (i) => [...m.keys()][i] ?? null,
        getItem: (k) => (m.has(k) ? m.get(k) : null),
        setItem: (k, v) => { m.set(k, String(v)); },
        removeItem: (k) => { m.delete(k); },
        _m: m
    };
}

/** A session as session-manager.js autosaves it. */
function doc(page, min, { dataset = '/d/a.zarr', tile = 'cell-plot-1' } = {}) {
    return {
        page, dataset, timestamp: new Date(2026, 11, 16, 10, min).toISOString(),
        view: { v: 1, layout: { hierarchy: [{ type: 'tile', id: tile }] } },
        panelConfigs: { [tile]: { id: tile, type: 'cell-plot', config: {} } }
    };
}

/** Browser pages sharing one origin: one localStorage and one lock table, a sessionStorage each. */
function origin() {
    const local = area();
    const held = new Set();
    const page = () => {
        const session = area();
        const mine = [];
        return {
            sessionStorage: session,
            localStorage: local,
            navigator: { locks: {
                request: (name, opts, cb) => {
                    if (held.has(name)) return Promise.resolve(cb(null));
                    held.add(name); mine.push(name);
                    return Promise.resolve(cb({ name }));
                },
                query: async () => ({ held: [...held].map(name => ({ name })) })
            } },
            close: () => mine.forEach(n => held.delete(n))
        };
    };
    return { local, page, held };
}

test('slotKey and widOfSlot round-trip; other keys are not slots', () => {
    assert.equal(W.slotKey(BASE, 'abc'), 'annzarro_autosave:abc');
    assert.equal(W.widOfSlot(BASE, 'annzarro_autosave:abc'), 'abc');
    assert.equal(W.widOfSlot(BASE, 'annzarro_autosave'), null);
    assert.equal(W.widOfSlot(BASE, 'annzarro_autosave:'), null);
    assert.equal(W.widOfSlot(BASE, 'annzarro_last_sessions'), null);
});

test('chooseWid: the stored id unless its lock is held (a duplicated tab) or there is none', () => {
    const make = () => 'new';
    assert.equal(W.chooseWid({ stored: 'old', locked: false, make }), 'old');
    assert.equal(W.chooseWid({ stored: 'old', locked: true, make }), 'new');
    assert.equal(W.chooseWid({ stored: null, locked: false, make }), 'new');
});

test('slotIsLive: own always; held locks decide; without locks the beat decides, 90 s', () => {
    const now = 1_000_000;
    assert.equal(W.slotIsLive('me', { ownWid: 'me', held: new Set() }), true);
    assert.equal(W.slotIsLive('a', { ownWid: 'me', held: new Set(['a']) }), true);
    assert.equal(W.slotIsLive('a', { ownWid: 'me', held: new Set(['b']) }), false);
    assert.equal(W.slotIsLive('a', { ownWid: 'me', held: null, beats: { a: now - 89000 }, now }), true);
    assert.equal(W.slotIsLive('a', { ownWid: 'me', held: null, beats: { a: now - 91000 }, now }), false);
    assert.equal(W.slotIsLive('a', { ownWid: 'me', held: null, beats: {}, now }), false);
});

test('deadSlots lists only slots of windows that are not live', () => {
    const keys = ['annzarro_autosave:me', 'annzarro_autosave:a', 'annzarro_autosave:b', 'annzarro_last_sessions', 'annzarro_autosave'];
    const dead = W.deadSlots(keys, BASE, { ownWid: 'me', held: new Set(['a']) });
    assert.deepEqual(dead, [{ key: 'annzarro_autosave:b', wid: 'b' }]);
});

test('two tabs never overwrite each other, and a reload restores its own tab', async () => {
    const o = origin();
    const tabA = o.page(), tabB = o.page();
    W._resetWindowId();
    const a = await W.claimWindowId({ win: tabA });
    assert.equal(tabA.sessionStorage.getItem(W.WID_KEY), null, 'the id is kept only once the window saves');
    W.rememberWindowId(tabA);
    W._resetWindowId();
    const b = await W.claimWindowId({ win: tabB });
    W.rememberWindowId(tabB);
    assert.notEqual(a, b);
    // each writes its own slot
    o.local.setItem(W.slotKey(BASE, a), JSON.stringify(doc('pa', 1)));
    o.local.setItem(W.slotKey(BASE, b), JSON.stringify(doc('pb', 2, { dataset: '/d/b.zarr' })));
    o.local.setItem(W.slotKey(BASE, a), JSON.stringify(doc('pa', 3)));
    assert.equal(JSON.parse(o.local.getItem(W.slotKey(BASE, b))).page, 'pb');
    assert.equal(JSON.parse(o.local.getItem(W.slotKey(BASE, a))).page, 'pa');
    // a sweep from tab B finds both live: nothing moves
    let history = [];
    W._resetWindowId();
    W.windowId(tabB);       // B's sessionStorage holds b
    const moved = await W.sweepSlots({ store: o.local, base: BASE, readHistory: () => history, writeHistory: (h) => { history = h; }, win: tabB });
    assert.equal(moved, 0);
    assert.equal(history.length, 0);
    // tab A reloads: the old page ends (lock released), the new page of the same tab keeps A's sessionStorage
    tabA.close();
    W._resetWindowId();
    const again = await W.claimWindowId({ win: tabA });
    assert.equal(again, a, 'the reload keeps its window id');
    assert.equal(JSON.parse(o.local.getItem(W.slotKey(BASE, again))).page, 'pa', 'and finds its own slot');
});

test('a duplicated tab copies sessionStorage, finds the lock held and takes a new id', async () => {
    const o = origin();
    const orig = o.page();
    W._resetWindowId();
    const a = await W.claimWindowId({ win: orig });
    const copy = o.page();
    copy.sessionStorage.setItem(W.WID_KEY, a);
    W._resetWindowId();
    const c = await W.claimWindowId({ win: copy });
    assert.notEqual(c, a);
    W.rememberWindowId(copy);
    assert.equal(copy.sessionStorage.getItem(W.WID_KEY), c);
    assert.ok(o.held.has(W.LOCK_PREFIX + c) && o.held.has(W.LOCK_PREFIX + a));
});

test('closing a tab makes its slot a last session for the other, and its slot is gone', async () => {
    const o = origin();
    const tabA = o.page(), tabB = o.page();
    W._resetWindowId();
    const a = await W.claimWindowId({ win: tabA });
    W._resetWindowId();
    const b = await W.claimWindowId({ win: tabB });
    o.local.setItem(W.slotKey(BASE, a), JSON.stringify(doc('pa', 1)));
    o.local.setItem(W.slotKey(BASE, b), JSON.stringify(doc('pb', 2, { dataset: '/d/b.zarr' })));
    tabA.close();
    let history = [];
    const moved = await W.sweepSlots({ store: o.local, base: BASE, readHistory: () => history, writeHistory: (h) => { history = h; }, win: tabB });
    assert.equal(moved, 1);
    assert.deepEqual(history.map(s => s.page), ['pa']);
    assert.equal(o.local.getItem(W.slotKey(BASE, a)), null);
    assert.notEqual(o.local.getItem(W.slotKey(BASE, b)), null, 'the live tab keeps its slot');
});

test('the single key of earlier versions is swept once into the history', async () => {
    const o = origin();
    const tab = o.page();
    W._resetWindowId();
    await W.claimWindowId({ win: tab });
    o.local.setItem(BASE, JSON.stringify(doc('old', 5)));
    let history = [doc('h', 1, { dataset: '/d/h.zarr' })];
    const write = (h) => { history = h; };
    assert.equal(await W.sweepSlots({ store: o.local, base: BASE, readHistory: () => history, writeHistory: write, win: tab }), 1);
    assert.deepEqual(history.map(s => s.page), ['old', 'h']);
    assert.equal(o.local.getItem(BASE), null);
    assert.equal(await W.sweepSlots({ store: o.local, base: BASE, readHistory: () => history, writeHistory: write, win: tab }), 0);
});

test('without Web Locks a slot is listed late: a fresh beat keeps it, a stale one sweeps it', async () => {
    const local = area();
    const win = { sessionStorage: area(), localStorage: local, navigator: {} };
    W._resetWindowId();
    const me = await W.claimWindowId({ win, store: local });
    assert.ok(local.getItem(W.beatKey(me)), 'the page beats');
    local.setItem(W.slotKey(BASE, 'fresh'), JSON.stringify(doc('pf', 1)));
    local.setItem(W.beatKey('fresh'), String(Date.now() - 10000));
    local.setItem(W.slotKey(BASE, 'stale'), JSON.stringify(doc('ps', 2, { dataset: '/d/s.zarr' })));
    local.setItem(W.beatKey('stale'), String(Date.now() - 200000));
    let history = [];
    await W.sweepSlots({ store: local, base: BASE, readHistory: () => history, writeHistory: (h) => { history = h; }, win });
    assert.deepEqual(history.map(s => s.page), ['ps']);
    assert.equal(local.getItem(W.beatKey('stale')), null);
    assert.notEqual(local.getItem(W.slotKey(BASE, 'fresh')), null);
    W._resetWindowId();
});

test('Web Locks that cannot be asked: no slot is called dead', async () => {
    const local = area();
    const win = { sessionStorage: area(), localStorage: local,
        navigator: { locks: { request: (n, o, cb) => Promise.resolve(cb({ name: n })), query: async () => { throw new Error('no'); } } } };
    W._resetWindowId();
    await W.claimWindowId({ win });
    local.setItem(W.slotKey(BASE, 'other'), JSON.stringify(doc('po', 1)));
    let history = [];
    assert.equal(await W.sweepSlots({ store: local, base: BASE, readHistory: () => history, writeHistory: (h) => { history = h; }, win }), 0);
    assert.equal(history.length, 0);
    W._resetWindowId();
});

test('removeAllSlots removes slots, beats and the old key but not the history', () => {
    const s = area({ [BASE]: '{}', [`${BASE}:a`]: '{}', [W.beatKey('a')]: '1', [HISTORY_KEY]: '[]', other: 'x' });
    W.removeAllSlots(s, BASE);
    assert.deepEqual([...s._m.keys()].sort(), [HISTORY_KEY, 'other'].sort());
});

test('a window is called gone only on a sure answer; a live one never is', async () => {
    const o = origin();
    const live = o.page(), tab = o.page();
    W._resetWindowId();
    const theirs = await W.claimWindowId({ win: live });
    W._resetWindowId();
    assert.equal(W.lockedWindowId(), null, 'no lock yet');
    assert.equal(await W.windowIsGone('gone', tab), false, 'nothing is said before this page holds its own lock');
    const own = await W.claimWindowId({ win: tab });
    assert.equal(W.lockedWindowId(), own);
    assert.equal(await W.windowIsGone(theirs, tab), false);
    assert.equal(await W.windowIsGone(undefined, tab), false);
    assert.equal(await W.windowIsGone('gone', tab), true);
    assert.equal(await W.windowIsGone(own, tab), true, 'its lock is ours: the page that had it ended');
    const answers = (query) => ({ ...tab, navigator: { locks: { ...tab.navigator.locks, query } } });
    assert.equal(await W.windowIsGone('gone', answers(async () => { throw new Error('refused'); })), false);
    assert.equal(await W.windowIsGone('gone', answers(async () => ({ held: [] }))), false, 'an answer without our own lock is not believed');
    assert.equal(await W.windowIsGone('gone', answers(() => new Promise(() => {}))), false, 'no answer');
    assert.equal(await W.windowIsGone('gone', { navigator: {} }), false, 'no Web Locks');
});

test('a window lives while its lock is listed; gone and not known are two answers', async () => {
    const o = origin();
    const live = o.page(), tab = o.page();
    W._resetWindowId();
    const theirs = await W.claimWindowId({ win: live });
    W._resetWindowId();
    assert.equal(await W.windowIsLive(theirs, tab), true, 'listed: no lock of our own is needed');
    assert.equal(await W.windowIsLive('gone', tab), null, 'before this page holds its own lock');
    const own = await W.claimWindowId({ win: tab });
    assert.equal(await W.windowIsLive('gone', tab), false);
    assert.equal(await W.windowIsLive(own, tab), false, 'its lock is ours: the page that had it ended');
    assert.equal(await W.windowIsLive(undefined, tab), null, 'a marker that names no window');
    assert.equal(await W.windowIsLive(theirs, { navigator: {} }), null, 'no Web Locks');
    live.close();
    assert.equal(await W.windowIsLive(theirs, tab), false);
    W._resetWindowId();
});

test('a page whose lock request failed holds no lock', async () => {
    W._resetWindowId();
    const win = { sessionStorage: area(), navigator: { locks: { request: () => Promise.reject(new Error('refused')), query: async () => ({ held: [] }) } } };
    assert.ok(await W.claimWindowId({ win }));
    assert.equal(W.lockedWindowId(), null);
    W._resetWindowId();
});
