/**
 * Text that is not ours in a line of ours: a name an agent, a dataset or a link chose.
 */

/** One short line of text that is not ours: control characters out, runs of space folded, cut to `max`. */
export function oneLine(text, max = 100) {
    const clean = String(text ?? '').replace(/[\p{C}\u2028\u2029]/gu, ' ').replace(/\s+/g, ' ').trim();       // every control, format (bidi, zero-width, tag, soft hyphen) and unassigned character, as the server's label does
    return clean.length > max ? `${clean.slice(0, max - 1)}\u2026` : clean;
}

/** The same in quotes. A quotation mark inside would end the quotation, and what follows would read as AnnZarro's own words. */
export const quotedLine = (text, max) => `\u201c${oneLine(text, max).replace(/[\u201c-\u201f\u275d\u275e\u301d-\u301f\uff02]/g, '"')}\u201d`;
