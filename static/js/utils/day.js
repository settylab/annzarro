/**
 * A day and a time of day as the interface writes them: 2026-12-09 and 14:05, in the user's own time zone. The one place a date is
 * formatted, so no date follows the browser's language, and a list of them sorts as it reads. '' for a time that cannot be read.
 */
const two = (n) => String(n).padStart(2, '0');
const read = (at) => {
    const d = at instanceof Date ? at : new Date(at);
    return Number.isNaN(d.getTime()) ? null : d;
};

/** @param {Date|number|string} at a Date, milliseconds, or an ISO string */
export function day(at) {
    const d = read(at);
    return d ? `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}` : '';
}

/** @param {Date|number|string} at a Date, milliseconds, or an ISO string */
export function clock(at) {
    const d = read(at);
    return d ? `${two(d.getHours())}:${two(d.getMinutes())}` : '';
}
