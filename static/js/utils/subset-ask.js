/**
 * Asking /data/subset for the cells a dataset load shows, and what happens when it does not give them. A view (a link, a panel set, a step
 * of the history) is shown on other cells than it meant only when the server says its subset cannot be made from this dataset, and the
 * notice of that stays until it is closed. Any other failure (the server, the network, access) leaves the view unopened, with Retry.
 */
import { subsetParam, describeCondition } from './subset.js';
import { notify } from './notify.js';
import { count } from './count.js';
import { isAbort } from './load-scope.js';

/** The reasons of a 400 or 404 that say this subset cannot be made here (core/subset.py): the same request would be answered the same way. */
const CANNOT = ['key_not_found', 'bad_subset', 'part_out_of_range', 'too_many_categories', 'unavailable'];
const cannotBeMadeHere = (error) => (error.status === 400 || error.status === 404) && !!error.data && CANNOT.includes(error.data.reason);

/**
 * The subset request of a view.
 * @param {Object|null} spec - the view's subset (null: every cell)
 * @param {'link'|'panel set'|'proposal'|'view'} what - what the notices call it
 * @param {Function|false} retry - opens it again; false: the notice offers no Retry (a proposal opens only by its own buttons)
 */
export function viewRequest(spec, what, retry) {
    return { viewSpec: spec, what, retry };
}

/** "40 cells, that pass n_counts ≥ 3, balanced by sample, seed 0". */
function words(spec) {
    if (!spec) return 'every cell';
    const parts = [spec.n ? `${count(spec.n)} cells` : 'every cell'];
    if (spec.where && spec.where.length) parts.push(`of those where ${spec.where.map(describeCondition).join(' and ')}`);
    if (spec.balance) parts.push(`balanced by ${spec.balance}`);
    if (spec.seed !== undefined && spec.n) parts.push(`seed ${spec.seed}`);
    if (spec.part) parts.push(`part ${spec.part + 1}`);
    return parts.join(', ');
}

let latestRetry = null;      // of the view that failed last: a notice already on screen is kept for the same words, and its button must open that one

/**
 * @param {(param: string) => Promise<Object>} ask - GET /data/subset with this `subset` parameter
 * @param {'auto'|Object|null} request - 'auto', a spec, null, or a viewRequest
 * @returns {Promise<Object|null>} the reply; null when an 'auto' request cannot be answered (every cell is shown)
 */
export async function askForSubset(ask, request) {
    const view = request && request.viewSpec !== undefined ? request : null;
    const spec = view ? view.viewSpec : request;
    try {
        return await ask(spec === 'auto' ? 'auto' : subsetParam(spec));
    } catch (error) {
        if (!error || isAbort(error)) throw error;
        if (spec === 'auto') {
            // A server that cannot say (an older one without the route)
            // serves every cell, as before subsets existed.
            console.warn('No cell subset information; showing every cell:', error);
            return null;
        }
        if (view && !cannotBeMadeHere(error)) {
            if (view.retry) latestRetry = view.retry;
            // the failure is told by whoever handles the load that did not happen (main.js): in these words
            error.say = (_title, message) => notify(`${view.what[0].toUpperCase()}${view.what.slice(1)} not opened`,
                `The ${view.what}'s cell subset could not be loaded.\n${message}`, 'error', undefined, view.retry ? { label: 'Retry', run: () => latestRetry() } : undefined);
            throw error;
        }
        if (view) {
            notify('Cell subset not applied', `${error.message || error}\nThe ${view.what} asked for ${words(spec)}. The default cells of this `
                + `dataset are shown instead: counts and plots are of other cells than the ${view.what} meant.`, 'warning', 0);
        } else {
            notify('Cell subset not applied', `${error.message || error}\nShowing the default for this dataset instead.`, 'warning');
        }
        return ask('auto');
    }
}

/** Retry of a history step that did not open: go to its entry again, from wherever the browser is by then. */
export function stepAgain(at = () => (history.state && history.state.azIdx) || 0) {
    const target = at();
    return () => history.go(target - at());
}
