/**
 * The page's "something that decides whether a figure is final has changed" signal.
 *
 * A headless export waits for the page to be quiet (app/headless.js, utils/headless-ready.js). It does not poll and does not
 * sleep: the places where the answer can change call `notifySettle()`, and the waiter looks again. They are the end of a load
 * (utils/load-scope.js), the end of an automatic size or opacity pass (utils/view-point-style.js, panels/plot-utilities/plot-make.js)
 * and the end of a dataset load (main.js). With no listener, a notify costs one empty loop.
 *
 * This module is a leaf: it imports nothing.
 */

const _listeners = new Set();

/**
 * Call `fn` at every notify.
 * @param {() => void} fn
 * @returns {() => void} stops it
 */
export function onSettleChange(fn) { // export-unused-ok: consumed by app/headless.js
    _listeners.add(fn);
    return () => { _listeners.delete(fn); };
}

/** Something that decides whether the figures are final may have changed: tell the listeners. */
export function notifySettle() {
    for (const fn of [..._listeners]) {
        try { fn(); } catch (error) { console.warn('settle listener failed:', error && error.message); }
    }
}
