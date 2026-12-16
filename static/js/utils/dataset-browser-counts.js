/**
 * Counts after names, in the dataset browser (the pure part).
 *
 * The folder request asks for `counts=cached` (server/routes/dataset_folders.py): the names come at once, and a
 * store whose cells and genes the server has not counted is `pending: true` with no counts. The dialog then asks
 * for those counts, a few at a time and one request at a time (`fillCounts`). A request that fails or does not
 * answer in time ends the fill: the rows not counted yet read a dash and say so, nothing spins without a request
 * in flight, and Refresh asks again. Nothing here retries on a timer: a file system that has just shown it is
 * struggling is not asked again until the user asks.
 */
import { countLabel } from './dataset-browser-model.js';
import { hw } from './host-words.js';

/** Paths asked for in one request. */
const CHUNK = 8;
/** The longest one request is waited for. */
export const COUNTS_CAP_MS = 20000;

// export-unused-ok: the Node test holds it
export const NOT_COUNTED = `Not counted: ${hw.actor} did not answer in time. Refresh to try again.`;

/** Paths of the entries still waiting for their counts. */
// export-unused-ok: the Node test holds it
export function pendingPaths(entries) {
    return entries.filter(e => e && e.pending && e.path).map(e => e.path);
}

// export-unused-ok: the Node test holds it
export function chunksOf(items, size = CHUNK) {
    const chunks = [];
    for (let i = 0; i < items.length; i += size) chunks.push(items.slice(i, i + size));
    return chunks;
}

/** What a Cells or Genes cell says for `value` of `row`: the count, an ellipsis while it is being counted, a dash when it was not. */
export function countCellText(row, value) {
    if (row.pending) return '…';
    if (row.notCounted) return '—';
    return countLabel(value);
}

/** Its tooltip: why a cell is an ellipsis or a dash, else nothing. */
export function countCellTitle(row) {
    return row.pending ? 'Counting…' : row.notCounted ? NOT_COUNTED : '';
}

/**
 * Rows of a fresh listing that are still being counted keep the place the listing before gave them: a store that was found unreadable
 * stays among the unreadable ones (`wasUnreadable`, which only the sort reads) until its count says otherwise, so a refresh does not
 * move a row when the counts arrive. Returns `fresh`.
 */
export function carryUnreadable(before, fresh) {
    const was = new Set((before || []).filter(e => e && e.path && (e.error || e.wasUnreadable)).map(e => e.path));
    for (const e of fresh) if (e && e.pending && was.has(e.path)) e.wasUnreadable = true;
    return fresh;
}

/** `entries` as the listing cache keeps them: a count that is not known is none, and no flag that only means "not yet". */
export function forCache(entries) {
    return entries.map(e => {
        if (!e || !(e.pending || e.notCounted)) return e;
        const kept = { ...e, cells: null, genes: null };
        delete kept.pending;
        delete kept.notCounted;
        delete kept.wasUnreadable;
        return kept;
    });
}

/**
 * `entries` with the answer put on every pending entry it names: a lookup's reply is a whole listing entry, replacing the
 * placeholder; one that says `unavailable` (or any status) leaves the entry not counted. `by` maps path to reply; `paths`
 * (instead) names entries that are given up on.
 */
// export-unused-ok: the Node test holds it
export function settle(entries, { by = null, paths = null }) {
    return entries.map(e => {
        if (!e.pending || !(by ? by.has(e.path) : paths.has(e.path))) return e;
        const found = by && by.get(e.path);
        const settled = found && !found.status ? { ...e, ...found } : { ...e, notCounted: true };
        delete settled.pending;
        delete settled.wasUnreadable;
        return settled;
    });
}

/**
 * Ask for the counts of the entries that are pending, `CHUNK` paths a request, one request at a time.
 * @param {Object} o
 * @param {() => Array} o.entries - the entries shown now (read again after every answer)
 * @param {(paths: string[], options: {signal: AbortSignal}) => Promise<Array>} o.lookup - POST /datasets/lookup
 * @param {() => AbortSignal} o.capped - a signal of the dialog's scope that aborts itself after `COUNTS_CAP_MS`
 * @param {(signal: AbortSignal) => boolean} o.timedOut
 * @param {() => boolean} o.alive - false once the dialog closed or the folder changed: the fill stops quietly
 * @param {(results: Array) => void} o.apply - put the answers on the entries (the reply of a lookup is a whole listing entry)
 * @param {(paths: string[]) => void} o.giveUp - mark these as not counted
 * @returns {Promise<boolean>} whether every count arrived
 */
// export-unused-ok: the Node test holds it
export async function fillCounts({ entries, lookup, capped, timedOut, alive, apply, giveUp }) {
    for (;;) {
        const chunk = chunksOf(pendingPaths(entries()))[0];
        if (!chunk || !alive()) return !chunk;
        const signal = capped();
        let results;
        try { results = await lookup(chunk, { signal }); } catch { results = null; }
        if (!alive() || (signal.aborted && !timedOut(signal))) return false;      // closed, or a newer fill took over: nothing to say
        if (!Array.isArray(results)) {
            giveUp(pendingPaths(entries()));          // this chunk and every one not asked yet
            return false;
        }
        apply(results);
        if (pendingPaths(entries()).some(path => chunk.includes(path))) { giveUp(pendingPaths(entries())); return false; }   // an answer that left rows unanswered ends the fill, it does not loop
    }
}

/**
 * Start the fill for the folder shown: one at a time, ended by a navigation (a new `filling` token) or by closing; when it ends
 * the page of the listing is kept again with its counts.
 * @param {Object} o
 * @param {() => Object|null} o.state - the dialog's state (null once closed), with `listing`, `folder`, `filling`
 * @param {() => void} o.render
 * @param {(paths: string[], options: {signal: AbortSignal}) => Promise<Array>} o.lookup
 * @param {() => AbortSignal} o.capped
 * @param {(signal: AbortSignal) => boolean} o.timedOut
 */
export function fillPending({ state, render, lookup, capped, timedOut }) {
    const mine = state();
    if (!mine || mine.filling || !mine.listing.entries.some(e => e.pending)) return;
    const { listing, folder } = mine;
    const run = mine.filling = {};
    fillCounts({
        entries: () => listing.entries,
        lookup,
        capped,
        timedOut,
        alive: () => state() === mine && mine.filling === run && mine.folder === folder,
        apply: results => {
            listing.entries = settle(listing.entries, { by: new Map(results.map(r => [r.path, r])) });
            render();
        },
        giveUp: paths => {
            listing.entries = settle(listing.entries, { paths: new Set(paths) });
            render();
        }
    }).then(() => {
        if (state() !== mine || mine.filling !== run) return;
        mine.filling = null;
        if (listing.keep) listing.keep();
        render();
    });
}
