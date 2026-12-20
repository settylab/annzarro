/**
 * What was open before the loads that have not finished. A load that fails goes back to it: the dataset named last may be one whose load
 * was ended, which never was open.
 */
export function createOpenBefore() {
    let state = null;
    return {
        /** A load begins on the state `now`; returns what a failure goes back to (an earlier load's, when that one was ended). */
        begin(now) {
            if (!state) state = now;
            return state;
        },
        /** A load is done, or its failure has been put right: the next one begins anew. */
        end() { state = null; }
    };
}
