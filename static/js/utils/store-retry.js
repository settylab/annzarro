/**
 * Asking again while a layer is being written to (A5 P0). A z-score mean of a cell group is refused with `store_changing`
 * while the layer's chunks are being written, and the sentence the page shows promises the plot is drawn when writing has
 * stopped. This is what keeps the promise: one retry after `retry_after_s` (5 s when the server gives none), for at most
 * `limit` answers in a row (about a minute); after the last the notice offers Retry, which starts a new series.
 *
 * One series per record (utils/group-stat-source.js). It is told every snapshot of the record (`observe`); a failure that
 * is not `store_changing`, a ready answer or any other end clears it, a state on its way (computing, queued) keeps the
 * count. The timers are a parameter so a Node test drives them without real time.
 */

/** The states a request is in while it is being answered: the count is kept through them. */
const IN_FLIGHT = new Set(['estimating', 'queued', 'computing', 'updating', 'awaiting', 'changing']);

/** Every series made and not released: a Refresh clears them all (`clearAllStoreRetries`). */
const LIVE = new Set();

/** The header Refresh read the disk again and the statistics were dropped: no series keeps a count or a timer of the old answers. */
export function clearAllStoreRetries() {
    for (const series of [...LIVE]) series.clear();
}

const defaultTimers = () => ({ set: (fn, ms) => globalThis.setTimeout(fn, ms), clear: (id) => globalThis.clearTimeout(id) });

/**
 * @param {Object} opts
 * @param {() => void} opts.retry - asks again
 * @param {() => boolean} opts.visible - whether the panel is shown (a hidden panel asks nothing)
 * @param {{set: (fn: Function, ms: number) => *, clear: (id: *) => void}} [opts.timers]
 * @param {number} [opts.limit] - answers in a row after which it stops
 * @param {number} [opts.defaultDelayS]
 */
export function createStoreRetry({ retry, visible, timers = defaultTimers(), limit = 12, defaultDelayS = 5 }) {
    let count = 0;
    let timer = null;
    let counted = false;          // the failure on screen has been counted
    let waitVisible = false;      // the timer ran while the panel was hidden
    let done = false;

    const stop = () => {
        if (timer !== null) timers.clear(timer);
        timer = null;
        waitVisible = false;
    };

    function fire() {
        timer = null;
        if (!visible()) { waitVisible = true; return; }
        waitVisible = false;
        counted = false;
        retry();
    }

    const series = {
        /** Hear a snapshot of the record. */
        observe(snap) {
            const changing = !!snap && snap.state === 'failed' && snap.reason === 'store_changing';
            if (changing) {
                if (counted) {
                    if (waitVisible && visible()) fire();
                    return;
                }
                counted = true;
                count++;
                if (count >= limit) { done = true; stop(); return; }
                stop();
                const seconds = Number(snap.retryAfterS) > 0 ? Number(snap.retryAfterS) : defaultDelayS;
                timer = timers.set(fire, seconds * 1000);
                return;
            }
            counted = false;
            if (snap && IN_FLIGHT.has(snap.state)) return;
            stop();
            count = 0;
            done = false;
        },
        /** Whether the series has ended without an answer: the notice offers Retry. */
        exhausted: () => done,
        /** The user's Retry: a new series. */
        restart() { stop(); count = 0; done = false; counted = false; },
        /** The record is released or its setting changed. */
        clear() { stop(); count = 0; done = false; counted = false; },
        /** The record is gone for good: it is no longer cleared by a Refresh. */
        release() { series.clear(); LIVE.delete(series); }
    };
    LIVE.add(series);
    return series;
}
