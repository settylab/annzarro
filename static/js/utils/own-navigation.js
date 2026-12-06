/**
 * Address writes the page makes itself (history.pushState / replaceState).
 * With the Navigation API each of them fires a `navigate` event like a typed
 * or pasted address does; the page tells its own apart by running them here.
 */
let _depth = 0;

/** Run a history write of this page's own; returns what it returns. */
export function ownNavigation(write) {
    _depth++;
    try { return write(); } finally { _depth--; }
}

/** True while an own history write runs (its navigate event is delivered synchronously). */
export function isOwnNavigation() {
    return _depth > 0;
}
