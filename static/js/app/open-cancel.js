/**
 * Cancel of "Opening <name>…" (the Cancel in the dataset bar's progress line, utils/load-progress.js): the offer, the plan and
 * the load give up, the page stays on the dataset that was open, and the dataset browser comes back so the user can choose again.
 */
import { abortError } from '../utils/load-scope.js';

/**
 * @param {Object} o
 * @param {Object} o.state - the DatasetState
 * @param {() => void} o.supersede - ends what an older open is still asking (offer, plan)
 * @param {() => AbortController|null} o.loading - the controller of the dataset load running now
 * @param {() => void} o.reopenBrowser
 */
export function installOpenCancel({ state, supersede, loading, reopenBrowser }) {
    // once the dataset is in, giving up could no longer put the old one back: the progress line stops offering Cancel
    document.addEventListener('datasetChanged', () => state.markLeft());
    state.setCanceller(() => {
        supersede();
        const running = loading();
        if (running) running.abort(abortError('Opening cancelled'));
        reopenBrowser();
    });
}
