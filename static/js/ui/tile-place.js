/**
 * Put a panel's tile at a new place in the page's layout, in the DOM: the one synchronous step a drop is.
 *
 * The page is described as a working tree (ui/layout-dom.js describe), the pure move is computed on it
 * (utils/layout-tree.js placeTile) and the page is reconciled to the result: the tile is TRANSPORTED, never closed and
 * rebuilt, so its panel object, listeners, observers, load scope and requests in flight stay as they are, and nothing awaits
 * between taking the tile out and putting it in (a draw that finds its plot detached abandons itself without an error). Where
 * the browser has Element.moveBefore the move keeps focus, scroll positions and animations; otherwise insertBefore is used
 * and the scroll positions and the focus are put back afterwards.
 *
 * It never goes through closePanel, replacePanel or restoreLayout.
 */
import { describe, reconcile } from './layout-dom.js';
import { placeTile } from '../utils/layout-tree.js';
import * as LayoutMotion from '../utils/layout-motion.js';

/** The page's layout as a working tree (ui/layout-dom.js describe). */
export const describeLayout = describe;

/** A move builds nothing: every panel and chooser it needs is on the page. */
const NOTHING_NEW = () => { throw new Error('a move builds nothing'); };

/**
 * Move a tile to a place. One synchronous step.
 * @param {HTMLElement} container - the tile container
 * @param {HTMLElement} tile - the tile to move
 * @param {Object} place - {beside, side} | {replace: path} | {row: index} (utils/layout-tree.js)
 * @param {{hierarchy: Object[]}} layout - describeLayout, taken before the move
 * @returns {boolean} whether the tile was moved
 */
export function placeTileInDom(container, tile, place, layout) {
    const next = placeTile(layout.hierarchy, tile.dataset.tileId, place);
    if (!next) return false;
    LayoutMotion.capture();
    reconcile(container, next, { makeTile: NOTHING_NEW, makeChooser: NOTHING_NEW });
    return true;
}
