/**
 * What a click on a dataset does in the dataset browser, apart from the DOM.
 *
 * A row the server has not confirmed since the dialog opened (a listing kept from an earlier visit, a hit in the
 * description index) may name a dataset that is gone, so the click asks first. The ask must never leave the
 * user without a sign that the click arrived:
 *
 *  - `onBusy(path)` is called synchronously, before the first `await` and before any request is made, so the row
 *    shows it even when the network is stalled and the request never leaves the browser;
 *  - the ask is capped (`timeoutMs`): on a timeout or a network error the dataset is opened anyway;
 *  - one choice is pending at a time: a click on the same row is ignored, a click on another row replaces it.
 */

/** Seconds' worth of patience before a check gives up and the dataset opens anyway. */
const CHOOSE_CHECK_MS = 2000;

/**
 * @param {Object} o
 * @param {(paths: string[], options: {signal: AbortSignal}) => Promise<Array>} o.lookup - POST /datasets/lookup
 * @param {(ms: number) => AbortSignal} o.capped - a signal of the dialog's scope that aborts itself after `ms`
 * @param {(signal: AbortSignal) => boolean} o.timedOut - whether that signal aborted by its cap
 * @param {number} [o.timeoutMs]
 * @param {(path: string) => void} o.onBusy - the click arrived (synchronous)
 * @param {(path: string) => void} o.onIdle - the check ended or was replaced
 * @param {(path: string) => void} o.onUnavailable - the server says the dataset is gone
 * @param {(path: string) => any} o.proceed - open it
 * @returns {{choose: (path: string, o: {needsCheck: boolean}) => Promise<string|null>, cancel: () => boolean, pending: () => string|null}}
 */
export function createChooser({ lookup, capped, timedOut, timeoutMs = CHOOSE_CHECK_MS, onBusy, onIdle, onUnavailable, proceed }) {
    let pending = null;           // {path, signal}: the choice being checked

    async function choose(path, { needsCheck }) {
        if (pending && pending.path === path) return null;          // the same row again: nothing more to send
        if (pending) onIdle(pending.path);                           // another row replaces it (its signal is superseded below)
        pending = null;
        if (!needsCheck) return proceed(path);
        const mine = pending = { path, signal: capped(timeoutMs) };
        onBusy(path);                                                // before the first await
        let found = [];
        try { found = await lookup([path], { signal: mine.signal }); } catch { /* timed out, no network, or given up: below */ }
        if (pending !== mine) return null;                           // replaced, cancelled, or the dialog closed
        pending = null;
        onIdle(path);
        if (mine.signal.aborted && !timedOut(mine.signal)) return null;
        if (found && found[0] && found[0].status === 'unavailable') { onUnavailable(path); return null; }
        return proceed(path);
    }

    /** Give up the pending choice (the dialog closes); nothing opens. @returns {boolean} whether one was pending */
    function cancel() {
        if (!pending) return false;
        const { path } = pending;
        pending = null;
        onIdle(path);
        return true;
    }

    return { choose, cancel, pending: () => (pending ? pending.path : null) };
}
