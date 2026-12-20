/**
 * Whether an edit of a source is applied at once or waits for a press of Update, from what the server says its values cost
 * (utils/derived-sources.js). The slowest of the values the consumers read decides.
 */
import { limit } from './limits.js';

/**
 * @param {?Array<?{estimate?: {seconds: number, live_max_s?: number}}>} replies - the estimate replies; null when no answer came in time
 * @returns {{atOnce: boolean, seconds: ?number}} `seconds`: the slowest estimate, or null when there is none
 */
export function editCost(replies) {
    let slowest = null;
    for (const r of replies || []) if (r && r.estimate && (!slowest || r.estimate.seconds > slowest.seconds)) slowest = r.estimate;
    if (!slowest) return { atOnce: !!replies, seconds: null };      // a failed estimate shows when the edit is applied and computed
    // seconds the estimate may be to apply an edit at once: the reply's, else the server's limits.live_update_s
    const live = typeof slowest.live_max_s === 'number' ? slowest.live_max_s : limit('live_update_s');
    return { atOnce: slowest.seconds < live, seconds: slowest.seconds };
}
