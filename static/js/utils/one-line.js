/**
 * Text that is not ours in a line of ours: a name an agent, a dataset or a link chose.
 */

/** One short line of text that is not ours: control characters out, runs of space folded, cut to `max`. */
export function oneLine(text, max = 100) {
    const clean = String(text ?? '').replace(/[\p{C}\u2028\u2029]/gu, ' ').replace(/\s+/g, ' ').trim();       // every control, format (bidi, zero-width, tag, soft hyphen) and unassigned character, as the server's label does
    return clean.length > max ? `${clean.slice(0, max - 1)}\u2026` : clean;
}

/** Two texts cut to `max` from where they differ, so that the cut never makes them look alike; short ones, and ones that differ early, as they are. */
export function cutApart(a, b, max) {
    const [x, y] = [a, b].map((text) => [...oneLine(text, Infinity)]);
    const cut = (from) => [x, y].map((text) => oneLine((from ? '\u2026' : '') + text.slice(from).join(''), max));
    const whole = cut(0);
    if (whole[0] !== whole[1] || x.join('') === y.join('')) return whole;
    return cut(x.findIndex((c, i) => c !== y[i]) < 0 ? Math.max(0, x.length - (max >> 1)) : Math.max(0, x.findIndex((c, i) => c !== y[i]) - (max >> 1)));
}

/** The same in quotes. A quotation mark inside would end the quotation, and what follows would read as AnnZarro's own words. */
export const quotedLine = (text, max) => `\u201c${oneLine(text, max).replace(/[\u201c-\u201f\u275d\u275e\u301d-\u301f\uff02]/g, '"')}\u201d`;
