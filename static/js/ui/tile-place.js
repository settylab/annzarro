/**
 * Put a panel's tile at a new place in the page's layout, in the DOM: the one synchronous step a drop is.
 *
 * The tile is TRANSPORTED, never closed and rebuilt: its panel object, listeners, observers, load scope and
 * requests in flight stay as they are, and nothing awaits between taking the tile out and putting it in
 * (a draw that finds its plot detached abandons itself without an error). Where the browser has
 * Element.moveBefore the move keeps focus, scroll positions and animations; otherwise insertBefore is used and
 * the scroll positions and the focus are put back afterwards.
 *
 * It never goes through closePanel, replacePanel or restoreLayout. The old place closes as a closed panel's does:
 * the sibling takes the room, and a row left with no panel but choosers goes. The result is the arrangement
 * utils/layout-tree.js placeTile computes; tests hold the two together.
 */

import { childPanes, describe, moveNode, panelWrapper } from './layout-dom.js';
import * as LayoutMotion from '../utils/layout-motion.js';

const HANDLE = '.split-handle[data-panel-handle="true"]';
const BOTTOM = '.tile-selector[data-is-bottom-selector="true"]';

/** The bottom chooser, or null. */
function bottomChooser(container) {
    return container.querySelector(`:scope > ${BOTTOM}`);
}

/** The page's layout as a working tree (ui/layout-dom.js describe). */
export const describeLayout = describe;

/** A split of two panes with its handle, in the DOM and not yet in the layout: what createSplit makes, with no chooser. */
function makeSplit(direction) {
    const container = document.createElement('div');
    container.className = `split-container split-${direction}`;
    container.style.flexDirection = direction === 'vertical' ? 'column' : 'row';
    container.dataset.splitDirection = direction;
    const pane = () => {
        const el = document.createElement('div');
        el.className = 'split-pane';
        el.style.flex = '50';
        el.dataset.flexPercentage = '50';
        return el;
    };
    const first = pane();
    const second = pane();
    const handle = splitHandle(direction, first, second);
    container.append(first, handle, second);
    return { container, first, second, handle };
}

function splitHandle(direction, first, second) {
    const handle = document.createElement('div');
    handle.className = `split-handle ${direction === 'vertical' ? 'horizontal' : 'vertical'}`;
    handle.dataset.isSplitHandle = 'true';
    return handle;
}

const directionOf = (side) => (side === 'left' || side === 'right' ? 'horizontal' : 'vertical');
const goesFirst = (side) => side === 'left' || side === 'top';

/** Two panels of one split trade places; the direction follows the side. Each pane keeps its share. */
function swapSiblings(split, tilePane, targetPane, side) {
    const direction = directionOf(side);
    const [first, second] = goesFirst(side) ? [tilePane, targetPane] : [targetPane, tilePane];
    const oldHandle = [...split.children].find((c) => c.classList.contains('split-handle'));
    if (split.dataset.splitDirection !== direction) {
        split.dataset.splitDirection = direction;
        split.className = `split-container split-${direction}`;
        split.style.flexDirection = direction === 'vertical' ? 'column' : 'row';
    }
    const handle = splitHandle(direction, first, second);
    oldHandle.remove();
    moveNode(first, split, split.firstElementChild);
    split.insertBefore(handle, second);
    moveNode(second, split, null);
}

/** After the tile left a pane: the split it shared gives way to the other pane's content, as closing does. */
function collapsePane(pane) {
    const split = pane.parentElement;
    if (!split || !split.classList.contains('split-container')) return;
    const other = childPanes(split).find((p) => p !== pane);
    const parent = split.parentElement;
    const content = other ? [...other.children] : [];
    LayoutMotion.capture({ widen: split.dataset.splitDirection === 'vertical' ? null : content[0] || null });
    for (const child of content) moveNode(child, parent, split);
    split.remove();
    if (parent.classList.contains('panel-wrapper')) {
        const kept = content.find((c) => c.classList.contains('tile') || c.classList.contains('tile-selector'));
        if (kept) kept.style.height = '';
    }
}

function removeRow(wrapper) {
    const handle = wrapper.nextElementSibling;
    if (handle && handle.matches(HANDLE)) handle.remove();
    wrapper.remove();
}

/**
 * Move a tile to a place. One synchronous step.
 * @param {HTMLElement} container - the tile container
 * @param {HTMLElement} tile - the tile to move
 * @param {Object} place - {beside, side} | {replace: path} | {row: index} (utils/layout-tree.js)
 * @param {{choosers?: {path: number[], el: HTMLElement}[], rows?: HTMLElement[]}} layout - describeLayout, taken before the move
 * @returns {boolean} whether the tile was moved
 */
export function placeTileInDom(container, tile, place, layout) {
    const from = tile.parentElement;
    const oldWrapper = tile.closest('.panel-wrapper');
    if (!from || !oldWrapper) return false;
    const alone = from === oldWrapper;
    const rowHeight = alone ? parseFloat(oldWrapper.style.getPropertyValue('--panel-height')) : 0;

    LayoutMotion.capture();
    if (place.beside !== undefined) {
        const target = container.querySelector(`.tile[data-tile-id="${CSS.escape(place.beside)}"]`);
        if (!target || target === tile) return false;
        const pane = from.classList.contains('split-pane') ? from : null;
        const targetPane = target.parentElement;
        if (pane && targetPane !== pane && targetPane.classList.contains('split-pane') && targetPane.parentElement === pane.parentElement) {
            swapSiblings(pane.parentElement, pane, targetPane, place.side);
            return true;
        }
        const split = makeSplit(directionOf(place.side));
        const [first, second] = goesFirst(place.side) ? [tile, target] : [target, tile];
        targetPane.insertBefore(split.container, target);
        moveNode(first, split.first);
        moveNode(second, split.second);
    } else if (place.replace !== undefined) {
        const chooser = ((layout && layout.choosers) || []).find((c) => c.path.join('.') === place.replace.join('.'));
        if (!chooser || !container.contains(chooser.el)) return false;
        moveNode(tile, chooser.el.parentElement, chooser.el);
        chooser.el.remove();
    } else if (place.row !== undefined) {
        const before = ((layout && layout.rows) || [])[place.row] || bottomChooser(container);
        const wrapper = panelWrapper(container, before, rowHeight > 0 ? rowHeight : undefined);
        wrapper.dataset.wrapperId = tile.dataset.tileId;
        moveNode(tile, wrapper);
    } else {
        return false;
    }

    // the old place closes: its row when the tile was alone in it, else its pane (the sibling takes the room)
    if (alone) removeRow(oldWrapper);
    else if (container.contains(from) && from.classList.contains('split-pane') && !from.children.length) collapsePane(from);
    // a row left with choosers only goes too
    if (container.contains(oldWrapper) && !oldWrapper.querySelector('.tile')) removeRow(oldWrapper);

    tile.style.width = '100%';
    if (tile.closest('.split-pane')) tile.dataset.isInSplitPane = 'true';
    else delete tile.dataset.isInSplitPane;
    return true;
}
