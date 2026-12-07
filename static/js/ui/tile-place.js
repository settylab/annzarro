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

// The layout manager is handed in (installPanelMove): a ui module does not import a root module.
let LayoutManager = null;

/** Give this module the layout manager it builds splits and rows with. */
export function useLayoutManager(manager) { LayoutManager = manager; }
import * as LayoutMotion from '../utils/layout-motion.js';

const HANDLE = '.split-handle[data-panel-handle="true"]';
const BOTTOM = '.tile-selector[data-is-bottom-selector="true"]';

/** The bottom chooser, or null. */
function bottomChooser(container) {
    return container.querySelector(`:scope > ${BOTTOM}`);
}

const contentOf = (wrapper) => [...wrapper.children].find((c) =>
    c.classList.contains('split-container') || c.classList.contains('tile') || c.classList.contains('tile-selector'));

/**
 * The layout as the saved form has it, and the pane choosers with their paths.
 * @param {HTMLElement} container - the tile container
 * @returns {{hierarchy: Object[], choosers: {path: number[], el: HTMLElement}[], rows: HTMLElement[]}}
 *   rows: the element of each row node, by its index in the hierarchy
 */
export function describeLayout(container) {
    const hierarchy = [];
    const choosers = [];
    const rows = [];
    const walk = (el, path) => {
        if (!el) return;
        if (el.classList.contains('tile-selector')) { choosers.push({ path, el }); return; }
        if (!el.classList.contains('split-container')) return;
        LayoutManager.childPanes(el).forEach((pane, i) => walk(pane.children[0], path.concat(i)));
    };
    for (const child of container.children) {
        const node = LayoutManager.buildLayoutHierarchy(child);
        if (!node) continue;
        const path = [hierarchy.length];
        hierarchy.push(node);
        if (child.classList.contains('panel-wrapper')) { rows.push(child); walk(contentOf(child), path); }
        else rows.push(child);
    }
    return { hierarchy, choosers, rows };
}

/** A scroll offset or the focus, kept across an insertBefore (a removal resets both). */
function snapshot(node) {
    const scrolls = [];
    for (const el of [node, ...node.querySelectorAll('*')]) {
        if (el.scrollTop || el.scrollLeft) scrolls.push([el, el.scrollTop, el.scrollLeft]);
    }
    const active = document.activeElement;
    return { scrolls, focus: active && node.contains(active) ? active : null };
}

function restore({ scrolls, focus }) {
    for (const [el, top, left] of scrolls) { el.scrollTop = top; el.scrollLeft = left; }
    if (focus && document.contains(focus) && document.activeElement !== focus) focus.focus({ preventScroll: true });
}

/** Move a node to a parent before a reference node (null: at the end), keeping what a removal would lose. */
function moveNode(node, parent, ref = null) {
    if (node === ref || (node.parentElement === parent && node.nextSibling === ref)) return;
    if (typeof parent.moveBefore === 'function') {
        try { parent.moveBefore(node, ref); return; } catch { /* not movable here: insert it */ }
    }
    const saved = snapshot(node);
    parent.insertBefore(node, ref);
    restore(saved);
}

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
    LayoutManager.setupResizableHandle(handle, first, second, direction);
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
    const other = LayoutManager.childPanes(split).find((p) => p !== pane);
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
        const wrapper = LayoutManager.createPanelWrapper(container, before, rowHeight > 0 ? rowHeight : undefined);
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
