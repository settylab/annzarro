/**
 * A panel that waits for a value nobody computes as long as nobody sees the panel (utils/derived-store.js) rests. Whoever told it of a change
 * (utils/notify-panels.js) would wait with it until somebody scrolls there: it hears of the rest here, and counts the panel as told, not as drawn.
 */

const _hearers = new Map();     // panel id -> Set of functions

/** The panel's load waits for a value, out of sight. @param {?string} id */
export function restsUnseen(id) {
    for (const fn of [...(_hearers.get(id) || [])]) fn();
}

/** Call `fn` each time the panel rests. @param {string} id @param {() => void} fn @returns {() => void} stops it */
export function onRest(id, fn) {
    if (!_hearers.has(id)) _hearers.set(id, new Set());
    const mine = _hearers.get(id).add(fn);
    return () => { mine.delete(fn); if (!mine.size && _hearers.get(id) === mine) _hearers.delete(id); };
}
