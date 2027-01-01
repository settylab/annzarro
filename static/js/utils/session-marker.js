/**
 * Browser-storage helpers of the last sessions and the restore marker (session-manager.js). A leaf: no imports of the page.
 */
import { Config } from '../config.js';
import { convenienceStorage } from './convenience-storage.js';
import { HISTORY_KEY, RESTORING_KEY, navigationType, sessionDrawnAgain } from './last-sessions.js';

/** Write the history; when the browser's storage is full, with fewer sessions. */
export function writeHistory(history) {
    const store = convenienceStorage(Config.SERVER_CONFIG);
    if (!store) return;
    let list = history;
    for (;;) {
        try {
            if (list.length) store.setItem(HISTORY_KEY, JSON.stringify(list));
            else store.removeItem(HISTORY_KEY);
            return;
        } catch {
            if (!list.length) return;
            list = list.slice(0, -1);
        }
    }
}

/**
 * The restore marker in the browser's storage: one for all tabs, so a page takes away its own only. While the page holds its window's Web
 * Lock the marker names that window (`wid`), and the lock says whether the page lives (last-sessions.js deadMarker). A page that goes
 * (pagehide) did not crash: it takes the name off a marker it leaves standing and notes that it was `left`, and one back from the back/forward cache, where it may have
 * lost its lock, writes none again. Such a marker is told by its age, as where there are no Web Locks.
 * @param {Window} target
 * @param {string} page - this page's id
 * @param {() => string|null} own - window-slots.js lockedWindowId
 * @returns {{read: () => Object|null, write: (marker: Object) => void, clear: (of?: string) => void}} clear: remove the marker if page `of` wrote it
 */
export function markerStore(target, page, own) {
    let left = false;
    const store = () => convenienceStorage(Config.SERVER_CONFIG);
    const read = () => { try { return JSON.parse(store().getItem(RESTORING_KEY)); } catch { return null; } };
    const write = (marker) => {
        const wid = left ? null : own();
        try { store().setItem(RESTORING_KEY, JSON.stringify({ ...marker, ...(wid ? { wid } : {}) })); } catch { /* private window, quota: no marker */ }
    };
    const clear = (of = page) => {
        if ((read() || {}).page !== of) return;
        try { store().removeItem(RESTORING_KEY); } catch { /* storage blocked */ }
    };
    target.addEventListener('pagehide', () => {
        left = true;
        const { wid, ...marker } = read() || {};
        if (marker.page === page) write({ ...marker, left: true });
    });
    return { read, write, clear };
}

/** Whether another view's dataset is being read (app/view-arrival.js holds the page meanwhile): what is on screen is the view left. */
export function viewOnItsWay(doc = globalThis.document) {
    return !!doc?.getElementById('tile-container')?.inert;
}

const LINK_KEY = 'annzarro_opens_link';

/** This page reloads its tab for a link (app/link-navigation.js): the next page draws another view than this one's. */
export function noteReloadForLink(target = window) {
    try { target.sessionStorage.setItem(LINK_KEY, '1'); } catch { /* storage blocked */ }
}

/**
 * The page of this tab that a reload follows, or null: from the tab's history entry. A browser may reload with the entry as it was before the
 * page's last write (seen in Chromium and WebKit): then the page that saved the tab's autosave (`own`), except after noteReloadForLink.
 */
export function pageBefore(own, page, target = window) {
    let link = null;
    try { link = target.sessionStorage.getItem(LINK_KEY); target.sessionStorage.removeItem(LINK_KEY); } catch { /* storage blocked */ }
    return target.history.state?.azPage || (link ? null : sessionDrawnAgain(own, page, navigationType(target.performance))) || null;
}

const DRAWING_KEY = 'annzarro_drawing';

/**
 * The tab's own note of the page that draws in it (sessionStorage): a copy of that page's restore marker, with its window's id, while the
 * marker stands. The page takes it away when it goes (pagehide) and then writes none again; it never takes away another page's, which it may
 * not have read yet. So a page that reloads its tab and finds a note follows one that ended without going: the tab crashed, and its history
 * entry has lost its state. Or the note is a copy, in a window opened from a page that still draws. The window's Web Lock tells them apart:
 * a note is written only by a page that holds its window's lock, and believed only when that lock is surely free. So without Web Locks
 * (a plain http address) there is no note, and a crash is told by the marker's age.
 * @param {Window} target
 * @param {string} page - this page's id
 * @param {{own: () => string|null, isGone: (wid: string) => Promise<boolean>}} locks - window-slots.js lockedWindowId, windowIsGone
 * @returns {{write: (marker: Object|null) => void, take: () => Promise<Object|null>}} take: at start, the marker of the page that crashed here, or null
 */
export function drawingNote(target, page, { own, isGone }) {
    let left = false;          // this page has gone (it may be back from the back/forward cache, where it may have lost its lock)
    const read = () => {
        try { return JSON.parse(target.sessionStorage.getItem(DRAWING_KEY)); } catch { return null; }
    };
    const remove = () => { try { target.sessionStorage.removeItem(DRAWING_KEY); } catch { /* storage blocked */ } };
    const write = (marker) => {
        const wid = own();
        if (marker && wid && !left) {
            try { target.sessionStorage.setItem(DRAWING_KEY, JSON.stringify({ ...marker, wid })); } catch { /* storage blocked or full */ }
        } else if ((read() || {}).page === page) remove();
    };
    target.addEventListener('pagehide', () => { left = true; write(null); });
    return {
        write,
        take: async () => {
            const note = read();
            const crashed = !!(note && note.page) && navigationType(target.performance) === 'reload' && await isGone(note.wid);
            remove();
            return crashed ? note : null;
        }
    };
}

/**
 * A page that goes while it is quiet (no heavy draw, none out of memory) was not frozen by what it draws: its restore marker goes
 * with it, so a reload reopens the view, also one still being read or drawn. One that goes in a heavy draw keeps it, which is what a
 * reload after a frozen draw reads (last-sessions.js deadMarker). `quiet` also holds where the reload opens another view than the one being drawn, one
 * the tab has shown (session-manager.js). A tab that crashes sends no pagehide, so its marker stands whatever `quiet` would say.
 * A page put in the back/forward cache is sent pagehide too, and goes on where it was when it returns: `back` gets the marker that `drop` took.
 * @param {Window} target
 * @param {{quiet: () => boolean, drop: () => Object|null, back: (marker: Object) => void}} page - quiet: the page holds a marker that a reload need not heed; drop: remove it and return it; back: the page returned
 */
export function dropMarkerWhenQuiet(target, { quiet, drop, back }) {
    let taken = null;
    target.addEventListener('pagehide', () => { taken = quiet() ? drop() : null; });
    target.addEventListener('pageshow', (event) => { if (event.persisted && taken) back(taken); });
}
