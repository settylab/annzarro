/**
 * The ticks of a logarithmic count axis (a Count Plot's bars and histogram, an UpSet's two count axes): pure, with no import, so a figure
 * drawn in a page with no server can read it.
 */

/**
 * A tick and a label, written in full, at each power of ten when the values span three decades or more, else at 1, 2 and 5 of each decade.
 * Plotly's own choice labels every digit (9 8 7 ... 3) on a range of a decade or two, and its 1-2-5 mode writes a bare "2" for 200.
 * Ticks outside the axis' range are not drawn, so the list runs a decade past the values on each side; a count below 1 has no tick.
 * @param {ArrayLike<number>} values - the counts the axis shows
 * @returns {{tickmode: 'array', tickvals: number[], ticktext: string[]}}
 */
export function logTicks(values) {
    let lo = Infinity, hi = 0;
    for (let i = 0; i < values.length; i++) { const v = values[i]; if (v > 0) { if (v < lo) lo = v; if (v > hi) hi = v; } }
    if (!(hi > 0)) return { tickmode: 'array', tickvals: [1, 10], ticktext: ['1', '10'] };
    const steps = Math.log10(hi / lo) >= 3 ? [1] : [1, 2, 5];
    const tickvals = [];
    for (let e = Math.floor(Math.log10(lo)) - 1; e <= Math.ceil(Math.log10(hi)) + 1; e++) for (const m of steps) if (m * 10 ** e >= 1) tickvals.push(m * 10 ** e);
    return { tickmode: 'array', tickvals, ticktext: tickvals.map((v) => v.toLocaleString('en-US')) };
}
