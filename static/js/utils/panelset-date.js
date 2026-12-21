/**
 * The date a panel set card shows: when it was saved. A set whose date is missing or cannot be read (a hand-made file, an
 * older document) says "Date unknown" instead of a browser's "Invalid Date". Pure, so Node tests cover it.
 */

import { day, clock } from './day.js';

/** null and '' are no time (new Date(null) is 1970, which no set was saved in) */
const known = (timestamp) => (timestamp === undefined || timestamp === null || timestamp === '' ? '' : day(timestamp));

/** What a card prints for a saved time (an ISO string or a number of milliseconds): 2026-12-09 14:05. */
export function panelSetDateText(timestamp) {
    return known(timestamp) ? `${day(timestamp)} ${clock(timestamp)}` : 'Date unknown';
}

/** The day only (the welcome list), "Date unknown" for a time that is missing or unreadable. */
export function panelSetDayText(timestamp) {
    return known(timestamp) || 'Date unknown';
}
