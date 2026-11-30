/**
 * The size a manual order of groups adds to a share link: its keys' JSON deflated, in kB, at least 1 (category-order UX 2.3).
 * Shared by the grouping's own moves and the "Use this order in the grouping" of a plot.
 */

/**
 * @param {string[][]} keys - the group keys of the list
 * @returns {Promise<number>}
 */
export async function linkKb(keys) {
    const json = new TextEncoder().encode(JSON.stringify(keys));
    let bytes = json.length;
    if (typeof CompressionStream === 'function') {
        try {
            const out = new Response(new Blob([json]).stream().pipeThrough(new CompressionStream('deflate-raw')));
            bytes = (await out.arrayBuffer()).byteLength;
        } catch { /* the size of the text stands */ }
    }
    return Math.max(1, Math.round(bytes / 1000));
}

/** More keys than this and the message says what the list adds to a link. */
export const LIST_NOTICE_KEYS = 500;
