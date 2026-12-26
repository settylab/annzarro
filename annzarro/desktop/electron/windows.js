/**
 * The desktop app's windows. Every window shows the one server; this registry knows each window's
 * state, so no code assumes a single "main window". The decisions about which window a thing goes to
 * are in shell-logic.js; main.js and dataset-open.js do the I/O.
 *
 * An entry: {id, win, webContents, dataset, claim, queue}
 *   dataset  the path or address of the dataset the window's page reported (null: Welcome)
 *   claim    a path an outside open is about to put there (it counts as the window's dataset until the
 *            open ends, so two paths that arrive together do not land in one window)
 *   queue    paths from outside that wait until this window's page can open them (createOpenQueue)
 *   ready    whether the window shows the app's page, loaded (setReady); whenReady() waits for it
 *
 * The target is the window menu commands act on: the focused window, else the last focused one that is
 * still open, else none.
 *
 *   createWindowRegistry({onFlush(entry, paths), onChange()})
 *   add(win) / get(id) / fromSender(event) / target() / all() / size / routing() / setDataset(id, p)
 */
'use strict';

const logic = require('./dataset-open-logic');

/** How long closing a window waits for its page to save its state. */
const LEAVE_TIMEOUT_MS = 1000;

function createWindowRegistry({ onFlush, onChange } = {}) {
    const entries = new Map();
    // ids, most recently focused first
    let order = [];
    let nextId = 1;
    // callers of whenWindow() while no window is open
    const windowWaiters = [];
    const changed = () => { if (onChange) onChange(); };

    function touch(id) {
        order = [id, ...order.filter((i) => i !== id)];
    }

    function add(win) {
        const id = nextId++;
        const entry = {
            id,
            win,
            webContents: win.webContents,
            dataset: null,
            claim: null,
            queue: null,
            ready: false,
            waiters: [],
        };
        entry.queue = logic.createOpenQueue((paths) => { if (onFlush) onFlush(entry, paths); });
        entries.set(id, entry);
        order.push(id);
        for (const resolve of windowWaiters.splice(0)) resolve(true);
        win.on('focus', () => { if (entries.has(id)) { touch(id); changed(); } });
        win.on('blur', changed);
        win.on('closed', () => remove(id));
        changed();
        return entry;
    }

    function remove(id) {
        if (!entries.delete(id)) return;
        order = order.filter((i) => i !== id);
        changed();
    }

    const get = (id) => entries.get(id) || null;

    /** The entry whose page sent an IPC call (or owns this webContents); null for any other sender. */
    function fromSender(eventOrContents) {
        const wc = eventOrContents && eventOrContents.sender ? eventOrContents.sender : eventOrContents;
        if (!wc) return null;
        for (const entry of entries.values()) {
            if (entry.webContents === wc) return entry;
        }
        return null;
    }

    function target() {
        for (const id of order) {
            const entry = entries.get(id);
            if (entry && !entry.win.isDestroyed() && entry.win.isFocused()) return entry;
        }
        for (const id of order) {
            const entry = entries.get(id);
            if (entry && !entry.win.isDestroyed()) return entry;
        }
        return null;
    }

    const all = () => Array.from(entries.values());

    /** The open windows, the last used first. */
    const ordered = () => order.map((id) => entries.get(id)).filter((e) => e && !e.win.isDestroyed());

    /** What shell-logic.routeOpen needs: [{id, dataset}], a claim counting as the dataset. */
    const routing = () => all().map((e) => ({ id: e.id, dataset: e.dataset || e.claim }));

    /** Record the dataset the page of window `id` has open (null: none, back to Welcome). */
    function setDataset(id, p) {
        const entry = entries.get(id);
        if (!entry) return;
        const next = typeof p === 'string' && p ? p : null;
        if (entry.dataset === next) return;
        entry.dataset = next;
        changed();
    }

    /** The window's page is loaded (or is loading again): releases whoever waits in whenReady. */
    function setReady(entry, ready) {
        entry.ready = Boolean(ready);
        if (!entry.ready) return;
        const waiting = entry.waiters;
        entry.waiters = [];
        for (const resolve of waiting) resolve(true);
    }

    /** Resolves true when the window's page is loaded, false after `ms` (or if the window closes first). */
    function whenReady(entry, ms = 30000) { // contract-value-ok: how long a window may take to be ready, not limits.levelRenewS
        if (entry.ready) return Promise.resolve(true);
        return new Promise((resolve) => {
            const timer = setTimeout(() => {
                entry.waiters = entry.waiters.filter((r) => r !== done);
                resolve(false);
            }, ms);
            const done = (v) => { clearTimeout(timer); resolve(v); };
            entry.waiters.push(done);
            entry.win.once('closed', () => done(false));
        });
    }

    /** Resolves as soon as a window is open (at once when one is): the update prompt waits for one on macOS. */
    function whenWindow() {
        if (entries.size) return Promise.resolve(true);
        return new Promise((resolve) => windowWaiters.push(resolve));
    }

    return {
        whenWindow, add, remove, get, fromSender, target, all, ordered, routing, setDataset, setReady, whenReady,
        touch,
        get size() { return entries.size; },
    };
}

/**
 * Closing a window: ask its page to save (`window.annzarro.leave()`, which runs the final autosave and
 * the pending address write) and wait at most `ms`. A page without it (loading or error page, an older
 * page) answers at once. Never rejects. Resolves to what the page answered, or null.
 */
async function leavePage(win, ms = LEAVE_TIMEOUT_MS) {
    if (!win || win.isDestroyed() || !win.webContents || win.webContents.isDestroyed()) return null;
    let timer = null;
    const cap = new Promise((resolve) => { timer = setTimeout(() => resolve(null), ms); });
    const ask = win.webContents.executeJavaScript(`(async () => {
        try {
            if (window.annzarro && typeof window.annzarro.leave === 'function') return await window.annzarro.leave();
        } catch (err) { /* the window closes anyway */ }
        return null;
    })()`, true).catch(() => null);
    try {
        return await Promise.race([ask, cap]);
    } finally {
        clearTimeout(timer);
    }
}

module.exports = { createWindowRegistry, leavePage, LEAVE_TIMEOUT_MS };
