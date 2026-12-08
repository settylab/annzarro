/**
 * Layout Manager module for AnnZarro
 * Handles layout hierarchy, state management, and restoration
 * 
 * This module implements a tiling window manager approach where:
 * 1. Panels always use their maximum available space
 * 2. Resizing happens by moving separation lines (handles)
 * 3. Closing a panel removes its divider with no trace
 * 4. The bottom always has a selection tile for adding new panels
 */
import * as LayoutMotion from './utils/layout-motion.js';
import * as LayoutDom from './ui/layout-dom.js';
import * as LayoutTree from './utils/layout-tree.js';
import { morph, heavyAround } from './utils/view-motion.js';
import { fitPlot } from './panels/plot-utilities/listeners.js';

const LayoutManager = (function() {
    // Constants
    const has = (el, cls) => !!el && el.classList.contains(cls);
    
    // Private variables
    let _addTileCallback = null;
    
    /**
     * Initialize the layout manager
     * @param {Function} addTileCallback - Callback to create a selection tile
     */
    function init(addTileCallback) {
        _addTileCallback = addTileCallback;
        
        // one listener for every split handle (ui/layout-dom.js)
        LayoutDom.installSplitDrag(document);
        
        console.log('Layout Manager initialized');
    }
    
    /** The panes of a split container: its own children, not every pane below it (ui/layout-dom.js). */
    const childPanes = LayoutDom.childPanes;

    /** The saved form of a row, a tile, a chooser or a split container (ui/layout-dom.js). */
    const buildLayoutHierarchy = LayoutDom.buildHierarchy;

    /** Make the page show a layout: panels already on it are moved in, `createTileElement(id)` builds the others. */
    function reconcileLayout(container, hierarchy, createTileElement) {
        return LayoutDom.reconcile(container, hierarchy, { makeTile: createTileElement, makeChooser: _addTileCallback || (() => {}) });
    }

    /** A panel that is not on the page cannot be reconciled in by a split or a close: those only rearrange what is there. */
    const NO_NEW_TILES = (id) => { throw new Error(`layout: no panel ${id} on the page`); };

    let _fits = [];   // the fits the last change started (a view transition waits for them)

    /**
     * Fit the plots to the boxes the change has just given them, at once and once, instead of at their resize observer's turn
     * (the plot showed its old picture, too tall or too wide for the new box, until then). In a view transition every plot is
     * fitted here: its new picture is taken when the change ends. Otherwise only a plot whose box got smaller: one that grew is
     * clipped to its old size while the layout motion eases and is fitted when it ends, and a fit in the middle of the motion
     * would take the frames the motion needs.
     */
    function fitPlots() {
        const all = LayoutMotion.isHeld();
        const smaller = (gd) => {
            const full = gd._fullLayout;
            const style = window.getComputedStyle(gd);
            return !full || parseFloat(style.width) < full.width - 1 || parseFloat(style.height) < full.height - 1;
        };
        _fits = [...document.querySelectorAll('.js-plotly-plot')].filter(gd => all || smaller(gd)).map(fitPlot);
    }

    /** The hierarchy's chooser node that has no element yet: the one an operation just made. */
    function _newChooser(nodes) {
        for (const node of nodes) {
            if (node.type === 'selector' && !node.cid) return node;
            const inner = node.children && _newChooser(node.children);
            if (inner) return inner;
        }
        return null;
    }

    /**
     * Split a panel (the buttons, H and V, "open beside"): a chooser opens beside it (side by side) or below it. A stacked split
     * of a panel as wide as the page is a new row below it; on the last row the bottom chooser is that place already.
     * @param {HTMLElement} container - unused, kept for the callers
     * @param {HTMLElement} element - the panel's tile
     * @param {'horizontal'|'vertical'} direction
     * @returns {{secondPane: ?HTMLElement, bottom?: true}} the element holding the new chooser (a pane, or a chooser row); none and
     *   `bottom` when the bottom chooser is the place below the panel already
     */
    function createSplit(container, element, direction) {
        const root = element.closest('.tile-container');
        const layout = LayoutDom.describe(root);
        const next = LayoutTree.splitAt(layout.hierarchy, element.dataset.tileId, direction);
        if (!next) return { secondPane: null };
        if (!Array.isArray(next)) return { secondPane: null, bottom: true };
        LayoutMotion.capture();
        const { placed } = LayoutDom.reconcile(root, next, { makeTile: NO_NEW_TILES, makeChooser: _addTileCallback });
        fitPlots();
        const secondPane = placed.get(_newChooser(next)) || null;
        // the row eases to its new height; a pane beside opens from zero width
        if (secondPane && direction !== 'vertical') LayoutMotion.capture({ slideIn: secondPane });
        return { secondPane };
    }

    /**
     * Close a panel, or a pane's chooser: the siblings take the room, a stack left alone in its row becomes rows, a row with no
     * panel goes. The page is made to show the layout without it (ui/layout-dom.js reconcile).
     * @param {HTMLElement} element - the tile or chooser (or its pane)
     */
    function closePanel(element) {
        // Don't close selection tiles, especially not the welcome tile
        if (element.dataset.isBottomSelector === 'true') return;
        const leaf = has(element, 'split-pane') ? element.querySelector('.tile, .tile-selector') || element : element;
        const root = leaf.closest('.tile-container');
        // a bare tile (PanelManager.createPanel without a row) is no part of the rows: it just goes
        if (root && leaf.parentElement === root) { leaf.remove(); return; }
        const layout = root ? LayoutDom.describe(root) : null;
        const chooser = layout && layout.choosers.find((c) => c.el === leaf);
        const next = layout && LayoutTree.removeLeaf(layout.hierarchy, chooser ? chooser.path : leaf.dataset.tileId);
        if (!next) { leaf.remove(); return; }
        // a sibling beside widens into the room
        const pane = leaf.closest('.split-pane');
        const split = pane && pane.parentElement;
        const sibling = split && split.dataset.splitDirection !== 'vertical'
            ? LayoutDom.childPanes(split).find((p) => p !== pane) : null;
        LayoutMotion.capture({ widen: sibling ? sibling.children[0] : null, flip: true });
        LayoutDom.reconcile(root, next, { makeTile: NO_NEW_TILES, makeChooser: _addTileCallback });
        fitPlots();
    }

    const createPanelWrapper = LayoutDom.panelWrapper;

    /**
     * Creates a panel with a simple horizontal resizer, keeping the welcome tile
     * @param {HTMLElement} container - The container element  
     * @param {HTMLElement} selectionTile - The selection tile element
     * @param {Function} createPanelCallback - Function to create the panel
     * @param {string} panelType - The type of panel to create
     * @param {Object} panelConfig - Optional panel configuration
     * @returns {Object} - The created panel instance
     */
    function createPanelWithSelectionTile(container, selectionTile, createPanelCallback, panelType, panelConfig = {}) {
        // Check if container is a split pane - we'll track this for later
        const isInSplitPane = container.classList.contains('split-pane');
        
        // If we're in a split pane, we'll mark this information on the panel
        if (isInSplitPane) {
            console.log('Creating panel in a split pane');
        }
        // Create a wrapper div that won't be replaced, with its height handle
        const panelWrapper = createPanelWrapper(container, selectionTile);
        
        // Create a panel element inside the wrapper
        const panelElement = document.createElement('div');
        panelElement.className = 'tile';
        panelElement.style.width = '100%';
        
        // Add panel to wrapper
        panelWrapper.appendChild(panelElement);
        
        // Mark if this is inside a split pane
        if (isInSplitPane) {
            panelElement.dataset.isInSplitPane = 'true';
            
            // For debugging: Find the split container and its parent wrapper relationship
            const splitContainer = container.closest('.split-container');
            if (splitContainer && splitContainer.dataset.parentWrapperId) {
                console.log(`This panel's split container belongs to wrapper: ${splitContainer.dataset.parentWrapperId}`);
            }
        }
        
        // Create the panel in the panel element
        const panel = createPanelCallback(panelType, panelConfig, panelElement);
        const panelId = panel.getId();
        
        // createPanel built its own .tile inside panelElement, so the page had
        // two nested .tile elements with the same data-tile-id (queries found
        // the outer one, which has no header of its own). Put the panel's tile
        // in the host's place.
        const innerTile = [...panelElement.children].find(c => c.classList && c.classList.contains('tile'));
        if (innerTile) {
            innerTile.style.width = '100%';
            innerTile.style.height = '';
            if (panelElement.dataset.isInSplitPane) innerTile.dataset.isInSplitPane = panelElement.dataset.isInSplitPane;
            panelWrapper.replaceChild(innerTile, panelElement);
        } else {
            panelElement.dataset.tileId = panelId;
        }
        const placed = innerTile || panelElement;
        panelWrapper.dataset.wrapperId = panelId;
        
        // Store a link to the split container's parent wrapper if applicable
        if (isInSplitPane) {
            const splitContainer = container.closest('.split-container');
            if (splitContainer && splitContainer.dataset.parentWrapperId) {
                // Store the parent wrapper ID directly on the panel element
                placed.dataset.parentWrapperId = splitContainer.dataset.parentWrapperId;
                console.log(`Panel's parent wrapper ID set to: ${placed.dataset.parentWrapperId}`);
            }
        }
        
        // We don't remove the welcome tile - it stays at the bottom
        
        return panel;
    }

    // Public API
    return {
        init,
        buildLayoutHierarchy,
        childPanes,
        reconcileLayout,
        animate: (change, near) => morph(change, () => Promise.all(_fits), { instant: () => heavyAround(near) }),
        createSplit,
        closePanel,
        createPanelWrapper,
        createPanelWithSelectionTile
    };
})();

// Export the module
export { LayoutManager };