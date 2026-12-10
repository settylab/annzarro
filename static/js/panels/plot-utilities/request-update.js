/**
 * One entry for every partial update of a Cell or Gene Plot.
 *
 * A change of an axis or of the colour used to be handled by three functions, each with its own copy of the
 * question "can the plot be changed in place, or must it be loaded again?", each loading, writing and drawing on its
 * own. With several settings changed in a row, every landing drew by itself. `requestUpdate` asks the question once
 * (`needsFull`), starts one load per role, and draws once when the last of the loads in flight has landed.
 *
 * Two stages stay apart, with one record each:
 *   before the draw  are sibling partial loads still reading?  `landed` here (a union of draw flags)
 *   at the draw      is a draw of this graph running?          `plotContainer.__azUpdates` (plot-update.js
 *                    updatePlotElements), which merges draws that queue behind a draw
 *
 * This module is a leaf (it imports load-scope only), so Node tests drive it with fakes.
 */
import {
    beginLoad, endLoad, onFullLoadEnd, hasLoads, pendingPartial, commitOrStop, nextTask, isAbort, wasCancelled
} from '../../utils/load-scope.js';

/** The load-scope kind of each role. */
const KIND = { x: 'axis:x', y: 'axis:y', z: 'axis:z', color: 'colour' };

const _plots = new WeakMap();    // host -> { plot, landed }

/**
 * Give a plot its update machinery. Called once per panel, where the listeners are set up, before any control can
 * fire.
 * @param {HTMLElement} host - the plot container (the load-scope host)
 * @param {object} plot
 * @param {() => boolean} plot.needsFull - true when a partial update cannot be applied to what is drawn: nothing
 *        complete is loaded (`data.generation == null`), a refusal is up, or the plot is large
 * @param {() => (Promise|void)} plot.fullLoad - the panel's refreshPlot (it calls beginLoad(host, 'plot') itself)
 * @param {(role: string, signal: AbortSignal) => Promise<object|null>} plot.load - read the series of one role with
 *        the settings as they are now
 * @param {(role: string, result: object) => (object|null)} plot.write - synchronous: put the result into `data`;
 *        returns the updatePlotElements flags this role needs, or null when the result cannot be drawn in place
 * @param {(flags: object) => Promise} plot.draw - updatePlotElements with the merged flags
 * @param {(role: string) => boolean} [plot.declined] - true when the request is refused before anything starts
 *        (the caller has said why)
 * @param {(role: string) => void} [plot.busy] - the role's loading indicator on
 * @param {(role: string) => void} [plot.idle] - the role's load ended (landed, aborted or failed)
 * @param {(error: Error, role: string) => void} [plot.failed] - a load that failed for a reason other than an abort
 *        (default: fullLoad)
 * @param {(signal: AbortSignal) => void} [plot.cancelled] - Cancel was pressed
 */
export function registerPlot(host, plot) {
    _plots.set(host, { plot, landed: {} });
    onFullLoadEnd(host, () => flushLanded(host));
}

/** Forget the plot (the panel closes). Does not abort: cancelLoads(host) does that. */
// export-unused-ok: the Node test (request-update.test.mjs) holds it; the record is a WeakMap entry, so a closed panel needs no call
export function unregisterPlot(host) {
    _plots.delete(host);
}

/**
 * The settings of `roles` changed (they are already written into `settings`): bring the plot up to date. Legal at
 * any time after registerPlot, the first draw included.
 * @param {HTMLElement} host
 * @param {Array<'x'|'y'|'z'|'color'>} roles
 * @returns {Promise<void>} settles when this request's part is drawn, handed on to the load that draws it, or
 *   superseded; never rejects for an abort
 */
export function requestUpdate(host, roles) {
    const rec = _plots.get(host);
    if (!rec) return Promise.resolve();
    const { plot } = rec;
    if (plot.needsFull()) {
        rec.landed = {};
        return Promise.resolve(plot.fullLoad());
    }
    const running = [];
    for (const role of roles) {
        if (!KIND[role]) continue;
        if (plot.declined && plot.declined(role)) continue;
        const signal = beginLoad(host, KIND[role]);
        if (plot.busy) plot.busy(role);
        running.push(_one(host, rec, role, signal));
    }
    return Promise.all(running).then(() => undefined);
}

async function _one(host, rec, role, signal) {
    const { plot } = rec;
    let then = null;        // what is left to do once this load has ended (rule 6: endLoad after the last commit)
    try {
        const result = await plot.load(role, signal);
        const flags = commitOrStop(signal, () => plot.write(role, result));
        if (flags === null || flags === undefined) {
            rec.landed = {};
            then = () => plot.fullLoad();       // nothing drawable in place
        } else {
            Object.assign(rec.landed, flags);
        }
    } catch (error) {
        if (!isAbort(error)) {
            rec.landed = {};
            then = () => (plot.failed ? plot.failed(error, role) : plot.fullLoad());
        } else if (wasCancelled(signal) && plot.cancelled) {
            plot.cancelled(signal);
        }
    } finally {
        endLoad(host, signal);
        if (plot.idle) plot.idle(role);
    }
    if (then) return then();
    return _flush(host, rec);
}

/**
 * A full load of the plot has ended: draw what partial updates landed while it ran. A partial that lands under a running full load
 * is not drawn by its own flush (the full load "draws everything"), but the full load may have read `data` before the partial
 * wrote it, and then nothing would draw the new column: `data` and the figure would disagree until the next edit.
 */
function flushLanded(host) {
    const rec = _plots.get(host);
    return rec ? _flush(host, rec) : undefined;
}

/** A full load has read the series afresh: what partial updates had landed before is in its draw, so nothing is owed for it. */
export function landedAreDrawn(host) {
    const rec = _plots.get(host);
    if (rec) rec.landed = {};
}

/** The one place that draws a partial update. */
async function _flush(host, rec) {
    if (pendingPartial(host) > 0) return;            // a sibling is still reading: it will flush
    if (hasLoads(host)) return;                      // a full load took over: it draws everything
    if (!Object.keys(rec.landed).length) return;
    await nextTask();                                // let queued changes in before the draw
    if (pendingPartial(host) > 0 || hasLoads(host)) return;   // one arrived: it will flush
    if (!Object.keys(rec.landed).length) return;     // a flush that waited beside this one drew it already
    const flags = rec.landed;
    rec.landed = {};
    return rec.plot.draw(flags);
}
