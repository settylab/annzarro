/**
 * "Loading part 3..." over every open panel while other cells are read.
 *
 * A subset change (a part step, the dialog's Apply) reads the new cells' indices and names before any panel starts its own load,
 * which on a very large dataset takes tens of seconds with the old plot unchanged and no sign that anything happens. This puts
 * the loading display (utils/wait.js) on every tile at once, with the text and a Cancel button; the panel under it stays as it is, and says it in its bottom bar.
 *
 * It touches only the tiles' DOM, not the panels: a panel opened or closed meanwhile is not harmed, and the panels' own loading
 * displays take over when they start.
 */
import { wait } from './wait.js';

const KEY = 'subset';

function tiles(root, concerned = null) {
    const all = Array.from((root || document).querySelectorAll('.tile-content'));
    return concerned ? all.filter(concerned) : all;
}

/**
 * Mark every tile as waiting for other cells.
 * @param {string} text - e.g. "Loading part 3..."
 * @param {() => void} [onCancel] - the Cancel button
 * @param {Document|HTMLElement} [root]
 * @param {(tile: HTMLElement) => boolean} [concerned] - the tiles other cells change; all when omitted
 * @returns {number} tiles marked
 */
export function showSubsetLoading(text, onCancel = null, root = null, concerned = null) {
    const marked = tiles(root, concerned);
    for (const tile of marked) wait(tile, { text, ...(onCancel ? { cancel: onCancel } : {}) }, KEY);
    return marked.length;
}

/** Take the mark off every tile. */
export function hideSubsetLoading(root = null) {
    for (const tile of tiles(root)) wait(tile, null, KEY);
}
