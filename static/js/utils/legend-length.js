/**
 * Legend length, one option for every plot (0.9.6; design-legend-length.md): the stored cap `legendMax` is a whole number
 * from 1 to 500 or the string "all". Pure: no DOM and no Plotly, so annzarro/tests/js/legend-length.test.mjs holds it in Node.
 *  - `readLegendMax(value, dflt)`: the cap as a number, `Infinity` for "all"; a value that cannot be one reads as the default.
 *  - `shorten(list, max)`: the first `max` entries in the list's order, and the rest.
 *  - `moreLine(k)`, `moreHover(hidden, opts)`: the last line "+ k more" and the text of its hover.
 * Shortening is display only: the plot draws every level whatever the legend lists.
 */
import { LEGEND_LENGTH_WORDS as W } from './vocabulary-legend-length.js';
import { VOCABULARY } from './vocabulary.js';

/** The stored word for no cap, and the schema's range of a number. */
export const LEGEND_ALL = 'all';
export const LEGEND_MAX_LEAST = 1;
export const LEGEND_MAX_MOST = 500;
/** The most names the hover of the "+ N more" line lists. */
// export-unused-ok: the Node tests pin it
export const HOVER_NAMES = 30;

const asCap = (v) => {
    if (v === LEGEND_ALL || v === Infinity) return Infinity;
    return typeof v === 'number' && Number.isFinite(v) && v >= LEGEND_MAX_LEAST - 0.5 && Math.round(v) >= LEGEND_MAX_LEAST ? Math.round(v) : undefined;
};

/** The cap of a stored `value`: a number, or `Infinity` for "all"; the plot kind's default `dflt` (a number or "all") when it is none. */
export function readLegendMax(value, dflt) {
    const own = asCap(value);
    if (own !== undefined) return own;
    const fallback = asCap(dflt);
    return fallback === undefined ? Infinity : fallback;
}

/** The first `max` entries of `list` in order, and the rest (a cap under 1 is 1). A copy; `hidden` is empty when the list fits. */
export function shorten(list, max) {
    const cap = Math.max(LEGEND_MAX_LEAST, max);
    if (list.length <= cap) return { shown: list.slice(), hidden: [] };
    return { shown: list.slice(0, cap), hidden: list.slice(cap) };
}

/** The last line of a shortened legend: "+ 12 more". */
export const moreLine = (k) => VOCABULARY.cellGene.options.more(k);

/**
 * The hover of the "+ N more" line: the hidden names in order (at most 30, then "and 14 more") and the way to list them all.
 * @param {string[]} hidden
 * @param {{join?: string, escape?: (s: string) => string, noRoom?: boolean}} [opts] - `join` the line break of the medium (a newline;
 *   Plotly's hover text takes "<br>"), `escape` the medium's text escape for a name, `noRoom` the Cell-Gene Plot's tile that cannot hold the rest
 */
export function moreHover(hidden, opts = {}) {
    const { join = '\n', escape = (s) => s, noRoom = false } = opts;
    const lines = hidden.slice(0, HOVER_NAMES).map((n) => escape(String(n)));
    if (hidden.length > HOVER_NAMES) lines.push(W.andMore(hidden.length - HOVER_NAMES));
    lines.push(noRoom ? W.noRoom : W.wayOut);
    return lines.join(join);
}

/** The cap a plot's settings ask for in its layout's `meta.azLegendMax`: a number, or "all" (the default of the Cell Plot and Gene Plot). */
export function legendMaxOf(settings) {
    const n = settings && settings.legendMax;
    return typeof n === 'number' && Number.isFinite(n) && n >= LEGEND_MAX_LEAST ? Math.min(LEGEND_MAX_MOST, Math.round(n)) : LEGEND_ALL;
}
