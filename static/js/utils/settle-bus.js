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
let _unattended = false;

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

/** Run `fn` as work under way, until what it returns has ended. @param {string} why @param {() => *} fn @param {?HTMLElement} [host] @returns {Promise<*>} */
export async function duringWork(why, fn, host = null) {
    const end = beginWork(why, host);
    try { return await fn(); } finally { end(); }
}

/**
 * A module that knows from its own state what is under way.
 * @param {() => string[]} fn - the work it has now, in words; it calls `notifySettle()` when that changes
 * @returns {() => void} stops it
 */
export function reportWork(fn) {
    _reporters.add(fn);
    return () => { _reporters.delete(fn); };
}

/** The work under way now, each kind once, in words; empty when every figure shows the page's present state. @returns {string[]} */
export function workUnderWay() {
    const all = new Set([..._work].map((w) => w.why));
    for (const fn of _reporters) for (const why of fn()) all.add(why);
    return [...all];
}

/** Whether this plot is about to be drawn again, or is being drawn: its values have come and are not in it yet. @param {HTMLElement} host */
export const workOn = (host) => [..._work].some((w) => w.host === host);

const _books = new Set();

/**
 * A module of derived values lets utils/present-state.js see who reads what, and which changes are not applied. Unlike `reportWork`
 * this includes a change that waits for a person.
 * @param {{handles: () => Iterable<Object>, heldOf: (id: string) => (Object|null), checking: (id: string) => boolean, update: (id: string) => *}} book
 *   a handle has `id`, `kind`, `role`, `panelId`, and as last read `state` and `onItsWay`; the module calls `notifySettle()` at a change
 */
export function reportSources(book) { _books.add(book); }
export const sourceBooks = () => [..._books];

/** Nobody is at the page (a headless export): what would wait for a press of Update is done at once. */
export function setUnattended(on) { _unattended = !!on; }
export const isUnattended = () => _unattended;

/** Something that decides whether the figures are final may have changed: tell the listeners. */
export function notifySettle() {
    for (const fn of [..._listeners]) {
        try { fn(); } catch (error) { console.warn('settle listener failed:', error && error.message); }
    }
}
