/**
 * The `description` of a panel set (design 0.10.0, "Words for the story"): plain text, at most 2,000 characters, that says what the
 * set shows. It is kept by the server's cleaning (`clean_set`) and read here again before it is shown, because a set from a file, a
 * link or a dataset is somebody else's text. It is only ever shown as text (`textContent`), never as markup.
 */

/** The longest description kept, in characters (code points). The server's `MAX_DESCRIPTION_CHARS` is the same number. */
// export-unused-ok: the Node test holds it equal to the server's limit
export const MAX_DESCRIPTION_CHARS = 2000;

// control characters but the tab and the line breaks (the server removes the same set)
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g;

/**
 * The description as it is shown: text only (anything else gives ''), control characters removed, trimmed, cut to the limit.
 * @param {*} value
 * @returns {string}
 */
export function cleanDescription(value) {
    if (typeof value !== 'string') return '';
    const text = value.replace(CONTROL, '').trim();
    const points = Array.from(text);
    return points.length > MAX_DESCRIPTION_CHARS ? points.slice(0, MAX_DESCRIPTION_CHARS).join('') : text;
}
