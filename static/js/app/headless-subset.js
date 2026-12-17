/**
 * Which cells the page shows, as the headless hook states it (`annzarroHeadless.subset()`): the spec the server applied (null: every cell),
 * its cell count and the dataset's. Read from the page's own state, never from its words; changes nothing. `panel-sets check --render` sets
 * it against what the set asked for (annzarro/agent/render.py), so a subset the page did not apply is a finding and not a silent default.
 */
import { DataManager } from '../data-manager.js';

/** @returns {{applied: Object|null, n: number|null, n_total: number|null}} */
export function appliedSubset() {
    const info = DataManager.getSubset();
    const reply = DataManager.getSubsetReply();
    const nTotal = reply && Number.isFinite(reply.n_total) ? reply.n_total : (info && Number.isFinite(info.n_total) ? info.n_total : null);
    const n = info && Number.isFinite(info.n) ? info.n : nTotal;
    return { applied: info && info.subset ? info.subset : null, n, n_total: nTotal };
}
