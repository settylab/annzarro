/**
 * A panel move is not a step of its own: Back and Forward do not undo it. The address still holds the layout it
 * made, so the entry it was made in is rewritten, not followed by a new one. The move says so here, with the
 * arrangement it made; main.js asks when it is about to write that layout and replaces the entry instead of
 * pushing one.
 */
import { arrangementKey } from './layout-tree.js';

const TTL_MS = 10000;
let pending = null;     // {key, until}

/** A move just made this arrangement: the next write of it rewrites the current entry. */
export function replaceNextWrite(hierarchy, now = Date.now()) {
    pending = { key: arrangementKey(hierarchy), until: now + TTL_MS };
}

/**
 * Whether this view's write is the move's: true once, for the arrangement the move made, until it expires.
 * @param {{layout?: {hierarchy?: Object[]}}} view - what SessionManager.captureView returns
 */
export function takeReplaceHint(view, now = Date.now()) {
    if (!pending) return false;
    if (now > pending.until) { pending = null; return false; }
    const hierarchy = view && view.layout && view.layout.hierarchy;
    if (!Array.isArray(hierarchy) || arrangementKey(hierarchy) !== pending.key) return false;
    pending = null;
    return true;
}
