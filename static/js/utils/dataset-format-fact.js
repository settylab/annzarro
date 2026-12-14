/**
 * The format of the open dataset ("zarr v2") in the dataset bar (#dataset-format-fact), read from the details the dataset
 * browser reads too.
 *
 * The read belongs to the dataset: it takes a controller `abortAllLoads` reaches, so leaving the dataset (or a switch
 * that went on) gives the request up instead of holding a connection for a dataset nobody looks at any more, and the
 * format is read again when the page comes back to a dataset whose read was given up.
 */
import { isAbort, newController } from './load-scope.js';
import { formatLabel } from './dataset-browser-model.js';

/**
 * @param {string} detailsUrl - GET /datasets/details
 * @returns {(state: {path: string|null, status: string}) => void} call it with every state of the dataset
 */
export function createFormatFact(detailsUrl) {
    let readFor = null;      // the path whose format is shown or being read

    return async function show(state) {
        const fact = document.getElementById('dataset-format-fact');
        const field = document.getElementById('dataset-format');
        if (!fact || !field) return;
        if (!state.path || state.status !== 'open') {
            if (state.status !== 'opening') { fact.hidden = true; readFor = null; }
            return;
        }
        if (readFor === state.path) return;
        readFor = state.path;
        const mine = newController();
        try {
            const response = await fetch(`${detailsUrl}?path=${encodeURIComponent(state.path)}&check=0`, { signal: mine.signal });
            const body = response.ok ? await response.json() : null;
            if (readFor !== state.path) return;
            field.textContent = body && body.format ? formatLabel(body.format) : '';
            fact.hidden = !field.textContent;
        } catch (error) {
            if (isAbort(error)) { if (readFor === state.path) readFor = null; return; }
            fact.hidden = true;
        } finally {
            mine.release();
        }
    };
}
