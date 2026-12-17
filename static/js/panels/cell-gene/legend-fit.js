/**
 * How many of a strip legend's levels the Cell-Gene Plot lists (WP-5a; 0.9.6 design-legend-length.md D3). Plot Options' Columns and
 * Entries, at most set the columns and the cap; the slot's room (`fit` lines a column) decides the rest. Pure.
 */
import { COLUMNS_MAX } from '../../utils/legend-options.js';

/** A number cap wraps into at most this many columns by itself; All, as many as Columns takes. */
const AUTO_COLUMNS = 4;
/** A label keeps this many characters (and 3 go to the swatch) before another column is not made. */
const MIN_LABEL_CHARS = 8;

/**
 * @param {Array} all - the strip's levels, in order
 * @param {{columns?: number, max?: number}} layout - model.legendLayout: Columns, and the cap (`Infinity` for All)
 * @param {{fit: number, chars: number}} room - lines a column holds, and the characters of the column's width
 * @returns {{columns: number, shown: Array, more: number, keep: number}} `keep`: what the cap allows; `shown` what the room lists
 */
export function fitStripLegend(all, { columns: set = 1, max = Infinity }, { fit, chars }) {
    // what the cap allows that one column cannot hold wraps into more columns (as far as a label keeps a few characters),
    // so the levels the setting allows are drawn; only past that does the last line say how many more there are
    let columns = set;
    const wanted = Math.min(all.length, max);
    const wrapTo = max === Infinity ? COLUMNS_MAX : AUTO_COLUMNS;
    if (wanted > fit * columns) {
        const widest = Number.isFinite(chars) ? Math.max(1, Math.floor(chars / (MIN_LABEL_CHARS + 3))) : wrapTo;
        columns = Math.max(columns, Math.min(wrapTo, widest, Math.ceil(wanted / fit)));
    }
    const room = fit * columns;
    const keep = Math.min(all.length, max);
    const shown = keep === all.length && keep <= room ? all : all.slice(0, Math.min(keep, room - 1));
    return { columns, shown, more: all.length - shown.length, keep };
}
