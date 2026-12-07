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

const LayoutManager = (function() {
    // Constants
    const DEFAULT_SPLIT_RATIO = 50;
    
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

    /**
     * Creates a new split in the container
     * @param {HTMLElement} container - The container to split
     * @param {HTMLElement} element - The element being split
     * @param {string} direction - Split direction ('horizontal' or 'vertical')
     * @returns {Object} - Object containing the created panes
     */
    function createSplit(container, element, direction) {
        // Check if this split is happening within a panel wrapper
        const isInsidePanelWrapper = container.classList.contains('panel-wrapper') || 
                                     container.closest('.panel-wrapper') !== null;
        
        // Create the split container
        const splitContainer = document.createElement('div');
        
        if (direction === 'vertical') {
            splitContainer.className = 'split-container split-vertical';
            splitContainer.style.flexDirection = 'column';
        } else {
            splitContainer.className = 'split-container split-horizontal';
            splitContainer.style.flexDirection = 'row';
        }
        
        splitContainer.dataset.splitDirection = direction;
        
        // Create the two panes
        const firstPane = document.createElement('div');
        firstPane.className = 'split-pane';
        firstPane.style.flex = DEFAULT_SPLIT_RATIO;
        firstPane.dataset.flexPercentage = DEFAULT_SPLIT_RATIO;
        
        const handle = document.createElement('div');
        handle.className = `split-handle ${direction === 'vertical' ? 'horizontal' : 'vertical'}`;
        // Explicitly mark this as a split handle, not a panel height handle
        handle.dataset.isSplitHandle = 'true';
        
        const secondPane = document.createElement('div');
        secondPane.className = 'split-pane';
        secondPane.style.flex = DEFAULT_SPLIT_RATIO;
        secondPane.dataset.flexPercentage = DEFAULT_SPLIT_RATIO;
        
        // The row eases to its new height; a pane beside opens from zero width
        LayoutMotion.capture({ slideIn: direction === 'vertical' ? null : secondPane });

        // Replace the element with the split container
        container.insertBefore(splitContainer, element);
        container.removeChild(element);
        
        // Add the element to the first pane
        firstPane.appendChild(element);
        
        // Create a selection tile in the second pane
        if (_addTileCallback) {
            _addTileCallback(secondPane);
        }
        
        // Assemble the split container
        splitContainer.appendChild(firstPane);
        splitContainer.appendChild(handle);
        splitContainer.appendChild(secondPane);
        
        // If splitting a panel inside a wrapper, mark the split container as part of the wrapper
        if (isInsidePanelWrapper) {
            // Find the wrapper
            const panelWrapper = container.classList.contains('panel-wrapper') ? 
                                container : container.closest('.panel-wrapper');
            
            if (panelWrapper && panelWrapper.dataset.panelWrapper === 'true') {
                // Just track the relationship to know which wrapper this split belongs to
                const wrapperId = panelWrapper.dataset.wrapperId;
                splitContainer.dataset.parentWrapperId = wrapperId;
                
                console.log(`Split created in wrapper with ID: ${wrapperId}`);
            }
        }
        
        return {
            container: splitContainer,
            firstPane,
            secondPane,
            handle
        };
    }
    
    /**
     * Closes a panel and properly cleans up all related elements
     * @param {HTMLElement} element - The element to close (can be a tile, pane, or other container)
     */
    function closePanel(element) {
        // Don't close selection tiles, especially not the welcome tile
        if (element.dataset.isBottomSelector === 'true') {
            return;
        }
        
        // Find the actual tile element if we're given a pane
        let tileElement = element;
        if (element.classList.contains('split-pane')) {
            const tile = element.querySelector('.tile, .tile-selector');
            if (tile) {
                tileElement = tile;
            } else {
                tileElement = element;
            }
        }
        
        const container = document.querySelector('.tile-container');

        // Find the panel wrapper that directly contains this tile
        const panelWrapper = tileElement.closest('.panel-wrapper');
        
        // Find the parent pane of this tile (if it's in a split)
        const parentPane = tileElement.closest('.split-pane');
        
        // remove associated split handle
        if (panelWrapper && !parentPane) {
            // Look for the immediate next sibling of panelWrapper that is a split-handle with the expected attribute.
            const nextSibling = panelWrapper.nextElementSibling;
            if (nextSibling && nextSibling.matches('.split-handle[data-panel-handle="true"]')) {
              nextSibling.remove();
            }
            panelWrapper.remove();
          }
          
          if (!parentPane) {
            // Not in a split, just remove it
            tileElement.remove();
            
            // Check if there are any remaining panels
            const remainingPanels = container.querySelectorAll('.tile');
            
            // If no panels left, remove all height handles
            if (remainingPanels.length === 0) {
                //const heightHandles = container.querySelectorAll('.split-handle[data-panel-handle="true"]');
                const heightHandles = container.querySelectorAll('.split-handle, .panel-wrapper');
                heightHandles.forEach(handle => handle.remove());
            }
            return;
        }
        
        // Find the split container
        const splitContainer = parentPane.parentElement;
        if (!splitContainer || !splitContainer.classList.contains('split-container')) {
            tileElement.remove();
            return;
        }
        
        // Find the other pane in this split
        const otherPane = childPanes(splitContainer)
            .find(pane => pane !== parentPane);
        
        // Get the container parent
        let containerParent = splitContainer.parentElement;

        if (!containerParent) {
            tileElement.remove();
            return;
        }
        
        // Move all content from the other pane to the parent container
        const otherPaneContents = Array.from(otherPane.children);
        // The row eases to its new height; a sibling beside widens into the space
        LayoutMotion.capture({ widen: splitContainer.dataset.splitDirection === 'vertical'
            ? null : otherPaneContents[0] || null });
        otherPaneContents.forEach(child => {
            containerParent.insertBefore(child, splitContainer);
        });
        
        // Remove the split container with both panes and the handle
        splitContainer.remove();

        // Check if containerParent is wrapping a panel-wrapper
        if (containerParent.classList.contains('panel-wrapper')) {
            // Look for an alternative tile in otherPaneContents.
            const otherTile = otherPaneContents.find(child =>
                child.classList.contains('tile') || child.classList.contains('tile-selector')
              );
            // make the otherTile use the whole hight of the wrapper
            if (otherTile) {
                otherTile.style.height = '';
            }
        }

        // Remove all empty wrappers, even if it contains only tile-selectors
        // until we find a regular tile (starting from the bottom).
        const mainContainer = document.querySelector('.tile-container');
        if (mainContainer) {
            // Get all panel wrappers as an array, then reverse (process from bottom-most to top-most)
            const wrappers = Array.from(mainContainer.querySelectorAll('.panel-wrapper'));
            let encounteredRegularWrapper = false; // Indicates we've encountered a wrapper containing a regular .tile

            wrappers.reverse().forEach(wrapper => {
                // Check if the wrapper contains a regular tile (.tile) and/or a selection tile (.tile-selector)
                const hasTile = wrapper.querySelector('.tile') !== null;
                const hasTileSelector = wrapper.querySelector('.tile-selector') !== null;

                if (!encounteredRegularWrapper) {
                // For wrappers from the bottom until we find one that also contains a .tile:
                    if (!hasTile) {
                        // This wrapper contains only selection tiles – remove it and its immediate handle if present.
                        const nextSibling = wrapper.nextElementSibling;
                        if (nextSibling && nextSibling.classList.contains('split-handle')) {
                            nextSibling.remove();
                        }
                        wrapper.remove();
                    } else {
                        // We found a wrapper that has a regular .tile; mark that we should now be less aggressive
                        encounteredRegularWrapper = true;
                    }
                } else {
                    // Once we've encountered a regular wrapper, remove any wrapper that contains neither a .tile nor a .tile-selector.
                    if (!hasTile && !hasTileSelector) {
                        const nextSibling = wrapper.nextElementSibling;
                        if (nextSibling  && nextSibling.classList.contains('split-handle')) {
                            nextSibling.remove();
                        }
                        wrapper.remove();
                    }
                }
            });

            // If no panel wrappers remain, remove all height handles.
            if (mainContainer.querySelectorAll('.panel-wrapper').length === 0) {
                const heightHandles = mainContainer.querySelectorAll('.split-handle');
                heightHandles.forEach(handle => handle.remove());
            }
        }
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
        createSplit,
        closePanel,
        createPanelWrapper,
        createPanelWithSelectionTile
    };
})();

// Export the module
export { LayoutManager };