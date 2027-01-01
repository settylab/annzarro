/**
 * One abort signal per load of a panel, and the vocabulary for "this work is no longer wanted".
 *
 * Every load a panel starts (a full plot load, a recolour, an axis refocus, a
 * table load) takes its signal from `beginLoad`, which aborts the loads it
 * makes stale, so the old requests stop and the old result never reaches the
 * panel. The loading overlay's Cancel button calls `cancelLoads`.
 *
 * A panel is keyed by the element its loads draw into (the plot container,
 * the table container). A full load (`'plot'`, `'table'`) supersedes every
 * other load of the panel; a partial one (`'colour'`, `'axis:x'`) only an
 * earlier load of its own kind, so a recolour does not drop an axis change
 * that is still arriving.
 *
 * Conventions for every caller:
 *  1. Abandoned work ends by throwing an AbortError made by `abortError(why)`; never by returning quietly from the
 *     middle, never with another error name.
 *  2. The reason travels with the signal: whoever aborts passes `abortError(why)`; whoever notices throws
 *     `abortOf(signal)`.
 *  3. Abort errors are recognised by `isAbort(error)` only.
 *  4. An abort is not a failure: never logged as an error, never shown, never retried, never answered with a
 *     fallback full load. The one exception is the Cancel button (`wasCancelled`).
 *  5. After an `await`, a load writes only inside `commit(signal, fn)` (panel data or settings, the panel's DOM,
 *     Plotly, status tags, ledgers). `check(signal)` is an early exit that saves work, never a substitute.
 *  6. `endLoad` comes after the load's last commit, in a `finally`.
 *  7. Controllers of a panel's or the dataset's work come from `newController()`, so that `abortAllLoads` reaches
 *     them. Work a dialog owns takes `uiController()` and is aborted by the dialog.
 *
 * This module imports only the leaf utils/settle-bus.js (a load that ends tells a waiting headless export).
 */

import { notifySettle, workUnderWay } from './settle-bus.js';
import { notify } from './notify.js';

const _loads = new WeakMap();        // host -> Map(kind -> AbortController)
const _cancelled = new WeakSet();    // signals aborted by the Cancel button
const _live = new Set();             // every controller of work that has not ended (abortAllLoads)
const _waiters = new WeakMap();      // host -> [resolve] of partialsSettled

const FULL = new Set(['plot', 'table']);

// ---------------------------------------------------------------------------------------------------------------
// the abort vocabulary
// ---------------------------------------------------------------------------------------------------------------

/** The one AbortError. @returns {DOMException} name 'AbortError', message `why` */
export function abortError(why = 'Aborted') {
    return new DOMException(why, 'AbortError');
}

/** Whether `error` is an abort (ours, fetch's, or a stream's). */
export function isAbort(error) {
    return !!error && error.name === 'AbortError';
}

/** The error to throw for an aborted signal: its reason when that is an AbortError, else a new one. */
export function abortOf(signal) {
    const reason = signal && signal.reason;
    return isAbort(reason) ? reason : abortError();
}

/** Throw `abortOf(signal)` when the signal is aborted; nothing otherwise. `signal` may be null (never aborted). */
export function check(signal) {
    if (signal && signal.aborted) throw abortOf(signal);
}

// A thenable from a commit is a bug (the write would happen after a stale check). The tests run in Node, where it
// throws; in the browser it is left to the lint and the tests.
const _STRICT_COMMIT = typeof document === 'undefined';

function _run(fn) {
    const value = fn();
    if (_STRICT_COMMIT && value && typeof value.then === 'function') {
        throw new TypeError('commit(): fn must be synchronous');
    }
    return value;
}

/**
 * The commit point. Runs fn() and returns its value when `signal` is not aborted (or is null); returns undefined and
 * does NOT call fn when it is aborted. Never throws by itself. fn must be synchronous.
 */
export function commit(signal, fn) {
    if (signal && signal.aborted) return undefined;
    return _run(fn);
}

/** Like `commit`, but throws `abortOf(signal)` instead of returning undefined: for a load that cannot go on without the write. */
export function commitOrStop(signal, fn) {
    check(signal);
    return _run(fn);
}

/**
 * Resolves after `ms`; rejects with `abortOf(signal)` at once when the signal aborts (or is aborted already).
 * Clears its timer and listener either way.
 */
export function sleep(ms, signal = null) {
    return new Promise((resolve, reject) => {
        if (signal && signal.aborted) { reject(abortOf(signal)); return; }
        const onAbort = () => { clearTimeout(timer); reject(abortOf(signal)); };
        const timer = setTimeout(() => {
            if (signal) signal.removeEventListener('abort', onAbort);
            resolve();
        }, ms);
        if (signal) signal.addEventListener('abort', onAbort, { once: true });
    });
}

/**
 * One macrotask turn: lets queued input events and due timers run. A MessageChannel post, else setTimeout(0) (Node).
 * Not `scheduler.yield()` (its continuation runs before the timers already due, so edits scheduled by a timer do not get in:
 * measured), not requestAnimationFrame and not a bare setTimeout in the browser (both are throttled in background tabs).
 * With a signal: checks it after the turn (throws abortOf).
 */
export async function nextTask(signal = null) {
    if (typeof MessageChannel !== 'undefined') {
        await new Promise((resolve) => {
            const channel = new MessageChannel();
            channel.port1.onmessage = () => { channel.port1.close(); resolve(); };
            channel.port2.postMessage(0);
        });
    } else {
        await new Promise((resolve) => setTimeout(resolve, 0));
    }
    check(signal);
}

// ---------------------------------------------------------------------------------------------------------------
// reading a body
// ---------------------------------------------------------------------------------------------------------------

async function _readBody(read, fallback, signal) {
    try {
        return await read();
    } catch (error) {
        if (isAbort(error)) throw error;
        // some browsers reject an aborted body read with a TypeError
        if (signal && signal.aborted) throw abortOf(signal);
        return fallback;
    }
}

/**
 * Read a response's body as JSON. An unreadable or empty body gives `fallback`; a read that was GIVEN UP is not an
 * answer and throws: an AbortError from the read is rethrown as it is, and when `signal` is given and aborted, any
 * failure of the read throws abortOf(signal). Never returns `fallback` for an aborted request.
 * @param {Response} response
 * @param {{fallback?: *, signal?: AbortSignal|null}} [options] - fallback defaults to null
 */
export async function readJson(response, { fallback = null, signal = null } = {}) {
    return _readBody(() => response.json(), fallback, signal);
}

/** The same for text; fallback defaults to ''. */
export async function readText(response, { fallback = '', signal = null } = {}) {
    return _readBody(() => response.text(), fallback, signal);
}

// ---------------------------------------------------------------------------------------------------------------
// loads of a panel
// ---------------------------------------------------------------------------------------------------------------

function _partialCount(host) {
    const loads = _loads.get(host);
    if (!loads) return 0;
    let n = 0;
    for (const kind of loads.keys()) if (!FULL.has(kind)) n++;
    return n;
}

/** The partial count of `host` may have changed: release whoever waits for it to reach 0. */
function _changed(host) {
    notifySettle();
    const waiting = _waiters.get(host);
    if (!waiting || _partialCount(host) > 0) return;
    _waiters.delete(host);
    for (const resolve of waiting) resolve();
}

/**
 * Start a load of `host`. Aborts the loads it supersedes.
 * @param {object} host - the panel's plot or table container
 * @param {string} [kind] - 'plot' / 'table' (full), or a partial kind
 * @param {AbortSignal|null} [external] - a signal that also ends this load
 *    (the batch signal of PanelManager.notifyPanels)
 * @returns {AbortSignal}
 */
export function beginLoad(host, kind = 'plot', external = null) {
    const older = _loads.get(host);
    if (older) {
        for (const [k, controller] of [...older]) {
            if (FULL.has(kind) || k === kind) controller.abort(abortError('Superseded by a newer load'));
        }
    }
    // the aborts above may have emptied (and dropped) the host's table
    let loads = _loads.get(host);
    if (!loads) _loads.set(host, loads = new Map());
    const controller = new AbortController();
    loads.set(kind, controller);
    _live.add(controller);
    // The one place an aborted load is forgotten: from the live set and from the host's table, whoever aborted it.
    controller.signal.addEventListener('abort', () => {
        _live.delete(controller);
        const mine = _loads.get(host);
        if (mine && mine.get(kind) === controller) {
            mine.delete(kind);
            if (!mine.size) _loads.delete(host);
        }
        _changed(host);
    }, { once: true });
    if (external) {
        const end = () => { if (_cancelled.has(external) && !controller.signal.aborted) _cancelled.add(controller.signal); controller.abort(abortError('Update aborted')); };
        if (external.aborted) end();
        else external.addEventListener('abort', end, { once: true });
    }
    return controller.signal;
}

const _fullEnded = new WeakMap();    // host -> what to do when a full load of it has ended
/** Run `fn` each time a full load of `host` ends without being aborted (the plot draws partial updates that landed under it). */
export function onFullLoadEnd(host, fn) { _fullEnded.set(host, fn); }

/** The load `signal` belongs to has ended: forget it unless a newer one replaced it. */
export function endLoad(host, signal) {
    const loads = _loads.get(host);
    if (!loads) return;
    let fullEnded = false;
    for (const [k, controller] of [...loads]) {
        if (controller.signal === signal) { loads.delete(k); _live.delete(controller); fullEnded = FULL.has(k) && !signal.aborted; }
    }
    if (fullEnded && _fullEnded.has(host)) queueMicrotask(_fullEnded.get(host));
    if (!loads.size) _loads.delete(host);
    _changed(host);
}

/** Whether a load of `host` is running. */
export function hasLoads(host) {
    const loads = _loads.get(host);
    return !!(loads && loads.size);
}

/** What a plot says of itself that may not be saved for want of its last change. */
export const NOT_ITS_LAST = 'The plot does not show its last change. Undo that change, or make it again.';

const _drawings = new WeakMap();     // host -> its whole drawings under way, and whether two of them met since the last that ran alone
/**
 * Runs a whole drawing of `host`. A large one (`slow`) waits between its steps, also after its load was given up, so of two that meet the older may
 * paint last. Which of them stands is not asked: the plot is not saved until a whole drawing has begun and ended alone.
 */
export async function drawInTurn(host, slow, draw) {
    const at = _drawings.get(host) || { running: new Set(), met: false }, mine = { slow, alone: !at.running.size };
    _drawings.set(host, at);
    for (const other of at.running) { other.alone = false; other.replaced = true; at.met = at.met || slow || other.slow; }
    at.running.add(mine);
    try { const out = await draw(() => mine.replaced === true); if (mine.alone) at.met = false; return out; } finally { at.running.delete(mine); }
}

const _undrawn = new WeakMap();      // host -> () => why its picture is not that of its settings, '' where it is
/**
 * A change of `host` ended without its drawing (canceled, refused, failed as it was drawn): `why` is asked at each save from here on.
 * Without one its last change is drawn. A plot of which every change was drawn is never asked.
 */
export const endedUndrawn = (host, why = null) => { if (why) _undrawn.set(host, why); else _undrawn.delete(host); };
/**
 * A whole drawing of `host` has ended: what a change beside it noted (canceled after the picture was made) goes only where its own question has no answer.
 * `why`: the question of a drawing that was itself canceled. A change that had been read beside it is not drawn any more, and nobody noted it. Both are
 * asked, for what was noted may ask less, and the one with an answer stays.
 * @returns {boolean} whether the plot still lacks a change
 */
export function drawnWhole(host, why = null) {
    const lacks = [why, _undrawn.get(host)].find((asks) => asks?.());
    endedUndrawn(host, lacks);
    return !!lacks;
}

/**
 * Why no image is made of a plot for its table's filter, else '': it is not applied (panel-surface.js setFilterNotice: empty axes) or
 * out of date (the strip's tag: cells that pass are missing, or gray, and nothing in the image would say so), or the plot is too large for one.
 */
export function filterNotApplied(host) {
    const said = [...(host?.querySelectorAll?.('.filter-notice[data-state="unresolved"] :is(.coverage-placeholder__headline, .filter-notice__text)') || [])];
    const stale = host?.parentElement?.querySelector?.(':scope > .plot-status .ps-tag:is([data-tag="table-stale"], [data-tag="table-large"])');
    return said.length ? said.map((el) => el.textContent.trim()).join(': ') : stale?.title || '';
}

/** What the card in the plot's place says (panel-surface.js drawPlaceholder), '' where a plot stands: there is no picture to save, as for `annzarro export` (app/headless.js). */
export const cardInPlace = (host) => [...(host?.querySelectorAll?.(':scope > .coverage-placeholder :is(.coverage-placeholder__headline, li)') || [])].map((el) => el.textContent.trim()).join(' ');

/**
 * Why what a panel shows may not be saved now, '' when it may: the one check of Export, Copy and the CSV files. A load of the panel, or any work
 * under way on the page (utils/settle-bus.js; `annzarro export` waits for the same list), since a panel may read the one that changes.
 * @param {?HTMLElement} [host]
 * @returns {string}
 */
export function notFinal(host = null) {
    if (host && hasLoads(host)) return 'It is still loading.';
    // a notice about to be painted changes no number (headless waits for it: it changes a plot's size); values on their way are listed apart
    const work = workUnderWay(host).filter((why) => why !== 'a notice to show');
    if (work.length) return `It waits for ${work[0]}${work.length > 1 ? ` and ${work.length - 1} more` : ''}.`;
    if (host && _drawings.has(host) && _drawings.get(host).met) return NOT_ITS_LAST;
    return host && _undrawn.has(host) ? _undrawn.get(host)() : '';
}

/** The same for the file of a panel that draws no plot (a table, a grouping, a gene set analysis): a message says why. @param {?HTMLElement} [host] @returns {boolean} whether it is refused */
export function refuseFile(host = null) {
    const why = notFinal(host);
    if (why) notify('Not downloaded', `${why} Save it again when it is there.`, 'warning');
    return !!why;
}

/** The live partial loads of `host`: kinds other than 'plot' and 'table'. @returns {number} */
export function pendingPartial(host) {
    return _partialCount(host);
}

/**
 * Resolves when `host` has no partial load in flight (at once when it has none), by the endLoad or abort that takes
 * the count to 0. A full load begun meanwhile aborts the partial ones, which also resolves it; the caller then finds
 * its own signal aborted.
 * @returns {Promise<void>}
 */
export function partialsSettled(host) {
    if (_partialCount(host) === 0) return Promise.resolve();
    return new Promise((resolve) => {
        const waiting = _waiters.get(host);
        if (waiting) waiting.push(resolve); else _waiters.set(host, [resolve]);
    });
}

/** How many controllers are live on the page: the product's own "is a load running". @returns {number} */
export function loadsInFlight() {
    return _live.size;
}

/**
 * Abort every load of `host`. `byUser`: the Cancel button, so the panel says
 * the loading was cancelled; otherwise (the panel closes) it says nothing.
 * @returns {boolean} whether a load was running
 */
export function cancelLoads(host, byUser = false) {
    const loads = _loads.get(host);
    if (!loads || !loads.size) return false;
    // each controller's abort listener removes it from `_live` and from the host's table
    for (const controller of [...loads.values()]) {
        if (byUser) _cancelled.add(controller.signal);
        controller.abort(abortError(byUser ? 'Loading canceled' : 'Panel closed'));
    }
    _loads.delete(host);
    _changed(host);
    return true;
}

/**
 * An AbortController that `abortAllLoads` reaches: for work that is not a load of one panel host (the large draw's
 * shared entry, PanelManager's notify batch). Forgotten when it aborts, or by `release()`.
 * @returns {AbortController & { release: () => void }}
 */
export function newController() {
    const controller = new AbortController();
    _live.add(controller);
    // a headless export waits on the live count, so every way out of it says so (a release or an abort that went unheard left it
    // holding "1 load in flight" to its deadline)
    controller.signal.addEventListener('abort', () => { _live.delete(controller); notifySettle(); }, { once: true });
    controller.release = () => { if (_live.delete(controller)) notifySettle(); };
    return controller;
}

/**
 * An AbortController that `abortAllLoads` does NOT reach, and that `loadsInFlight` does not count: work that belongs
 * to a dialog (the dataset browser's requests), not to the dataset. Its owner aborts it.
 * @returns {AbortController}
 */
export function uiController() {
    return new AbortController();
}

/**
 * Abort every live controller of every panel: the dataset they read is being left. A load started afterwards is a
 * load of what comes next and is not touched.
 * @param {string} [why]
 * @returns {number} how many were running
 */
export function abortAllLoads(why = 'Dataset changed') {
    const running = [..._live];
    _live.clear();
    for (const controller of running) controller.abort(abortError(why));
    return running.length;
}

/**
 * `error`, or for a load whose `signal` was aborted by the user's Cancel of the open (reason "Opening cancelled") a plain
 * Error that says so: the open fails and is reverted like any failure, instead of passing as a superseded load.
 */
export function asCancelled(error, signal) {
    return signal && signal.aborted && signal.reason && signal.reason.message === 'Opening canceled' ? new Error('Opening was canceled') : error;
}

/** The user's Cancel of what many panels load at once: each load begun with this controller's signal, before or after it, is `wasCancelled`. */
export function cancelForUser(controller) {
    _cancelled.add(controller.signal);
    controller.abort(abortError('Loading canceled'));
}

/** Whether `signal` was aborted by the Cancel button (not by a newer load). */
export function wasCancelled(signal) {
    return !!signal && _cancelled.has(signal);
}
