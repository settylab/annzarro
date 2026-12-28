/** Lock (contract 3b): the server ends this page's token, then the page forgets it and shows the locked state whatever the answer was. */
const KEY_GONE = 'The key this page held is no longer kept in this browser; it ends when AnnZarro stops.';
const NOT_ANSWERED = `AnnZarro did not answer. ${KEY_GONE}`;
const NOT_LOCKED = `AnnZarro could not end this page's access. ${KEY_GONE}`;
const LOCK_WAIT_MS = 10000;      // contract-value-ok: chosen, in the page alone: a server that is only slow has answered by then; the page does not stay open for one that never does

/**
 * The server is asked before anything else is done, and nothing of the page is waited for: a step back from a preview may take long.
 * @param {{api: Object, ownerStore: Object|null, visit: () => *, begun: () => void, locked: (note: string|null) => void, late: (note: string) => void, done: () => void}} env -
 *   visit: what the page is unlocked as; begun: the server is asked; locked: the page is locked now, with what is to be said of it; late: what `note` said is not so,
 *   the answer came after all; done: whatever became of it
 */
export function createLock({ api, ownerStore, visit, begun, locked, late, done }) {
    let out = null;              // a Lock that has no answer yet

    async function lock() {
        const answer = api.lockOwner().then(() => null, (error) => (!error || error.status === undefined ? NOT_ANSWERED : error.code === 'locked' ? null : NOT_LOCKED));
        const key = ownerStore && ownerStore.get(), at = visit();
        begun();
        let timer = null;
        const tooLate = new Promise((over) => { timer = setTimeout(over, LOCK_WAIT_MS, NOT_ANSWERED); });
        const note = await Promise.race([answer, tooLate]);
        clearTimeout(timer);
        if (at !== visit() && ownerStore && ownerStore.get() !== key) return;      // the server said so already by another answer; the page may be unlocked again since
        if (note) answer.then((said) => { if (!said) late(note); });
        if (ownerStore) ownerStore.clear();
        locked(note);
    }

    return {
        press() {
            if (!out) out = lock().finally(() => { out = null; done(); });
            return out;
        },
        /** Lock was pressed and the server has not answered yet. */
        waits: () => !!out,
    };
}
