/**
 * One autosave slot per window (design-desktop-shell.md, A2).
 *
 * Two tabs used to share one autosave key and took turns: each save pushed the
 * other's session into the history, a fourth page lost one, and a reload
 * restored whichever page had written last. Now each window writes only its
 * own slot, `<autosave key>:<WID>`.
 *
 * - WID: a random id kept in sessionStorage, so a reload keeps it and a new tab
 *   or window gets a new one. PAGE_ID (new per load) stays what the restore and
 *   crash markers use.
 * - Liveness: each page holds a Web Lock `annzarro-window:<WID>` for its life,
 *   so a slot whose lock is free belongs to a closed window. A duplicated tab
 *   copies sessionStorage, finds the lock held and takes a new WID. Where Web
 *   Locks are missing (plain http on a network name) a slot is live while its
 *   `annzarro_beat:<WID>` is under BEAT_LIVE_MS old.
 * - Sweep: dead slots, and the single key an earlier version wrote, move into
 *   the last-session history (pushHistory, same caps) and are removed.
 *
 * The pure parts come first (Node tests: window-slots.test.mjs); the page's
 * storage and locks follow.
 */
import { pushHistory, sessionKey } from './last-sessions.js';

// export-unused-ok: the Node test (window-slots.test.mjs)
export const WID_KEY = 'annzarro_window';
// export-unused-ok: the Node test (window-slots.test.mjs)
export const LOCK_PREFIX = 'annzarro-window:';
export const BEAT_PREFIX = 'annzarro_beat:';
/** A slot of a page without Web Locks is live while its beat is younger than this. */
const BEAT_LIVE_MS = 90000;
const BEAT_EVERY_MS = 30000;

// export-unused-ok: the Node test (window-slots.test.mjs)
export const slotKey = (base, wid) => `${base}:${wid}`;
// export-unused-ok: the Node test (window-slots.test.mjs)
export const beatKey = (wid) => `${BEAT_PREFIX}${wid}`;

/** The window id of a slot key, or null if `key` is not one. */
export function widOfSlot(base, key) {
    const prefix = `${base}:`;
    return typeof key === 'string' && key.startsWith(prefix) && key.length > prefix.length ? key.slice(prefix.length) : null;
}

/**
 * The id this window uses: the stored one unless another page holds its lock
 * (a duplicated tab), else a new one.
 * @param {{stored: string|null, locked: boolean, make: Function}} p
 */
// export-unused-ok: the Node test (window-slots.test.mjs)
export function chooseWid({ stored, locked, make }) {
    return stored && !locked ? stored : make();
}

/**
 * Whether the slot of window `wid` is live.
 * @param {string} wid
 * @param {{ownWid: string, held: Set<string>|null, beats?: Object, now?: number}} where
 *   held: the window ids whose lock is held (null where Web Locks are missing); beats: wid -> ms
 */
// export-unused-ok: the Node test (window-slots.test.mjs)
export function slotIsLive(wid, { ownWid, held, beats = {}, now = Date.now() }) {
    if (wid === ownWid) return true;
    if (held) return held.has(wid);
    const beat = Number(beats[wid]);
    return Number.isFinite(beat) && now - beat < BEAT_LIVE_MS;
}

/**
 * The slots to sweep: the keys of `keys` that are slots of dead windows.
 * @returns {Array<{key: string, wid: string}>}
 */
// export-unused-ok: the Node test (window-slots.test.mjs)
export function deadSlots(keys, base, where) {
    const out = [];
    for (const key of keys) {
        const wid = widOfSlot(base, key);
        if (wid && !slotIsLive(wid, where)) out.push({ key, wid });
    }
    return out;
}

/**
 * The history after `sessions` (each the parsed document of a swept slot)
 * are kept: oldest first, so the newest ends up first, one per page and view.
 */
function historyAfterSweep(history, sessions) {
    const byAge = [...sessions].filter(s => s && typeof s === 'object')
        .sort((a, b) => (Date.parse(a.timestamp) || 0) - (Date.parse(b.timestamp) || 0));
    return byAge.reduce((h, s) => pushHistory(h, s), history);
}

// -- the page's storage and locks -----------------------------------------------

function randomId() {
    try {
        if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') return globalThis.crypto.randomUUID();
    } catch { /* not a secure context */ }
    return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

let _wid = null;
let _beatTimer = null;

/**
 * This window's id: the one in sessionStorage, else a new one kept in memory. Nothing is
 * written until the window has something to keep (rememberWindowId): "Close all" with
 * "clear storage" promises a first visit that leaves nothing behind.
 */
export function windowId(win = globalThis) {
    if (_wid) return _wid;
    try {
        _wid = win.sessionStorage.getItem(WID_KEY);
    } catch { /* blocked */ }
    if (!_wid) _wid = randomId();
    return _wid;
}

/** Keep this window's id in sessionStorage, so a reload of the tab finds its slot again. */
export function rememberWindowId(win = globalThis) {
    try { win.sessionStorage.setItem(WID_KEY, windowId(win)); } catch { /* blocked */ }
}

const locksOf = (win) => (win && win.navigator && win.navigator.locks && typeof win.navigator.locks.request === 'function' ? win.navigator.locks : null);

// the window id whose lock this page was really given (a request that failed counts as claimed, but gives none)
let _lockedWid = null;

/** The id of this page's window while the page holds its lock, else null: before the lock is given, after a failed request, without Web Locks. */
export const lockedWindowId = () => _lockedWid;

/** Take the lock `annzarro-window:<wid>` for the page's life. Resolves false if another page holds it. */
function holdLock(locks, wid) {
    return new Promise((resolve) => {
        try {
            locks.request(`${LOCK_PREFIX}${wid}`, { ifAvailable: true }, (lock) => {
                if (!lock) { resolve(false); return undefined; }
                _lockedWid = wid;
                resolve(true);
                return new Promise(() => {});     // held until the page ends
            }).catch(() => { if (_lockedWid === wid) _lockedWid = null; resolve(true); });
        } catch {
            resolve(true);
        }
    });
}

/**
 * Settle this window's id and hold its lock (or start its beat where there are no
 * Web Locks). Call once at start, before anything reads the slot.
 * @param {Object} [opts]
 * @param {Object} [opts.win]
 * @param {Object|null} [opts.store] - where the beat goes without Web Locks
 * @returns {Promise<string>} the id
 */
// export-unused-ok: the Node test (window-slots.test.mjs)
export async function claimWindowId({ win = globalThis, store = null } = {}) {
    let wid = windowId(win);
    const locks = locksOf(win);
    if (locks) {
        const got = await holdLock(locks, wid);
        if (!got) {
            wid = chooseWid({ stored: wid, locked: true, make: randomId });
            _wid = wid;
            await holdLock(locks, wid);
        }
    } else if (store) {
        startBeat(store, wid);
    }
    return wid;
}

function startBeat(store, wid) {
    const beat = () => { try { store.setItem(beatKey(wid), String(Date.now())); } catch { /* storage full or blocked */ } };
    beat();
    if (!_beatTimer) {
        _beatTimer = setInterval(beat, BEAT_EVERY_MS);
        if (_beatTimer && typeof _beatTimer.unref === 'function') _beatTimer.unref();
    }
}

/** How long the browser may take to say which locks are held (chosen; it answers within milliseconds). */
const LOCK_ANSWER_MS = 1000;

/** The window ids whose locks are held, or null where Web Locks are missing, cannot be asked or do not answer. */
async function heldWindowIds(win = globalThis) {
    const locks = locksOf(win);
    if (!locks || typeof locks.query !== 'function') return null;
    let timer = null;
    try {
        const state = await Promise.race([locks.query(), new Promise((_, late) => { timer = setTimeout(late, LOCK_ANSWER_MS, new Error('no answer')); })]);
        const held = new Set();
        for (const l of state.held || []) {
            if (l && typeof l.name === 'string' && l.name.startsWith(LOCK_PREFIX)) held.add(l.name.slice(LOCK_PREFIX.length));
        }
        return held;
    } catch {
        return null;
    } finally {
        clearTimeout(timer);
    }
}

/**
 * Whether the page that took the lock of window `wid` still lives. True: the browser lists its lock, however long the page has slept.
 * False: this page holds that lock now (one page can), or the browser lists this page's lock and not that one. Null, not known: no Web
 * Locks, no lock of our own, no or a wrong answer.
 * @returns {Promise<boolean|null>}
 */
export async function windowIsLive(wid, win = globalThis) {
    if (!wid) return null;
    if (wid === _lockedWid) return false;
    const held = await heldWindowIds(win);
    if (held && held.has(wid)) return true;
    return held && _lockedWid && held.has(_lockedWid) ? false : null;
}

/** Whether the page that held the lock of window `wid` is surely gone; where that is not known it may be live, and the answer is no. */
export const windowIsGone = async (wid, win = globalThis) => (await windowIsLive(wid, win)) === false;

function allKeys(store) {
    const keys = [];
    try {
        for (let i = 0; i < store.length; i++) keys.push(store.key(i));
    } catch { /* blocked */ }
    return keys;
}

/** Every slot key in `store` (including this window's). */
function slotKeys(store, base) {
    return allKeys(store).filter(k => widOfSlot(base, k));
}

/**
 * Move the slots of closed windows, and the key an earlier version wrote, into the
 * history. Run at page start and when the welcome screen or Load panel set opens.
 * @param {Object} p
 * @param {Object} p.store - the convenience storage
 * @param {string} p.base - the autosave key
 * @param {Function} p.readHistory
 * @param {Function} p.writeHistory
 * @param {Object} [p.win]
 * @returns {Promise<number>} slots moved
 */
// export-unused-ok: the Node test (window-slots.test.mjs)
export async function sweepSlots({ store, base, readHistory, writeHistory, win = globalThis }) {
    if (!store) return 0;
    const held = await heldWindowIds(win);
    const beats = {};
    // Web Locks exist but could not be asked: nothing can be called dead
    const unknown = !held && !!locksOf(win);
    if (!held && !unknown) {
        for (const k of allKeys(store)) {
            if (k.startsWith(BEAT_PREFIX)) beats[k.slice(BEAT_PREFIX.length)] = store.getItem(k);
        }
    }
    const dead = unknown ? [] : deadSlots(slotKeys(store, base), base, { ownWid: windowId(win), held, beats });
    const sessions = [];
    const remove = [];
    for (const { key, wid } of dead) {
        try {
            const doc = JSON.parse(store.getItem(key));
            if (doc && typeof doc === 'object') sessions.push(doc);
        } catch { /* unreadable: dropped */ }
        remove.push(key, beatKey(wid));
    }
    // the single key of earlier versions, once
    try {
        const legacy = store.getItem(base);
        if (legacy !== null) {
            try {
                const doc = JSON.parse(legacy);
                if (doc && typeof doc === 'object') sessions.push(doc);
            } catch { /* unreadable: dropped */ }
            remove.push(base);
        }
    } catch { /* blocked */ }
    if (sessions.length) writeHistory(historyAfterSweep(readHistory(), sessions));
    for (const key of remove) {
        try { store.removeItem(key); } catch { /* blocked */ }
    }
    return dead.length + (remove.includes(base) ? 1 : 0);
}

/** Remove every slot, beat and the legacy key (Close all with "forget everything"). */
// export-unused-ok: the Node test (window-slots.test.mjs)
export function removeAllSlots(store, base) {
    if (!store) return;
    for (const k of allKeys(store)) {
        if (k === base || widOfSlot(base, k) || k.startsWith(BEAT_PREFIX)) {
            try { store.removeItem(k); } catch { /* blocked */ }
        }
    }
}

/** For tests: forget the id read so far. */
// export-unused-ok: the Node test (window-slots.test.mjs)
export function _resetWindowId() {
    _wid = null;
    _lockedWid = null;
    if (_beatTimer) { clearInterval(_beatTimer); _beatTimer = null; }
}

/**
 * This window's autosave slot as the session manager uses it: its key, the sweep of closed windows, and the
 * last session a starting page restores by itself (adopted) until the window saves its own.
 * @param {Object} io
 * @param {function(): string} io.base - the autosave key
 * @param {function(): Object|null} io.store - the convenience storage
 * @param {function(): Array} io.readHistory
 * @param {function(Array): void} io.writeHistory
 * @param {function(): boolean} io.enabled
 */
export function createAutosaveSlot({ base, store, readHistory, writeHistory, enabled }) {
    let adopted = null;          // {key, session}
    const sweep = async () => (enabled() ? sweepSlots({ store: store(), base: base(), readHistory, writeHistory }) : 0);
    return {
        key: () => slotKey(base(), windowId()),
        /** The key to write the slot under from outside (it also keeps the id for a reload; tests). */
        ownKey: () => { rememberWindowId(); return slotKey(base(), windowId()); },
        sweep,
        /** At start: this window's id and lock, then the slots of windows that closed. */
        start: async () => { try { await claimWindowId({ store: store() }); await sweep(); } catch (e) { console.warn('Sweeping the autosave slots failed:', e); } },
        removeAll: () => removeAllSlots(store(), base()),
        /**
         * The last session this window restores by itself, none of its own being kept: the slot swept while its tab
         * was discarded or reloading (`history`, the finished ones), else with `always` the newest finished one.
         */
        adopt: ({ history, always, newest }) => {
            const mine = history.find(e => e && e.wid === windowId());
            const pick = mine ? { key: sessionKey(mine), session: mine } : always && newest ? { key: newest.key, session: newest.session } : null;
            adopted = pick;
            return pick ? pick.session : null;
        },
        adoptedSession: () => (adopted ? adopted.session : null),
        /** This window has saved its own: what it adopted leaves the history. */
        saved: (dropFromHistory) => { if (adopted) { dropFromHistory(adopted.key); adopted = null; } }
    };
}
