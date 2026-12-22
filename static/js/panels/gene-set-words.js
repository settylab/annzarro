/** What the Gene Set panel says of a run that cannot start, and of a section's state. */
import { GAP } from '../utils/coverage.js';

/** Why Run and Refresh are off while the source selects no gene: the bar's text and the button's tooltip. */
export const NO_GENES = 'No genes are selected in the source. Tick or filter genes there first.';

/** What a blocked run is, as a coverage gap: [reason, kind] (coverage.js KIND_LABEL). */
export const GAP_OF = {
    empty: [GAP.EMPTY, ''], capped: [GAP.CAPPED, 'over-limit'], species: [GAP.UNAVAILABLE, 'unsupported'],
    idtype: [GAP.UNAVAILABLE, 'unsupported'], unfocused: [GAP.UNFOCUSED, ''], declined: [GAP.UNAVAILABLE, 'declined'],
    // asked, and the service knew none of the genes (an answer, not a failure)
    unmapped: [GAP.UNAVAILABLE, 'unmapped']
};

export const STATUS_WORD = { idle: 'not run', loading: 'loading…', ok: 'ok', stale: 'out of date', error: 'error' };

/** Whether this run of a section sent a request: a blocked or declined one did not. */
export const hasSent = (run) => ['loading', 'ok', 'stale'].includes(run.status) || (run.status === 'error' && !GAP_OF[run.error && run.error.kind]);
