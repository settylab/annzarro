/**
 * Panel Manager module for AnnZarro
 * Manages the tile-based panel system
 * 
 * This module has been refactored to:
 * 1. Use responsive layouts with flex for better resizing
 * 2. Improve session saving/restoration with proper hierarchy tracking
 * 3. Fix split functionality to correctly handle horizontal/vertical arrangements
 * 4. Reduce code duplication and improve structure
 */
import { LayoutManager } from './layout-manager.js';
import { SelectionTile } from './selection-tile.js';
import { Config } from './config.js';
import { VIEW_SCHEMA_VERSION, panelTypeFromTileId, collectTileIds, serializableConfig } from './utils/deeplink.js';
import { setControlsVisible, controlsElementOf } from './utils/controls-visibility.js';
import { notifyEach } from './utils/notify-panels.js';
import { askPolicy } from './utils/ask-policy.js';
import { createPlaceholderPanel } from './utils/placeholder-panel.js';
import { Policy } from './policy.js';
import * as LayoutMotion from './utils/layout-motion.js';
import { viewOf } from './utils/url-history.js';
import { dropSkeleton, panelReady } from './utils/load-progress.js';
import { orientRange, isFlipped, autorangeValue } from './panels/plot-utilities/plot-make-helper.js';
import { TableResolver } from './utils/table-resolver.js';
import { attachCloseMenu } from './ui/close-menu.js';
import { referencesTo } from './utils/panel-references.js';
import { isSafeId, layoutWithSafeIds } from './utils/escape-html.js';
import { installPanelMove, movePanel } from './ui/panel-move.js';
import { installTileMoreMenu } from './ui/tile-more-menu.js';

const PanelManager = (function() {
    // Private variables
    const _panels = new Map(); // All panels by ID
    const _panelsByType = new Map(); // Panels by type
    const _activePanels = new Set(); // Currently open panels
    const _panelTypes = new Map(); // Panel types (constructors)
    const UNFOLDABLE_TYPES = new Set(['gene-signature', 'cell-grouping']); // editors: no Hide Controls
    
    // References to DOM elements
    let _container = null;
    let _welcomeSelectionTile = null;

    // How long the autosave "restoring previous panel set" spinner may stay up
    // before we give up and fall back to the Welcome screen (ms). Generous enough
    // for a legitimate large-session restore, short enough that a stalled restore
    // doesn't strand the user on an infinite spinner.
    const _RESTORE_FALLBACK_MS = 20000;
    
    /**
     * Initialize the panel manager
     * @param {string} containerId - ID of the container element
     * @param {Object} options - Optional configuration options
     * @param {boolean} options.hasAutosave - Whether there's an autosave session
     */
    function init(containerId, options = {}) {
        _container = document.getElementById(containerId);
        
        if (!_container) {
            console.error(`Container element with ID "${containerId}" not found.`);
            return;
        }
        
        // moving a panel: delegated listeners on the document, so they outlive every layout restore
        installPanelMove({ container: _container, reveal: revealPanel });
        installTileMoreMenu();
        
        // Set up event listener for tableFiltered events to update relevant plots
        document.addEventListener('tableFiltered', (event) => {
            if (event.detail && event.detail.id) {
                const tableId = event.detail.id;
                
                // Find all panels that use this table as a filter
                _activePanels.forEach(panel => {
                    const config = panel.getConfig && panel.getConfig();
                    if (config && config.tableFilter === tableId) {
                        // Call onDataUpdate with tableChanged event type
                        if (panel.onDataUpdate) {
                            panel.onDataUpdate('tableChanged');
                        }
                    }
                });
            }
        });
        
        // Initialize the LayoutManager with a callback to create selection tiles
        LayoutManager.init((parentElement) => {
            new SelectionTile({
                container: parentElement,
                variant: "pane",
                panels: _panels,
                activePanels: _activePanels,
                layoutManager: LayoutManager,
                createPanel: createPanel,
                panelsByType: _panelsByType,
                generateUniqueName: _generateUniqueName
            });
        });
        
        // If there's an autosave session, show a welcome tile with loading indication
        if (options.hasAutosave) {
            _welcomeSelectionTile = new SelectionTile({
                container: _container,
                variant: "welcome",
                showSessions: false,  // Don't show sessions section
                panels: _panels,
                activePanels: _activePanels,
                layoutManager: LayoutManager,
                createPanel: createPanel,
                panelsByType: _panelsByType,
                generateUniqueName: _generateUniqueName,
                sessionManager: window.sessionManager
            });
            
            // Customize the welcome tile to indicate autosave is loading
            const header = _welcomeSelectionTile.tileSelector.querySelector('.tile-selection-header');
            if (header) {
                header.innerHTML = `
                    <h2>Loading Dataset and Autosaved Panels</h2>
                    <p><div class="spinner-border spinner-border-sm text-primary me-2" role="status">
                        <span class="visually-hidden">Loading...</span>
                    </div> Your previous panel set is being restored...</p>
                `;
            }

            // Safety net: a restore that never resolves (stalled fetch, a swallowed
            // error, or a corrupt autosave that opens nothing) must not pin this
            // spinner forever. After a generous window, fall back to the Welcome
            // screen if still nothing has opened. ensureWelcomeFallback is a no-op
            // once any panel exists, so a normal restore is unaffected.
            setTimeout(() => ensureWelcomeFallback(), _RESTORE_FALLBACK_MS);
        }
        // Otherwise show the standard welcome tile
        else {
            _welcomeSelectionTile = new SelectionTile({
                container: _container,
                variant: "welcome",
                showSessions: true,
                panels: _panels,
                activePanels: _activePanels,
                layoutManager: LayoutManager,
                createPanel: createPanel,
                panelsByType: _panelsByType,
                generateUniqueName: _generateUniqueName,
                sessionManager: window.sessionManager
            });
        }
    }
    
    /**
     * Register a panel type
     * @param {string} type - Panel type identifier
     * @param {Function} constructor - Panel constructor function
     */
    function registerPanelType(type, constructor) {
        _panelTypes.set(type, constructor);
        _panelsByType.set(type, new Set());
        
        // No longer need to initialize counters
    }
    
    
    
    /**
     * Generate a unique name to avoid collisions
     * @param {string} baseName - Original name
     * @param {string} [type] - Optional type for more specific naming
     * @returns {string} - Unique name
     * @private
     */
    function _generateUniqueName(baseName, type = null) {
        if (!baseName) {
            // a new panel's title: the type's own word for one ("Grouping 1") where it has one, else its label
            const info = type ? Config.panelTypeInfo(type) : null;
            baseName = type ? `${(info && info.title) || _formatPanelType(type)} 1` : 'Panel 1';
        }
        const existingNames = new Set();
        _panels.forEach(panel => {
            existingNames.add(panel.getTitle());
        });
        
        // If the base name doesn't exist, use it
        if (!existingNames.has(baseName)) {
            return baseName;
        }
        
        // Check if the base name ends with a number
        const match = baseName.match(/^(.*?)\s*(\d+)$/);
        let counter = 1;
        let cleanBaseName = baseName;

        if (match) {
            cleanBaseName = match[1].trim(); // Extract the base name without the number and trim
            counter = parseInt(match[2], 10); // Use the extracted number as the starting counter
        }
        let newName = `${cleanBaseName} ${counter}`;
        
        while (existingNames.has(newName)) {
            counter++;
            newName = `${cleanBaseName} ${counter}`;
        }
        
        return newName;
    }
    
    
    /**
     * Create a new panel
     * @param {string} type - Panel type
     * @param {Object} config - Optional configuration
     * @param {HTMLElement} [targetContainer] - Optional container to place the panel in
     * @returns {Object} - The created panel instance
     */
    function createPanel(type, config = {}, targetContainer = null) {
        if (!_panelTypes.has(type)) {
            if (!Config.isReservedPanelType(type)) console.error(`Unknown panel type: ${type}`);
            return null;
        }
        
        // Generate a unique ID for the panel
        // If config.id is provided:
        //   - If it's from a reopened panel, use it exactly as is to maintain references
        //   - Otherwise, generate a new ID based on current time
        let id;
        if (config.id) {
            // Check if this is a reopened panel (has the expected type prefix)
            // an id becomes part of element ids, attributes and selectors, so one that carries
            // anything but letters, digits, "_" and "-" is never reused
            if (config.id.startsWith(type) && isSafeId(config.id)) {
                id = config.id; // Keep the exact same ID for reopened panels
            } else {
                id = `${type}-${Date.now()}`;
            }
        } else {
            id = `${type}-${Date.now()}`;
        }
        
        // Create tile element
        const tileElement = _createTileElement(id);
        
        // Determine where to add the tile
        const container = targetContainer || _container;
        
        // Check if we're replacing a tile selector
        const tileSelector = container.querySelector('.tile-selector');
        if (tileSelector) {
            // Only replace non-bottom selectors
            if (!tileSelector.dataset.isBottomSelector) {
                // Replace the tile selector with the new tile; the row eases
                // from the chooser's height to the panel's
                LayoutMotion.capture();
                container.insertBefore(tileElement, tileSelector);
                tileSelector.remove();
            } else {
                // If this is a bottom selector, insert before it but don't remove it
                container.insertBefore(tileElement, tileSelector);
            }
        } else {
            // Just add the tile to the container
            container.appendChild(tileElement);
        }
        
        // Get the content container
        const contentContainer = tileElement.querySelector('.tile-content');
        
        // Create panel instance
        const Constructor = _panelTypes.get(type);
        const panelConfig = {
            id,
            title: config.title || _generateUniqueName(null, type),
            ...config
        };
        // a type the administrator disabled stands as a placeholder that keeps its settings
        const panel = Policy.panelEnabled(type)
            ? new Constructor(contentContainer, panelConfig)
            : createPlaceholderPanel(contentContainer, type, panelConfig, { disabled: true });
        
        // Store reference to the panel
        _panels.set(id, panel);
        _panelsByType.get(type).add(panel);
        _activePanels.add(panel);
        
        const titleInput = tileElement.querySelector('.tile-title');
        if (titleInput && panel.getTitle) {
            titleInput.value = panel.getTitle();
        }

        // Set up all event handlers
        _setupTileEventHandlers(tileElement, id);
        
        // Initialize the panel; a history step waits on initDone
        // aria-busy from now until it is drawn (or failed): a screen reader hears "busy", then the panel
        tileElement.setAttribute('aria-busy', 'true');
        const initial = panel.init();
        panel.initDone = Promise.resolve(initial).then(() => {}, error => {
            console.error(`Error initializing panel ${id}:`, error);
        }).then(() => { tileElement.removeAttribute('aria-busy'); panelReady(id); });
        
        // Apply control panel visibility if specified
        if (Object.prototype.hasOwnProperty.call(config, 'controlsVisible')) {
            _applyControlsVisible(tileElement, config.controlsVisible);
        }
        
        // Scroll the new panel into view
        setTimeout(() => {
            scrollTileIntoView(tileElement, 'start');
        }, 100);
        
        updateSourcePanelSelection();
        return panel;
    }

    /**
     * Materialize a panel directly into the layout, identical to an
     * interactively-created one.
     *
     * The interactive "add panel" flow (the welcome selection tile) routes
     * through LayoutManager.createPanelWithSelectionTile, which wraps the tile in
     * a sized `.panel-wrapper` (fixed height) plus a horizontal `.split-handle`
     * wired for vertical resizing. Callers that create panels programmatically
     * (e.g. deep-link `view=` materialization) MUST use this so the panel gets
     * the same wrapper, resize handle, and a sized parent — the plot's
     * ResizeObserver relies on that parent to autosize Plotly correctly.
     *
     * Calling createPanel() directly (no targetContainer) instead appends a
     * bare, height-less `.tile` straight into the flex-column container, which
     * yields an inner scrollbar, no resize handle, and a distorted plot.
     *
     * Falls back to createPanel() if no welcome selection tile is present.
     *
     * @param {string} type - Panel type identifier
     * @param {Object} [config] - Panel configuration
     * @returns {Object|null} - The created panel instance, or null on unknown type
     */
    function createPanelInLayout(type, config = {}) {
        if (!_panelTypes.has(type)) {
            if (!Config.isReservedPanelType(type)) console.error(`Unknown panel type: ${type}`);
            return null;
        }

        const selectionTile = _welcomeSelectionTile && _welcomeSelectionTile.tileSelector;
        // The welcome tile lives in _container; mirror createPanelFromType and use
        // the tile's actual parent so the wrapper is inserted in the right place.
        const container = (selectionTile && selectionTile.parentElement) || _container;

        if (selectionTile && container) {
            return LayoutManager.createPanelWithSelectionTile(
                container,
                selectionTile,
                createPanel,
                type,
                config
            );
        }

        // No welcome selection tile available — fall back to a direct create so
        // the panel still appears (will lack the wrapper/resize wiring).
        return createPanel(type, config);
    }

    /**
     * Guarantee the UI never stays stuck on a "restoring previous panel set"
     * spinner. If no panels materialized — a deep-link with no view, an empty or
     * corrupt autosave, or a restore that threw — reset the welcome tile to its
     * default "Welcome to AnnZarro / Get started by choosing a panel type" state
     * so the user always has a usable fallback instead of an infinite spinner.
     *
     * No-op once any panel exists: in that case the welcome tile has already been
     * consumed/hidden by the panel-creation path, so a normal restore or a
     * successful deep-link is unaffected.
     */
    function ensureWelcomeFallback() {
        if (_panels.size > 0) return;
        if (_welcomeSelectionTile && typeof _welcomeSelectionTile.showWelcomeHeader === 'function') {
            _welcomeSelectionTile.showWelcomeHeader();
            if (typeof _welcomeSelectionTile.toggleSessions === 'function') {
                _welcomeSelectionTile.toggleSessions(true);
            }
        }
    }

    /**
     * Update all selection tiles when panels are added, removed, or modified
     */
    function updateSourcePanelSelection() {
        // First, find all selection tiles in the DOM
        const selectionTiles = document.querySelectorAll('.tile-selector');
        selectionTiles.forEach(tile => {
            // Get the SelectionTile instance from the element
            const instance = tile._selectionTileInstance;
            if (instance && typeof instance.updateSourcePanelGrid === 'function') {
                instance.updateSourcePanelGrid();
            }
        });
        
        // Also update the welcome selection tile if it exists
        if (_welcomeSelectionTile && typeof _welcomeSelectionTile.updateSourcePanelGrid === 'function') {
            _welcomeSelectionTile.updateSourcePanelGrid();
            
            // If we have panels and this is the welcome tile, show clone section
            if (_panels.size > 0) {
                _welcomeSelectionTile.hideHeader();
                _welcomeSelectionTile.toggleSessions(false);
            }
        }
        
        // Update all table filter dropdowns in plot panels
        try {
            // Find all plot panels
            const plotPanels = document.querySelectorAll('.plot-panel');
            
            // Import the utility to update table filter dropdowns
            _filterRefresh = import('./panels/plot-utilities/panel-ui-update.js')
                .then(({ updateTableFilterSelect }) => {
                    plotPanels.forEach(plotPanel => {
                        // Extract the id and get the appropriate entity type
                        const plotId = plotPanel.closest('.tile')?.dataset.tileId;
                        if (plotId) {
                            // Find the controls container inside the plot panel
                            const controlsContainer = plotPanel.querySelector('.plot-controls');
                            if (controlsContainer) {
                                const plotType = plotId.startsWith('cell-plot') ? 'cells' : 'genes';
                                // Pass the full panel ID, not just the numeric part
                                updateTableFilterSelect(controlsContainer, plotId, plotType);
                            }
                        }
                    });
                })
                .catch(err => console.error('Error updating table filter dropdowns:', err));
        } catch (error) {
            console.error('Error updating table filter dropdowns:', error);
        }

        // Gene-score key lists and the plots that show a signature follow the signatures that exist
        document.dispatchEvent(new CustomEvent('annzarro:panels-changed'));

        // Panels that follow another panel (a gene set panel's source
        // table) hear that one was added, closed, reopened or renamed
        _activePanels.forEach(panel => {
            if (typeof panel.onPanelsChanged !== 'function') return;
            try {
                panel.onPanelsChanged();
            } catch (error) {
                console.error(`Error updating panel ${panel.getId && panel.getId()}:`, error);
            }
        });
        
        // Notify SessionManager about panel update to trigger autosave if enabled
        if (window.sessionManager && typeof window.sessionManager.notifyPanelUpdate === 'function') {
            window.sessionManager.notifyPanelUpdate();
        }
    }
    
    /**
     * Format panel type for display
     * @param {string} type - Panel type identifier
     * @returns {string} - Formatted panel type name
     * @private
     */
    function _formatPanelType(type) {
        // Use the label from centralized panel type definitions
        const panelType = Config.panelTypeInfo(type);
        if (panelType && panelType.label) {
            return panelType.label;
        }
        
        // Fallback to original formatting
        return type.split('-').map(word => 
            word.charAt(0).toUpperCase() + word.slice(1)
        ).join(' ');
    }
    
    /**
     * Create a new tile DOM element
     * @param {string} id - Tile ID
     * @returns {HTMLElement} - The created tile element
     * @private
     */
    function _createTileElement(id) {
        const template = document.getElementById('tile-template');
        const tile = template.content.cloneNode(true).querySelector('.tile');
        tile.dataset.tileId = id;
        
        return tile;
    }
    
    /**
     * Whether a tile has a Hide Controls chevron. The Gene Signature and Cell Grouping panels are
     * editors, all controls and no visualization, so they never fold.
     * @param {string} id - tile id
     * @returns {boolean}
     * @private
     */
    function foldsControls(id) {
        return !UNFOLDABLE_TYPES.has(panelTypeFromTileId(id));
    }

    /**
     * Toggle panel controls visibility
     * @param {string} id - ID of the panel
     * @param {HTMLElement} button - The toggle button element
     * @private
     */
    function _togglePanelControls(id, button) {
        const panel = _panels.get(id);
        if (!panel || !foldsControls(id)) return;
        
        const tileElement = document.querySelector(`.tile[data-tile-id="${id}"]`);
        const contentContainer = tileElement.querySelector('.tile-content');
        
        // The panel's control bar (a plot's, a table's, a gene set panel's)
        const controlsElement = controlsElementOf(contentContainer);
        if (!controlsElement) return;
        
        // Toggle controls visibility (recorded, so dataset loading keeps it)
        const isVisible = controlsElement.style.display !== 'none';
        setControlsVisible(controlsElement, !isVisible);
        
        // Store state in the panel's config for session saving (only this
        // key: handing a whole getConfig() back hit the tables' read-only
        // searchBuilderConfig)
        panel.updateConfig && panel.updateConfig({ controlsVisible: !isVisible });
        
        // Store state in the DOM for immediate reference
        const parentPane = tileElement.closest('.split-pane');
        if (parentPane) {
            parentPane.dataset.controlsVisible = !isVisible;
        }
        
        // Update button icon and title
        const icon = button.querySelector('i');
        if (isVisible) {
            icon.classList.remove('fa-chevron-up');
            icon.classList.add('fa-chevron-down');
            button.title = 'Show Controls';
        } else {
            icon.classList.remove('fa-chevron-down');
            icon.classList.add('fa-chevron-up');
            button.title = 'Hide Controls';
        }
    }
    
    /**
     * Split a tile into two panes
     * @param {string} id - ID of the tile to split
     * @param {string} direction - Split direction ('horizontal' or 'vertical')
     * @private
     */
    function _splitTile(id, direction) {
        const panel = _panels.get(id);
        if (!panel) return;
        
        // Get the original tile
        const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
        if (!tile) return;
        
        // Get the parent container
        const parentContainer = tile.parentElement;
        if (!parentContainer) return;
        
        // Use the LayoutManager to create the split
        LayoutManager.createSplit(parentContainer, tile, direction);
    }
    
    
    // _setupResizableHandle has been removed and moved to LayoutManager.setupResizableHandle
    
    let _closeSeq = 0;
    // the plots' table-filter menus read the panels again in updateSourcePanelSelection, after a module has loaded: this is that work, so
    // what depends on it (a delete's `after`, an Undo's menus) waits for it and never for a time
    let _filterRefresh = Promise.resolve();

    /**
     * Scroll a tile into view: smooth, unless the user asked for reduced motion.
     * @param {HTMLElement} tile
     * @param {'start'|'nearest'} block
     */
    function scrollTileIntoView(tile, block) {
        const calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        tile.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block });
    }

    let _revealTimer = null;

    /**
     * Take the user to an open panel (the opener's "Go to"): scroll its tile into view, pulse the tile's outline
     * once (a steady outline for two seconds with reduced motion) and move focus to its title. Creates nothing.
     * @param {string} id - panel id
     * @returns {boolean} whether the panel is open and was shown
     */
    function revealPanel(id) {
        const tile = document.querySelector(`.tile[data-tile-id="${CSS.escape(String(id))}"]`);
        if (!tile) return false;
        const calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        document.querySelectorAll('.tile.tile-revealed').forEach(t => t.classList.remove('tile-revealed'));
        clearTimeout(_revealTimer);
        scrollTileIntoView(tile, 'nearest');
        tile.classList.add('tile-revealed');
        _revealTimer = setTimeout(() => tile.classList.remove('tile-revealed'), calm ? 2000 : 1200);
        const title = tile.querySelector('.tile-title');
        if (title) title.focus({ preventScroll: true });
        return true;
    }

    /**
     * Close a panel
     * @param {string} id - Panel ID
     */
    function closePanel(id) {
        const panel = _panels.get(id);
        if (!panel) return;
        askPolicy.clear(id);   // "Don't ask again for this panel" ends with the panel (14.4)
        
        // Remove from DOM
        const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
        if (tile) {
            // Use the LayoutManager to properly close the panel and handle container cleanup
            LayoutManager.closePanel(tile);
        }
        
        // Remove from active panels
        _activePanels.delete(panel);
        // when it was closed: the opener lists the latest first
        panel._closedSeq = ++_closeSeq;
        
        // Store the panel configuration before cleanup
        const config = panel.getConfig();
        config.active = false; // Mark as closed
        
        // Call cleanup on the panel
        panel.cleanup();

        // Remove from source panels of bottom selection
        updateSourcePanelSelection();

        // Its locked cells/genes are no longer offered as table columns
        document.dispatchEvent(new CustomEvent('fixedEntitiesChanged', { detail: { closed: id } }));
        // a build that only this panel wanted ends
        TableResolver.reassess();
    }
    
    /**
     * Get a panel by ID
     * @param {string} id - Panel ID
     * @returns {Object} - Panel instance
     */
    function getPanel(id) {
        return _panels.get(id);
    }
    
    /**
     * Get all panels of a specific type
     * @param {string} type - Panel type
     * @returns {Array} - Array of panel instances
     */
    function getPanelsByType(type) {
        return Array.from(_panelsByType.get(type) || []);
    }
    
    // Track active data update signal for cancellation
    let _currentUpdateAbortController = null;

    // Updates that change which cells or fields every panel shows. A smaller
    // notice (a table's rows changed) never cancels one that is still running:
    // it would leave the panels it does not concern on the previous cells, and
    // a cell table announces its rows from inside every subset change.
    const _WHOLE_VIEW_UPDATES = new Set(['datasetChanged', 'subsetChanged']);
    let _wholeViewUpdate = null;   // the running whole-view batch, as a promise
    
    /**
     * Notify panels of a data update
     * @param {string} updateType - Type of update
     * @param {Object} data - Update data
     * @returns {Promise<void>} - Promise that resolves when all panels are updated
     */
    async function notifyPanels(updateType, data) {
        // other cells (or another dataset): builds of closed tables for the old ones end
        if (_WHOLE_VIEW_UPDATES.has(updateType)) TableResolver.cellsChanged();
        // A table's rows changed: a gene table that is a source of a gene score has new genes (utils/score-source.js)
        if (updateType === 'tableFiltered' && data && data.id) {
            document.dispatchEvent(new CustomEvent('annzarro:table-filtered', { detail: { id: data.id } }));
        }
        // A table notice waits for the whole-view update that is running; it
        // is told the table's rows as they are by then
        while (_wholeViewUpdate && !_WHOLE_VIEW_UPDATES.has(updateType)) {
            await _wholeViewUpdate;
        }

        // If there's an ongoing update, abort it
        if (_currentUpdateAbortController) {
            console.debug(`Aborting current panel updates for ${updateType}`);
            _currentUpdateAbortController.abort();
            _currentUpdateAbortController = null;
        }
        
        // Create a new abort controller for this update batch
        _currentUpdateAbortController = new AbortController();
        const signal = _currentUpdateAbortController.signal;
        
        // Add the signal to the data object so panels can check for abort
        const updateData = {
            ...data,
            _abortSignal: signal
        };
        
        // A whole-view batch is running from before its first panel is told:
        // a panel may announce a smaller notice from inside its own update
        // (a Gene Signature tells its readers its genes on a dataset change),
        // and that notice waits for the batch. Marked only once every panel
        // had been told, it cancelled the batch instead: the plots kept the
        // previous dataset, through Refresh too.
        let ended = null;
        let running = null;
        if (_WHOLE_VIEW_UPDATES.has(updateType)) {
            running = new Promise(resolve => { ended = resolve; });
            _wholeViewUpdate = running;
        }
        // Wait for all panel updates to complete or be aborted. Every panel
        // updates on its own: one failing cannot hold up the rest.
        const batch = notifyEach(_activePanels, updateType, updateData);
        if (running) {
            batch.catch(() => {}).then(() => {
                if (_wholeViewUpdate === running) _wholeViewUpdate = null;
                ended();
            });
        }
        try {
            await batch;

            // The opener's rows say what each panel's settings are (utils/panel-summary.js), and a new dataset
            // changes some of them (a colour the panel picked itself is dropped where the dataset lacks it)
            if (updateType === 'datasetChanged' && !signal.aborted) updateSourcePanelSelection();

            // Clear the controller reference after successful completion
            if (_currentUpdateAbortController && _currentUpdateAbortController.signal === signal) {
                _currentUpdateAbortController = null;
            }
        } catch (error) {
            // Only log non-abort errors
            if (!error || error.name !== 'AbortError') {
                console.error('Error during panel updates:', error);
            } else if (Config.DEBUG_MODE) {
                console.debug('Panel updates were aborted');
            }
            
            // Clear the controller reference if it's still the current one
            if (_currentUpdateAbortController && _currentUpdateAbortController.signal === signal) {
                _currentUpdateAbortController = null;
            }
        }
    }
    
    /**
     * Stop the panel updates that are running (a newer subset change, or
     * Cancel, makes them pointless). Each panel's loads end with an abort and
     * its previous plot stays.
     */
    function abortUpdates() {
        if (_currentUpdateAbortController) {
            _currentUpdateAbortController.abort();
            _currentUpdateAbortController = null;
        }
    }

    /**
     * Reset all panels
     */
    function resetPanels() {
        // Close all panels
        Array.from(_panels.keys()).forEach(id => {
            closePanel(id);
        });
        
        // Clear the container
        if (_container) {
            _container.innerHTML = '';
        }
    }
    
    /**
     * Get all active panels
     * @returns {Array} - Array of active panel instances
     */
    function getActivePanels() {
        return Array.from(_activePanels);
    }
    
    /**
     * Save the current layout dimensions and structure
     * This function only saves the layout structure and visual state, not panel data configurations
     * @returns {Object} - Layout configuration with hierarchy only
     */
    /** The element the tiles live in: the page's main container, or the one init() was given. null before the page has started. @private */
    function _layoutRoot() {
        return document.getElementById('main-container') || _container;
    }

    /**
     * Whether the page has started: the tile container exists, so a layout can be saved or restored.
     * window.PanelManager is set earlier (main.js waits for the policy and the config before init), so anything that
     * polls for it should also wait for this.
     * @returns {boolean}
     */
    function isReady() {
        return !!_layoutRoot();
    }

    function saveLayout() {
        // Use the LayoutManager to build a hierarchical representation of the layout
        const mainContainer = _layoutRoot();
        // Saving "nothing" before the page has started could overwrite a real layout: fail loudly instead
        if (!mainContainer) {
            throw new Error('PanelManager is not started: saveLayout() needs the tile container (wait for PanelManager.isReady())');
        }
        const layoutHierarchy = [];
        
        // Process each root element in the container
        Array.from(mainContainer.children).forEach(element => {
            const node = LayoutManager.buildLayoutHierarchy(element);
            if (node) {
                layoutHierarchy.push(node);
            }
        });
        
        // Control panel visibility is part of the layout visual state (not panel config)
        const controlState = {};
        // Per-panel config keyed by tile id. restoreLayout already reads
        // `layout.panelConfigs[id]` when re-instantiating a panel; emitting it
        // here completes the saveLayout↔restoreLayout round-trip so a serialized
        // layout (e.g. a shareable deep link) reopens with each panel's actual
        // settings, not defaults. The value is the constructor-ready config
        // (getConfig() output + its id), matching what restoreLayout passes to
        // `new Constructor(container, panelConfig)`.
        const panelConfigs = {};
        _panels.forEach((panel, id) => {
            const tileElement = document.querySelector(`.tile[data-tile-id="${id}"]`);
            if (tileElement) {
                const controlsElement = foldsControls(id)
                    ? controlsElementOf(tileElement.querySelector('.tile-content')) : null;

                if (controlsElement) {
                    controlState[id] = controlsElement.style.display !== 'none';
                }
            }
            try {
                // without derived state (a table's row list): see serializableConfig
                const cfg = serializableConfig((panel.getConfig && panel.getConfig()) || {});
                panelConfigs[id] = { id, ...cfg };
            } catch (err) {
                console.warn(`saveLayout: could not serialize config for ${id}:`, err);
                panelConfigs[id] = { id };
            }
        });

        const layout = {
            v: VIEW_SCHEMA_VERSION,
            hierarchy: layoutHierarchy,
            controlState: controlState,
            panelConfigs: panelConfigs
        };

        console.log('Layout saved:', layout);
        return layout;
    }
    
    /**
     * Restore layout dimensions and structure
     * @param {Object} layout - Layout configuration
     * @param {Object} [options]
     * @param {string[]} [options.keep] - ids of open panels to keep as drawn (a history step)
     * @param {Object} [options.placeholder] - open the layout without data:
     *     every tile gets a placeholder that keeps its saved settings
     *     (utils/placeholder-panel.js), given {message, onChangeDataset}
     * @returns {Promise<void>} - Promise that resolves when all panels are initialized
     */
    async function restoreLayout(layout, options = {}) {
        if (!layout) return;
        // ids become part of element ids, attributes and selectors: a hand-written one is renamed
        layout = layoutWithSafeIds(layout);
        
        console.log('Restoring layout:', layout);
        
        // Track currently active panels before restore
        const previouslyActivePanels = new Set(_activePanels);

        // Panels kept as they are (a history step that did not change them): their content, with the
        // graph or table drawn in it, is lifted out before the container is cleared and put into the
        // new tile of the same id. Nothing is read, built or drawn again for them.
        const kept = new Map();
        for (const id of options.keep || []) {
            const panel = _panels.get(id);
            const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
            const content = tile && tile.querySelector('.tile-content');
            if (panel && content && !panel.isPlaceholder && _activePanels.has(panel)) {
                content.remove();
                kept.set(id, content);
            }
        }
        
        // the named skeleton of the view gives way to the real tiles, built next
        dropSkeleton();

        // Clear the active panels set - we'll repopulate it
        _activePanels.clear();
        
        // Collect panel IDs from the layout
        const panelIdsInLayout = new Set();
        
        // Clear the container
        if (_container) {
            _container.innerHTML = '';
        }
        
        // Handle new hierarchical format
        if (layout.hierarchy) {
            // Collect all panel IDs in the layout. collectTileIds (utils/deeplink.js)
            // is the shared walk, so the deep-link encoder and this restore agree
            // on exactly which tiles a hierarchy opens.
            collectTileIds(layout.hierarchy).forEach(id => panelIdsInLayout.add(id));
            
            // First pass: Build the DOM layout structure without initializing panels.
            // Each top-level node goes in a sized .panel-wrapper with its height
            // handle, as the bottom chooser makes it. Rebuilt bare into the flex
            // column, the tiles shrank together with the chooser, and a plot
            // drawn into that space ran under it. `height` (px) is what the
            // wrapper had; older layouts without it get the default height.
            // A top-level selector node is the bottom chooser itself: rebuilt
            // through the layout callback it became a pane chooser that fills
            // the container. It is skipped here and the welcome-variant chooser
            // is appended below; selectors nested in split panes stay pane
            // choosers.
            const topLevel = layout.hierarchy.filter(node => node && node.type !== 'selector');
            topLevel.forEach(node => {
                const wrapper = LayoutManager.createPanelWrapper(_container, null, node.height);
                const built = LayoutManager.rebuildLayoutFromHierarchy(
                    node,
                    wrapper,
                    // Callback to create a tile element
                    (id) => _createTileElement(id),
                    // Empty callback - we'll initialize panels in second pass
                    () => {}
                );
                if (node.type === 'tile' && built) {
                    built.style.width = '100%';
                    wrapper.dataset.wrapperId = node.id;
                }
            });

            // Every restored layout ends with exactly one bottom chooser, whether
            // or not the hierarchy listed it: a hand-written link or an older
            // panel set may not, and the chooser then never came back.
            if (_container) {
                _welcomeSelectionTile = new SelectionTile({
                    container: _container,
                    variant: "welcome",
                    showSessions: false,
                    panels: _panels,
                    activePanels: _activePanels,
                    layoutManager: LayoutManager,
                    createPanel: createPanel,
                    panelsByType: _panelsByType,
                    generateUniqueName: _generateUniqueName,
                    sessionManager: window.sessionManager
                });
                // below restored panels it is "Create New Panel", as after
                // picking a first panel; with none, the welcome header stays
                if (topLevel.length > 0) {
                    _welcomeSelectionTile.hideHeader();
                    const cloneSection = _welcomeSelectionTile.tileSelector
                        .querySelector(`#clone-panel-section-${_welcomeSelectionTile.selectionId}`);
                    if (cloneSection) cloneSection.style.display = 'block';
                }
            }

            // The closed panels a view restored are offered by the chooser from here on: the notice
            // of a plot filtered by a closed table (second pass) offers "Open table" through it
            updateSourcePanelSelection();

            // Set up all the handle resizing
            document.querySelectorAll('.split-handle').forEach(handle => {
                const container = handle.parentElement;
                // its own two panes; a nested split's would make it four
                const panes = LayoutManager.childPanes(container);
                
                if (panes.length === 2) {
                    const direction = container.dataset.splitDirection;
                    LayoutManager.setupResizableHandle(handle, panes[0], panes[1], direction);
                }
            });
            
            // Second pass: Initialize all panels in the layout
            const initializationPromises = [];
            
            for (const id of panelIdsInLayout) {
                const tileElement = document.querySelector(`.tile[data-tile-id="${id}"]`);
                if (!tileElement) continue;
                
                const contentContainer = tileElement.querySelector('.tile-content');
                if (!contentContainer) continue;
                
                if (kept.has(id)) {
                    const panel = _panels.get(id);
                    contentContainer.replaceWith(kept.get(id));
                    _setupTileEventHandlers(tileElement, id);
                    _activePanels.add(panel);
                    const keptTitle = tileElement.querySelector('.tile-title');
                    if (keptTitle && panel.getTitle) keptTitle.value = panel.getTitle();
                    const visible = layout.controlState && layout.controlState[id] !== undefined
                        ? layout.controlState[id]
                        : (layout.panelConfigs && layout.panelConfigs[id] || {}).controlsVisible;
                    if (visible !== undefined) _applyControlsVisible(tileElement, visible);
                    continue;
                }

                // Extract panel type from ID (everything before the last dash).
                // Shared with the deep-link encoder via panelTypeFromTileId.
                const type = panelTypeFromTileId(id);
                
                // Set up event handlers first
                _setupTileEventHandlers(tileElement, id);
                
                // Check if panel type is registered
                if (!_panelTypes.has(type)) {
                    if (!Config.isReservedPanelType(type)) console.error(`Unknown panel type: ${type} for panel id: ${id}`);
                    continue;
                }
                
                // Get the panel config from the layout
                const savedConfig = layout.panelConfigs && layout.panelConfigs[id];
                const panelConfig = savedConfig ? savedConfig : { id };

                // A saved config describes this panel exactly; an existing
                // instance with the same id (the same set loaded twice, or a
                // panel still around from before) would otherwise be reused
                // with ITS settings. Replace it so the saved view comes back.
                if (savedConfig && _panels.has(id)) {
                    removePanel(id);
                }

                // Get existing panel or create a new one
                let panel = _panels.get(id);
                let promise;

                // Without data, or replacing a placeholder: a placeholder
                // is never reused for a real panel, nor the other way round
                // (a type the administrator disabled is always a placeholder)
                const disabled = !Policy.panelEnabled(type);
                if (panel && !!panel.isPlaceholder !== !!(options.placeholder || disabled)) {
                    removePanel(id);
                    panel = null;
                }

                if (!panel && (options.placeholder || disabled)) {
                    panel = createPlaceholderPanel(contentContainer, type, { ...panelConfig, id },
                        options.placeholder || { disabled: true });
                    _panels.set(id, panel);
                    _panelsByType.get(type).add(panel);
                } else if (!panel) {
                    const Constructor = _panelTypes.get(type);
                    panel = new Constructor(contentContainer, panelConfig);
                    _panels.set(id, panel);
                    _panelsByType.get(type).add(panel);
                }
                _activePanels.add(panel);

                const titleInput = tileElement.querySelector('.tile-title');
                if (titleInput && panel.getTitle) {
                    titleInput.value = panel.getTitle();
                }

                // Controls shown or hidden as saved. controlState is what
                // saveLayout records (plot AND table controls); a config's own
                // controlsVisible is the fallback. Applied right after init
                // builds the controls (synchronously, before its first await),
                // so the first draw already has the saved plot area: a plot
                // drawn under controls that should be hidden can be squeezed
                // to nothing, which Plotly reports by throwing.
                const savedVisible = layout.controlState && layout.controlState[id] !== undefined
                    ? layout.controlState[id]
                    : panelConfig.controlsVisible;
                tileElement.setAttribute('aria-busy', 'true');
                promise = new Promise(resolve => {
                    const settle = () => { tileElement.removeAttribute('aria-busy'); panelReady(id); resolve(); };
                    Promise.resolve().then(() => {
                        try {
                            const pending = panel.init();
                            if (savedVisible !== undefined) _applyControlsVisible(tileElement, savedVisible);
                            return pending;
                        } catch (error) {
                            console.error(`Error initializing restored panel ${id}:`, error);
                        }
                    }).then(settle, error => {
                        console.error(`Error initializing restored panel ${id}:`, error);
                        settle();
                    });
                });
                
                initializationPromises.push(promise);
            }
            
            // Wait for all initializations to complete
            await Promise.all(initializationPromises);
            
            // Make panels that weren't in the layout inactive
            previouslyActivePanels.forEach(panel => {
                if (!panelIdsInLayout.has(panel.getId())) {
                    _activePanels.delete(panel);
                    // Don't delete from _panels so they're still available for cloning
                }
            });

            // the restored panels, offered under "Duplicate or Reopen" (the
            // chooser above was built before they existed)
            updateSourcePanelSelection();
        } 
        // Handle legacy formats
        else if (layout.tiles || layout.structure) {
            console.warn('Restoring from legacy layout format. Consider saving a new session.');
        } 
        else {
            console.warn('Unknown layout format.');
        }
        
        console.log('Layout restoration completed');
    }
    
    /**
     * Set up event handlers for a tile
     * @param {HTMLElement} tileElement - The tile element
     * @param {string} id - The panel ID
     * @private
     */
    function _setupTileEventHandlers(tileElement, id) {
        // Update the title in the DOM
        const titleInput = tileElement.querySelector('.tile-title');
        if (titleInput) {
            titleInput.addEventListener('change', () => {
                const panel = _panels.get(id);
                if (panel) {
                    const newTitle = titleInput.value;
                    // Update the panel's title using the setTitle method
                    // This will update the internal title state of the panel
                    panel.setTitle(newTitle);
                    
                    // Update any selection tiles to show the new title
                    updateSourcePanelSelection();
                }
            });
        }
        
        // Set up split handlers
        const splitHBtn = tileElement.querySelector('.tile-split-h');
        if (splitHBtn) {
            splitHBtn.addEventListener('click', () => _splitTile(id, 'horizontal'));
        }
        
        const splitVBtn = tileElement.querySelector('.tile-split-v');
        if (splitVBtn) {
            splitVBtn.addEventListener('click', () => _splitTile(id, 'vertical'));
        }
        
        // Set up close handler - don't add close functionality to selection tiles
        const closeBtn = tileElement.querySelector('.tile-close');
        if (closeBtn) {
            if (tileElement.classList.contains('tile-selector') || 
                tileElement.dataset.isBottomSelector === 'true' ||
                tileElement.querySelector('.tile-selector[data-is-bottom-selector="true"]')) {
                // Hide close button for selection tiles
                closeBtn.style.display = 'none';
            } else {
                // the X: a click closes; hold, right-click, Shift+F10 or Shift+W open Close / Close and delete (ui/close-menu.js)
                attachCloseMenu(closeBtn, id, { close: () => closePanel(id) });
                closeBtn.addEventListener('click', () => closePanel(id));
            }
        }
        
        // Set up toggle controls handler
        const toggleControlsBtn = tileElement.querySelector('.tile-toggle-controls');
        if (toggleControlsBtn && !foldsControls(id)) {
            // an editor: everything in it is a control, so there is nothing to fold
            toggleControlsBtn.remove();
        } else if (toggleControlsBtn) {
            toggleControlsBtn.addEventListener('click', () => _togglePanelControls(id, toggleControlsBtn));
        }
    }

    /**
     * Show or hide a panel's control bar and keep its toggle button in step.
     * @param {HTMLElement} tileElement
     * @param {boolean} visible
     * @private
     */
    function _applyControlsVisible(tileElement, visible) {
        if (tileElement && tileElement.dataset && !foldsControls(tileElement.dataset.tileId)) return;
        const contentContainer = tileElement && tileElement.querySelector('.tile-content');
        if (!contentContainer) return;
        const controlsElement = controlsElementOf(contentContainer);
        if (!controlsElement) return;
        setControlsVisible(controlsElement, visible);
        const pane = tileElement.closest && tileElement.closest('.split-pane');
        if (pane) pane.dataset.controlsVisible = String(!!visible);
        const toggleBtn = tileElement.querySelector('.tile-toggle-controls');
        const icon = toggleBtn && toggleBtn.querySelector('i');
        if (icon) {
            icon.classList.toggle('fa-chevron-up', !!visible);
            icon.classList.toggle('fa-chevron-down', !visible);
            toggleBtn.title = visible ? 'Hide Controls' : 'Show Controls';
        }
    }

    /**
     * Rebuild one open panel in its own tile with another config, leaving
     * every other panel as it is (a history step that changed one plot's
     * settings). False when the panel is not open, or is a placeholder.
     * @param {string} id
     * @param {Object} config - the panel's saved config
     * @returns {Promise<boolean>}
     */
    async function replacePanel(id, config) {
        const old = _panels.get(id);
        const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
        const content = tile && tile.querySelector('.tile-content');
        const type = panelTypeFromTileId(id);
        const Constructor = _panelTypes.get(type);
        if (!old || !content || !Constructor || old.isPlaceholder || !_activePanels.has(old)) return false;
        // An open Plot Options pop-over (ui/popover.js since WP-5b) closes with the panel's cleanup, at once
        _activePanels.delete(old);
        try {
            if (typeof old.destroy === 'function') old.destroy();
            else if (typeof old.cleanup === 'function') old.cleanup();
        } catch (error) {
            console.warn(`replacePanel: cleanup of ${id} failed:`, error);
        }
        _panelsByType.forEach(set => set.delete(old));
        content.innerHTML = '';
        const panel = new Constructor(content, { ...config, id });
        _panels.set(id, panel);
        _panelsByType.get(type).add(panel);
        _activePanels.add(panel);
        const titleInput = tile.querySelector('.tile-title');
        if (titleInput && panel.getTitle) titleInput.value = panel.getTitle();
        const pending = panel.init();
        if (config.controlsVisible !== undefined) _applyControlsVisible(tile, config.controlsVisible);
        await pending;
        updateSourcePanelSelection();
        return true;
    }

    /** Pane shares and row heights of a layout, set on the open tiles: shares ease, rows follow the layout motion. */
    function _applySizes(hierarchy) {
        const nodes = (hierarchy || []).filter(n => n && n.type !== 'selector');
        const splits = [];
        const walk = (node) => {
            if (node && node.type === 'split') {
                splits.push(node);
                (node.children || []).forEach(walk);
            }
        };
        nodes.forEach(walk);
        const containers = [...(_container || document).querySelectorAll('.split-container')];
        const changes = [];
        if (containers.length === splits.length) {
            containers.forEach((container, i) => {
                const panes = LayoutManager.childPanes(container);
                const shares = splits[i].panes || [];
                if (panes.length !== 2 || shares.length !== 2) return;
                panes.forEach((pane, k) => {
                    const share = shares[k].percentage || 50;
                    pane.dataset.flexPercentage = share;
                    changes.push([pane, share]);
                });
            });
        }
        const rows = [...document.querySelectorAll('.tile-container > .panel-wrapper')];
        if (rows.length === nodes.length) {
            LayoutMotion.capture();
            rows.forEach((row, i) => {
                if (nodes[i].height > 0) row.style.setProperty('--panel-height', `${nodes[i].height}px`);
            });
        }
        LayoutMotion.flex(changes);
    }

    /**
     * Show one layout move (utils/url-history.js layoutStep) the way the app
     * makes it by hand: a closed panel through closePanel, an opened one into a
     * new row or a split-off pane, a moved split by easing the shares. The
     * panels that stay are neither rebuilt nor drawn again. Resolves true once
     * the motion has ended and a new panel has drawn; false (nothing changed)
     * when the screen is not as the move needs, and the caller rebuilds.
     *
     * @param {Object} step - from layoutStep
     * @param {Object} layout - the layout to show
     * @returns {Promise<boolean>}
     */
    async function applyLayoutStep(step, layout) {
        const tileOf = (id) => document.querySelector(`.tile[data-tile-id="${id}"]`);
        const opened = [];
        for (const move of [step]) {
            if (move.op === 'close') {
                const panel = _panels.get(move.id);
                if (!panel || !_activePanels.has(panel) || !tileOf(move.id)) return false;
                closePanel(move.id);
            } else if (move.op === 'open') {
                const type = panelTypeFromTileId(move.id);
                if (!_panelTypes.has(type) || tileOf(move.id) || !_container) return false;
                const saved = (layout.panelConfigs || {})[move.id] || {};
                const config = { ...saved, id: move.id };
                const visible = layout.controlState && layout.controlState[move.id] !== undefined
                    ? layout.controlState[move.id] : saved.controlsVisible;
                if (visible !== undefined) config.controlsVisible = visible;
                let beside = null;
                if (move.where === 'pane') {
                    beside = tileOf(move.sibling);
                    if (!beside || !beside.parentElement || !_activePanels.has(_panels.get(move.sibling))) return false;
                } else if (!_welcomeSelectionTile || !_welcomeSelectionTile.tileSelector.isConnected) {
                    return false;
                }
                // a panel closed earlier under this id: the saved settings are what comes back
                if (_panels.has(move.id)) removePanel(move.id);
                let panel;
                if (beside) {
                    const { secondPane } = LayoutManager.createSplit(beside.parentElement, beside, move.direction);
                    panel = createPanel(type, config, secondPane);
                } else {
                    panel = createPanelInLayout(type, config);
                }
                if (!panel) return false;
                opened.push(panel);
            }
        }
        _applySizes(layout.hierarchy);
        await LayoutMotion.whenIdle();
        await Promise.all(opened.map(panel => panel.initDone));
        updateSourcePanelSelection();
        return true;
    }

    /**
     * Put an open plot at the zoom or camera a saved config records: one relayout, nothing rebuilt or
     * fetched again. A fitted plot (no zoom recorded) is fitted again. False when the panel has no
     * drawn graph to move (the caller rebuilds it).
     *
     * @param {string} id
     * @param {Object} config - the panel's saved settings
     * @returns {Promise<boolean>}
     */
    async function applyViewport(id, config) {
        const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
        const gd = tile && tile.querySelector('.js-plotly-plot');
        const settings = gd && gd.__azSettings;
        const panel = _panels.get(id);
        // a plot that keeps its zoom itself (the Cell-Gene and Cell Count Plots, utils/plane-zoom.js) moves it
        if (gd && gd.__azPlaneZoom && panel && _activePanels.has(panel) && window.Plotly) return gd.__azPlaneZoom.apply(config.viewport2D);
        if (!gd || !settings || !panel || !_activePanels.has(panel) || !window.Plotly) return false;
        const view = viewOf(config);
        let update;
        if (settings.z) {
            update = { 'scene.camera': view && view.camera ? view.camera
                : { up: { x: 0, y: 0, z: 1 }, center: { x: 0, y: 0, z: 0 }, eye: { x: 1.25, y: 1.25, z: 1.25 } } };
        } else if (view && (view.x || view.y)) {
            update = {};
            if (view.x) update['xaxis.range'] = orientRange(view.x, isFlipped(settings, 'x'));
            if (view.y) update['yaxis.range'] = orientRange(view.y, isFlipped(settings, 'y'));
        } else {
            update = { 'xaxis.autorange': autorangeValue(settings, 'x'), 'yaxis.autorange': autorangeValue(settings, 'y') };
        }
        await window.Plotly.relayout(gd, update);
        // exactly what the entry records, whatever the event handler rounded it to
        settings.viewport2D = settings.z ? settings.viewport2D : (config.viewport2D || null);
        settings.viewport3D = settings.z ? (config.viewport3D || null) : settings.viewport3D;
        return true;
    }

    /** Show or hide an open panel's control bar. @param {string} id @param {boolean} visible */
    function showControls(id, visible) {
        _applyControlsVisible(document.querySelector(`.tile[data-tile-id="${id}"]`), visible);
    }

    /**
     * Forget a panel entirely (not just close it): its tile, its listeners
     * and its entry in every registry. Used when a loaded panel set brings a
     * panel with the same id, so the id, and every reference to it (a plot's
     * tableFilter), keeps meaning the panel from the set.
     * @param {string} id
     */
    function removePanel(id) {
        const panel = _panels.get(id);
        if (!panel) return;
        askPolicy.clear(id);
        const tile = document.querySelector(`.tile[data-tile-id="${id}"]`);
        if (tile && _activePanels.has(panel)) {
            LayoutManager.closePanel(tile);
        }
        _activePanels.delete(panel);
        try {
            if (typeof panel.destroy === 'function') panel.destroy();
            else if (typeof panel.cleanup === 'function') panel.cleanup();
        } catch (error) {
            console.warn(`removePanel: cleanup of ${id} failed:`, error);
        }
        _panels.delete(id);
        // a table that is gone for good: its background build ends, and a plot reading it has nothing to wait for
        TableResolver.drop(id);
        TableResolver.reassess();
        const byType = _panelsByType.get(panelTypeFromTileId(id));
        if (byType) byType.delete(panel);
        _panelsByType.forEach(set => set.delete(panel));
        // what showed a score of a signature that is gone says so
        document.dispatchEvent(new CustomEvent('annzarro:panels-changed'));
    }

    /**
     * Delete a panel for good, as one function (the X's Close and delete, the opener's trash button and Clear closed panels all call it):
     * an open panel is closed first, then it leaves every registry. The snapshot it returns is what `restorePanel` needs to take it back.
     * @param {string} id
     * @returns {?{id: string, type: string, title: string, config: Object, wasOpen: boolean}} null when there is no such panel
     */
    function deletePanel(id) {
        const panel = _panels.get(id);
        if (!panel) return null;
        const wasOpen = _activePanels.has(panel);
        const config = JSON.parse(JSON.stringify(panel.getConfig()));
        delete config._closed;
        delete config.active;
        // what named it, in which fields, as they were and as the delete left them: an Undo puts back only what the delete changed
        const copyFields = (p, fields) => JSON.parse(JSON.stringify(Object.fromEntries(fields.map(f => [f, p.getConfig()[f] === undefined ? null : p.getConfig()[f]]))));
        const dependants = [];
        for (const { panelId, fields } of referencesTo(id)) {
            const p = _panels.get(panelId);
            if (p && typeof p.getConfig === 'function') dependants.push({ panelId, fields, before: copyFields(p, fields), after: null });
        }
        const snapshot = { id, type: panel.getType(), title: panel.getTitle(), config, wasOpen, dependants };
        if (wasOpen) closePanel(id);
        removePanel(id);
        updateSourcePanelSelection();
        // what the delete left them as, once the plots have read the panels again (their reset of a filter happens there)
        Object.defineProperty(snapshot, 'settled', { value: Promise.resolve(_filterRefresh).then(() => {
            for (const d of dependants) { const p = _panels.get(d.panelId); d.after = p ? copyFields(p, d.fields) : null; }
        }) });
        return snapshot;
    }

    /**
     * Take a deleted panel back under its own id and title, so what names it (a plot's table filter, a score column) finds it again; an
     * open one is opened again where a reopened panel goes (its old place in the layout is not kept).
     * @param {{id: string, type: string, title: string, config: Object, wasOpen: boolean}} snapshot - from `deletePanel`
     * Panels that named it get their references back (a plot's table filter) when the delete changed them and nothing has since;
     * one that was changed since keeps its settings and is named in `changed`.
     * @returns {false|{refs: string[], changed: string[]}} false when it could not be restored
     */
    async function restorePanel(snapshot) {
        if (!snapshot || _panels.has(snapshot.id)) return false;
        const config = JSON.parse(JSON.stringify(snapshot.config));
        const panel = registerClosedPanel(snapshot.type, { ...config, id: snapshot.id, title: snapshot.title }, { keepTitle: true });
        if (!panel) return false;
        if (snapshot.wasOpen) reopenClosedPanel(snapshot.id);
        // a plot that was waiting for this table (or was told it is gone) reads it again
        TableResolver.reassess();
        updateSourcePanelSelection();
        document.dispatchEvent(new CustomEvent('annzarro:panels-changed'));
        // the delete's own reset has finished, and the plots' menus list the table again
        if (snapshot.settled) await snapshot.settled;
        await _filterRefresh;
        const refs = [];
        const changed = [];
        const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
        for (const d of snapshot.dependants || []) {
            const p = _panels.get(d.panelId);
            if (!p || typeof p.getConfig !== 'function') continue;
            const now = JSON.parse(JSON.stringify(Object.fromEntries(d.fields.map(f => [f, p.getConfig()[f] === undefined ? null : p.getConfig()[f]]))));
            if (!d.after) continue;                                  // the panel was gone when the delete settled
            if (same(now, d.before)) continue;                       // the delete left it as it was
            if (!same(now, d.after)) { changed.push(p.getTitle()); continue; }
            const give = p.setConfig || p.updateConfig;
            if (typeof give === 'function') give.call(p, d.before);
            // an open plot shows its table filter in a menu: the menu is set as a person would, which draws the plot again
            if (d.fields.includes('tableFilter')) {
                const select = document.querySelector(`.tile[data-tile-id="${CSS.escape(d.panelId)}"] select.table-filter-select`);
                if (select && [...select.options].some(o => o.value === d.before.tableFilter)) {
                    select.value = d.before.tableFilter;
                    select.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }
            refs.push(p.getTitle());
        }
        return { refs, changed };
    }

    /**
     * Register a closed panel for potential future cloning
     * @param {string} type - Panel type
     * @param {Object} config - Panel configuration
     * @param {string} [id] - Optional panel ID (will be generated if not provided)
     * @returns {Object} - The created panel instance
     */
    function registerClosedPanel(type, config, { keepTitle = false } = {}) {
        if (!_panelTypes.has(type)) {
            if (!Config.isReservedPanelType(type)) console.error(`Unknown panel type: ${type}`);
            return null;
        }
        
        // Make sure ID is unique but only update if really needed:
        if (!config.id || _panels.has(config.id)) config.id = freshPanelId(type);
        // keepTitle: a panel added from a panel set keeps the title it was
        // saved with (the list tags where it came from)
        if (!keepTitle || !config.title) config.title = _generateUniqueName(config.title, type);

        // Create a "zombie" panel (stored but not active)
        const Constructor = _panelTypes.get(type);
        const dummyContainer = document.createElement('div'); // Will not be used
        
        const panel = new Constructor(dummyContainer, {
            id: config.id,
            title: config.title,
            ...config,
            _closed: true // Mark as closed
        });
        
        // Store reference but don't add to active panels
        _panels.set(config.id, panel);
        _panelsByType.get(type).add(panel);
        
        // Return the panel for additional operations
        return panel;
    }
    
    /**
     * Whether a closed panel of this type can be restored: registered, and not
     * switched off by the administrator (utils/closed-restore.js).
     * @param {string} type
     * @returns {boolean}
     */
    function canRestoreClosed(type) {
        return _panelTypes.has(type) && Policy.panelEnabled(type);
    }

    /**
     * Register the closed panels a view lists, from their saved configuration
     * only (utils/closed-restore.js). Called BEFORE the open panels are built,
     * so a plot filtered by a closed table finds it. A panel of the same id
     * that is closed is replaced by the saved one; an OPEN one is left alone.
     * @param {Array<{id: string, type: string, config: Object}>} entries
     * @returns {string[]} the ids registered
     */
    function restoreClosedPanels(entries) {
        const done = [];
        for (const { id, type, config } of entries || []) {
            if (!canRestoreClosed(type)) continue;
            const have = _panels.get(id);
            if (have && _activePanels.has(have)) continue;
            if (have) removePanel(id);
            const panel = registerClosedPanel(type, JSON.parse(JSON.stringify(config)), { keepTitle: true });
            if (panel) done.push(panel.getId());
        }
        if (done.length) updateSourcePanelSelection();
        return done;
    }

    /**
     * Open a closed panel again with the same id, so everything that names it
     * (a plot's table filter, a Gene Set Analysis source) keeps meaning it.
     * It needs no chooser tile in the page, which `reopen-table` (main.js)
     * does: with `nextTo` the tile of that panel is split and the panel opens
     * in the new half; without it the panel opens where a new one would.
     * @param {string} id - a closed panel
     * @param {{nextTo?: string, direction?: 'horizontal'|'vertical'}} [opts]
     * @returns {Object|null} the open panel, or null when there is no such closed panel
     */
    function reopenClosedPanel(id, { nextTo = null, direction = 'horizontal' } = {}) {
        const closed = _panels.get(id);
        if (!closed || _activePanels.has(closed)) return null;
        const type = closed.getType();
        const config = JSON.parse(JSON.stringify(closed.getConfig()));
        config.id = id;
        delete config._closed;
        delete config.active;
        const byType = _panelsByType.get(type);

        // the closed panel steps aside while the open one takes its id; put back if opening fails
        if (byType) byType.delete(closed);
        _panels.delete(id);
        let opened = null;
        try {
            const anchor = nextTo ? document.querySelector(`.tile[data-tile-id="${CSS.escape(nextTo)}"]`) : null;
            if (anchor && anchor.parentElement) {
                const split = LayoutManager.createSplit(anchor.parentElement, anchor, direction);
                opened = createPanel(type, config, split.secondPane);
            } else {
                opened = createPanelInLayout(type, config);
            }
        } catch (error) {
            console.error(`Could not reopen ${id}:`, error);
        }
        if (!opened) {
            _panels.set(id, closed);
            if (byType) byType.add(closed);
            return null;
        }
        updateSourcePanelSelection();
        return opened;
    }

    /**
     * Open a new panel beside an open one: the tile of `nextTo` splits and the panel opens in the new half.
     * @param {string} type
     * @param {string} nextTo - the id of an open panel
     * @param {Object} [config]
     * @param {'horizontal'|'vertical'} [direction]
     * @returns {Object|null} the open panel, or null
     */
    function createPanelNextTo(type, nextTo, config = {}, direction = 'horizontal') {
        const anchor = nextTo ? document.querySelector(`.tile[data-tile-id="${CSS.escape(nextTo)}"]`) : null;
        try {
            if (anchor && anchor.parentElement) {
                const split = LayoutManager.createSplit(anchor.parentElement, anchor, direction);
                return createPanel(type, config, split.secondPane);
            }
            return createPanelInLayout(type, config);
        } catch (error) {
            console.error(`Could not open a ${type} next to ${nextTo}:`, error);
            return null;
        }
    }

    /**
     * The panels on the page by id: whether each is open, and its settings
     * (what a history step compares closed panels by).
     * @returns {Map<string, {open: boolean, config: Object}>}
     */
    function panelStates() {
        const out = new Map();
        _panels.forEach((panel, id) => {
            let config = {};
            try { config = panel.getConfig ? panel.getConfig() : {}; } catch { /* a panel mid-teardown */ }
            out.set(id, { open: _activePanels.has(panel), config });
        });
        return out;
    }

    /**
     * Get all panels (both active and closed)
     * @returns {Array} - Array of all panel instances
     */
    function getAllPanels() {
        return Array.from(_panels.values());
    }
    
    /**
     * Get all active panels
     * @returns {Array} - Array of active panel instances
     */
    function getAllActivePanels() {
        // Return active panels or all panels if no active panels set exists
        return getActivePanels ? getActivePanels() : Array.from(_panels.values());
    }

    // Removed getCounters function as counters are no longer used
    
    /**
     * An id no panel has: `<type>-<n>`. Date.now() alone repeats when two
     * panels are registered in the same millisecond, and the second then
     * replaced the first in the panel map.
     * @param {string} type
     * @returns {string}
     */
    function freshPanelId(type) {
        let n = Date.now();
        while (_panels.has(`${type}-${n}`)) n++;
        return `${type}-${n}`;
    }

    // Public API
    /** The welcome tile's list of last sessions and saved sets is read again (a link was offered there). */
    function refreshWelcomeSessions() {
        if (_welcomeSelectionTile && typeof _welcomeSelectionTile.refreshSessionsList === 'function') _welcomeSelectionTile.refreshSessionsList();
    }

    return {
        init,
        refreshWelcomeSessions,
        registerPanelType,
        createPanel,
        createPanelInLayout,
        createPanelNextTo,
        ensureWelcomeFallback,
        closePanel,
        getPanel,
        getPanelsByType,
        getActivePanels,
        getAllPanels,
        getAllActivePanels,
        notifyPanels,
        abortUpdates,
        resetPanels,
        isReady,
        saveLayout,
        restoreLayout,
        applyLayoutStep,
        applyViewport,
        registerClosedPanel,
        canRestoreClosed,
        restoreClosedPanels,
        reopenClosedPanel,
        panelStates,
        removePanel,
        deletePanel,
        restorePanel,
        replacePanel,
        revealPanel,
        moveTile: movePanel,
        showControls,
        updateSourcePanelSelection
    };
})();

// Export the module
export { PanelManager };