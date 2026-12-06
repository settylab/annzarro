import { readsTableSource, isTableSetting } from '../utils/cell-table-source.js';
import { THEME_EVENT } from '../utils/theme.js';
import { legacyFont } from '../utils/fonts.js';
import { pinLayers } from '../utils/score-source.js';
import { shownHoverInfo } from './plot-utilities/hover-columns.js';
import { attachPlotUndo } from './plot-utilities/plot-undo.js';
import { releaseSourceHost } from '../utils/source-registry.js';
import { cancelIndexBuild } from './plot-utilities/large-plot.js';
import { initAutoPointStyle } from '../utils/point-style.js';
import { createPanelStructure, initializeUIState, checkDatasetLoadingStatus, holdAxisControls } from './plot-utilities/panel-ui-make.js';
import { loadDataAndCreatePlot } from './plot-utilities/plot-make.js';
import { updatePlotElements, updatePlotOnTableChange, highlightFocusedEntity, noteFocusOutside, refocusAxisOnEntity } from './plot-utilities/plot-update.js';
import { followSessionDefault } from './plot-utilities/plot-aesthetics-menu.js';
import { PanelManager } from '../panel-manager.js';
import { Config } from '../config.js';
import { DataManager } from '../data-manager.js';
import { setupPlotEventListeners } from './plot-utilities/listeners.js';
import { setupAxisSelector, focusedOptionLabel, relabelObspItem } from './plot-utilities/panel-ui-update.js';
import { Coverage, GAP } from '../utils/coverage.js';
import { drawPlaceholder, showCancelled } from '../utils/panel-surface.js';
import { beginLoad, endLoad, cancelLoads, wasCancelled } from '../utils/load-scope.js';
import { releasePlot } from '../utils/release-plot.js';
import { watchLegendLevels } from './plot-utilities/legend-levels.js';
import { hiddenOf } from '../utils/hidden-levels.js';
import { forget, dropGrant } from '../utils/memory-guard-ui.js';
import { restoreColorRange, storedColorRange } from '../utils/array-stats.js';

/**
 * Cell Plot Panel
 * Displays cells using data from obs, obsm, obsp, and layers
 */
const CellPlotPanel = (function() {
    /**
     * Cell Plot Panel constructor
     * @param {HTMLElement} container - Container element
     * @param {Object} options - Panel options
     */
    function CellPlotPanel(container, options = {}) {
        // Private variables
        const _id = options.id || `cell-plot-${Date.now()}`;
        let _title = options.title || 'Cell Plot';
        const _plotType = 'cells'; 
        const _container = container;
        let _plotContainer = null;
        /** Undo in the toolbar (plot-utilities/plot-undo.js, WP-5b). */
        let _undo = null;
        let _controlsContainer = null;
        let _resizeObserver = null;
        let _isFirstLoad = true;
        
        // Initialize settings with initial default options
        const _settings = {
            x: undefined,
            y: undefined,
            z: undefined, // undefined will try to set this, null will force 2d
            color: { type: 'none', key: '', column: '' }, // Start with no coloring
            pointSize: (Config && Config.DEFAULTS && Config.DEFAULTS.POINT_SIZE) || 5,
            pointOpacity: (Config && Config.DEFAULTS && Config.DEFAULTS.POINT_OPACITY) || 0.7,
            autoPointSize: true,      // size and opacity follow the points per plot area
            autoPointOpacity: true,   // until set (utils/point-style.js)
            colorScale: (Config && Config.DEFAULTS && Config.DEFAULTS.COLOR_SCALE) || 'Portland',
            categoryPalette: 'uns', // Default to using colors from uns if available
            colorMin: null,
            colorMax: null,
            colorReversed: false,
            hoverInfo: [{ type: 'obs', key: '_index' }],
            subsettedCells: null,
            hideNonSubset: false,
            showGrid: true,    // Show grid lines by default
            flipX: false,      // axis directions (Plot Options, Axes): a view setting, not a style
            flipY: false,
            drawMode: 'auto',        // 'normal': a normal plot above the large-plot threshold, up to the server's ceiling (plot-utilities/large-plot-controls.js drawPathFor)
            lockColorRange: false,  // Don't lock color range by default
            highlightFocusedCell: true, // Highlight focused cell by default
            exportWidth: 1200,      // Default export width in pixels
            exportHeight: 800       // Default export height in pixels
        };
        
        
        // Override with provided options, if any (colour bounds stored in
        // data units go back to drawn units: array-stats.js restoreColorRange)
        Object.assign(_settings, restoreColorRange(options));
        // a plot saved when Arial was the default has no font of its own: it keeps drawing in Arial (utils/fonts.js)
        legacyFont(_settings);
        // a hover entry no picker lists any more (a gene score, decision 32) goes quietly
        _settings.hoverInfo = shownHoverInfo(_settings.hoverInfo, 'cells');
        // On Default (made from the chooser, or saved on Default): the look is the session's default, whichever
        // session this opens in (utils/session-style.js)
        if (_settings.styleDefault === true) followSessionDefault(_settings, 'cell-plot');
        initAutoPointStyle(_settings, options);
        
        // Cached data
        let _data = {
            x: null,
            y: null,
            z: null,
            color: null
        };
        
        /**
         * Initialize the panel
         */
        async function init() {
            try {
                // Create panel structure
                const { plotContainer, controlsContainer, loadingScreen } = createPanelStructure(_container, _id, _settings, { plotType: _plotType, consumer: 'cell-plot' });
    
                // Store references for later use
                _plotContainer = plotContainer;
                _controlsContainer = controlsContainer;
                // the legend's hidden entries are the Color row's own list (utils/hidden-levels.js), read at every draw
                _plotContainer.__azLevelsHidden = () => (_settings.color && _settings.color.type && _settings.color.type !== 'none' ? new Set(hiddenOf(_settings.color)) : null);
                // Undo: the same as the new panels', in the toolbar's Undo slot (WP-5b); before the first draw, so the
                // toolbar's row never changes height after it
                _undo = attachPlotUndo(_id, _container);
                
                console.log('Panel structure created: ', 
                    'plotContainer=', _plotContainer ? 'defined' : 'undefined',
                    'controlsContainer=', _controlsContainer ? 'defined' : 'undefined',
                    'loadingScreen=', loadingScreen ? 'defined' : 'undefined');
                
                
                // If a dataset is already loaded, fill the controls from it. The controls are live as soon as they
                // are filled, before the first draw: a change made while the first load is still reading replaces
                // that load (a user who opens a link and changes an axis at once does not wait for a draw nobody wants).
                let prepared = null;
                if (DataManager.isDatasetLoaded()) {
                    prepared = DataManager.getCurrentDataset();
                    try {
                        await prepareControls(prepared);
                    } catch (error) {
                        _showLoadError(error);
                        prepared = null;
                    }
                }
                
                // Set up event listeners (these work even when no dataset is loaded)
                _setupEventListeners();
                holdAxisControls(_controlsContainer, false);
                if (prepared) await drawFirst(prepared);
                if (_undo) _undo.settled();
            } catch (error) {
                holdAxisControls(_controlsContainer, false);
                console.error('Error initializing panel:', error);
                console.error(error.stack);
                if (_plotContainer) {
                    drawPlaceholder(_plotContainer, error.coverage || Coverage.missing(GAP.FAILED,
                        error.message || 'unknown error',
                        { source: 'initializing panel', unit: 'cells' }), 'cells');
                } else {
                    console.error('Cannot show error - plotContainer is undefined');
                }
            }
        }
        
        /**
         * Handle dataset loaded event
         * @param {string} datasetPath - The path to the loaded dataset
         */
        async function onDatasetLoaded(datasetPath) {
            try {
                await prepareControls(datasetPath);
                
                // Load data and create plot
                await refreshPlot();
                
                _isFirstLoad = false;
                console.log(`Dataset ${datasetPath} loaded successfully for panel ${_id}`);
            } catch (error) {
                _showLoadError(error);
            }
        }
        
        /**
         * Fill the controls from the dataset's structure (what the first draw does not need)
         * @param {string} datasetPath - The path to the loaded dataset
         */
        async function prepareControls(datasetPath) {
            console.log(`Loading dataset for panel ${_id}: ${datasetPath}`);
            
            // Get the dataset structure
            const datasetStructure = await DataManager.getDatasetStructure(datasetPath);
            if (!datasetStructure) {
                throw new Error('Failed to load dataset structure');
            }
            
            // Initialize UI state with the dataset
            await initializeUIState(_id, _settings, datasetStructure, _plotType, _controlsContainer, 'cell-plot');
        }
        
        /**
         * The panel's first load and draw, once its controls are live
         * @param {string} datasetPath - The path to the loaded dataset
         */
        async function drawFirst(datasetPath) {
            try {
                await refreshPlot();
                _isFirstLoad = false;
                console.log(`Dataset ${datasetPath} loaded successfully for panel ${_id}`);
            } catch (error) {
                _showLoadError(error);
            }
        }
        
        function _showLoadError(error) {
            console.error(`Error loading dataset for panel ${_id}:`, error);
            if (_plotContainer) {
                drawPlaceholder(_plotContainer, error.coverage || Coverage.missing(GAP.FAILED,
                    error.message || 'unknown error',
                    { source: 'loading dataset', unit: 'cells' }), 'cells');
            }
            _isFirstLoad = false;
        }
        
        
        /**
         * Set up event listeners
         * @private
         */
        function _setupEventListeners() {
            
            _resizeObserver = setupPlotEventListeners({
                plotContainer: _plotContainer,
                controlsContainer: _controlsContainer,
                settings: _settings,
                plotType: _plotType,
                consumer: 'cell-plot',
                data: _data,
                id: _id,
                loadDataAndCreatePlot: refreshPlot,
                onFocusedCellChanged: handleFocusedCellChanged,
                onFocusedGeneChanged: handleFocusedGeneChanged
            })
            
            
            // Event handler functions that can be removed when cleaning up
            const focusedCellChangedHandler = async (e) => {
                const focusedCell = e.detail.cell;
                const duringDatasetTransition = e.detail.duringDatasetTransition || false;
                
                if (duringDatasetTransition) {
                    // During dataset transition, only update menu labels without data reload
                    ['x', 'y', 'z', 'color'].forEach(axis => {
                        if (_settings[axis] && _settings[axis].type === 'obsp') {
                            _updateMenueLabelsForFocus(focusedCell, "cells", axis);
                        }
                    });
                } else {
                    // Full data reload for normal cell changes
                    handleFocusedCellChanged(focusedCell);
                }
            };
            
            const focusedGeneChangedHandler = async (e) => {
                const focusedGene = e.detail.gene;
                const duringDatasetTransition = e.detail.duringDatasetTransition || false;
                
                if (duringDatasetTransition) {
                    // During dataset transition, only update menu labels without data reload
                    ['x', 'y', 'z', 'color'].forEach(axis => {
                        if (_settings[axis] && _settings[axis].type === 'layer') {
                            _updateMenueLabelsForFocus(focusedGene, "genes", axis);
                        }
                    });
                } else {
                    // Full data reload for normal gene changes
                    handleFocusedGeneChanged(focusedGene);
                }
            };
            
            // Listen for focused cell changes
            document.addEventListener('focusedCellChanged', focusedCellChangedHandler);
            
            // Listen for focused gene changes
            document.addEventListener('focusedGeneChanged', focusedGeneChangedHandler);

            // a table this plot colours or lays out by that came or went (deleted, brought back by Undo) or was renamed: the plot reads it
            // again (its legend names and title are the table's)
            const tableSeen = () => ['color', 'x', 'y', 'z'].map(role => _settings[role]).filter(isTableSetting)
                .map(s => { const t = window.PanelManager && window.PanelManager.getPanel(s.key); return t ? `1${t.getTitle()}` : '0'; }).join('\u0001');
            let seenTables = tableSeen();
            const panelsChangedHandler = () => {
                const now = tableSeen();
                if (now === seenTables) return;
                seenTables = now;
                if (_plotContainer && _data) refreshPlot().catch(() => {});
            };
            document.addEventListener('annzarro:panels-changed', panelsChangedHandler);
            handleFocusedCellChanged.panelsChanged = panelsChangedHandler;
            // the "not in" grey of a table colour is the theme's: the app theme switching reads it again
            const themeHandler = () => { if (_plotContainer && _data && readsTableSource(_settings)) refreshPlot().catch(() => {}); };
            window.addEventListener(THEME_EVENT, themeHandler);
            handleFocusedCellChanged.themeChanged = themeHandler;
            
            // Store handlers so they can be removed during cleanup
            handleFocusedCellChanged.eventHandler = focusedCellChangedHandler;
            handleFocusedGeneChanged.eventHandler = focusedGeneChangedHandler;
        }

        async function handleFocusedCellChanged(focusedCell) {
            // A panel made while the dataset is still opening is already listening,
            // and the focus is resolved before its own load has set its axes. That
            // is a legitimate early event: the load reads the focus itself, so
            // there is nothing to refresh yet.
            if (!(_settings.x && _settings.y)) return;

            // whether the new focus is a point here: also with highlighting
            // off, and in large-plot mode, where nothing else is redrawn
            noteFocusOutside(_plotContainer, _data, _settings, _plotType);
        
            // Determine if any setting uses obsp data
            const usesObspData = _settings.x.type === 'obsp' ||
                                 _settings.y.type === 'obsp' ||
                                 (_settings.z && _settings.z.type === 'obsp') ||
                                 _settings.color.type === 'obsp';
        
            if (!usesObspData) {
                if (_settings.highlightFocusedCell) {
                    highlightFocusedEntity(_plotContainer, _data, _settings, _plotType);
                }
                return;
            }
        
            try {
                // Array to hold update promises for axes and color.
                const updatePromises = [];
            
                // Process non-color axes (x, y, z) that use obsp data.
                ['x', 'y', 'z', 'color'].forEach(axis => {
                    if (_settings[axis] && _settings[axis].type === 'obsp') {
                        updatePromises.push(refocusAxis(axis, focusedCell, _plotType));
                    }
                });

                await Promise.all(updatePromises);
                // If more than one axis was updated and highlighting is enabled,
                // ensure the focused entity is properly highlighted.
                // Always: a LOCKED axis is not refocused, so nothing else moves the
                // highlight to the new focus (it stayed on the old cell)
                if (_settings.highlightFocusedCell) {
                    highlightFocusedEntity(_plotContainer, _data, _settings, _plotType);
                }
            } catch (err) {
                console.error("Error during obsp data updates:", err);
                refreshPlot();
            }
        }
        
        /**
         * Update axis titles and menu labels to reflect the current focused entity
         * @param {string} focusedEntity - The entity to focus on
         * @param {string} endityType - Type of entity (genes, cells)
         * @param {string} axis - Axis to update (x, y, z)
         * @private
         */
        function _updateMenueLabelsForFocus(focusedEntity, endityType, axis) {
            const columnSelect = _controlsContainer.querySelector(`.axis-column-select[data-axis="${axis}"]`);
            if (!columnSelect) {
                console.warn(`Column select for axis ${axis} not found`);
                return;
            }
            // Update the label of the first option in the select element
            // A locked axis keeps showing the entity it is locked to
            const locked = !!(_settings[axis] && _settings[axis].locked && _settings[axis].column);
            if (locked) focusedEntity = _settings[axis].column;
            if (_settings[axis] && _settings[axis].type === 'layer' && endityType === 'genes') {
                columnSelect.options[0].text = focusedOptionLabel('genes', focusedEntity, locked);
            } else if (_settings[axis] && _settings[axis].type === 'obsp' && endityType === 'cells') {
                relabelObspItem(columnSelect, focusedEntity, _plotType, axis, locked);
            }
        }

        async function handleFocusedGeneChanged(focusedGene) {
            // A panel made while the dataset is still opening is already listening,
            // and the focus is resolved before its own load has set its axes. That
            // is a legitimate early event: the load reads the focus itself, so
            // there is nothing to refresh yet.
            if (!(_settings.x && _settings.y)) return;

            // Determine if any setting uses layer data
            const usesLayerData = _settings.x.type === 'layer' ||
                                  _settings.y.type === 'layer' ||
                                  (_settings.z && _settings.z.type === 'layer') ||
                                  _settings.color.type === 'layer';
        
            if (!usesLayerData) {
                return;
            }
        
            try {
                // Entity type is "genes" for this event.
                const updatePromises = [];
            
                // Process non-color axes (x, y, z) that use layer data.
                ['x', 'y', 'z', 'color'].forEach(axis => {
                    if (_settings[axis] && _settings[axis].type === 'layer') {
                        // Call the unified async update method for the axis
                        updatePromises.push(refocusAxis(axis, focusedGene, "genes"));
                    }
                });

                await Promise.all(updatePromises);
        
                // Optionally update highlighting if multiple updates occurred and highlighting is enabled.
                if (updatePromises.length > 1 && _settings.highlightFocusedGene) {
                    highlightFocusedEntity(_plotContainer, _data, _settings, _plotType);
                }
            } catch (err) {
                console.error("Error during layer data updates:", err);
                refreshPlot();
            }
        }

        /**
         * Update the axis based on the focused entity and its type
         * @param {string} axis - Axis to update (x, y, z, color)
         * @param {string} focusedEntity - The entity to focus on
         * @param {string} entityType - Type of entity (genes, cells)
         */
        async function refocusAxis(axis, focusedEntity, entityType) {
            await refocusAxisOnEntity(axis, focusedEntity, entityType, {
            settings: _settings,
            controlsContainer: _controlsContainer,
            container: _container,
            plotContainer: _plotContainer,
            data: _data,
            id: _id,
            plotType: _plotType,
            refreshPlot,
            updateMenueLabelsForFocus: _updateMenueLabelsForFocus,
            });
        }

        
        /**
         * Reload the data and redraw the plot
         * @param {AbortSignal} [signal] - Optional abort signal of the update that asks for it
         * @returns {Promise<void>} - Promise that resolves when the plot is refreshed
         */
        async function refreshPlot(signal) {
            // One signal per load (utils/load-scope.js): a newer load of this
            // panel, closing it and the overlay's Cancel abort it
            signal = beginLoad(_plotContainer, 'plot', signal);
            try {
                await loadDataAndCreatePlot(_container, _plotContainer, _settings, _data, _id, _isFirstLoad, signal);
                watchLegendLevels(_plotContainer, _id);
            } catch (error) {
                // Only log non-abort errors
                if (!error || error.name !== 'AbortError') {
                    console.error(`Error refreshing cell plot ${_id}:`, error);
                    throw error;
                }
                if (window.Config && window.Config.DEBUG_MODE) {
                    console.debug(`Plot refresh aborted for ${_id}`);
                }
            } finally {
                endLoad(_plotContainer, signal);
            }
            // loadDataAndCreatePlot returns quietly when it was aborted; the
            // Cancel button leaves what was drawn, or says there is nothing
            if (wasCancelled(signal)) {
                showCancelled(_plotContainer, 'cells',
                    !!(_plotContainer._fullLayout && Array.isArray(_plotContainer.data) && _plotContainer.data.length));
            }
        }


        /**
         * Update plot with current settings without recreating it
         * @param {boolean} fullDataUpdate - Whether to update all data or just visual properties 
         * @private
         */
        /**
         * Centralized function to efficiently update plot elements
         * @param {Object} options - Update options
         * @param {boolean} options.xAxis - Whether to update x-axis data
         * @param {boolean} options.yAxis - Whether to update y-axis data
         * @param {boolean} options.zAxis - Whether to update z-axis data
         * @param {boolean} options.colors - Whether to update any coloring properties
         * @param {boolean} options.colorData - Whether to update the color data array (set to true for new color data)
         * @param {boolean} options.colorScale - Whether to update the color scale only
         * @param {boolean} options.colorRange - Whether to update color range (min/max) only
         * @param {boolean} options.styling - Whether to update visual styling
         * @param {boolean} options.layout - Whether to update layout properties 
         * @param {boolean} options.filter - Whether to update the filtering (hide outliers)
         * @private
         */
        function _updatePlotElements(options = {}) {
            updatePlotElements(_plotContainer, _data, _settings, refreshPlot, options)
                .catch(error => {
                    console.error("Error in CellPlotPanel._updatePlotElements:", error);
                    refreshPlot();
                });
        }

        
        /**
         * Clean up resources
         */
        function cleanup() {
            if (_undo) { _undo.destroy(); _undo = null; }
            // what this plot shows from a provider (a score, a grouping) is no longer needed by it: each provider lets go
            // at once, and a value nothing else needs stops computing and leaves the memory guard's ledger
            if (_plotContainer) releaseSourceHost(_plotContainer);

            // Remove document event listeners
            if (handleFocusedCellChanged.eventHandler) {
                document.removeEventListener('focusedCellChanged', handleFocusedCellChanged.eventHandler);
            }
            
            if (handleFocusedGeneChanged.eventHandler) {
                document.removeEventListener('focusedGeneChanged', handleFocusedGeneChanged.eventHandler);
            }
            if (handleFocusedCellChanged.themeChanged) window.removeEventListener(THEME_EVENT, handleFocusedCellChanged.themeChanged);
            if (handleFocusedCellChanged.panelsChanged) {
                document.removeEventListener('annzarro:panels-changed', handleFocusedCellChanged.panelsChanged);
            }

            // Remove event listeners
            if (_plotContainer) {
                // Clean up any loading indicators before purging the plot
                if (window.loadingIndicator && typeof window.loadingIndicator.cleanupContainer === 'function') {
                    window.loadingIndicator.cleanupContainer(_plotContainer);
                }
                
                // Clean up aesthetics menu event listeners
                if (_plotContainer._aestheticsCleanup && typeof _plotContainer._aestheticsCleanup === 'function') {
                    _plotContainer._aestheticsCleanup();
                    _plotContainer._aestheticsCleanup = null;
                }
                
                // the WebGL side too: Plotly.purge leaves it to the garbage collector
                releasePlot(_plotContainer);
            }

            // A closed panel is kept for "Reopen", and this closure with it:
            // drop the loaded series, or closing frees nothing (a reopen
            // loads them again). A load still running is stopped.
            cancelLoads(_plotContainer);
            cancelIndexBuild(_plotContainer);
            Object.keys(_data).forEach(key => delete _data[key]);
            Object.assign(_data, { x: null, y: null, z: null, color: null });
            forget(_id);
            dropGrant(_id);       // the panel's try (amendment 1) ends with the panel

            // Clear container
            _container.innerHTML = '';
        }
        
        /**
         * Get panel ID
         * @returns {string} - Panel ID
         */
        function getId() {
            return _id;
        }
        
        /**
         * Get panel title
         * @returns {string} - Panel title
         */
        function getTitle() {
            return _title;
        }
        
        /**
         * Set panel title
         * @param {string} title - New title
         */
        function setTitle(title) {
            _title = title;
            // Update title in settings to ensure it's included in getConfig()
            _settings.title = title;
        }
        
        /**
         * Get panel type
         * @returns {string} - Panel type
         */
        function getType() {
            return 'cell-plot';
        }
        
        /**
         * Get panel configuration
         * @returns {Object} - Panel configuration
         */
        function getConfig() {
            return {
                title: _title,
                ..._settings,
                ...storedColorRange(_settings)   // Min/Max in data units, also under Log
            };
        }
        
        /**
         * Destroy the panel and clean up resources
         */
        function destroy() {
            // Clean up the resize observer if it exists
            if (_resizeObserver) {
                console.log(`Disconnecting ResizeObserver for ${_id}`);
                _resizeObserver.disconnect();
                _resizeObserver = null;
            }
            
            // Call the standard cleanup
            cleanup();
        }
        
        /**
         * Handle data updates, especially dataset changes
         * @param {string} updateType - Type of update
         * @param {Object} data - Update data
         * @returns {Promise<void>} - Promise that resolves when the update is complete
         */
        async function onDataUpdate(updateType, updateData) {
            // Check if an abort signal was provided in the update data
            const signal = updateData && updateData._abortSignal;
            
            // Process the update based on type
            // Other cells of the open dataset: the selectors still apply,
            // only the points change; drawn into the graph shown, which keeps
            // the view the user chose
            if (updateType === 'subsetChanged') {
                await refreshPlot(signal);
                return;
            }

            if (updateType === 'datasetChanged') {
                if (window.Config && window.Config.DEBUG_MODE) {
                    console.log(`CellPlot ${_id}: Dataset changed, reinitializing plot`);
                }
                
                // A panel made before the first dataset load began (its type
                // picked while the page was still starting) kept its "No
                // dataset loaded" screen and its hidden, disabled controls:
                // nothing lifted them when the dataset came. Lift them now,
                // and only then, so a panel that already had a dataset keeps
                // its controls as they are.
                const noDataScreen = document.getElementById(`loading-screen-${_id}`);
                if (noDataScreen && noDataScreen.style.display !== 'none') checkDatasetLoadingStatus(_id);

                // For dataset changes, fully reinitialize the plot with abort signal
                try {
                    const datasetPath = updateData["dataset"];
                    const datasetStructure = await DataManager.getDatasetStructure(datasetPath);

                    await initializeUIState(_id, _settings, datasetStructure, _plotType, _controlsContainer, 'cell-plot');

                    // Another dataset's coordinates: the zoom and camera chosen
                    // on the previous one do not apply (the plot is drawn into
                    // the same graph, under the new dataset's uirevision)
                    // A Refresh of the same dataset (the header's) re-reads it: the same coordinates, so the view stays
                    if (!(updateData && updateData.refresh)) {
                        _settings.viewport2D = null;
                        _settings.viewport3D = null;
                    }
                    await refreshPlot(signal);
                    // a dataset that arrived is not a change of the user's: Undo starts here (plot-undo.js)
                    if (_undo) _undo.settled();
                    
                    // If we get here, the operation completed successfully
                    return;
                } catch (error) {
                    // If this is an abort error, propagate it
                    if (error && error.name === 'AbortError') {
                        throw error;
                    }
                    
                    // Otherwise this plot shows its own failure instead of
                    // the previous dataset's plot (issue #2)
                    console.error(`Error updating cell plot ${_id}:`, error);
                    if (_plotContainer) {
                        drawPlaceholder(_plotContainer, error.coverage || Coverage.missing(GAP.FAILED,
                            error.message || 'unknown error',
                            { source: 'loading dataset', unit: 'cells' }), 'cells');
                    }
                }
            } 
            
            // Handle table updates for filtering
            else if (updateType === 'tableChanged' || updateType === 'tableFiltered') {
                // Check if the update is from the table we're using for filtering
                // or if it's a direct tableChanged event without specific ID
                const tableId = updateData?.id || '';
                
                // Handle both: 
                // 1. Updates from specific table we're filtering by
                // 2. Direct tableChanged events (e.g., when a table is no longer available)
                // a table the plot colours or lays out by is read again: the points move between the two traces
                if (tableId !== '' && readsTableSource(_settings, tableId)) {
                    try {
                        await refreshPlot();
                        return;
                    } catch (error) {
                        if (error && error.name === 'AbortError') throw error;
                        console.error(`Error updating cell plot ${_id} after its table source changed:`, error);
                    }
                }
                if (tableId === '' || tableId === _settings.tableFilter) {
                    if (window.Config && window.Config.DEBUG_MODE) {
                        console.log(`CellPlot ${_id}: Filtered table ${tableId || 'none'} changed, updating plot`);
                    }
                    
                    try {
                        // Update the plot based on the table change
                        await updatePlotOnTableChange(_plotContainer, _data, _settings, refreshPlot);
                        
                        return;
                    } catch (error) {
                        if (error && error.name === 'AbortError') {
                            throw error;
                        }
                        console.error(`Error updating cell plot ${_id} after table change:`, error);
                    }
                }
            }
            
            // Return a resolved promise to indicate completion
            return Promise.resolve();
        }

        /**
         * Set specific values of the config
         * @param {Object} config - New configuration
         */
        function setConfig(config) {
            if (!config) return;
            config = restoreColorRange(config);
            
            // Update settings with new configuration
            Object.keys(config).forEach(key => {
                _settings[key] = config[key];
            });
            if ('hoverInfo' in config) _settings.hoverInfo = shownHoverInfo(_settings.hoverInfo, 'cells');
        }

        /**
         * Update panel configuration
         * @param {Object} config - New configuration
         */
        function updateConfig(config) {
            if (!config) return;
            config = restoreColorRange(config);
            
            // Update title if provided
            if (config.title) {
                _title = config.title;
            }
            
            // Update other settings if needed
            Object.keys(config).forEach(key => {
                if (key !== 'title' && _settings[key] !== undefined) {
                    _settings[key] = config[key];
                }
            });
            if ('hoverInfo' in config) _settings.hoverInfo = shownHoverInfo(_settings.hoverInfo, 'cells');
        }
        
        // Public API
        const api = {
            init,
            refreshPlot,
            /**
             * The levels row `role` leaves out (utils/hidden-levels.js): written on the row's setting, one step of Undo.
             * @returns {boolean} false when the row has no source with levels
             */
            setHiddenLevels: (role, list) => {
                const row = _settings[role];
                if (!row || !row.type || row.type === 'none') return false;
                if (list.length) row.hiddenLevels = list; else delete row.hiddenLevels;
                document.dispatchEvent(new CustomEvent('plotSettingsChanged', { detail: { id: _id, setting: 'hiddenLevels', value: list } }));
                return true;
            },
            // the values the plot was drawn from, for a look that is changed in place (utils/cell-group-source.js)
            getPlotData: () => _data,
            cleanup,
            destroy,
            getId,
            getTitle,
            setTitle,
            getType,
            getConfig,
            setConfig,
            updateConfig,
            // gene-score sources with no layer take the signature's input as it is now (utils/score-column.js)
            pinScoreLayers: () => pinLayers(_settings, () => ''),
            onDataUpdate
        };
        return api;
    }
    
    // Register this panel type with the PanelManager
    PanelManager.registerPanelType('cell-plot', CellPlotPanel);
    
    return CellPlotPanel;
})();

// Export the module
export { CellPlotPanel };