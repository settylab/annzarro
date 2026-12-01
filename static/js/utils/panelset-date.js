/**
 * The date a panel set card shows: when it was saved. A set whose date is missing or cannot be read (a hand-made file, an
 * older document) says "Date unknown" instead of a browser's "Invalid Date". Pure, so Node tests cover it.
 */

/** What a card prints for a saved time (an ISO string or a number of milliseconds). */
export function panelSetDateText(timestamp, locale) {
    const at = timestamp === undefined || timestamp === null || timestamp === '' ? null : new Date(timestamp);
    if (!at || Number.isNaN(at.getTime())) return 'Date unknown';
    const day = at.toLocaleDateString(locale);
    const time = at.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
    return `${day} ${time}`;
}

/** The day only (the welcome list), "Date unknown" for a time that is missing or unreadable. */
export function panelSetDayText(timestamp, locale) {
    const at = timestamp === undefined || timestamp === null || timestamp === '' ? null : new Date(timestamp);
    return !at || Number.isNaN(at.getTime()) ? 'Date unknown' : at.toLocaleDateString(locale);
}
