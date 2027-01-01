/**
 * Address writes the page makes itself (history.pushState / replaceState).
 * With the Navigation API each of them fires a `navigate` event like a typed
 * or pasted address does; the page tells its own apart by running them here.
 */
const here = () => globalThis.location?.href;
let _depth = 0;
let _wrote = false;
let _known = here();      // the address this page knows of: its own last write, or the one it was told of

const noteAddress = () => { _known = here(); };
globalThis.addEventListener?.('hashchange', noteAddress);      // from the moment _known was taken: no change of the address goes unnoticed

/**
 * Whether somebody opened another address in this tab that the page was not told of yet (the entries it writes itself carry azPage). The
 * browser changes the address first and tells the page later: a write in between would cover the link that was opened.
 */
export function addressUnseen() {
    return here() !== _known && !globalThis.history?.state?.azPage;
}

/** Run a history write of this page's own; returns what it returns. Over an address the page was not told of yet nothing is written. */
export function ownNavigation(write) {
    if (addressUnseen()) return undefined;
    _depth++;
    try { const out = write(); _wrote = true; return out; } finally { _depth--; noteAddress(); }
}

/** Whether this page has written an entry: one without its mark then came after it; before that, it is the one the page began on. */
export const hasWritten = () => _wrote;

/** True while an own history write runs (its navigate event is delivered synchronously). */
export function isOwnNavigation() {
    return _depth > 0;
}
