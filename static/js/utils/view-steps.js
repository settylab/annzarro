/**
 * How far the view history reaches from where it stands: how many Undo and Redo steps stay inside the app. Pure (no DOM, no
 * history), so Node tests cover it; app/step-ledger.js reads the browser and calls it.
 */

/** The history's ceiling in Chromium: the oldest entry falls off past this many. */
const ENTRY_CAP = 50;

/** Whether an address is a view of ours: a dataset named in it (the bare address is the welcome screen, not a view). */
function isViewUrl(url) {
    try { return new URL(url).searchParams.has('dataset_path'); } catch { return false; }
}

/**
 * @param {{entries: ?Array<{sameDocument: boolean, url: string}>, at: number, idx: number, top: number}} s
 *   entries: the Navigation API's entries (null without it); at: the index of the current one; idx: the `azIdx` of the entry on
 *   screen; top: the highest `azIdx` this page has seen (what lies ahead is known only up to it)
 * @returns {{undo: number, redo: number}} the steps each way
 */
export function reach({ entries, at, idx, top }) {
    if (entries) {
        const run = (from, step) => {
            let n = 0;
            for (let i = from + step; i >= 0 && i < entries.length; i += step) {
                if (!entries[i].sameDocument || !isViewUrl(entries[i].url)) break;
                n++;
            }
            return n;
        };
        return { undo: run(at, -1), redo: run(at, 1) };
    }
    return { undo: Math.max(0, Math.min(idx, idx - (top - (ENTRY_CAP - 1)))), redo: Math.max(0, top - idx) };
}
