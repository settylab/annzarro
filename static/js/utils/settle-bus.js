/**
 * The page's "something that decides whether a figure is final has changed" signal.
 *
 * A headless export waits for the page to be quiet (app/headless.js, utils/headless-ready.js). It does not poll and does not
 * sleep: the places where the answer can change call `notifySettle()`, and the waiter looks again. They are the end of a load
 * (utils/load-scope.js), the end of an automatic size or opacity pass (utils/view-point-style.js, panels/plot-utilities/plot-make.js)
 * and the end of a dataset load (main.js). With no listener, a notify costs one empty loop.
 *
 * It also holds the one list of WORK UNDER WAY that will change a figure (`workUnderWay`), besides the loads utils/load-scope.js
 * counts: an answer a panel still waits for while it keeps its old drawing, a redraw that is due, a draw that runs. What starts such
 * work says so here, once: with `beginWork` for one piece, or with `reportWork` for a module that knows its own state
 * (utils/derived-sources.js, for every plot, table column and grouping that reads another panel). Work that was refused, failed or
 * given up is over.
 *
 * This module is a leaf: it imports nothing.
 */

const _listeners = new Set();

/**
 * Call `fn` at every notify.
 * @param {() => void} fn
 * @returns {() => void} stops it
 */
export function onSettleChange(fn) {
    _listeners.add(fn);
    return () => { _listeners.delete(fn); };
}

const _work = new Set();
const _reporters = new Set();
const _askers = new Set();

/**
 * Work that will change a figure has begun.
 * @param {string} why - what it is, in words: an export that gives up says it
 * @param {?HTMLElement} [host] - the plot it will change, when it is one
 * @returns {() => void} call it when the work has ended, in whatever way; a second call does nothing
 */
export function beginWork(why, host = null) {
    const entry = { why, host };
    _work.add(entry);
    return () => { if (_work.delete(entry)) notifySettle(); };
}

/** Whether a redraw of this plot is due or runs. @param {HTMLElement} host */
export const isDrawing = (host) => [..._work].some((w) => w.host === host);

/** Run `fn` as work under way, until what it returns has ended. @param {string} why @param {() => *} fn @param {?HTMLElement} [host] @returns {Promise<*>} */
export async function duringWork(why, fn, host = null) {
    const end = beginWork(why, host);
    try { return await fn(); } finally { end(); }
}

/**
 * A module that knows from its own state what is under way.
 * @param {(host: ?HTMLElement) => string[]} fn - the work it has now, in words, with what concerns `host` alone; it calls `notifySettle()` when that changes
 * @returns {() => void} stops it
 */
export function reportWork(fn) {
    _reporters.add(fn);
    return () => { _reporters.delete(fn); };
}

/**
 * A plot that reads a panel by itself, without a handle utils/derived-sources.js knows, and shows an unfinished picture until that panel can be read.
 * It holds back this plot alone, for a table may also wait for a click.
 * @param {(host: HTMLElement) => ?string} titleOf - the title of the panel this plot waits for now, if any
 * @returns {() => void} stops it
 */
export const reportWaiting = (titleOf) => reportWork((host) => {
    const title = host && titleOf(host);
    return title ? [`new values of ${title}`] : [];
});

/** The work under way now, each kind once, in words; empty when every figure shows the page's present state. @param {?HTMLElement} [host] - with what holds back this plot alone @returns {string[]} */
export function workUnderWay(host = null) {
    const all = new Set([..._work].map((w) => w.why));
    for (const fn of _reporters) for (const why of fn(host)) all.add(why);
    return [...all];
}

/** A module whose computations ask first (above ask_first_s): `fn` gives the snapshots ({estimate, detail}) of those someone reads now. */
export function reportQuestions(fn) {
    _askers.add(fn);
    return () => { _askers.delete(fn); };
}

/** The computations that ask first now: no work brings them on, a headless export ends on them (app/headless.js). */
export const openQuestions = () => [..._askers].flatMap((fn) => fn());

/** Something that decides whether the figures are final may have changed: tell the listeners. */
export function notifySettle() {
    for (const fn of [..._listeners]) {
        try { fn(); } catch (error) { console.warn('settle listener failed:', error && error.message); }
    }
}
