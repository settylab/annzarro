import { DEFAULT_FONT } from '../../utils/fonts.js';
import { sweepStaleRecords } from '../../utils/host-binding.js';
import { plotlyColorscale } from '../../utils/color-scales.js';
import { DataManager } from '../../data-manager.js';
import { plotColour, constantColour } from '../../utils/plot-theme.js';
import { RemoteNames } from '../../utils/remote-names.js';
import { 
  loadAxisData, 
  createFilterMask, 
  applyFilterMask, 
  updateTableEntities,
  panelLoadCoverage,
  withSubsetCoverage,
  stableAxisRanges,
  notePinned,
  applyHoverInfo,
  sortTracesByColor,
  unsortTraces,
  applyLogColor,
  applyLogColorbar,
  loadingIndicator,
  followDrawnPoints
} from '../plot-utilities/plot-make.js';
import { updateColorControlsVisibility, updateColorSliderUI } from './panel-ui-update.js';
import { unsPaletteTag, UNS_PALETTE_TAG } from '../../utils/uns-palette.js';
import { sortedDistinct } from '../../utils/categorical-colours.js';
import { notePaletteSource } from '../../ui/palette-select.js';
import { processCategories, isLegendProxy, keepsOwnMarker, axisTitle, axisChangeRelayout, NOT_IN_TABLE, IN_TABLE, POINTS } from './plot-make-helper.js';
import { greyMarker } from '../../utils/point-style.js';
import { applyAllAestheticSettings } from './plot-aesthetics-menu.js';
import { colourBar } from './colour-bar.js';
import { arrayMin, arrayMax } from '../../utils/array-stats.js';
import { Coverage, classifyFilterStats } from '../../utils/coverage.js';
import { renderCoverageNotice, setStatusTag, withCoverageAnnotation, showCancelled } from '../../utils/panel-surface.js';
import { registerPlot, requestUpdate } from './request-update.js';
import { withPlotlyBatch } from '../../utils/plotly-batch.js';
import { setGlMarkers, setGlPoint } from '../../utils/gl-markers.js';
import { recordLoad } from '../../utils/subset-presets.js';
import { recolourCheck, refusalText, bindingLabel } from '../../utils/memory-guard-ui.js';
import { MEMORY_ADVICE } from '../../utils/memory-guard.js';
import { colourTitle } from '../../utils/plot-titles.js';
import { legendUirevision } from '../../utils/legend-entries.js';
import { legendTitleText, legendTitleFontSize } from '../../utils/legend-options.js';
import { highlightLargeFocus, clearLargeFocus, restyleLargeFocus } from './large-interact.js';
import { large3dPointSize, large3dOpacity, large3dLookTags } from '../../utils/large-3d-look.js';
import { discCanaryLimit } from '../../utils/disc-canary.js';
import { Config } from '../../config.js';
import { focusMarker, focusRestyle, focusSize, focusParams } from '../../utils/focus-style.js';

import { isList } from '../../utils/take-at.js';
const FOCUS_RING = 'focused-ring';   // trace.meta of the ring of a cell outside the subset: a no-fill dot is hollow too




/**
 * Whether `data` is a complete load for the dataset that is loaded now.
 *
 * loadDataAndCreatePlot clears the series and rebuilds them asynchronously.
 * During a dataset switch a table reloads and fires tableChanged, and the
 * focus is re-resolved, while the plot's own reload is still in flight; the
 * incremental update those trigger then read `data.x` / `data.color` as null
 * (TypeError in createFilterMask / processCategories, caught, and a second
 * full redraw). Data is current only once a load has stamped it with the
 * dataset generation it was read under, and that generation is still live.
 * @param {Object} data - A plot panel's data cache
 * @returns {boolean}
 */
export function isPlotDataCurrent(data) {
    return !!(data && data.generation !== null && data.generation !== undefined
        && data.generation === DataManager.getDatasetGeneration()
        && data.x && data.y && data.x.values && data.y.values);
}

/**
 * Where each name is in `entities`, as a function, from one pass over the list.
 * A search of the list per point was quadratic: an axis change on a categorical
 * Cell Plot of 100,000 cells held the page for 4 s, and two changes in a row
 * (the second made while the first loaded) froze it. Cells kept on the server
 * (RemoteNames) answer from their own index.
 * @param {Array|Object} entities - the names of the plot's points
 * @returns {(name: string) => number} the position of a name, -1 if absent
 */
export function positionLookup(entities) {
    if (entities instanceof RemoteNames) return (name) => entities.indexOf(name);
    const at = typeof entities.at === 'function' ? (i) => entities.at(i) : (i) => entities[i];
    const index = new Map();
    for (let i = 0; i < entities.length; i++) {
        const name = at(i);
        if (!index.has(name)) index.set(name, i);      // the first, as indexOf
    }
    return (name) => {
        const i = index.get(name);
        return i === undefined ? -1 : i;
    };
}

/**
 * Centralized function to efficiently update plot elements.
 *
 * @param {HTMLElement} plotContainer - The DOM element containing the plot.
 * @param {object} data - The data object containing x, y, z, color, cells or genes, etc.
 * @param {object} settings - The settings for the plot (e.g., x, y, z, color, point sizes).
 * @param {object} options - Update options.
 * @param {boolean} options.xAxis - Whether to update x-axis data.
 * @param {boolean} options.yAxis - Whether to update y-axis data.
 * @param {boolean} options.zAxis - Whether to update z-axis data.
 * @param {boolean} options.colors - Whether to update any coloring properties.
 * @param {boolean} options.colorScale - Whether to update the color scale only.
 * @param {boolean} options.colorRange - Whether to update color range (min/max) only.
 * @param {boolean} options.styling - Whether to update visual styling.
 * @param {boolean} options.layout - Whether to update layout properties/
 * @param {Function} refreshPlot - Fallback function to recreate the plot.
 * @param {boolean} options.filter - Whether to update filtering (hide outliers).
 * @returns {Promise<void>} A promise that resolves when the update is complete.
 */
export function updatePlotElements(plotContainer, data, settings, refreshPlot, options = {}) {
    // an axis set to another source says nothing of the one it left: a refusal never changes, so nothing else would clear it
    if (plotContainer) sweepStaleRecords(plotContainer);
    // A refusal of large-plot mode is up over the plot that was there (plot-make.js): that plot is not what the settings
    // describe, so no part of it is updated; the full load decides again, with the change, and clears the refusal
    if (plotContainer && plotContainer.__azRefused) return Promise.resolve(refreshPlot());
    // One update at a time per graph. Each one unsorts the traces, edits them and sorts them again by colour
    // (sortTracesByColor), with awaits between: two at once (a colour slider dragged) unsorted each other's order and
    // left the points drawn in another order than a fresh draw (render drift, decision 39). An update asked for
    // while one runs waits; several waiting become one, with every part any of them asked for.
    if (!plotContainer) return updateNow(plotContainer, data, settings, refreshPlot, options);
    const q = plotContainer.__azUpdates || (plotContainer.__azUpdates = { running: null, waiting: null });
    if (q.waiting) {
        for (const [k, v] of Object.entries(options)) if (v) q.waiting.options[k] = true;
        Object.assign(q.waiting, { data, settings, refreshPlot });
        return q.waiting.done;
    }
    if (!q.running) {
        q.running = updateNow(plotContainer, data, settings, refreshPlot, options).finally(() => { q.running = null; });
        return q.running;
    }
    const next = { data, settings, refreshPlot, options: { ...options } };
    next.done = q.running.catch(() => {}).then(() => {
        q.waiting = null;
        q.running = updateNow(plotContainer, next.data, next.settings, next.refreshPlot, next.options).finally(() => { q.running = null; });
        return q.running;
    });
    q.waiting = next;
    return next.done;
}

async function updateNow(plotContainer, data, settings, refreshPlot, options = {}) {
    const defaultOptions = {
        xAxis: false,
        yAxis: false,
        zAxis: false,
        colors: false,
        colorScale: false,
        colorRange: false,
        styling: false,
        layout: false,
        filter: false 
    };
    
    // A large plot (large-plot.js) has no incremental updates: redraw it. So is a plot drawn with a filter
    // that is not applied yet (no points), or that is not applied yet now
    if (data && (data.large || data.tableFilterUnresolved || (plotContainer && plotContainer.__drawnUnresolved))) {
        refreshPlot();
        return;
    }

    // Merge provided options with defaults
    const updateOptions = { ...defaultOptions, ...options };

    // Check for required container element
    if (!plotContainer || !plotContainer.parentNode) {
        console.warn("Plot container doesn't exist or is not in the DOM, cannot update");
        return;
    }

    // Check if there is a Plotly plot in the plotContainer.
    if (!plotContainer.data || !Array.isArray(plotContainer.data) || plotContainer.data.length === 0) {
        console.warn("No Plotly plot found in the container, recreating plot");
        refreshPlot();
        return;
    }

    // A reload is rebuilding the series (or they are from the previous
    // dataset): leave the plot to that reload, which draws current settings.
    if (!isPlotDataCurrent(data)) {
        return;
    }
    
    // Every Plotly edit in apply() goes to a copy of the figure, drawn once
    // at the end (utils/plotly-batch.js): one recalculation of the points
    // instead of one per restyle. A case only a full redraw can show throws
    // RefreshNeeded, so the batch is dropped instead of drawn first.
    const apply = async () => {
        const refreshPlot = () => { throw new RefreshNeeded(); };

        removeHighlight(plotContainer); // One trace less to take care of
        // back to data order: the updates below write arrays in data order
        await unsortTraces(plotContainer);

        const is3D = plotContainer.data[0].type === 'scatter3d';
        const shouldBe3D = settings.z !== null;
        const isNumerical = data.colorType === 'numerical';
        const isCategorical = data.colorType === 'categorical';
        const entityType = data.entities
        const hasTableMask = data.tableFilterMask !== null && data.tableFilterMask?.length > 0;

        // Apply filtering using the shared functions from plot-make.js
        
        // First create the mask and get statistics - always run this to count NaNs
        const { indexMask, filterStats } = createFilterMask(data, settings);

        // Hiding or showing points changes the number drawn: automatic size
        // and opacity follow it (the styling step below restyles the markers)
        if (followDrawnPoints(plotContainer, settings, filterStats.shown)) {
            updateOptions.styling = true;
        }
        
        // Restate the panel's coverage. An incremental update changes what is
        // on screen, so a notice left over from the previous render would be
        // stale -- and a stale "all shown" is the same lie as no notice at all.
        const coverageUnit = entityType === 'genes' ? 'genes' : 'cells';
        // RECOMPUTED from the series now in `data`, not read from
        // `data.coverage` -- which is written only by the full render, so on
        // this path it described the PREVIOUS axis. Reading it here licensed a
        // suppression from the fresh axis while the sentence came from the
        // stale panel, and the user got a headline with no reason at all.
        const loaded = panelLoadCoverage(data, settings, coverageUnit);
        data.coverage = loaded;
        // Per AXIS, not per panel: only the series that loaded x can explain x.
        const liveCoverage = withSubsetCoverage(Coverage.merge([
            loaded,
            classifyFilterStats(filterStats, coverageUnit, {
                axisCoverage: {
                    x: data.x && data.x.coverage, y: data.y && data.y.coverage,
                    z: data.z && data.z.coverage
                }
            })
        ], coverageUnit), coverageUnit);
        renderCoverageNotice(plotContainer, liveCoverage, coverageUnit, { persistent: true });
        try {
            const relaid = withCoverageAnnotation(
                (plotContainer.layout || {}), liveCoverage
            );
            Plotly.relayout(plotContainer, { annotations: relaid.annotations });
        } catch (e) {
            console.warn('Could not restate coverage annotation on the plot:', e);
        }

        // FILTER-ONLY MODE: apply filtering updates only.
        if (updateOptions.filter) {
            
            // Get entity data using our helper function
            const entities = data[entityType];
            if (!entities) {
                console.warn("Entities data is not present, skipping filtering updates.");
            } else {
                // When filter==true and tableFilterMask exists, use it to further subset data
                // but only for the trace that is named "In table"
                if (hasTableMask && plotContainer.data && plotContainer.data.length > 1) {
                    // Find index of trace named "In table"
                    const tableTraceIndex = plotContainer.data.findIndex(trace => trace && trace.name != "Not in table");
                    
                    if (tableTraceIndex >= 0) {
                        // Apply both indexMask and tableFilterMask
                        const combinedMask = indexMask.map((keep, i) => keep && data.tableFilterMask[i]);
                        const filteredData = applyFilterMask(data, combinedMask);
                        
                        const update = {
                            x: [filteredData.x.values],
                            y: [filteredData.y.values],
                            'marker.color': [filteredData.color],
                            text: [DataManager.cellLabels(filteredData[entityType])],
                            customdata: [filteredData.customdata]
                        };
                        
                        if (shouldBe3D && filteredData.z) {
                            update.z = [filteredData.z.values];
                        }
                        
                        // Only update the "In table" trace
                        Plotly.restyle(plotContainer, update, [tableTraceIndex]);
                    } else {
                        // If no "In table" trace found, try to find any trace that's not "Not in table"
                        const alternativeTraceIndex = plotContainer.data.findIndex(trace => trace && trace.name !== "Not in table");
                        
                        if (alternativeTraceIndex >= 0) {
                            // Apply both indexMask and tableFilterMask
                            const combinedMask = indexMask.map((keep, i) => keep && data.tableFilterMask[i]);
                            const filteredData = applyFilterMask(data, combinedMask);
                            
                            const update = {
                                x: [filteredData.x.values],
                                y: [filteredData.y.values],
                                'marker.color': [filteredData.color],
                                text: [DataManager.cellLabels(filteredData[entityType])],
                                customdata: [filteredData.customdata]
                            };
                            
                            if (shouldBe3D && filteredData.z) {
                                update.z = [filteredData.z.values];
                            }
                            
                            // Update the alternative trace
                            Plotly.restyle(plotContainer, update, [alternativeTraceIndex]);
                        } else {
                            // If no suitable trace found, fall back to standard approach
                            const filteredData = applyFilterMask(data, indexMask);
                            
                            const update = {
                                x: [filteredData.x.values],
                                y: [filteredData.y.values],
                                'marker.color': [filteredData.color],
                                text: [DataManager.cellLabels(filteredData[entityType])],
                                customdata: [filteredData.customdata]
                            };
                            
                            if (shouldBe3D && filteredData.z) {
                                update.z = [filteredData.z.values];
                            }
                            
                            Plotly.restyle(plotContainer, update, [0]);
                        }
                    }
                } else {
                    // Standard approach without table filtering
                    const filteredData = applyFilterMask(data, indexMask);
                    
                    const update = {
                        x: [filteredData.x.values],
                        y: [filteredData.y.values],
                        'marker.color': [filteredData.color],
                        text: [DataManager.cellLabels(filteredData[entityType])],
                        customdata: [filteredData.customdata]
                    };
                    
                    if (shouldBe3D && filteredData.z) {
                        update.z = [filteredData.z.values];
                    }
                    
                    Plotly.restyle(plotContainer, update, [0]);
                }
            }
        }

        const hasMultipleTraces = plotContainer.data && plotContainer.data.length > 1;

        // Update POSITION data if required.
        const positionChange = updateOptions.xAxis || updateOptions.yAxis || updateOptions.zAxis;
        if (positionChange) {
            // Recreate plot if switching between 2D and 3D.
            if (is3D !== shouldBe3D) {
                refreshPlot();
                return;
            }
            
            if (isCategorical || hasMultipleTraces) {
                try {
                    // Determine entity type
                    const entities = data[entityType];
                    if (!entities) {
                        console.warn("Entities data is not present, skipping filtering updates.");
                        throw new Error("Entities data is not present");
                    }
                    
                    // Update each trace independently for categorical data.
                    const positionOf = positionLookup(entities);
                    plotContainer.data.forEach((trace, i) => {
                        if (trace.mode !== 'markers') return;
                        const entityNames = trace.customdata;
                        if (!entityNames || !entityNames.length) return;

                        // Map entity names back to indices for accessing coordinate data
                        const indices = entityNames.map(positionOf).filter(idx => idx !== -1);
                        if (!indices.length) return;

                        const update = {};
                        if (updateOptions.xAxis && data.x?.values) update.x = [indices.map(idx => data.x.values[idx])];
                        if (updateOptions.yAxis && data.y?.values) update.y = [indices.map(idx => data.y.values[idx])];
                        if (updateOptions.zAxis && data.z?.values && shouldBe3D) update.z = [indices.map(idx => data.z.values[idx])];
                        update.text = [DataManager.cellLabels(entityNames)];
                        update.customdata = [entityNames];

                        if (Object.keys(update).length > 0) {
                            Plotly.restyle(plotContainer, update, [i]);
                        }
                    });
                } catch (error) {
                    console.error("Error updating categorical trace positions:", error);
                    refreshPlot();
                    return;
                }
                
            } else {
                // Standard update for a single trace (numerical data).
                const update = {};
                const applyMask = idx => !indexMask || indexMask[idx];
                
                const fx = updateOptions.xAxis ? data.x.values.filter((_, i) => applyMask(i)) : null;
                const fy = updateOptions.yAxis ? data.y.values.filter((_, i) => applyMask(i)) : null;
                const fz = updateOptions.zAxis && data.z?.values && shouldBe3D ? data.z.values.filter((_, i) => applyMask(i)) : null;
                
                if (fx) update.x = [fx];
                if (fy) update.y = [fy];
                if (fz) update.z = [fz];
                
                if (Object.keys(update).length > 0) {
                    console.log("Updating position data:", update);
                    Plotly.restyle(plotContainer, update, [0]);
                }
            }
        }
        
        // COLOR DATA UPDATES
        if (updateOptions.colors && data.color) {
            // From a number colour to none or one colour: drawn again. The restyle below kept the number colour's
            // scale and colour bar on the trace, which a fresh draw of no colour does not have (render drift)
            if (!isNumerical && !isCategorical && plotContainer.data.some(t => t && t.marker && t.marker.colorscale !== undefined
                && (Array.isArray(t.marker.color) || ArrayBuffer.isView(t.marker.color)))) refreshPlot();

            // When switching from categorical (multiple traces) to numerical (single trace)
            if (!isCategorical && hasMultipleTraces && !hasTableMask) {
                // To no colour (or one colour): drawn again. The trace below is a number colour's, and it drew the
                // constant as numbers with a colour bar where a fresh draw has one plain colour (render drift)
                if (!isNumerical) refreshPlot();
                // Create a new single trace using the data object
                const newTrace = {
                    type: settings.z ? 'scatter3d' : 'scattergl',
                    mode: 'markers',
                    name: POINTS,
                    x: data.x.values,
                    y: data.y.values,
                    text: DataManager.cellLabels(data[entityType]),
                    customdata: data[entityType],
                    hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` +
                        (settings.z ? `<br>z: %{z}` : '') +
                        `<br>c: %{marker.color}<extra></extra>`,
                    marker: {
                        size: settings.pointSize,
                        opacity: settings.pointOpacity,
                        color: data.color,
                        colorscale: plotlyColorscale(settings.colorScale),
                        reversescale: settings.colorReversed,
                        cmin: settings.colorMin !== null ? settings.colorMin : arrayMin(data.color.filter(v => !isNaN(v))),
                        cmax: settings.colorMax !== null ? settings.colorMax : arrayMax(data.color.filter(v => !isNaN(v))),
                        colorbar: colourBar(settings, colourTitle(settings.color)),
                        showscale: true
                    },
                    showlegend: false
                };
                
                if (settings.z) newTrace.z = data.z.values;
                
                // First remove all traces
                while (plotContainer.data.length > 0) {
                    Plotly.deleteTraces(plotContainer, 0);
                }
                
                // Add the new trace
                Plotly.addTraces(plotContainer, newTrace);
                    
            } else if (isCategorical) {
                // Get unique category values and prepare color data
                const catValues = data.colorCategories || sortedDistinct(data.color);
                // a provider's colours are its own (a grouping's); a column's are stored in uns
                let customColors = data.colorColours || null;
                
                // Try to load custom colors from uns if categoryPalette is set to "uns"
                // (read whichever palette is chosen: the menu offers Dataset colors while the column has some)
                if (!customColors) {
                    const colorKey = `${settings.color.key}_colors`;
                    const datasetPath = DataManager.getCurrentDataset();
                    try {
                        // DataManager.loadUns is async
                        const response = await DataManager.loadUns({
                            datasetPath: datasetPath,
                            unsKey: colorKey
                        });
                        
                        if (response && response.data) {
                            customColors = Array.isArray(response.data) ? response.data : [response.data];
                        }
                    } catch (error) {
                        console.warn(`Error fetching custom colors from uns.${colorKey}:`, error);
                    }
                }
                
                // Process categories to create traces for each category, from
                // the same masked points as the full render: with Hide NaN on,
                // the points it counted as hidden must not be drawn under NA.
                const shownData = (settings.hideNaN || settings.hideOutliers || filterStats.offHidden > 0)
                    ? applyFilterMask(data, indexMask) : data;
                const categoricalTraces = processCategories(settings, shownData, catValues, customColors);
                
                // Remove all existing traces
                while (plotContainer.data.length > 0) {
                    Plotly.deleteTraces(plotContainer, 0);
                }
                
                // Add new categorical traces
                Plotly.addTraces(plotContainer, categoricalTraces);
                notePaletteSource(plotContainer, categoricalTraces.paletteSource, categoricalTraces.paletteColours);
                if (settings.categoryPalette === "uns" && !data.colorColours) {
                    setStatusTag(plotContainer, UNS_PALETTE_TAG,
                        unsPaletteTag(customColors, categoricalTraces.categoryCount));
                }
                
                // Update the legend title for categorical data; the entries
                // hidden with the legend are kept for this colour column only
                Plotly.relayout(plotContainer, {
                    'legend.uirevision': legendUirevision(
                        (plotContainer.layout && plotContainer.layout.uirevision) || 'view', settings.color),
                    'legend.title.text': legendTitleText(settings),
                    'legend.title.font': { 
                        size: legendTitleFontSize(settings),
                        family: settings.fontFamily || DEFAULT_FONT,
                        color: plotColour(settings, 'textColor')
                    }
                });
                  
            } else if (isNumerical) {
              // Handle numerical coloring with table filtering
              const isTableFilterActive = settings.tableFilter && settings.tableFilter !== 'none' && data.tableEntities;
              
              // Special case: if we have table filtering active 
              if (isTableFilterActive) {
                const entityKey = data.entities;
                const entities = data[entityKey];
                
                // Split into table and non-table indices
                const tableIndices = [];
                const nonTableIndices = [];
                
                entities.forEach((entity, i) => {
                  if (data.tableEntities.has(entity)) {
                    tableIndices.push(i);
                  } else {
                    nonTableIndices.push(i);
                  }
                });
                
                // Every point in the table, and a plot still drawn as one trace: recolour that trace. Anything
                // else is rebuilt, an empty group included: restyling trace 0 handed the "Not in table" trace
                // the colours of every point (and left the points that had just left the table out of the
                // plot), and a filter that matches nothing must grey every point, not only the old rest
                const drawnAsGroups = plotContainer.data.some(t => t && (t.name === NOT_IN_TABLE || t._azTable));
                if (nonTableIndices.length === 0 && !settings.removeNonTableEntries && !drawnAsGroups) {
                  // Fall back to standard numerical update
                  const update = {};
                  const applyMask = idx => !indexMask || indexMask[idx];
  
                  if (updateOptions.colors) {
                      update['marker.color'] = [data.color.filter((_, i) => applyMask(i))];
                  }
                  
                  if (updateOptions.colorScale || updateOptions.colors) {
                      update['marker.colorscale'] = [plotlyColorscale(settings.colorScale)];   // [ ]: a stops array is one value, not one per trace
                      update['marker.reversescale'] = settings.colorReversed;
                  }
                  
                  if (settings.colorMin !== null && (updateOptions.colorRange || updateOptions.colors)) {
                      update['marker.cmin'] = settings.colorMin;
                  }
                  
                  if (settings.colorMax !== null && (updateOptions.colorRange || updateOptions.colors)) {
                      update['marker.cmax'] = settings.colorMax;
                  }
                  
                  if (Object.keys(update).length > 0) {
                      Plotly.restyle(plotContainer, update, [0]);
                  }
                } else {
                  // Create traces based on table filter settings
                  const traces = [];
                  
                  // Apply the filter mask only to the table entities
                  // For numerical coloring with multiple traces, we only want to apply filtering 
                  // (like outlier removal) to the "In table" trace
                  const tableFilteredIndices = tableIndices.filter(idx => {
                    // Only apply outlier and NaN filtering to table entities
                    let keepPoint = true;
                    
                    // Apply color NaN filtering if enabled
                    if (settings.hideNaN && (data.color[idx] === null || isNaN(data.color[idx]))) {
                      keepPoint = false;
                    }
                    
                    // Apply outlier filtering if enabled
                    if (keepPoint && settings.hideOutliers) {
                      const colorVal = data.color[idx];
                      if (colorVal !== null && !isNaN(colorVal)) {
                        const cmin = settings.colorMin ?? arrayMin(data.color.filter(v => !isNaN(v)));
                        const cmax = settings.colorMax ?? arrayMax(data.color.filter(v => !isNaN(v)));
                        if (colorVal < cmin || colorVal > cmax) {
                          keepPoint = false;
                        }
                      }
                    }
                    
                    return keepPoint;
                  });
                  
                  // First, add the "Not in table" trace if we're not removing non-table entries
                  if (!settings.removeNonTableEntries && nonTableIndices.length > 0) {
                    const nonTableTrace = {
                      type: settings.z ? 'scatter3d' : 'scattergl',
                      mode: 'markers',
                      name: 'Not in table',
                      text: DataManager.cellLabels(nonTableIndices.map(i => entities[i])),
                      customdata: nonTableIndices.map(i => entities[i]),
                      hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                                    (settings.z ? `<br>z: %{z}` : '') + 
                                    `<extra></extra>`,
                      x: nonTableIndices.map(i => data.x.values[i]),
                      y: nonTableIndices.map(i => data.y.values[i]),
                      marker: {
                        ...greyMarker(settings, nonTableIndices.length),
                        showscale: false
                      },
                      // For numerical coloring, don't show in legend
                      showlegend: false
                    };
                    
                    // Add z-values for 3D plots
                    if (settings.z && data.z) {
                      nonTableTrace.z = nonTableIndices.map(i => data.z.values[i]);
                    }
                    
                    traces.push(nonTableTrace);
                  }
                  
                  // Then add the "In table" trace with filtered indices
                  if (tableFilteredIndices.length > 0) {
                    const tableTrace = {
                      type: settings.z ? 'scatter3d' : 'scattergl',
                      mode: 'markers',
                      // named as a fresh draw names it (plot-make.js IN_TABLE); told by _azTable
                      name: IN_TABLE,
                      _azTable: true,
                      text: DataManager.cellLabels(tableFilteredIndices.map(i => entities[i])),
                      customdata: tableFilteredIndices.map(i => entities[i]),
                      hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                                    (settings.z ? `<br>z: %{z}` : '') + 
                                    `<br>c: %{marker.color}<extra></extra>`,
                      x: tableFilteredIndices.map(i => data.x.values[i]),
                      y: tableFilteredIndices.map(i => data.y.values[i]),
                      marker: {
                        size: settings.pointSize,
                        opacity: settings.pointOpacity,
                        color: tableFilteredIndices.map(i => data.color[i]),
                        colorscale: plotlyColorscale(settings.colorScale),
                        reversescale: settings.colorReversed,
                        cmin: settings.colorMin !== null ? settings.colorMin : undefined,
                        cmax: settings.colorMax !== null ? settings.colorMax : undefined,
                        colorbar: colourBar(settings, colourTitle(settings.color)),
                        showscale: true
                      },
                      showlegend: false
                    };
                    
                    // Add z-values for 3D plots
                    if (settings.z && data.z) {
                      tableTrace.z = tableFilteredIndices.map(i => data.z.values[i]);
                    }
                    
                    traces.push(tableTrace);
                  }
                  
                  // First remove all existing traces
                  while (plotContainer.data.length > 0) {
                    Plotly.deleteTraces(plotContainer, 0);
                  }
                  
                  // Add new traces - order matters for z-index (first traces are drawn on bottom)
                  Plotly.addTraces(plotContainer, traces);
                }
              } else {
                // Standard numerical update (no table filter or removing non-table entries). A plot still drawn as
                // "In table" and "Not in table" (the filter just went) is drawn again: restyling trace 0 kept the
                // table's grouping and names, which a fresh draw of the same settings does not have (render drift)
                if (plotContainer.data.some(t => t && (t.name === NOT_IN_TABLE || t._azTable))) refreshPlot();
                const update = {};
                const applyMask = idx => !indexMask || indexMask[idx];

                if (updateOptions.colors) {
                    update['marker.color'] = [data.color.filter((_, i) => applyMask(i))];
                }
                
                if (updateOptions.colorScale || updateOptions.colors) {
                    update['marker.colorscale'] = [plotlyColorscale(settings.colorScale)];   // [ ]: a stops array is one value, not one per trace
                    update['marker.reversescale'] = settings.colorReversed;
                }
                
                // An unset bound goes back to Plotly's auto range (null): skipping
                // it kept the previous colour values' range on the trace
                if (updateOptions.colorRange || updateOptions.colors) {
                    update['marker.cmin'] = settings.colorMin ?? null;
                    update['marker.cmax'] = settings.colorMax ?? null;
                }
                
                if (Object.keys(update).length > 0) {
                    Plotly.restyle(plotContainer, update, [0]);
                }
              }
            } else if (data.colorType === 'constant') {
                // Handle constant color with table filtering
                const isTableFilterActive = settings.tableFilter && settings.tableFilter !== 'none' && data.tableEntities;
                
                // Special case: if we have table filtering active
                if (isTableFilterActive) {
                    const entityKey = data.entities;
                    const entities = data[entityKey];
                    
                    // Split into table and non-table indices
                    const tableIndices = [];
                    const nonTableIndices = [];
                    
                    entities.forEach((entity, i) => {
                        if (data.tableEntities.has(entity)) {
                            tableIndices.push(i);
                        } else {
                            nonTableIndices.push(i);
                        }
                    });
                    
                    // If one of the groups is empty, handle with standard approach
                    if (tableIndices.length === 0 || (nonTableIndices.length === 0 && !settings.removeNonTableEntries)) {
                        // Fall back to standard constant color update; a plot drawn as the table's groups is drawn again
                        if (plotContainer.data.some(t => t && (t.name === NOT_IN_TABLE || t._azTable))) refreshPlot();
                        const update = {};
                        update['marker.color'] = constantColour(settings);
                        update['marker.showscale'] = false;
                        update['showlegend'] = false;
                        
                        if (Object.keys(update).length > 0) {
                            Plotly.restyle(plotContainer, update, [0]);
                        }
                    } else {
                        // Create traces based on table filter settings
                        const traces = [];
                        
                        // First, add the "Not in table" trace if we're not removing non-table entries
                        if (!settings.removeNonTableEntries && nonTableIndices.length > 0) {
                            const nonTableTrace = {
                                type: settings.z ? 'scatter3d' : 'scattergl',
                                mode: 'markers',
                                name: 'Not in table',
                                text: DataManager.cellLabels(nonTableIndices.map(i => entities[i])),
                                customdata: nonTableIndices.map(i => entities[i]),
                                hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                                            (settings.z ? `<br>z: %{z}` : '') + 
                                            `<extra></extra>`,
                                x: nonTableIndices.map(i => data.x.values[i]),
                                y: nonTableIndices.map(i => data.y.values[i]),
                                marker: {
                                    ...greyMarker(settings, nonTableIndices.length),
                                    showscale: false
                                },
                                showlegend: false
                            };
                            
                            // Add z-values for 3D plots
                            if (settings.z && data.z) {
                                nonTableTrace.z = nonTableIndices.map(i => data.z.values[i]);
                            }
                            
                            traces.push(nonTableTrace);
                        }
                        
                        // Then add the "In table" trace with table indices
                        // For constant color, we don't need to apply outlier filtering
                        if (tableIndices.length > 0) {
                            const tableTrace = {
                                type: settings.z ? 'scatter3d' : 'scattergl',
                                mode: 'markers',
                                name: IN_TABLE,               // as a fresh draw names it (plot-make.js)
                                _azTable: true,
                                text: DataManager.cellLabels(tableIndices.map(i => entities[i])),
                                customdata: tableIndices.map(i => entities[i]),
                                hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                                            (settings.z ? `<br>z: %{z}` : '') + 
                                            `<extra></extra>`,
                                x: tableIndices.map(i => data.x.values[i]),
                                y: tableIndices.map(i => data.y.values[i]),
                                marker: {
                                    size: settings.pointSize,
                                    opacity: settings.pointOpacity,
                                    color: constantColour(settings),
                                    showscale: false
                                },
                                showlegend: false
                            };
                            
                            // Add z-values for 3D plots
                            if (settings.z && data.z) {
                                tableTrace.z = tableIndices.map(i => data.z.values[i]);
                            }
                            
                            traces.push(tableTrace);
                        }
                        
                        // First remove all existing traces
                        while (plotContainer.data.length > 0) {
                            Plotly.deleteTraces(plotContainer, 0);
                        }
                        
                        // Add new traces - order matters for z-index (first traces are drawn on bottom)
                        Plotly.addTraces(plotContainer, traces);
                    }
                } else {
                    // Standard constant color update (no table filter or removing non-table entries); a plot drawn
                    // as the table's groups is drawn again, as for a number colour
                    if (plotContainer.data.some(t => t && (t.name === NOT_IN_TABLE || t._azTable))) refreshPlot();
                    const update = {};
                    update['marker.color'] = constantColour(settings);
                    update['marker.showscale'] = false;
                    update['showlegend'] = false;
                    
                    if (Object.keys(update).length > 0) {
                        Plotly.restyle(plotContainer, update, [0]);
                    }
                }
            } else {
                refreshPlot();
                return;
            }
        }

        // Filtering removed or restored points: keep the axes on all points, with the ranges a fresh draw of the same
        // settings pins (stableAxisRanges). Keeping Plotly's autorange of the moment instead (its padding is in px)
        // left the plot wider than its own link drew it (render drift, decision 39)
        if (updateOptions.filter) {
            const pinned = stableAxisRanges(data, settings);
            if (pinned) {
                // awaited: the highlight below snapshots the layout and puts it
                // back, which would otherwise undo this
                try {
                    await Plotly.relayout(plotContainer, pinned);
                } catch (err) {
                    console.warn('Axis range update skipped:', err && err.message);
                }
            }
        }

        // A new field on an axis: the axis takes the type of its data (the old type
        // stays on a graph redrawn in place), and the zoom made on the old field goes
        const changedAxes = ['x', 'y', 'z'].filter(a => updateOptions[`${a}Axis`]);
        if (changedAxes.length) {
            const update = axisChangeRelayout(settings, data, changedAxes,
                (plotContainer.layout && plotContainer.layout.uirevision) || 'view');
            if (!settings.z) settings.viewport2D = null;
            const pinned = settings.z ? null : stableAxisRanges(data, settings);
            if (pinned) {       // hidden points keep the axes on all points: that range, not a fit
                for (const key of Object.keys(pinned)) delete update[key.replace('.range', '.autorange')];
                Object.assign(update, pinned);
            }
            if (Object.keys(update).length) {
                try {
                    await Plotly.relayout(plotContainer, update);
                } catch (err) {
                    console.warn('Axis type update skipped:', err && err.message);
                }
            }
        }

        // hover labels for whatever traces the update left
        await applyHoverInfo(plotContainer, data, settings);
        await applyLogColorbar(plotContainer, data, settings);
        await sortTracesByColor(plotContainer, settings);

        // bring back the focused entity if enabled
        highlightFocusedEntity(plotContainer, data, settings, entityType);
        
        // STYLING UPDATES (e.g., point size and opacity)
        if (updateOptions.styling) {
            const update = {
                'marker.size': settings.pointSize,
                'marker.opacity': settings.pointOpacity
            };
            
            const dataTraceIndices = plotContainer.data
                .map((trace, i) => (trace && !isLegendProxy(trace) && trace.name !== NOT_IN_TABLE
                    && trace.name !== `Focused ${entityType === 'cells' ? 'Cell' : 'Gene'}` ? i : -1))
                .filter(i => i !== -1);
            
            if (dataTraceIndices.length > 0) {
                Plotly.restyle(plotContainer, update, dataTraceIndices);
            }
            
            const highlightIndex = plotContainer.data.findIndex(trace => trace && trace.name === `Focused ${entityType === 'cells' ? 'Cell' : 'Gene'}`);
            if (highlightIndex >= 0) {
                // the focused marker's own style (utils/focus-style.js)
                Plotly.restyle(plotContainer, focusWant(plotContainer.data[highlightIndex], settings), [highlightIndex]);
            }
        }
        
        // LAYOUT UPDATES (e.g., axis titles and colorbar properties)
        if (updateOptions.layout) {
            
            if (!plotContainer || !plotContainer.data || !plotContainer.data[0]) {
                console.warn("Unable to update layout: plot or container is not valid");
                return;
            }
            
            if (settings && settings.color && settings.color.type && settings.color.key) {
                if (data.colorType === 'numerical') {
                    const colorbar = colourBar(settings, colourTitle(settings.color));
                    const restyleUpdate = {
                        'marker.colorbar': colorbar,
                        'marker.showscale': true,
                        'showlegend': false
                    };
                    Plotly.restyle(plotContainer, restyleUpdate, [0]);
                } else if (data.colorType === 'categorical') {
                    // Update the legend title for categorical data
                    Plotly.relayout(plotContainer, {
                        'legend.title.text': legendTitleText(settings),
                        'legend.title.font': { 
                            size: legendTitleFontSize(settings),
                            family: settings.fontFamily || DEFAULT_FONT,
                            color: plotColour(settings, 'textColor')
                        }
                    });
                } else if (settings.color.type === 'none' || data.colorType === 'constant') {
                    const restyleUpdate = {
                        'marker.showscale': false,
                        'showlegend': false
                    };
                    Plotly.restyle(plotContainer, restyleUpdate, [0]);
                }
            }
        }

        applyAllAestheticSettings(plotContainer, settings);
        // the log colour bar's ticks once more, after the aesthetics: they give the colour bar again without them,
        // which left a score recoloured under Log with linear tick labels (a fresh draw labels it last, too)
        await applyLogColorbar(plotContainer, data, settings);

        // what Hide NaN / outliers pin now, for the relayout handler (plot-make.js notePinned)
        notePinned(plotContainer, data, settings);
    };

    try {
        await withPlotlyBatch(plotContainer, apply);
    } catch (error) {
        if (!(error instanceof RefreshNeeded)) {
            console.error("Error updating plot:", error);
            console.log("Falling back to recreating the plot");
        }
        refreshPlot();
    }
}

/** Thrown inside updatePlotElements' batch when only a full redraw can show the update. */
class RefreshNeeded extends Error {}


// Plotly events after which a graph shows what was just set
const DRAWN_EVENTS = ['plotly_restyle', 'plotly_afterplot', 'plotly_react'];

/**
 * The registration of a Cell or Gene Plot with `requestUpdate` (request-update.js): how a role's series is read with the
 * settings as they are now, written into `data`, and drawn. A change of an axis or of the colour does not recreate the plot:
 * only that role's series is read and only what it changes is updated. Several settings in flight draw once, when the last
 * has landed.
 *
 * @param {object} context
 * @param {HTMLElement} context.controlsContainer - holds the UI controls
 * @param {HTMLElement} context.plotContainer - the DOM element that holds the plot
 * @param {Object} context.settings - plot configuration (axes, colour, ...)
 * @param {Object} context.data - the panel's data (x, y, z, color, ...)
 * @param {string|number} context.id - panel id, to find its controls
 * @param {string} context.plotType - 'cells' or 'genes'
 * @param {Function} context.refreshPlot - the full load, for what cannot be changed in place
 * @returns {object} the `plot` argument of registerPlot
 */
export function plotUpdateHooks({ controlsContainer, plotContainer, settings, data, id, plotType, refreshPlot }) {
    // The loading overlay of a recolour stays until the colours are drawn, not only while the column loads: on a remote
    // store the category colours (uns.<key>_colors) took seconds more, and the plot sat on the old colours with nothing
    // saying why. Not until the update's tail is done: after the colours are drawn, drawing order, hover labels and the
    // like take another second at 1M points, with the new colours already on screen.
    let overlays = 0;           // 'recolour' overlays this plot has up
    let owed = false;           // colours have landed in `data` and are not drawn yet
    let listening = false;      // hideOverlays waits for a drawn event
    let started = 0;
    const hideOverlays = () => {
        owed = false;
        while (overlays > 0) { overlays--; loadingIndicator.hide(plotContainer, 'recolour'); }
        listening = false;
        for (const ev of DRAWN_EVENTS) if (plotContainer.removeListener) plotContainer.removeListener(ev, hideOverlays);
    };
    return {
        needsFull: () => !!(plotContainer && plotContainer.__azRefused) || !data || data.generation == null || !!data.large,
        fullLoad: () => refreshPlot(),
        declined: (role) => {
            if (role !== 'color') return false;
            // the new colour series and the restyle need memory next to the old ones
            const memory = recolourCheck(plotContainer);
            if (memory.verdict === 'block') {
                const why = refusalText(memory, MEMORY_ADVICE);
                setStatusTag(plotContainer, 'memory', { text: `Color not changed: ${bindingLabel(memory.binding)}`, severity: 'warning',
                    title: why, pop: { text: why, actions: [['subset', 'Subset\u2026']] } });
                return true;
            }
            setStatusTag(plotContainer, 'memory', null);
            setStatusTag(plotContainer, UNS_PALETTE_TAG, null);
            return false;
        },
        busy: (role) => {
            if (role !== 'color') return;
            started = performance.now();
            overlays++;
            loadingIndicator.show(plotContainer, 'recolour');
        },
        idle: (role) => {
            // colours that landed are drawn by the merged draw, which hides the overlay; a load that ended without any
            // (aborted, failed, handed to a full load) hides its own
            if (role !== 'color' || owed || overlays === 0) return;
            overlays--;
            loadingIndicator.hide(plotContainer, 'recolour');
        },
        load: (role, signal) => (role === 'color'
            ? loadAxisData(settings.color, data.entities, plotContainer, { role: 'colour', panel: settings, signal, axis: 'color' })
            : loadAxisData(settings[role], plotType, plotContainer, { signal, axis: role })),
        write: (role, loaded) => {
            if (role !== 'color') {
                if (!loaded || !loaded.values) return null;
                data[role] = loaded;
                return { [`${role}Axis`]: true, layout: true };
            }
            if (!loaded || !loaded.values) {
                console.warn('No valid color data returned, falling back to full plot reload');
                return null;
            }
            // Update the data cache with new color information.
            data.color = loaded.values;
            data.colorType = loaded.type;
            applyLogColor(data, settings);
            data.colorCategories = loaded.categories;
            // a provider's own colours, one per category (a grouping's); the dataset's are read from uns at the draw
            data.colorColours = loaded.colours || null;
            data.colorRankOf = loaded.rankOf || null;
            // each category's place in the legend, a grouping's display order (null: the order the categories came in)
            data.colorLegendRank = loaded.legendRank || null;
            data.colorIds = loaded.ids || null;
            data.colorRanked = !!loaded.ranked;
            data.colorGroupNames = loaded.groupNames || null;
            // what the legend calls the points without a category: a provider's own words ('Not in any group'), else 'NA'
            data.colorMissingLabel = loaded.missingLabel || null;
            // the cells of a group that is turned off in the grouping are not drawn: 1 = leave out (createFilterMask)
            data.colorHide = loaded.hide || null;
            data.colorHideInfo = loaded.hideInfo || null;
            // Colour DESCRIBES the points (see ROLE). Without this the panel kept announcing the PREVIOUS colour column's
            // coverage -- and, on a refocus, said nothing about a varp/obsp/layer row that came back all blank for the newly
            // focused entity (settylab/annzarro#40).
            data.colorCoverage = loaded.coverage ? loaded.coverage.asDescribing() : null;
            // Update UI controls within the container.
            updateColorControlsVisibility(controlsContainer, data.colorType, id);
            updateColorSliderUI(controlsContainer, data, settings, id);
            // the first draw from here on carries the new colours
            owed = true;
            if (!listening && typeof plotContainer.on === 'function') {
                listening = true;
                for (const ev of DRAWN_EVENTS) plotContainer.on(ev, hideOverlays);
            }
            return { colors: true, colorScale: true, colorRange: true, filter: true, layout: true };
        },
        draw: async (flags) => {
            const recolour = !!flags.colors;
            try {
                await updatePlotElements(plotContainer, data, settings, refreshPlot, flags);
                if (recolour && data.entities !== 'genes' && data.color) {
                    recordLoad({ n: data.color.length, seconds: (performance.now() - started) / 1000, kind: 'recolour' });
                }
            } catch (error) {
                if (!recolour) {
                    console.error('Error updating the plot:', error);
                    refreshPlot();
                }
            } finally {
                hideOverlays();
            }
        },
        failed: (error, role) => {
            if (role === 'color') console.error('Error updating color data:', error);
            return refreshPlot();
        },
        cancelled: () => showCancelled(plotContainer, data.entities || plotType, true)
    };
}


/**
 * The colour of a plot changed: the whole path of a recolour as one call (registers the plot and requests the update).
 * The panels register once and call `requestUpdate`; this is the unit the Node tests of the colour path drive.
 * @returns {Promise<void>} when the new colours are drawn
 */
export function loadColorDataAndUpdatePlot(container, plotContainer, settings, data, id, refreshPlot) {
    registerPlot(plotContainer, plotUpdateHooks({ controlsContainer: container, plotContainer, settings, data, id, plotType: data && data.entities, refreshPlot }));
    return requestUpdate(plotContainer, ['color']);
}


/**
 * The status-strip tag of a LARGE cell plot whose focused cell the subset
 * does not show: large-plot mode draws no ring for it, so the strip says it,
 * and the tag's action goes to the part that shows it. A regular plot draws
 * the ring, and the header badge beside the focus control says it for every
 * panel, so it carries no tag: one fact, one place.
 * @param {HTMLElement} plotContainer
 * @param {Object} data - the plot's data ({cells, large?})
 * @param {Object} settings
 * @param {string|null} entityType
 */
export function noteFocusOutside(plotContainer, data, settings, entityType = null) {
  if (!plotContainer || !data || (entityType || data.entities) !== 'cells') return;
  const clear = () => setStatusTag(plotContainer, 'focus', null);
  const name = DataManager.getFocusedCell();
  if (!name || !data.large) return clear();
  DataManager.locateCell(name).then(cell => {
    if (DataManager.getFocusedCell() !== name || !plotContainer.isConnected) return;
    if (!(cell && !cell.shown && cell.row !== null)) return clear();
    setStatusTag(plotContainer, 'focus', {
      text: `${name} not shown`,
      title: `The focused cell ${name} is not in this part, so this plot has no marker for it`,
      pop: { text: `The focused cell ${name} is not among the cells shown.`,
             actions: [['focus-part', 'Go to its part']] }
    });
  }).catch(() => {});
}

/**
 * Highlights the focused entity (cell or gene) in the Plotly plot.
 *
 * @param {HTMLElement} plotContainer - The container element holding the plot.
 * @param {Object} data - The data object. Expected to have:
 *   - For cells: { x: { values: [...] }, y: { values: [...] }, (optional z: { values: [...] }), cells: [...] }
 *   - For genes: { x: { values: [...] }, y: { values: [...] }, (optional z: { values: [...] }), genes: [...] }
 *   Also expected to include a "colorType" property.
 * @param {Object} settings - Plot settings object. Expected to include:
 *   - pointSize,
 *   - z (non-null if 3D)
 * @param {string} entityType - Either "cell" or "gene" to indicate the type of entity to highlight.
 */
export function highlightFocusedEntity(plotContainer, data, settings, entityType=null) {
  noteFocusOutside(plotContainer, data, settings, entityType);
  // any ring still being read is for an older state
  if (plotContainer) plotContainer.__ringSeq = (plotContainer.__ringSeq || 0) + 1;
  // A large plot (large-plot.js) marks the focus with a layout shape, not a trace
  if (data && data.large) return highlightLargeFocus(plotContainer, settings);
  // Capture current view state before making changes
  let currentLayout = null;
  let newXTitle = axisTitle(settings, 'x');
  let newYTitle = axisTitle(settings, 'y');
  if (plotContainer && plotContainer.layout) {
    // Store current view state as a deep copy
    currentLayout = JSON.parse(JSON.stringify(plotContainer.layout));
  }

  // Determine which property to use: cells or genes.
  entityType = entityType || data.entities
  if (!plotContainer || !data || !data[entityType] || !data.x || !data.y ||
      !data.x.values || !data.y.values) {
    console.warn(`Missing required data for highlighting ${entityType}`);
    return;
  }

  // Get the focused entity based on type.
  const focusedEntity = entityType === 'cells'
    ? DataManager.getFocusedCell()
    : DataManager.getFocusedGene();
  const highlightEnabled = entityType === 'cells'
    ? settings.highlightFocusedCell
    : settings.highlightFocusedGene;
  if (!focusedEntity || !highlightEnabled) {
    removeHighlight(plotContainer);
    return;
  }

  let focusedIndex = -1;
  let traceIndex = 0;
  const entityArray = data[entityType];

  // A plot of cells whose names are fetched when needed holds a token per
  // cell: the focused cell is found by the token of its position, which is
  // known once the cell was named, picked or located
  let focusedKey = focusedEntity;
  if (entityType === 'cells' && RemoteNames.isToken(entityArray[0])) {
    const cells = DataManager.getCells();
    focusedKey = cells instanceof RemoteNames ? cells.tokenOf(focusedEntity) : null;
    if (focusedKey === null) {
      // not known to be among the shown cells: find out, and draw again if it is
      DataManager.locateCell(focusedEntity).then(cell => {
        if (cell && cell.shown && cells.tokenOf(focusedEntity) !== null
            && DataManager.getFocusedCell() === focusedEntity && plotContainer.isConnected) {
          highlightFocusedEntity(plotContainer, data, settings, entityType);
        }
      }).catch(() => {});
    }
  }

  if (!plotContainer.data || !Array.isArray(plotContainer.data)) {
    console.warn("Plot data is not available for highlighting");
    return;
  }

  // Check if the data is categorical with multiple traces.
  const isCategorical = data.colorType === 'categorical';
  const dataTraces = plotContainer.data.filter(trace => trace && 
    trace.name !== `Focused ${entityType === 'cells' ? 'Cell' : 'Gene'}`);
  const hasMultipleTraces = dataTraces.length > 1;

  if (isCategorical && hasMultipleTraces) {
    for (let i = 0; i < dataTraces.length; i++) {
      const trace = dataTraces[i];
      const ids = trace && (Array.isArray(trace.customdata) ? trace.customdata : trace.text);
      if (Array.isArray(ids)) {
        const idx = focusedKey === null ? -1 : ids.indexOf(focusedKey);
        if (idx !== -1) {
          focusedIndex = idx;
          traceIndex = i;
          break;
        }
      }
    }
  } else {
    focusedIndex = focusedKey === null ? -1 : entityArray.indexOf(focusedKey);
  }

  if (focusedIndex === -1) {
    // a cell the subset does not show: the header badge says so, and a ring
    // marks where it lies in this plot
    if (entityType === 'cells') return drawOutsideRing(plotContainer, data, settings, focusedEntity);
    removeHighlight(plotContainer);
    return;
  }

  // Determine if we are in 3D mode.
  const is3D = settings.z !== null;

  // Retrieve the coordinates for the focused entity.
  let xValue, yValue, zValue;
  if (isCategorical && hasMultipleTraces) {
    const trace = dataTraces[traceIndex];
    if (trace && isList(trace.x) && isList(trace.y) &&
        focusedIndex < trace.x.length && focusedIndex < trace.y.length) {
      xValue = trace.x[focusedIndex];
      yValue = trace.y[focusedIndex];
      if (is3D && trace.z && isList(trace.z) && focusedIndex < trace.z.length) {
        zValue = trace.z[focusedIndex];
      }
    } else {
      console.error("Invalid trace data for highlighting");
      return;
    }
  } else {
    if (focusedIndex < entityArray.length &&
        focusedIndex < data.x.values.length && focusedIndex < data.y.values.length) {
      xValue = data.x.values[focusedIndex];
      yValue = data.y.values[focusedIndex];
      if (is3D && data.z && data.z.values && Array.isArray(data.z.values) &&
          focusedIndex < data.z.values.length) {
        zValue = data.z.values[focusedIndex];
      }
    } else {
      console.error("Invalid data for highlighting");
      return;
    }
  }

  // Build the highlight trace.
  const highlightTrace = {
    x: [xValue],
    y: [yValue],
    mode: 'markers',
    type: is3D ? 'scatter3d' : 'scattergl',
    // the panel's Focused style (utils/focus-style.js); by default a red dot twice the point size
    marker: focusMarker(settings),
    hoverinfo: 'skip',
    name: `Focused ${entityType === 'cells' ? 'Cell' : 'Gene'}`,
    showlegend: false  // Prevent the trace from appearing in the legend.
  };
  // in 3D the dot is drawn last without a depth test (the bundle's scatter3d `alwaysontop`), so translucent points in front never hide it
  if (is3D) highlightTrace.alwaysontop = true;
  if (is3D && zValue !== undefined) {
    highlightTrace.z = [zValue];
  }

  // A ring drawn for a cell outside the subset is replaced, not moved: the
  // marker style differs
  if (plotContainer.__focusRing) {
    plotContainer.__focusRing = false;
    removeHighlight(plotContainer);
  }

  // Update existing highlight trace if one exists; otherwise add a new one.
  const existingIdx = plotContainer.data.findIndex(trace => trace && 
    trace.name === `Focused ${entityType === 'cells' ? 'Cell' : 'Gene'}`);
  
  // Plotly reports a degenerate plot area (a panel squeezed to nothing,
  // e.g. while a restored layout is still sizing itself) by THROWING from
  // update/relayout, synchronously or from the returned promise. Inside a
  // focus-change handler that surfaced as an unhandled promise rejection on
  // every focus change. The highlight is cosmetic: log it and move on; the
  // next resize or focus change redraws it.
  const settle = (what, run) => Promise.resolve()
    .then(run)
    .catch(error => console.warn(`Focused-${entityType === 'cells' ? 'cell' : 'gene'} highlight ${what} skipped:`, error && error.message ? error.message : error));

  if (existingIdx >= 0) {
    // Move the existing highlight marker. 2D: straight to the regl scene
    // (utils/gl-markers.js): a restyle reruns calc and the scene of every
    // trace, 450 ms at 1M points. Otherwise restyle touches only that trace;
    // the layout is unchanged, so it is not re-sent (re-sending a deep copy
    // of it is what made Plotly redo the axis scaling here).
    const from = glPointOf(plotContainer, existingIdx);
    if (!is3D && setGlPoint(plotContainer, existingIdx, xValue, yValue)) {
      return settle('refit', () => refitAfterMove(plotContainer, from, [xValue, yValue]));
    }
    const update = { x: [highlightTrace.x], y: [highlightTrace.y] };
    if (is3D) update.z = [highlightTrace.z];
    return settle('update', () => Plotly.restyle(plotContainer, update, [existingIdx]));
  }

  // A second call while the first add is still in flight would see no
  // highlight trace either and add another one (seen after a restore: two
  // 'Focused Cell' traces). Wait for that add, then move its marker.
  if (plotContainer.__focusHighlightAdding) {
    return plotContainer.__focusHighlightAdding
      .then(() => highlightFocusedEntity(plotContainer, data, settings, entityType));
  }

  // No highlight trace yet: add one, then put back the view the user had
  // (adding a trace must not reset zoom), with the configured axis titles.
  const adding = settle('add', () => Plotly.addTraces(plotContainer, highlightTrace)
    .then(() => restoreView(plotContainer, currentLayout, settings, newXTitle, newYTitle))).finally(() => {
    if (plotContainer.__focusHighlightAdding === adding) plotContainer.__focusHighlightAdding = null;
  });
  plotContainer.__focusHighlightAdding = adding;
  return adding;
}


/**
 * After a highlight trace is added, put back only the VIEW (zoom, camera)
 * and the axis titles. Re-sending the whole layout snapshot taken before the
 * add undid any layout change made meanwhile, e.g. the legend moved off the
 * colour bar.
 */
function restoreView(plotContainer, currentLayout, settings, xTitle, yTitle) {
  if (!currentLayout) return undefined;
  const restore = {};
  for (const axis of ['xaxis', 'yaxis']) {
    const ax = currentLayout[axis];
    if (!ax) continue;
    if (Array.isArray(ax.range)) restore[`${axis}.range`] = ax.range;
    if (ax.autorange !== undefined) restore[`${axis}.autorange`] = ax.autorange;
    if (ax.title) restore[`${axis}.title.text`] = settings.showAxisTitles ? (axis === 'xaxis' ? xTitle : yTitle) : "";
  }
  if (currentLayout.scene && currentLayout.scene.camera) restore['scene.camera'] = currentLayout.scene.camera;
  return Object.keys(restore).length ? Plotly.relayout(plotContainer, restore) : undefined;
}

/** Axis types whose value is the cell's own: a ring can be placed on them. */
const RING_AXIS_TYPES = new Set(['obs', 'obsm', 'layer']);

/**
 * Where a focused cell the subset does not show would be: a hollow red ring
 * at its own coordinates, read by its dataset row, so a cell from another
 * part can be placed in this part's embedding. Distinct from the filled dot
 * of a shown cell, not coloured by the colour axis, and named like the
 * highlight, so it is left out of hover columns, point counts and colour
 * ranges as the highlight is (the plots offer no lasso or box selection).
 * Not drawn when an axis is an obsp row (the cell's own column is not
 * among the cells shown), nor in large-plot mode, which draws no marker.
 * @returns {Promise<void>}
 */
export async function drawOutsideRing(plotContainer, data, settings, name) {
  // the latest call wins: a redraw and a focus change can overlap
  const seq = plotContainer.__ringSeq = (plotContainer.__ringSeq || 0) + 1;
  const axes = settings.z ? [settings.x, settings.y, settings.z] : [settings.x, settings.y];
  const clear = () => {
    plotContainer.__focusRing = false;
    removeHighlight(plotContainer);
  };
  if (data.large || !axes.every(a => a && RING_AXIS_TYPES.has(a.type))) return clear();
  const cell = await DataManager.locateCell(name).catch(() => null);
  if (!cell || cell.shown || !DataManager.cellRowParams(cell)) return clear();
  let coords;
  try {
    coords = await Promise.all(axes.map(axis => DataManager.loadCellValue(axis, cell)));
  } catch (error) {
    console.warn(`The ring for ${name} is not drawn:`, error && error.message ? error.message : error);
    return clear();
  }
  // the focus moved, the plot went, or a newer call took over, while the values were read
  if (seq !== plotContainer.__ringSeq || DataManager.getFocusedCell() !== name
      || !plotContainer.isConnected) return undefined;
  if (coords.some(v => v === null || v === undefined || (typeof v === 'number' && Number.isNaN(v)))) return clear();
  const is3D = axes.length === 3;
  const ring = {
    x: [coords[0]],
    y: [coords[1]],
    mode: 'markers',
    type: is3D ? 'scatter3d' : 'scattergl',
    marker: focusMarker(settings, true),
    meta: FOCUS_RING,
    // like the filled dot: a ring on top must not take the clicks and hover
    // of the shown points under it (the plot's note names the cell)
    hoverinfo: 'skip',
    name: 'Focused Cell',
    showlegend: false
  };
  // in 3D drawn last without a depth test (scatter3d `alwaysontop`): translucent points in front never hide the ring
  if (is3D) { ring.z = [coords[2]]; ring.alwaysontop = true; }
  // a ring already drawn moves to the new cell, in 2D straight in the regl scene (as the dot does)
  const drawn = plotContainer.__focusRing && Array.isArray(plotContainer.data)
    ? plotContainer.data.findIndex(t => isFocusTrace(t) && isRingTrace(t)) : -1;
  const from = drawn >= 0 ? glPointOf(plotContainer, drawn) : null;
  if (!is3D && drawn >= 0 && setGlPoint(plotContainer, drawn, coords[0], coords[1])) {
    await refitAfterMove(plotContainer, from, [coords[0], coords[1]]);
    return undefined;
  }
  const currentLayout = plotContainer.layout ? JSON.parse(JSON.stringify(plotContainer.layout)) : null;
  clear();
  plotContainer.__focusRing = true;
  const xTitle = axisTitle(settings, 'x');
  const yTitle = axisTitle(settings, 'y');
  try {
    await Plotly.addTraces(plotContainer, ring);
    await restoreView(plotContainer, currentLayout, settings, xTitle, yTitle);
  } catch (error) {
    console.warn('Focused-cell ring skipped:', error && error.message ? error.message : error);
  }
  return undefined;
}

/**
 * Apply the point size and opacity to an existing plot in at most two restyles.
 *
 * The slider path used to run updatePlotElements({styling: true}), which
 * removes and re-adds the focus highlight trace and re-applies every
 * aesthetic setting: ~38 Plotly calls and ~320 ms per slider step on
 * bm_aging. Size and opacity need none of that: they are marker properties
 * of the data traces, plus the highlight's own style (utils/focus-style.js).
 *
 * @param {HTMLElement} plotContainer - The Plotly plot.
 * @param {Object} settings - Plot settings (pointSize, pointOpacity).
 * @returns {Promise<void>} Resolves once Plotly has applied both restyles.
 */
export async function restyleMarkers(plotContainer, settings) {
    // a large plot's highlight is a shape: its size follows the points, its colours the theme
    // the large plot's focus shape alongside, awaited at the end: the sizes go to the scene at once, before anything
    // waits, so a resize fit that follows this call (plot-make.js __azPreFit) reads their padding
    const largeFocus = plotContainer && plotContainer.__isLarge ? restyleLargeFocus(plotContainer, settings) : null;     // a 3D plot's focus is a trace: restyled below
    if (!plotContainer || !Array.isArray(plotContainer.data) || plotContainer.data.length === 0) { await largeFocus; return; }
    const isHighlight = isFocusTrace;
    const dataIdx = [];
    const highlightIdx = [];
    // 2D: straight to the regl scene. A restyle reruns Plotly's calc for
    // every trace: out of V8 heap at 95.6M points, the heap nearly doubled
    // at 5M (utils/gl-markers.js). The axes keep their range.
    const is3D = plotContainer.data.some(t => t && t.type === 'scatter3d');
    // the greyed-out points: their own style, from their own count (greyMarker)
    const isGrey = (trace) => !!trace && trace.name === NOT_IN_TABLE && !isLegendProxy(trace);
    const greyOf = (trace) => greyMarker(settings, (trace.x && trace.x.length) || 0);
    const greyIdx = [];
    plotContainer.data.forEach((trace, i) => { if (isGrey(trace)) greyIdx.push(i); });
    if (!is3D && setGlMarkers(plotContainer, (trace) => {
        if (isGrey(trace)) { const m = greyOf(trace); return { size: m.size, opacity: m.opacity }; }
        return keepsOwnMarker(trace) ? null
            : isHighlight(trace) ? { size: focusSize(settings), opacity: focusParams(settings).opacity }
            : { size: settings.pointSize, opacity: settings.pointOpacity };
    })) {
        // the regl scene takes size and opacity; the colour goes through Plotly
        for (const i of greyIdx) {
            const color = greyOf(plotContainer.data[i]).color;
            if (plotContainer.data[i].marker.color !== color) await Plotly.restyle(plotContainer, { 'marker.color': color }, [i]);
        }
        await restyleNoneColour(plotContainer, settings);
        await restyleFocusColours(plotContainer, settings);
        refitAfterResize(plotContainer);
        await largeFocus;
        return;
    }
    plotContainer.data.forEach((trace, i) => {
        if (isGrey(trace)) return;
        if (keepsOwnMarker(trace)) return;   // legend entries stay at full opacity, the colour bar's point hidden
        (isHighlight(trace) ? highlightIdx : dataIdx).push(i);
    });
    if (dataIdx.length) {
        // a large 3D plot draws the size and opacity its look allows (large-3d-look.js: a size the browser draws, opaque above the
        // translucency cap), as one restyle of the point traces: the fork keeps their positions on the GPU
        const large3 = isLarge3d(plotContainer);
        const n = Number(plotContainer._pointCount) || 0;
        await Plotly.restyle(plotContainer, large3
            ? { 'marker.size': large3dPointSize(settings, Config.DEFAULTS, discCanaryLimit()), 'marker.opacity': large3dOpacity(settings, n, Config.DEFAULTS) }
            : { 'marker.size': settings.pointSize, 'marker.opacity': settings.pointOpacity }, dataIdx);
        if (large3) large3dLookTags(plotContainer, settings, n, Config.DEFAULTS, discCanaryLimit());
    }
    for (const i of highlightIdx) {
        await Plotly.restyle(plotContainer, focusWant(plotContainer.data[i], settings), [i]);
    }
    for (const i of greyIdx) {
        const m = greyOf(plotContainer.data[i]);
        await Plotly.restyle(plotContainer, { 'marker.size': m.size, 'marker.opacity': m.opacity, 'marker.color': m.color }, [i]);
    }
    await restyleNoneColour(plotContainer, settings);
    await largeFocus;
}

/**
 * The points of a plot coloured by None take the colour None has now (the app
 * theme's, or the pinned one). Not in large-plot mode: a colour restyle reruns
 * calc for each of its traces (utils/gl-markers.js), so a large plot takes it
 * when it is drawn next.
 */
async function restyleNoneColour(plotContainer, settings) {
    if (plotContainer.__isLarge || (settings.color && settings.color.type && settings.color.type !== 'none')) return;
    const want = constantColour(settings);
    const idx = [];
    plotContainer.data.forEach((trace, i) => {
        const color = trace && trace.marker && trace.marker.color;
        if (typeof color === 'string' && color !== want && trace.name !== NOT_IN_TABLE
                && !keepsOwnMarker(trace) && !isFocusTrace(trace)) idx.push(i);
    });
    if (idx.length) await Plotly.restyle(plotContainer, { 'marker.color': want }, idx);
}


/** Whether the plot is a drawn large 3D plot (large-interact.js attachLarge3dInteraction). */
function isLarge3d(gd) {
    return !!(gd && gd.__isLarge && gd.__largeState && gd.__largeState.kind === '3d');
}

/** The trace that marks the focused cell or gene (a filled dot, or the ring of a cell outside the subset). */
function isFocusTrace(trace) {
    return !!trace && typeof trace.name === 'string' && /^focused (cell|gene)$/i.test(trace.name.trim());
}

/** The ring drawn for a focused cell the subset does not show (drawOutsideRing). */
function isRingTrace(trace) {
    return !!trace && trace.meta === FOCUS_RING;
}

/** The restyle keys of the panel's Focused style for the highlight `trace` (a ring, a 3D or a 2D dot). */
function focusWant(trace, settings) {
    return focusRestyle(settings, isRingTrace(trace), !!trace && trace.type === 'scatter3d');
}

/** The keys of `focusRestyle` whose value differs from what the highlight `trace` draws (all but `skip`). */
function focusChanges(trace, settings, skip = []) {
    const want = focusWant(trace, settings);
    const m = trace.marker || {};
    const line = m.line || {};
    const have = { 'marker.size': m.size, 'marker.color': m.color, 'marker.opacity': m.opacity,
                   'marker.line.color': line.color, 'marker.line.width': line.width, 'marker.symbol': m.symbol || 'circle' };
    const update = {};
    for (const k of Object.keys(want)) if (!skip.includes(k) && have[k] !== want[k]) update[k] = want[k];
    return update;
}

/** Restyle the highlight's colours and edge where they differ from what it draws; its size and opacity are set already. */
async function restyleFocusColours(plotContainer, settings) {
    for (let i = 0; i < plotContainer.data.length; i++) {
        const trace = plotContainer.data[i];
        if (!isFocusTrace(trace)) continue;
        const update = focusChanges(trace, settings, ['marker.size', 'marker.opacity']);
        if (Object.keys(update).length) await Plotly.restyle(plotContainer, update, [i]);
    }
}

/**
 * Apply the panel's Focused style (utils/focus-style.js) to the highlight
 * only: no other trace is touched and nothing is drawn again. In 2D the size
 * and opacity go to the regl scene (utils/gl-markers.js) and one restyle
 * takes the colours and edge width; in 3D one restyle takes what changed;
 * nothing that is already drawn is sent again. A large plot's shape is
 * replaced (a relayout of its shapes).
 * @param {HTMLElement} plotContainer - The Plotly plot.
 * @param {Object} settings - Plot settings.
 * @returns {Promise<void>}
 */
export async function restyleFocus(plotContainer, settings) {
    if (!plotContainer) return;
    if (plotContainer.__isLarge && !isLarge3d(plotContainer)) { await restyleLargeFocus(plotContainer, settings); return; }
    if (!Array.isArray(plotContainer.data) || !plotContainer.data.some(isFocusTrace)) return;
    const is3D = plotContainer.data.some(t => t && t.type === 'scatter3d');
    if (!is3D && setGlMarkers(plotContainer, (trace) => (isFocusTrace(trace)
        ? { size: focusSize(settings), opacity: focusParams(settings).opacity } : null))) {
        await restyleFocusColours(plotContainer, settings);
        return;
    }
    for (let i = 0; i < plotContainer.data.length; i++) {
        const trace = plotContainer.data[i];
        if (!isFocusTrace(trace)) continue;
        const update = focusChanges(trace, settings);
        if (Object.keys(update).length) await Plotly.restyle(plotContainer, update, [i]);
    }
}


/**
 * Removes any highlight trace for cells or genes from the Plotly plot.
 *
 * This function will look for any trace in plotContainer.data whose name (case-insensitive)
 * is either "Focused Cell" or "Focused Gene" and remove it.
 *
 * @param {HTMLElement} plotContainer - The DOM element containing the Plotly plot.
 */
export function removeHighlight(plotContainer) {
    if (!plotContainer) return;
    // a large plot's focus: a shape (2D) or the focus trace without a position (3D)
    if (plotContainer.__isLarge) { clearLargeFocus(plotContainer); return; }
    try {
      if (!plotContainer.data || !Array.isArray(plotContainer.data)) return;
  
      const indicesToRemove = [];
      // Loop in reverse order to avoid index shifting while deleting traces.
      for (let i = plotContainer.data.length - 1; i >= 0; i--) {
        const trace = plotContainer.data[i];
        if (trace && typeof trace.name === 'string') {
          const traceName = trace.name.trim().toLowerCase();
          if (traceName === 'focused cell' || traceName === 'focused gene') {
            indicesToRemove.push(i);
          }
        }
      }
      if (indicesToRemove.length > 0) {
        Plotly.deleteTraces(plotContainer, indicesToRemove);
      }
    } catch (error) {
      console.error("Error removing highlight traces:", error);
    }
  }


/**
 * Update the axis based on the focused entity and its type
 * 
 * @param {string} axis - Axis to update ('x', 'y', 'z', 'color')
 * @param {string} focusedEntity - The entity to focus on (e.g., a gene or cell)
 * @param {string} entityType - Type of the entity ('genes', 'cells')
 * @param {object} context - Shared state and utilities
 * @param {object} context.settings - The current settings object
 * @param {HTMLElement} context.controlsContainer - DOM container holding UI controls
 * @param {HTMLElement} context.container - Outer container for the plot
 * @param {HTMLElement} context.plotContainer - Plotly target container
 * @param {object} context.data - Current data cache for axes
 * @param {string} context.id - Panel or plot identifier
 * @param {string} context.plotType - 'cells' or 'genes'
 * @param {function} context.refreshPlot - Fallback plot refresh function
 * @param {function} context.updateMenueLabelsForFocus - Updates dropdowns or labels
 */
export async function refocusAxisOnEntity(
    axis,
    focusedEntity,
    entityType,
    {
      settings,
      controlsContainer,
      plotContainer,
      updateMenueLabelsForFocus,
    }
  ) {
    const refocusButton = controlsContainer.querySelector(`.axis-refocus-btn[data-axis="${axis}"]`);
  
    if (axis === 'color') {
      if (settings.color.locked) {
        if (settings.color.column !== focusedEntity) {
          if (refocusButton) refocusButton.style.display = 'inline-block';
        } else {
          if (refocusButton) refocusButton.style.display = 'none';
        }
      } else if (settings.color.column !== focusedEntity) {
        settings.color.column = focusedEntity;
        updateMenueLabelsForFocus(focusedEntity, entityType, axis);
        await requestUpdate(plotContainer, ['color']);
      }
      return;
    }
  
    // For x, y, z axes
    if (settings[axis].locked) {
      if (settings[axis].column !== focusedEntity) {
        if (refocusButton) refocusButton.style.display = 'inline-block';
      } else {
        if (refocusButton) refocusButton.style.display = 'none';
      }
    } else if (settings[axis].column !== focusedEntity) {
      settings[axis].column = focusedEntity;
      updateMenueLabelsForFocus(focusedEntity, entityType, axis);
      await requestUpdate(plotContainer, [axis]);
    }
  }


/**
 * Updates a plot when a table filter has changed
 * @param {HTMLElement} plotContainer - The plot container
 * @param {Object} data - The data object
 * @param {Object} settings - The settings object 
 * @param {Function} refreshPlot - Function to refresh the plot
 * @returns {Promise<void>} - Promise that resolves when update is complete
 */
export async function updatePlotOnTableChange(plotContainer, data, settings, refreshPlot) {
  console.log(`Updating plot after table change with filter: ${settings.tableFilter || 'none'}`);

  // A table that reloads for a new subset or part says so while this plot's
  // own reload for it is in flight, and that notice aborts it (one batch of
  // panel updates at a time, panel-manager.js): the series here are half
  // built, or still the previous cells'. Load them again, table and all.
  const cellPlot = settings && settings.highlightFocusedGene === undefined;
  if (cellPlot && (!isPlotDataCurrent(data) || data.subsetKey !== DataManager.getSubsetParam())) {
    return refreshPlot();
  }
  
  // Use the new updateTableEntities function to efficiently update table entities
  const wasEmpty = plotContainer.__azTableEmpty != null;
  const tableEntitiesChanged = await updateTableEntities(data, settings, plotContainer);

  // A filter no cell passes, or one that did not a moment ago, is drawn from
  // the data again: the incremental restyles below keep the traces of the
  // rows that passed (an "in table" colour on cells that do not) and cannot
  // bring back a plot the empty state replaced by its placeholder
  if (tableEntitiesChanged && (wasEmpty || data.tableFilterEmpty != null)) {
    return refreshPlot();
  }
  
  // If table entities didn't change, no need to update the plot
  if (!tableEntitiesChanged) {
    console.log("Table entities unchanged, no plot update needed");
    return Promise.resolve();
  }
  
  console.log("Table entities changed, updating plot");
  
  // First only update color since this may resplit the trace"
  return updatePlotElements(plotContainer, data, settings, refreshPlot, { 
    filter: true, // Always apply filtering when table entities change 
    colors: true,  // Always update colors for table filtering (handles graying out)
    colorRange: true, // Update color range if needed
  });
}

/** The (x, y) of the one point of trace `i`, or null. */
function glPointOf(gd, i) {
  const t = gd && Array.isArray(gd.data) ? gd.data[i] : null;
  return t && t.x && t.y && t.x.length === 1 ? [t.x[0], t.y[0]] : null;
}

/**
 * A focus marker moved in the regl scene (setGlPoint) leaves the axes as they were. Autoranged axes include the
 * marker's padding (it is larger than a point), so a fresh draw of the same focus fitted them a little differently
 * (render drift, decision 39). When the marker was or is near an edge, the axes are fitted again; far from the edges
 * the move cannot change the fit and nothing more is drawn (a relayout draws the scene once more).
 * @param {HTMLElement} gd
 * @param {?Array} from - the marker's (x, y) before the move
 * @param {Array} to - after it
 * @returns {Promise<*>|undefined}
 */
export function refitAfterMove(gd, from, to) {
  const fl = gd && gd._fullLayout;
  if (!fl || !fl.xaxis || !fl.yaxis || fl.xaxis.autorange === false || fl.yaxis.autorange === false) return undefined;
  const near = (ax, v) => {
    if (!Array.isArray(ax.range) || typeof ax.d2l !== 'function') return true;
    const l = ax.d2l(v);
    if (!Number.isFinite(l)) return true;
    const lo = Math.min(ax.range[0], ax.range[1]);
    const hi = Math.max(ax.range[0], ax.range[1]);
    const tol = (hi - lo) * REFIT_EDGE;
    return l - lo < tol || hi - l < tol;
  };
  const atEdge = (p) => !!p && (near(fl.xaxis, p[0]) || near(fl.yaxis, p[1]));
  if (!atEdge(from) && !atEdge(to)) return undefined;
  return Plotly.relayout(gd, { 'xaxis.autorange': fl.xaxis.autorange, 'yaxis.autorange': fl.yaxis.autorange });
}
/** The share of an axis near each end where a marker's padding can decide its autorange (5% plus the marker). */
const REFIT_EDGE = 0.15;

/**
 * After sizes set in the regl scene (setGlMarkers), autoranged axes are fitted again for the new marker padding, as
 * a fresh draw of the same size fits them: they kept the padding of the old size (render drift, decision 39). Once the
 * size settles (a slider dragged sets many), and only while nothing pins the axes; the relayout draws the scene once
 * more and reruns no calc.
 * @param {HTMLElement} gd
 */
export function refitAfterResize(gd) {
  if (!gd) return;
  clearTimeout(gd.__azRefitTimer);
  // a resize's own style follows its fit at once, and so does the fit it needs (listeners.js setupResizeObserver)
  const delay = gd.__azRefitNow ? 0 : REFIT_SETTLE_MS;
  gd.__azRefitNow = false;
  gd.__azRefitTimer = setTimeout(() => {
    // under a pixel of padding the fit is the same to the pixel: no relayout (and no second draw of the scene)
    const moved = gd.__azPadMoved || 0;
    gd.__azPadMoved = 0;
    if (moved < REFIT_MIN_PX) return;
    const fl = gd._fullLayout;
    if (!fl || !fl.xaxis || !fl.yaxis || fl.xaxis.autorange === false || fl.yaxis.autorange === false || typeof Plotly === 'undefined') return;
    refitAxes(gd);
  }, delay);
}
/**
 * Fit the autoranged axes again for the padding now stored, as a fresh draw does. Plotly 2.20 ignores `autorange: true` on an
 * axis that is autoranged already, so the axes kept the fit made for the old padding: a plot resized from a larger size settled
 * on another range than the same plot resized from a smaller one (C16). The layout's own `autorange` is put to false first, in
 * the graph's layout and not by a relayout, so the one relayout that follows is a change to autorange and fits.
 * @param {HTMLElement} gd
 * @returns {Promise<*>}
 */
function refitAxes(gd) {
  const fl = gd._fullLayout;
  const want = { 'xaxis.autorange': fl.xaxis.autorange, 'yaxis.autorange': fl.yaxis.autorange };
  if (gd.layout && gd.layout.xaxis && gd.layout.yaxis) { gd.layout.xaxis.autorange = false; gd.layout.yaxis.autorange = false; }
  return Promise.resolve(Plotly.relayout(gd, want)).catch(() => {});
}
/** How long sizes must stay before the axes are fitted again (ms). */
const REFIT_SETTLE_MS = 150;
/** The padding change (px) from which the axes are fitted again. */
const REFIT_MIN_PX = 1;
