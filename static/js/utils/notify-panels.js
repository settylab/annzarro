import { onRest } from './rests-unseen.js';

/**
 * Hand one update to every panel so that each succeeds or fails on its own.
 *
 * Issue #2: after a dataset switch, an error in one panel (a field the new
 * dataset lacks) left every later panel showing the previous dataset. Here
 * every panel's onDataUpdate is STARTED before any is awaited, a synchronous
 * throw or a rejection is caught per panel, and the returned promise waits
 * for all of them. One panel's failure is its own; it cannot stop, delay or
 * reject another's update. A panel that rests out of sight (utils/rests-unseen.js) is
 * not waited for: its outcome carries `whole`, which ends when it has drawn or was stopped.
 *
 * @param {Iterable<Object>} panels - Panels with an optional onDataUpdate
 * @param {string} updateType - e.g. 'datasetChanged'
 * @param {Object} updateData - Passed to every panel
 * @param {Function} [report] - (panel, error) for a non-abort failure
 * @returns {Promise<Array<{id: string|undefined, ok: boolean, error?: *, whole?: Promise}>>}
 *     One outcome per panel that takes updates, in panel order
 */
export function notifyEach(panels, updateType, updateData, report = defaultReport) {
    const outcomes = [];
    for (const panel of panels) {
        if (!panel || typeof panel.onDataUpdate !== 'function') continue;
        // a panel whose data does not depend on which cells are shown is not
        // told that other cells are (utils/subset-reads.js)
        if (updateType === 'subsetChanged' && typeof panel.readsCellSubset === 'function'
            && !panel.readsCellSubset()) {
            // what it holds is still current: said so, or its later edits took its data for another dataset's
            // and were dropped (a Gene Plot's point size after a subset change; render drift, decision 39)
            if (typeof panel.subsetUnread === 'function') panel.subsetUnread();
            continue;
        }
        const id = typeof panel.getId === 'function' ? panel.getId() : undefined;
        let result, stop = () => {};
        const rest = new Promise((resolve) => { if (id !== undefined) stop = onRest(id, resolve); });
        try {
            result = panel.onDataUpdate(updateType, updateData);
        } catch (error) {
            result = Promise.reject(error);
        }
        const whole = Promise.resolve(result).then(
            () => ({ id, ok: true }),
            (error) => {
                if (!error || error.name !== 'AbortError') report(panel, error);
                return { id, ok: false, error };
            }).finally(stop);
        outcomes.push(Promise.race([whole, rest.then(() => ({ id, ok: true, whole }))]));
    }
    return Promise.all(outcomes);
}

function defaultReport(panel, error) {
    const id = typeof panel.getId === 'function' ? panel.getId() : '?';
    console.error(`Error updating panel ${id}:`, error);
}

/**
 * The panels that rest out of sight since they were told of a change: each with the batch's controller, which stops
 * it, and the smaller notices (a table's rows changed) kept for it until it has drawn: it is busy with the picture they would change.
 * @param {() => Map<string, Object>} panels - the page's, by id
 */
export function createRests(panels) {
    const resting = new Map();      // panel id -> {controller, later}
    return {
        /** What a batch ended with: those not drawn yet rest. */
        note(outcomes, controller) {
            for (const { id, whole } of outcomes) {
                if (!whole) continue;
                const mine = { controller, later: new Map() };
                resting.set(id, mine);
                whole.then(() => {
                    if (resting.get(id) !== mine) return;
                    resting.delete(id);
                    for (const [type, data] of mine.later.values()) notifyEach([panels().get(id)], type, data);
                });
            }
        },
        /** What they wait to draw is about to change: they are stopped. @returns {boolean} whether there were any */
        end() {
            const ended = [...resting.values()];
            resting.clear();
            for (const { controller } of ended) controller.abort();
            return ended.length > 0;
        },
        /** The panels a smaller notice goes to now; a resting one has the last of each kind later. */
        awake: (all, type, data) => [...all].filter((panel) => {
            const at = resting.get(panel?.getId?.());
            if (at) at.later.set(`${type} ${data?.id}`, [type, data]);
            return !at;
        })
    };
}
