/**
 * What was open before the loads that have not finished. A load that fails goes back to it: the dataset named last may be one whose load
 * was ended, which never was open.
 */
import { abortError } from './load-scope.js';

const waiting = new Set();

/** Waits until the page has the cells again that it had before an opening that did not come; what aborts `signal` (a newer load, Cancel) ends the wait. */
export const cellsBack = (signal) => new Promise((resolve, reject) => {
    const ended = () => { waiting.delete(resolve); reject(abortError()); };
    waiting.add(resolve);
    if (signal.aborted) ended(); else signal.addEventListener('abort', ended, { once: true });
});

export function createOpenBefore() {
    let state = null, read;
    return {
        /** Told in the step in which cells stand: what is held by the places of before is forgotten. */
        onLetIn: null,
        /**
         * Cells stand. An opening uses nothing kept; a part (`opening` false) only where its dataset's replies were dropped since the cells of
         * before were read. `asked`, `now`: how often they were dropped as this read began, and by now.
         */
        letIn(asked, now, opening) {
            if ((opening || now !== read) && this.onLetIn) this.onLetIn();
            read = asked;
        },
        /** Told when another dataset could not be opened and the page has the one before, and its cells, again. */
        onBack: null,
        /** Told when an opening has ended, however it did, and none is under way. */
        onEnd: null,
        /** The page has them again. */
        back() {
            if (this.onBack) this.onBack();
            for (const resolve of waiting) resolve();
            waiting.clear();
        },
        /** A load begins on the state `now`; returns what a failure goes back to (an earlier load's, when that one was ended). */
        begin(now) {
            if (!state) state = now;
            return state;
        },
        /** Other cells of that dataset came meanwhile (a part): they are what a failure goes back to. */
        keep(shown) { if (state) Object.assign(state, shown); },
        /** A load is done, or its failure has been put right: the next one begins anew. */
        end() { state = null; },
        /** Is a load under way? Also after one that was ended with none after it: the dataset named then never was open. */
        loading: () => state !== null
    };
}
