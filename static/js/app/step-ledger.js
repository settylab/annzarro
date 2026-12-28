/**
 * What the page knows of the steps around the entry on screen: how many Undo and Redo steps reach, and what each would do.
 * The label of a step lives in the browser's own entry (`history.state.azDid`, and the Navigation API's state of the same
 * entry, which can be read for an entry ahead too); this ledger is the fallback of a page without the Navigation API, and
 * lasts as long as the page does.
 */
import { reach } from '../utils/view-steps.js';
import { redoSteps, forgetWall } from './preview-entry.js';

export function createStepLedger() {
    let top = 0;                    // the highest azIdx this page has seen
    const did = new Map();          // azIdx -> the label of the step that made it
    const nav = () => (window.navigation && typeof window.navigation.entries === 'function' ? window.navigation : null);
    const navIndex = () => (nav() ? nav().currentEntry.index : null);
    let navAt = navIndex();         // the browser's own index of the entry on screen, as of the last step or write
    /** A label as the Navigation API's state of the entry on screen (history.pushState and replaceState leave it empty). */
    function stamp(label) {
        try { if (nav()) nav().updateCurrentEntry({ state: { azDid: label === undefined ? null : label } }); } catch { /* not a state to keep */ }
    }
    /** How far the browser goes for `n` steps of the user's from `idx`. */
    const over = (idx, n) => (n > 0 ? redoSteps(idx, n).by : n);
    return {
        stamp,
        over,
        /** An entry was pushed (idx) or rewritten, with its label: the entries ahead of a push are gone. */
        pushed(idx, label) { forgetWall(idx); navAt = navIndex(); top = idx; for (const k of [...did.keys()]) if (k > idx) did.delete(k); did.set(idx, label); },
        replaced(idx, label) { did.set(idx, label); },
        /** A step landed on idx. */
        landed(idx) { top = Math.max(top, idx); },
        /** The page starts, or comes back from the cache: the ledger knows nothing ahead. */
        reset(idx) { top = idx; did.clear(); navAt = navIndex(); },
        /**
         * Whether the step that just landed on idx (from `from`) went back: by the browser's own entries where it has them (azIdx starts again
         * at 0 on a pasted link, so it cannot tell across two chains), else by azIdx.
         */
        wentBack(idx, from) {
            const now = navIndex();
            if (now === null) return idx < from;
            const was = navAt;
            navAt = now;
            return now < was;
        },
        /**
         * @param {number} idx - the azIdx of the entry on screen
         * @param {boolean} [pending] - a change not written yet: one more Undo step, with no name yet
         * @returns {{undo: {n: number, label: ?string}, redo: {n: number, label: ?string}}}
         */
        status(idx, pending = false) {
            const api = nav();
            const entries = api ? api.entries().map(e => ({ sameDocument: e.sameDocument, url: e.url })) : null;
            const at = api ? api.currentEntry.index : idx;
            const steps = reach({ entries, at, idx, top });
            const next = over(idx, 1);
            steps.redo = redoSteps(idx, steps.redo, idx + steps.redo).steps;      // no Redo into a preview that was discarded: the step would be taken back at once
            const state = history.state || {};
            let ahead = null;
            try { ahead = api ? ((api.entries()[at + next] && api.entries()[at + next].getState()) || {}).azDid : did.get(idx + next); } catch { /* unreadable */ }
            return {
                undo: { n: steps.undo + (pending ? 1 : 0), label: steps.undo > 0 && !pending ? state.azDid || null : null },
                redo: { n: steps.redo, label: steps.redo > 0 ? ahead || null : null }
            };
        }
    };
}

let wayBack = null;
/** The position the page is on its own way back to, from a step or an opening that failed; null where it is on none. */
export const wayBackTo = () => wayBack;

/**
 * A step whose dataset does not open is taken back by as many entries as were stepped, so both ways stay: the screen
 * still shows the entry it came from, and nothing is applied on the way back.
 */
export function createStepReturn({ at = () => (history.state && history.state.azIdx) || 0, go = (n) => history.go(n) } = {}) {
    let shownIndex = 0;      // the entry whose view is on screen
    let returning = null;    // that entry, while the browser is on its way back to it
    return {
        /** The screen shows the view of the entry the browser is on. */
        shown() { shownIndex = at(); },
        /** Go back to it (or by `n` entries); `gaveUp` runs if the browser never arrives. False when it is there already. */
        back(gaveUp, n = shownIndex - at()) {
            if (!n) return false;
            returning = wayBack = at() + n;
            setTimeout(() => { if (returning !== null) { returning = wayBack = null; gaveUp(); } }, 2000);
            go(n);
            return true;
        },
        /** Whether the step that landed on `index` is that way back. */
        arrived(index) {
            if (returning !== index) return false;
            returning = wayBack = null;
            return true;
        }
    };
}
