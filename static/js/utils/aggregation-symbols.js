/**
 * The symbols of the aggregations (axis-aggregate-picker-080): ONE small table, by the value of a signature's method
 * (utils/signature-options.js METHOD_INFO) and of a group's statistic (utils/group-statistics.js STATISTIC_INFO). Names and
 * order are those tables'; only the symbol is written here, so a method or statistic added to a table is given its symbol
 * here and nowhere else.
 *
 * A symbol is `{text, over}`: `over` draws a bar over the letter (x̄, z̄) with CSS, never with a combining
 * character, whose placement differs between fonts and runs into the next word.
 */

/** A symbol: a few characters, with an overline when `over`; the first `lead` characters stay outside the bar (Δx̄ has the bar over the x only). */
const sym = (text, over = false, lead = 0) => Object.freeze(lead ? { text, over, lead } : { text, over });

/** A signature's (and a gene table's) methods: z̄ reads "mean of z", so it is not mistaken for a plain z-score. */
export const SCORE_SYMBOLS = Object.freeze({
    zscore_mean: sym('z', true), mean: sym('x', true), sum: sym('Σ'), control_adjusted: sym('Δ'),
    fraction_of_genes: sym('g⁺'), fraction_of_total: sym('%')
});

/** The statistics over a group's cells. `c⁺` is the fraction of cells expressing (`g⁺`, the fraction of a set's genes expressed in a cell); `⁺` marks a measure that reads Expressed above. `%` alone is a share of a total. */
export const STAT_SYMBOLS = Object.freeze({
    zscore_mean: sym('z', true), mean: sym('x', true), mean_vs_rest: sym('Δx', true, 1), fraction_of_cells: sym('c⁺'), mean_expressing: sym('x⁺', true), sum: sym('Σ'), sd: sym('σ')
});

/**
 * What the Cell-Gene Plot's Color, Size and Height choose from: the group statistics, Cell count (`n`) and, for Height,
 * "Same as Color" (`≡`).
 */
export const MEASURE_SYMBOLS = Object.freeze({ ...STAT_SYMBOLS, count: sym('n'), same: sym('\u2261') });

/** The element of a symbol: a span in the symbol column of the button and of the menu. */
export function symbolSpan(symbol, className = 'axis-agg-sym') {
    const span = document.createElement('span');
    span.className = symbol.over ? `${className} agg-sym--over` : className;
    if (symbol.over) {
        // the bar is the top border of the letters, so it sits right above them whatever the font
        const lead = Math.min(symbol.lead || 0, symbol.text.length);
        if (lead) span.append(document.createTextNode(symbol.text.slice(0, lead)));
        const letters = document.createElement('span');
        letters.className = 'agg-over';
        letters.textContent = symbol.text.slice(lead);
        span.append(letters);
    } else {
        span.textContent = symbol.text;
    }
    return span;
}
