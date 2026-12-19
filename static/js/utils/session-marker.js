/**
 * Browser-storage helpers of the last sessions and the restore marker (session-manager.js). A leaf: no imports of the page.
 */
import { Config } from '../config.js';
import { convenienceStorage } from './convenience-storage.js';
import { HISTORY_KEY } from './last-sessions.js';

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
 * A page that goes while it is quiet (nothing drawing or restoring, no draw out of memory) did finish: its restore marker goes
 * with it, so a reload inside the settle window reopens the view. One that goes mid-draw keeps it, which is what a reload after
 * a frozen draw reads (last-sessions.js deadMarker). `quiet` also holds where the reload opens another view than the one being drawn, one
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
