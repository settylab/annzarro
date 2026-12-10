import { DEFAULT_FONT } from '../../utils/fonts.js';
import { sweepStaleRecords } from '../../utils/host-binding.js';
import { escapeHtml } from '../../utils/escape-html.js';
import { strongOnTopKey, plotlyColorscale } from '../../utils/color-scales.js';
import { DataManager } from '../../data-manager.js';
import { outsideDetail } from '../../utils/subset.js';
import { createLayout, autorangeValue, processCategories, attachClickHandler, isMissingCategory, keptViewRanges, keepsOwnMarker, applyAxisKinds, adoptUnrecordedViewport, NOT_IN_TABLE, IN_TABLE, POINTS } from './plot-make-helper.js';
import { fitKeys, fitExtents, setFitBounds, noteExtent } from './axis-fit.js';
import { autoPointCount, debounced, plotArea, prefitArea } from '../../utils/view-point-style.js';
import { highlightFocusedEntity, noteFocusOutside, updatePlotElements, restyleMarkers } from './plot-update.js';
import { updateColorSliderUI, updateColorControlsVisibility, showPointStyle, showColorSortControl } from './panel-ui-update.js';
import { applyAutoPointStyle, pointStyleBase, greyMarker, styleArea } from '../../utils/point-style.js';
export { pointStyleBase };
import { getPositioningByLocation, applyAllAestheticSettings, initializeAestheticsSettings } from './plot-aesthetics-menu.js';
import { colorbarPosition, tickKeys, axisPaths } from './plot-options.js';
import { colourBar } from './colour-bar.js';
import { plotColour, modebarColours, constantColour, MODEBAR_REMOVE } from '../../utils/plot-theme.js';
import { arrayMin, arrayMax, inferValueType, logColorValues, logColorbarTicks } from '../../utils/array-stats.js';
import {
  Coverage, GAP, classifyColumn, classifyValues, classifyMatrixColumn,
  classifyError, classifyFilterStats, missingEntity, unreadableCell, classifyFocusRow
} from '../../utils/coverage.js';
import { unsPaletteTag, UNS_PALETTE_TAG } from '../../utils/uns-palette.js';
import { sortedDistinct } from '../../utils/categorical-colours.js';
import { notePaletteSource } from '../../ui/palette-select.js';
import { drawPlot, clearForDraw, drawPlaceholder, setStatusTag, setFilterNotice } from '../../utils/panel-surface.js';
import { largePlotPoints, drawPath, normalPlotTag, largePlotRefusal, threeDMaxPoints, threeDRefusal, aboveThreeDCeiling, large3dAvailable, createLargePlot, dropStaleLargeDraw, cancelIndexBuild, showProbeFailure, panelTryLines } from './large-plot.js';
import { recordLoad } from '../../utils/subset-presets.js';
import { updateLargePlotControls } from './large-plot-controls.js';
import { Config } from '../../config.js';
import { RemoteNames } from '../../utils/remote-names.js';
import { colourKind, isOutOfMemory, isNetworkFailure, loadFailureText, MEMORY_ADVICE, DRAW_ANYWAY_RISK } from '../../utils/memory-guard.js';
import { selectionOnCells, staleText } from '../../utils/closed-table.js';
import { TableResolver, describeUnresolved } from '../../utils/table-resolver.js';
import { colourTitle } from '../../utils/plot-titles.js';
import { plotlyText } from '../../utils/escape-html.js';
import { sourceKeyMissing } from '../../utils/structure-keys.js';
import { NO_HOVER } from './hover-columns.js';
import { getSource, hoverSources, plotSeries } from '../../utils/source-registry.js';
import { categoryCount, grouped, GROUP_COLOURS, LEGEND_NAMES, groupLegendLabel, hoverOffFor, hoverIsOff } from '../../utils/categories.js';
import { releasePlot } from '../../utils/release-plot.js';
import { clearLarge3dLookTags, aboveTranslucencyCap, opacityTip, large3dOpacity } from '../../utils/large-3d-look.js';
import { legendUirevision } from '../../utils/legend-entries.js';
import { legendOptionsIntoLayout, legendTitleFontSize } from '../../utils/legend-options.js';
import { abortError, cancelLoads, check, commit as commitWrite, commitOrStop, isAbort, nextTask } from '../../utils/load-scope.js';
import { takeAt, isList } from '../../utils/take-at.js';
import {
  drawCheck, reserve, commit, cancel, refusalText, refusalPanel, crashedDrawing, takeOverride, markIfRisky, unmark, hoverLabelsCheck,
  takeTurn, bindTurn, releaseTurn, noteOutOfMemory, bindingLabel, otherPlotCount, fittingCells,
  triedFor, grantOf, grantTry, loadGranted, threeDAskAbove, settleTried, noteDrawn
} from '../../utils/memory-guard-ui.js';

const escapeHtmlText = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');

/** What each loading overlay says: the step the panel is on (a status line per panel). */
const OPERATION_TEXT = {
  'axis-data': 'Reading coordinates…',
  'names': 'Reading cell names…',
  'full-plot': 'Drawing…',
  'recolour': 'Recolouring…',
  'refresh': 'Refreshing…',
  'table-data': 'Reading table…'
};
// the loads of a panel that the Cancel button can stop (utils/load-scope.js)
const CANCELLABLE = new Set(['full-plot', 'axis-data', 'recolour', 'table-data']);

/**
 * Manages loading indicators for plot operations with built-in counter to handle
 * concurrent loading operations properly.
 */
class LoadingIndicator {
  constructor() {
    this._counters = new WeakMap(); // Use WeakMap to avoid memory leaks
    this._instanceId = Date.now().toString(36); // Unique instance identifier
  }

  /**
   * Generate a stable ID for a container
   * @param {HTMLElement} container - The container element
   * @returns {string} - A stable identifier
   */
  _getContainerId(container) {
    // If container already has an ID or data-id attribute, use it
    if (container.id) return container.id;
    if (container.dataset.id) return container.dataset.id;
    
    // If container doesn't have an ID, generate one and store it
    if (!container.dataset.loadingId) {
      // Create a stable ID based on DOM position
      const domPath = [];
      let node = container;
      while (node && node !== document.body) {
        const siblings = Array.from(node.parentNode?.children || []);
        const index = siblings.indexOf(node);
        domPath.unshift(index);
        node = node.parentNode;
      }
      
      // Create a stable ID that persists for this DOM element
      const stableId = `loading-container-${this._instanceId}-${domPath.join('-')}`;
      container.dataset.loadingId = stableId;
    }
    
    return container.dataset.loadingId;
  }

  /**
   * Shows a loading indicator for the specified container if not already showing
   * @param {HTMLElement} plotContainer - The container to show loading indicator in
   * @param {string} operation - Identifier for the loading operation
   * @returns {void}
   */
  show(plotContainer, operation) {
    if (!plotContainer) return;
    
    // Generate a stable container ID
    const containerId = this._getContainerId(plotContainer);
    
    // Initialize counter map for this container if needed
    if (!this._counters.has(plotContainer)) {
      this._counters.set(plotContainer, new Map());
    }
    
    const operationCounts = this._counters.get(plotContainer);
    const currentCount = operationCounts.get(operation) || 0;
    operationCounts.set(operation, currentCount + 1);
    
    // Only modify DOM if this is the first concurrent operation of this type
    if (currentCount === 0) {
      const overlayId = `loading-overlay-${containerId}-${operation}`;
      // Check if overlay already exists and remove it if it does (handles edge cases)
      const existingOverlay = document.getElementById(overlayId);
      if (existingOverlay) existingOverlay.remove();
      
      // Create new overlay
      const overlay = document.createElement('div');
      overlay.id = overlayId;
      overlay.className = 'loading-overlay';
      overlay.dataset.operation = operation; // Store operation for fallback cleanup
      overlay.dataset.containerId = containerId; // Store containerId for fallback cleanup
      // Cancel appears after a moment (css), so a quick load does not flash it
      const cancellable = CANCELLABLE.has(operation);
      overlay.innerHTML = '<div class="spinner"></div> ' + escapeHtmlText(OPERATION_TEXT[operation] || 'Loading…') + (cancellable
        ? '<button type="button" class="btn btn-sm btn-outline-secondary load-cancel" title="Stop loading and keep what is shown">Cancel</button>' : '');
      overlay.setAttribute('role', 'status');
      if (cancellable) {
        overlay.onclick = (e) => {
          if (e.target.closest('.load-cancel')) cancelLoads(plotContainer, true);
        };
      }
      
      // Make sure container has position relative/absolute for proper overlay
      const containerPosition = window.getComputedStyle(plotContainer).position;
      if (containerPosition === 'static') {
        plotContainer.style.position = 'relative';
      }
      
      plotContainer.appendChild(overlay);
    }
  }

  /**
   * Hides the loading indicator for the specified container
   * @param {HTMLElement} plotContainer - The container to hide loading indicator in
   * @param {string} operation - Identifier for the loading operation 
   * @returns {void}
   */
  hide(plotContainer, operation) {
    if (!plotContainer) return;
    
    // Get the stable container ID
    const containerId = this._getContainerId(plotContainer);
    
    // Find and remove operation counts
    if (this._counters.has(plotContainer)) {
      const operationCounts = this._counters.get(plotContainer);
      const currentCount = operationCounts.get(operation) || 0;
      
      if (currentCount <= 1) {
        // Last or only operation is complete
        operationCounts.delete(operation);
        
        // Remove any overlay for this operation
        const overlayId = `loading-overlay-${containerId}-${operation}`;
        const overlay = document.getElementById(overlayId);
        if (overlay) {
          overlay.remove();
        } else {
          // Fallback: find by data attributes if ID approach fails
          const fallbackOverlays = plotContainer.querySelectorAll(
            `.loading-overlay[data-operation="${operation}"][data-container-id="${containerId}"]`
          );
          fallbackOverlays.forEach(el => el.remove());
        }
      } else {
        // Decrement counter for concurrent operations
        operationCounts.set(operation, currentCount - 1);
      }
      
      // Clean up the container entry if no more operations
      if (operationCounts.size === 0) {
        this._counters.delete(plotContainer);
      }
    } else {
      // Fallback: if counter tracking failed, attempt cleanup by data attributes
      const allOverlays = plotContainer.querySelectorAll(
        `.loading-overlay[data-operation="${operation}"]`
      );
      allOverlays.forEach(el => el.remove());
    }
  }
  
  /**
   * Clean up all loading indicators for a container when it's being destroyed
   * @param {HTMLElement} plotContainer - The container being destroyed
   */
  cleanupContainer(plotContainer) {
    if (!plotContainer) return;
    
    // First, delete the counter entry
    if (this._counters.has(plotContainer)) {
      this._counters.delete(plotContainer);
    }
    
    // Then remove all loading overlays from the container
    const overlays = plotContainer.querySelectorAll('.loading-overlay');
    overlays.forEach(overlay => overlay.remove());
  }
}

// Create a singleton instance
export const loadingIndicator = new LoadingIndicator();

// Make loadingIndicator globally available for cleanup.
//
// Guarded because an UNGUARDED touch here is why nothing in this repo has ever
// executed `loadAxisData`. This is the only module-scope global reference in
// the file, so without the guard the whole module throws on import under
// `node --test`, and a test cannot reach the function no matter how it is
// written. That is not a testing inconvenience -- it is the structural reason a
// `ReferenceError` in this file's catch block survived four commits and two
// review rounds while every suite stayed green. See
// `annzarro/tests/js/axis-coverage.test.mjs`, which imports this module.
if (typeof window !== 'undefined') {
  window.loadingIndicator = loadingIndicator;
}

/**
 * Each colour group's legend name from ranked codes alone: the group's
 * lowest ranks among the points (its largest categories) by name, and how
 * many more it has. Reads LEGEND_NAMES labels per colour, at most 192.
 * @returns {Promise<string[]>} GROUP_COLOURS names ('' for an empty colour)
 */
async function rankedGroupNames(datasetPath, key, slot, codes, missing, signal = null) {
  let top = 0;
  for (let i = 0; i < codes.length; i++) if (codes[i] !== missing && codes[i] > top) top = codes[i];
  const present = new Uint8Array(top + 1);
  for (let i = 0; i < codes.length; i++) if (codes[i] !== missing) present[codes[i]] = 1;
  const lowest = Array.from({ length: GROUP_COLOURS }, () => []);
  const total = new Float64Array(GROUP_COLOURS);
  for (let r = 0; r <= top; r++) {
    if (!present[r]) continue;
    const g = r % GROUP_COLOURS;
    total[g]++;
    if (lowest[g].length < LEGEND_NAMES) lowest[g].push(r);
  }
  const labels = await DataManager.loadCategoryLabels(datasetPath, key, lowest.flat(), slot, signal);
  return lowest.map((ranks, g) => (total[g] ? groupLegendLabel(ranks.map(r => labels.get(r) ?? String(r)), total[g]) : ''));
}

/** Below this many labels a hover's labels are not worth a guard check (65,536: a few MB). */
let HOVER_GUARD_MIN = 65536;

/** For tests: check hover labels from `n` labels on (a small fixture's). */

export function _setHoverGuardMin(n) { HOVER_GUARD_MIN = n; }

/**
 * Whether the hover labels of categorical column `slot.key` (`count`
 * categories, `points` points) fit the browser: the memory guard's check
 * with the cost measured for labels (memory-guard.js labelCost) and the
 * column's label length from three of its labels. A refusal is said on the
 * plot's status line with the guard's numbers; the plot stays coloured.
 */
async function hoverLabelsFit(datasetPath, slot, key, count, points, plotContainer, signal = null) {
  const labels = Math.min(count, points);
  if (!(labels > HOVER_GUARD_MIN)) return true;
  let chars = 16;   // when no label could be read: about a cell barcode
  try {
    const sample = [...(await DataManager.loadCategoryLabels(datasetPath, key, [0, 1, 2], slot, signal)).values()].map(String);
    if (sample.length) chars = sample.reduce((a, l) => a + l.length, 0) / sample.length;
  } catch (error) {
    if (isAbort(error)) throw error;
    // the guard's estimate with the default length
  }
  const result = hoverLabelsCheck({ points, labels, chars });
  const refused = result.verdict === 'block';
  if (plotContainer) {
    setStatusTag(plotContainer, `hover-memory-${slot}.${key}`, result.verdict === 'ok' ? null : {
      text: refused ? `Hover off: ${bindingLabel(result.binding)}` : 'Hover over the memory budget', severity: 'warning', title: result.why,
      pop: { text: `Hover labels of ${slot}.${key} (${labels.toLocaleString('en-US')}) ${refused ? 'not read' : 'read'}: ${result.why}.` }
    });
  }
  return !refused;
}

/**
 * Read the axes that are columns of ONE obsm matrix (a cell plot's UMAP x and
 * y) in a single request. Resolves when they are cached (or when that was not
 * possible: the per-axis loads then read them one by one); rejects only with
 * an abort.
 * @returns {Promise<boolean>}
 */
export function readAxesTogether(settings, plotType, signal = null) {
  if (plotType === 'genes' || !settings) return Promise.resolve(false);
  const axes = [settings.x, settings.y, settings.z].filter(a => a && a.type === 'obsm' && a.key && a.column !== '');
  if (axes.length < 2 || axes.some(a => a.key !== axes[0].key)) return Promise.resolve(false);
  return DataManager.prefetchObsmColumns({
    obsmKey: axes[0].key, columns: axes.map(a => a.column), signal
  });
}

/**
 * Whether turning a plot's hover on with `settings.hoverInfo` fits the
 * browser: every categorical hover column, and the colour column's labels
 * when the plot was coloured without them (`colourRanked`). Checked before
 * the pick is applied, so a refused pick leaves the hover as it was.
 */
export async function hoverPickFits(settings, plotType, plotContainer, colourRanked) {
  const datasetPath = DataManager.getCurrentDataset();
  const structure = await DataManager.getDatasetStructure(datasetPath).catch(() => null);
  const shown = plotType === 'genes' ? DataManager.getGenes() : DataManager.getCells();
  const points = shown && typeof shown.length === 'number' ? shown.length : 0;
  const columns = (Array.isArray(settings.hoverInfo) ? settings.hoverInfo : [])
    .filter(h => h && (h.type === 'obs' || h.type === 'var') && h.key && h.key !== '_index' && !h.column);
  const c = settings.color;
  if (colourRanked && c && (c.type === 'obs' || c.type === 'var')) columns.push({ type: c.type, key: c.key });
  for (const h of columns) {
    const count = categoryCount(structure, h.type, h.key);
    if (count !== null && !(await hoverLabelsFit(datasetPath, h.type, h.key, count, points, plotContainer))) return false;
  }
  return true;
}

/** Show a plot's hover setting in its Hover picker ("No hover" when off). */
export function showHoverChoice(plotContainer, panel) {
  const id = plotContainer && plotContainer.id ? plotContainer.id.replace(/^plot-container-/, '') : null;
  const select = id && typeof document !== 'undefined' ? document.getElementById(`hover-columns-${id}`) : null;
  if (!select || !select.options) return;
  const none = Array.from(select.options).find(o => o.value === NO_HOVER);
  if (none) none.selected = hoverIsOff(panel.hoverOff);
  if (hoverIsOff(panel.hoverOff)) for (const o of select.options) if (o.value !== NO_HOVER) o.selected = false;
}

/**
 * Loads data for a specific axis from an anndata-derived source.
 * 
 * @param {Object} settings - Axis settings object.
 * @param {string} [plotType=null] - Optional plot type ('cells' or 'genes') to determine context.
 * @param {HTMLElement} [plotContainer=null] - Container to show loading indicator in.
 * @param {{role?: 'colour'|null}} [opts] - role 'colour': an obs/var column with
 *    up to GROUP_COLOURS categories is loaded with every category (palette and
 *    legend order); one with more, with the labels of the points only, which
 *    are drawn in colour groups (utils/categories.js).
 * @returns {Promise<Object>} - Resolves to an object with:
 *    - values: The data values,
 *    - type: Data type ('numerical', 'categorical', 'constant', or 'string'),
 *    - categories: (optional) Category definitions.
 */
export async function loadAxisData(settings, plotType = null, plotContainer = null, { role = null, panel = null, signal = null, axis = null } = {}) {
  if (!settings) {
    throw new Error(`loadAxisData: settings is undefined`);
  }

  // DECLARED OUTSIDE THE `try` ON PURPOSE. The catch block below reads all four
  // of these. `let`/`const` are block-scoped, so while they lived inside the
  // `try` the catch could not see them and threw
  // `ReferenceError: coverage is not defined` -- and `error.coverage ||`
  // short-circuits, so it fired on exactly the paths that carry NO
  // classification, i.e. every path `classifyError` exists for. Measured 5 of 5
  // (HTTP 500, cap_exceeded, not_found, network drop, unknown axis type): the
  // user was shown "plot data: failed to read -- coverage is not defined".
  //
  // It also silently killed a feature: the axis-specific troubleshooting hints
  // below key on the message containing "Failed to load data for", which the
  // ReferenceError replaced.
  //
  // `node --check` passes on the broken form; ESLint's `no-undef` catches it
  // (`npm run lint`, run in CI). Keep these here.
  //
  // Only work that CANNOT throw belongs here, though: this region is outside
  // both the `catch` and the `finally`, so anything raised in it escapes
  // unclassified, unwrapped, and with the loading indicator still up. Fixing
  // the scope bug by hoisting widened that region from 3 lines to 39 and put
  // two `DataManager` calls inside it. So `expected` is DECLARED here and
  // ASSIGNED inside the `try`, and `loadingIndicator.show()` has moved in there
  // too. `unit` and `source` read only the arguments.
  let coverage = null;
  let expected = null;
  const unit = plotType === 'genes' ? 'genes' : 'cells';
  const source = seriesSource(settings);

  /**
   * A column measured RELATIVE to a focused cell or gene, where that entity is
   * not available -- either the dataset does not have it (the common case after
   * switching dataset with a panel still pointing at the old focus) or nothing
   * is focused yet.
   *
   * This DOES NOT THROW, and that is the point. It used to
   * `throw new Error('Focused cell not found in dataset')`, which failed the
   * whole plot load and rendered a red "Error loading data" box with
   * troubleshooting hints -- for a known, named, expected condition on a panel
   * whose actual data loaded fine. That is the same category error as the table
   * reporting "failed to read" for a column that is simply absent: a missing
   * SELECTION is not a read failure.
   *
   * Instead it yields a full-length blank series and the reason. The series
   * keeps `expected` length so every downstream length invariant holds, and its
   * values are NaN so nothing is drawn for it -- the plot renders, the
   * highlight is simply absent, and the notice says why. Which severity the
   * panel ends up at is decided by `Coverage.merge` from the SLOT this series
   * fills, not here: as a colour contributor it DESCRIBES points that are drawn
   * anyway, so the plot is complete and merely uncoloured; as an x/y/z
   * contributor it RESTRICTS, and "no cells shown" is then the truth.
   */
  const blankFocusSeries = (kind, name) => ({
    values: Array(typeof expected === 'number' ? expected : 0).fill(NaN),
    coverage: missingEntity(kind, name, { source, unit, total: expected }),
    dataType: 'numerical'
  });
  // The same for a cell located by DataManager.locateCell that cannot be read
  const blankCellSeries = (cell, name) => ({
    values: Array(typeof expected === 'number' ? expected : 0).fill(NaN),
    coverage: unreadableCell(cell || (name ? { name } : null), { source, unit, total: expected }),
    dataType: 'numerical'
  });

  try {
    // Inside the try: everything below can throw, and must be classified when
    // it does. The `finally` hides the indicator whether or not it was shown.
    if (plotContainer) {
      loadingIndicator.show(plotContainer, 'axis-data');
    }
    const entities = plotType === 'genes' ? DataManager.getGenes() : DataManager.getCells();
    // (names kept on the server are not an array, but they count the cells)
    expected = entities && typeof entities.length === 'number' ? entities.length : null;

    const { type, key, column } = settings;
    const datasetPath = DataManager.getCurrentDataset();
    const rowsArr = null; // Filtering no longer applies

    if (role === 'colour' && type !== 'none') {
      const known = knownMissingSource(await DataManager.getDatasetStructure(datasetPath, signal).catch(() => null),
        settings, { unit, total: expected });
      if (known) {
        return { values: Array(typeof expected === 'number' ? expected : 0).fill(1), type: 'constant',
          categories: null, coverage: known, rankOf: null, ranked: false, groupNames: null };
      }
    }

    let data, values, dataType;
    let categories = null;
    let rankOf = null;   // colour groups: category label -> rank over the whole column
    let groupNames = null;   // colour groups read without labels: each colour's legend name

    // --- Helper Functions ---
    // Returns at most maxSample elements of an array.
    function sampleArray(arr, maxSample = 100) {
      return arr.length > maxSample ? arr.slice(0, maxSample) : arr;
    }

    /**
     * Infer whether the sampled values are mostly numeric or categorical.
     * Booleans count as categorical.
     * @param {Array} arr - Array of values.
     * @returns {string} - 'numerical' or 'categorical'.
     */
    function determineDataType(arr) {
      return inferValueType(arr);
    }

    // Convert non-null booleans to strings.
    function convertBooleans(arr) {
      return arr.map(v => (v === null || v === undefined) ? v : String(v));
    }

    // Convert values to numbers when possible while preserving the array length.
    function processNumericValues(arr) {
      return arr.map(v => {
        if (v === null || v === undefined) return NaN;
        if (typeof v === 'number') return v;
        if (typeof v === 'object' && v && 'value' in v) return v.value;
        if (typeof v === 'string') {
          const parsed = parseFloat(v);
          return isNaN(parsed) ? NaN : parsed;
        }
        return NaN;
      });
    }

    // SPECIAL CASE: 'none' type (constant color).
    if (type === 'none') {
      const isGenePlot = plotType === 'genes';
      if (isGenePlot) {
        const genes = DataManager.getGenes();
        const geneCount = genes ? genes.length : 100;
        values = Array(geneCount).fill(1);
      } else {
        const cells = DataManager.getCells();
        const cellCount = cells ? cells.length : 100;
        values = Array(cellCount).fill(1);
      }
      dataType = 'constant';
      // A constant series is synthesised, not read: it covers every entity.
      return { values, type: dataType, categories, coverage: Coverage.complete(values.length, unit) };
    }

    // Common pattern for most data types.
    switch (type) {
      case 'obs':
      case 'var': {
        const loadMethod = type === 'obs' ? DataManager.loadObs : DataManager.loadVar;
        let categoriesWanted;
        if (role === 'colour') {
          // the structure says how many categories the column has
          let structure = null;
          try {
            structure = await DataManager.getDatasetStructure(datasetPath);
          } catch {
            structure = null;
          }
          const count = categoryCount(structure, type, key);
          categoriesWanted = count !== null && grouped(count) ? 'used' : 'all';
          // Past HOVER_OFF_LABELS labels the plot's hover starts off ("No
          // hover", utils/categories.js), and with the hover off a grouped
          // colour needs no label: the ranks colour it, and a few labels
          // name the legend's entries.
          const shownEntities = plotType === 'genes' ? DataManager.getGenes() : DataManager.getCells();
          const points = shownEntities && typeof shownEntities.length === 'number' ? shownEntities.length : 0;
          if (panel) {
            const off = hoverOffFor(panel.hoverOff, count, points);
            if (off === undefined) delete panel.hoverOff; else panel.hoverOff = off;
            // hover on: its labels must fit the browser (the memory guard)
            if (categoriesWanted === 'used' && !hoverIsOff(panel.hoverOff)
                && !(await hoverLabelsFit(datasetPath, type, key, count, points, plotContainer, signal))) panel.hoverOff = true;
            showHoverChoice(plotContainer, panel);
          }
          if (categoriesWanted === 'used' && panel && hoverIsOff(panel.hoverOff) && !rowsArr) {
            const r = await DataManager.loadCategoryCodes(datasetPath, key, { ranked: true, slot: type, signal });
            if (r && r.ranked && (typeof expected !== 'number' || r.codes.length === expected)) {
              values = Array.from(r.codes, c => (c === r.MISSING ? null : c));
              groupNames = await rankedGroupNames(datasetPath, key, type, r.codes, r.MISSING, signal);
              return { values, type: 'categorical', categories: null, coverage: classifyValues({ values, expected, unit, source }),
                rankOf: null, ranked: true, groupNames };
            }
          }
        } else if (type === 'obs' && (axis === 'x' || axis === 'y' || axis === 'z')) {
          // a categorical column on an axis lies in the column's own category order (plot-utilities/grouping-look.js axisOrder):
          // the list comes with the values, asked for only up to the colour-group limit, and the structure it is counted from is held
          let structure = null;
          try {
            structure = await DataManager.getDatasetStructure(datasetPath);
          } catch {
            structure = null;
          }
          const count = categoryCount(structure, type, key);
          if (count !== null && !grouped(count)) categoriesWanted = 'all';
        }
        // Colour groups (utils/categories.js): each point's category's rank
        // over the WHOLE column, so a category's colour does not depend on
        // the cells shown (subset, part, filter) or on the panel
        const ranked = categoriesWanted === 'used'
          ? DataManager.loadCategoryCodes(datasetPath, key, { ranked: true, slot: type, signal }) : null;
        data = await loadMethod({ datasetPath, columns: [key], rows: rowsArr, categories: categoriesWanted, signal });
        // classifyColumn encodes the server's measured semantics: key ABSENT
        // means the column is not in this dataset; key present but empty on a
        // non-empty dataset means the read FAILED. Those two look identical in
        // the response body and need opposite responses from the user.
        coverage = classifyColumn({
          column: key, response: data, expected, unit, source
        });
        if (!data.data || !data.data[key] || data.data[key].length === 0) {
          console.warn(`No data found for ${type}.${key} (${coverage.worstReason})`);
          const err = new Error(coverage.lines()[0] || `No data found for column '${key}' in ${type} table`);
          err.coverage = coverage;
          throw err;
        }
        values = data.data[key];
        if (ranked) {
          const r = await ranked;
          if (r && r.ranked && r.codes.length === values.length) {
            rankOf = new Map();
            for (let i = 0; i < values.length; i++) {
              if (r.codes[i] !== r.MISSING && !rankOf.has(values[i])) rankOf.set(values[i], r.codes[i]);
            }
          }
        }
        if (data.categories && data.categories[key]) {
          dataType = 'categorical';
          categories = data.categories[key];
          // A boolean column's categories are [false, true] (the order its
          // uns colours are stored in); label them as the values are labelled.
          if (categories.length && categories.every(c => typeof c === 'boolean')) {
            categories = convertBooleans(categories);
            values = convertBooleans(values);
          }
        } else {
          dataType = determineDataType(values);
          if (dataType === 'categorical') {
            values = convertBooleans(values);
          }
        }
        break;
      }
      case 'obsm':
      case 'varm': {
        const loadMethod = type === 'obsm' ? DataManager.loadObsm : DataManager.loadVarm;
        data = await loadMethod({
          datasetPath,
          [type === 'obsm' ? 'obsmKey' : 'varmKey']: key,
          columnName: column,
          rows: rowsArr,
          signal
        });
        if (!data.data || data.data.length === 0) {
          // Measured live: a missing obsm/varm key returns 200 with "data": [].
          // On a dataset with entities that cannot be a legitimate empty read.
          // The rule lives in `classifyMatrixColumn` rather than here, because
          // the TABLE reads this identical body and used to call it a failed
          // read -- `unavailable` (warning) beside `failed` (error) on one page.
          console.warn(`No data points received for ${type}.${key}.${column}`);
          coverage = classifyMatrixColumn({
            values: data.data, expected, unit, source, key
          });
          const err = new Error(coverage.lines()[0] || `No data points found for ${key}.${column}`);
          err.coverage = coverage;
          throw err;
        }
        values = data.data;
        dataType = 'numerical';
        break;
      }
      case 'obsp':
      case 'varp': {
        if (!key) {
          // A dataset without any obsp/varp matrix leaves the key selector
          // empty, and the request became `/data/obsp/` with no key: a 404
          // reported as "failed to read -- Not found". Nothing failed; the
          // dataset has no such matrix. Say so without asking the server, as
          // a blank series so the rest of the plot still renders.
          values = Array(typeof expected === 'number' ? expected : 0).fill(NaN);
          coverage = Coverage.missing(GAP.UNAVAILABLE,
            `this dataset has no ${type} matrices`,
            { source: type, unit, total: expected });
          dataType = 'numerical';
          break;
        }
        if (type === 'obsp') {
          // The cell's row over the cells shown; a cell the subset does not
          // show (another part, filtered out) is read by its dataset row
          const cell = await DataManager.locateCell(column);
          if (!DataManager.cellRowParams(cell)) {
            // Render the plot without the highlight; do not fail the load.
            ({ values, coverage, dataType } = blankCellSeries(cell, column));
            break;
          }
          data = await DataManager.loadObsp({ datasetPath, obspKey: key, cell, signal });
        } else {
          const focusIndex = DataManager.getGeneIndex(column);
          if (focusIndex === -1) {
            ({ values, coverage, dataType } = blankFocusSeries('gene', column));
            break;
          }
          data = await DataManager.loadVarp({ datasetPath, varpKey: key, rows: [focusIndex], signal });
        }
        if (data.data && Array.isArray(data.data) && data.data.length > 0) {
          const firstRow = data.data[0];
          values = Array.isArray(firstRow) ? firstRow : ((firstRow !== undefined && firstRow !== null) ? [firstRow] : []);
        } else {
          // Through the SHARED rule, not a hand-built verdict. The server
          // answers `200 {"data": []}` for an absent obsp/varp/layer key
          // exactly as it does for obsm -- measured against the live service --
          // so "returned nothing for the focused cell" at `error` severity
          // asserted a read failure of an existing key that the response body
          // cannot distinguish, while the table called the same body
          // "not in this dataset" at `warning`. That is B1's shape.
          console.warn(`Invalid or empty ${type} data received`);
          values = [];
          coverage = classifyMatrixColumn({
            values: data.data, expected, unit, source, key
          });
        }
        // Preserve length: map nulls/undefined to NaN.
        values = values.map(v => (v === null || v === undefined) ? NaN : v);
        const sample = sampleArray(values);
        if (sample.every(v => typeof v === 'object')) {
          values = processNumericValues(values);
          dataType = 'numerical';
        } else if (sample.every(v => typeof v === 'string')) {
          dataType = 'categorical';
        } else {
          dataType = 'numerical';
        }
        break;
      }
      case 'layer': {
        if (plotType === 'genes') {
          const cell = await DataManager.locateCell(column);
          if (!DataManager.cellRowParams(cell)) {
            ({ values, coverage, dataType } = blankCellSeries(cell, column));
            break;
          }
          data = await DataManager.loadLayer({
            datasetPath,
            layerName: key,
            cell,
            cols: null,
            signal
          });
          if (data.data && Array.isArray(data.data) && data.data.length > 0) {
            values = Array.isArray(data.data[0]) ? data.data[0] : data.data;
          } else {
            console.warn('Empty or invalid layer data received for gene plot');
            values = [];
            coverage = classifyMatrixColumn({
              values: data.data, expected, unit, source, key
            });
          }
          dataType = 'numerical';
        } else {
          const geneIndex = DataManager.getGeneIndex(column);
          if (geneIndex === -1) {
            ({ values, coverage, dataType } = blankFocusSeries('gene', column));
            break;
          }
          data = await DataManager.loadLayer({
            datasetPath,
            layerName: key,
            rows: rowsArr,
            cols: [geneIndex],
            signal
          });
          if (data.data && Array.isArray(data.data)) {
            if (data.data.length > 0) {
              if (Array.isArray(data.data[0])) {
                try {
                  values = data.data.map(row => (row[0] === undefined ? NaN : row[0]));
                } catch (e) {
                  console.error('Error extracting values from 2D array:', e);
                  values = Array(data.data.length).fill(NaN);
                }
              } else {
                values = data.data;
              }
            } else {
              console.warn('Empty layer data array received');
              values = [];
              coverage = classifyMatrixColumn({
                values: data.data, expected, unit, source, key
              });
            }
          } else {
            // Through the shared rule like every other matrix verdict. This
            // was the last hand-built one, and it was the last divergence:
            // both surfaces already agreed that a non-array body is FAILED,
            // but only the plot said WHICH format arrived. Agreement on the
            // verdict with disagreement on the sentence is still a divergence,
            // so the better sentence moved into the rule rather than the
            // weaker one being matched.
            console.warn(`Unexpected data format received: ${typeof data.data}`);
            values = [];
            coverage = classifyMatrixColumn({
              values: data.data, expected, unit, source, key
            });
          }
          if (values.length > 0) {
            const sample = sampleArray(values);
            if (sample.every(v => typeof v === 'object')) {
              values = processNumericValues(values);
            } else if (sample.every(v => typeof v === 'string')) {
              values = values.map(v => {
                if (v === null || v === undefined) return NaN;
                const parsed = parseFloat(v);
                return isNaN(parsed) ? NaN : parsed;
              });
            }
          }
          dataType = 'numerical';
        }
        break;
      }
      default: {
        // a provider's source (a signature's score, a grouping; utils/source-registry.js), one value per entity
        // shown. One that cannot be drawn yet throws SourceUnavailable, and the plot draws neutral points or the
        // provider's placeholder with the notice over it
        const provider = getSource(type);
        if (!provider) throw new Error(`Unknown data type: ${type}`);
        return plotSeries(await provider.load(settings, {
          host: plotContainer, role: role === 'colour' ? 'color' : (axis || role || 'x'), axis, expected, unit, signal
        }));
      }
    }

    // Reconcile length against the entity count even on the success path: a
    // short series is a partial read, and saying so is the point of the module.
    //
    // The classifier is chosen by MEMBER KIND, mirroring the table, which tags
    // every matrix-shaped path with `matrixKey`. An empty series extracted from
    // an obsp/varp/layer row means the same thing there as it does here, and
    // routing only SOME of these paths through the shared rule is how the
    // boundary moved rather than closed last time: the sites the fix reached
    // agreed and the ones just past it did not.
    if (!coverage) {
      const MATRIX = ['obsm', 'varm', 'obsp', 'varp', 'layer'];
      // obsp/varp/layer are sliced AT one entity (settings.column). A slice
      // that is full length and all blank means that entity is not covered by
      // the matrix, and the user needs to be told which entity and what to
      // pick instead -- see classifyFocusRow.
      const sliceKind = settings.type === 'obsp' ? 'cell'
        : settings.type === 'varp' ? 'gene'
        : settings.type === 'layer' ? (plotType === 'genes' ? 'cell' : 'gene')
        : null;
      coverage = sliceKind
        ? classifyFocusRow({
            values, expected, unit, source, key: settings.key,
            kind: sliceKind, name: settings.column, focused: !settings.locked
          })
        : MATRIX.includes(settings.type)
          ? classifyMatrixColumn({ values, expected, unit, source, key: settings.key })
          : classifyValues({ values, expected, unit, source });
    }
    return { values, type: dataType, categories, coverage, rankOf, ranked: false, groupNames };
  } catch (error) {
    // a load that was stopped is not a failed read
    if (isAbort(error) || (error && error.name === 'SourceUnavailable')) throw error;
    console.error('Error loading data for settings', settings, 'error:', error);
    const wrapped = new Error(`Failed to load data for (${settings.type}.${settings.key}${settings.column ? '.' + settings.column : ''}) error: ${error.message}`);
    // Carry the classification with the error so the panel can state a REASON
    // rather than only a symptom. An error raised before any classification
    // was made is classified here from the HTTP status / server reason code.
    wrapped.coverage = error.coverage
      || coverage
      || classifyError(error, { unit, source, total: expected });
    throw wrapped;
  } finally {
    // Hide loading indicator if container was provided
    if (plotContainer) {
      loadingIndicator.hide(plotContainer, 'axis-data');
    }
  }
}



/**
 * Make the automatic size and opacity follow the points actually drawn:
 * those the subset holds, less the ones the plot's own filters hide (a
 * table filter that removes the other rows, Hide NaN, Hide outliers) and
 * the ones a table link greys out (filterStats.shown).
 * @param {HTMLElement} plotContainer
 * @param {Object} settings
 * @param {number} drawn - points left after the filters
 * @param {string|number} [id] - the panel, to refresh its size and opacity boxes
 * @returns {boolean} whether size or opacity changed (markers need a restyle)
 */
export function followDrawnPoints(plotContainer, settings, drawn, id = plotContainer.__azPanelId) {
  plotContainer._drawnCount = drawn;
  const changed = applyAutoPointStyle(settings, autoPointCount(plotContainer, settings, keepsOwnMarker), pointStyleBase(),
    plotArea(plotContainer, settings));
  if (changed && id !== undefined) showPointStyle(id, settings);
  return changed;
}

/**
 * Loads data for all axes and then creates the plot.
 *
 * @param {HTMLElement} container - The container element for the panel/controls.
 * @param {HTMLElement} plotContainer - The Plotly plot container element.
 * @param {Object} settings - The settings object for the plot (e.g., axes settings for x, y, z, color).
 * @param {Object} data - A mutable data cache object (e.g., { x, y, z, color, cells, ... }).
 * @param {string|number} id - A unique identifier used to build element selectors.
 * @param {boolean} isFirstLoad - Flag indicating if this is the first load of the panel.
 * @param {AbortSignal} [signal] - Optional abort signal to allow cancellation.
 *
 * @returns {Promise<void>}
 */
export async function loadDataAndCreatePlot(container, plotContainer, settings, data, id, isFirstLoad = false, signal = null) {
  // the subset dialog's load-time estimate learns from these draws
  const started = performance.now();
  // the browser memory guard's ledger: reserved before the draw, committed
  // once it is drawn, cancelled otherwise (memoryGate)
  let reserved = 0, drawn = false, overlay = false;
  try {
    // Check if operation is already aborted before doing anything
    check(signal);
    // a load that was cancelled before has its tag until a new one starts
    setStatusTag(plotContainer, 'cancelled', null);
    // a source this plot no longer reads says nothing over it (a refusal never changes, so it would stay)
    sweepStaleRecords(plotContainer);
    
    // Determine if this is a gene or cell plot based on settings
    const isGenePlot = data.entities == 'genes'

    // A panel made while the dataset opens (within a second on a large store)
    // came here before the names did and said the dataset had none, for good.
    // Wait for them; only an opened dataset without names gets that sentence.
    if (DataManager.namesPending()) {
      loadingIndicator.show(plotContainer, 'names');
      try {
        await DataManager.whenNamesLoaded();
      } finally {
        loadingIndicator.hide(plotContainer, 'names');
      }
      check(signal);
    }
    
    if (isGenePlot) {
      // Validate that genes exist for gene plots
      const genes = DataManager.getGenes();
      if (!genes || !genes.length) {
        drawPlaceholder(plotContainer, Coverage.missing(GAP.UNAVAILABLE,
          'this dataset reported no gene names, so there is nothing to plot against',
          { source: 'var names', unit: 'genes' }), 'genes');
        return;
      }
    } else {
      // Validate that cells exist for cell plots
      const cells = DataManager.getCells();
      if (!cells || !cells.length) {
        drawPlaceholder(plotContainer, Coverage.missing(GAP.UNAVAILABLE,
          'this dataset reported no cell names, so there is nothing to plot against',
          { source: 'obs names', unit: 'cells' }), 'cells');
        return;
      }
    }
    
    // Size and opacity the user has not set follow the number of points
    // drawn (the subset, or every cell) per plot area (utils/point-style.js)
    const nPoints = (isGenePlot ? DataManager.getGenes() : DataManager.getCells()).length;
    plotContainer._pointCount = nPoints;
    plotContainer._drawnCount = nPoints;   // narrowed by the filters once the data is read (followDrawnPoints)
    plotContainer.__azPanelId = id;
    // in a zoomed view kept from the graph drawn now, the points in that view
    // (utils/view-point-style.js; checked again once the new graph is drawn)
    applyAutoPointStyle(settings, autoPointCount(plotContainer, settings, keepsOwnMarker), pointStyleBase(),
      plotArea(plotContainer, settings));
    // and after every draw, zoom, pan or resize, once it has settled
    // (plot-make-helper.js attachViewportTracking calls it). Here, not with
    // the controls: a panel whose controls are hidden has none. A marker
    // restyle only, which neither resizes nor relayouts the graph.
    if (plotContainer.__azFollowView) plotContainer.__azFollowView.cancel();
    plotContainer.__azFollowView = debounced(() => {
      if (!plotContainer._fullLayout) return;
      const area = plotArea(plotContainer, settings);
      // the greyed-out points follow the area whatever the main points do
      const greysMoved = area !== styleArea(settings)
        && (plotContainer.data || []).some(t => t && t.name === NOT_IN_TABLE);
      if (!settings.autoPointSize && !settings.autoPointOpacity && !greysMoved) return;
      const changed = applyAutoPointStyle(settings, autoPointCount(plotContainer, settings, keepsOwnMarker),
        pointStyleBase(), area);
      if (changed) showPointStyle(id, settings);
      if (changed || greysMoved) {
        plotContainer.__azRestyling = (plotContainer.__azRestyling || 0) + 1;     // annzarroPlotState reads it
        restyleMarkers(plotContainer, settings).catch(err => console.warn('Point size/opacity not updated:', err && err.message))
          .finally(() => { plotContainer.__azRestyling -= 1; });
      }
    });
    // Before a resize fits the axes (listeners.js setupResizeObserver, panel-surface.js fitToContainer): the
    // automatic values for the plot area the graph is about to have, from its new size and its margins, so the
    // one resize already draws the right markers (the axes' range does not depend on them).
    plotContainer.__azPreFit = (width, height) => {
      const s = plotContainer._fullLayout && plotContainer._fullLayout._size;
      if (!s || (!settings.autoPointSize && !settings.autoPointOpacity)) return;
      const area = prefitArea(plotContainer, settings, width - s.l - s.r, height - s.t - s.b);
      if (!(area > 0)) return;
      if (!applyAutoPointStyle(settings, autoPointCount(plotContainer, settings, keepsOwnMarker), pointStyleBase(), area, true)) return;
      showPointStyle(id, settings);
      plotContainer.__azRestyling = (plotContainer.__azRestyling || 0) + 1;
      // the regl scene takes the sizes at once (gl-markers.js); the fit that follows reads their padding
      restyleMarkers(plotContainer, settings).catch(err => console.warn('Point size/opacity not updated:', err && err.message))
        .finally(() => { plotContainer.__azRestyling -= 1; });
    };
    // An image export at its own size: the automatic values for its plot
    // area, on the copy drawn for it (utils/plot-export.js fullImage)
    plotContainer.__azExportMarkers = async (copy) => {
      const own = { ...settings };
      const area = plotArea(copy, own, plotContainer);    // the copy has no extents of its own: the graph's
      applyAutoPointStyle(own, autoPointCount(plotContainer, settings, keepsOwnMarker), pointStyleBase(), area);
      await restyleMarkers(copy, own);
    };
    showPointStyle(id, settings);
    showColorSortControl(id, settings);

    // Check again for abort signal before showing loading indicator
    check(signal);

    // A 3D plot above the 3D ceiling is refused before the memory gate: the user reads the ceiling sentence, never a memory
    // sentence about a plot that would not be drawn anyway (large-3d-083.md 1.1)
    if (!isGenePlot && drawPath(settings, nPoints).large && aboveThreeDCeiling(settings, nPoints) && !triedFor(id, nPoints, true)) {
      refuseAboveThreeD(plotContainer, container, settings, nPoints);
      return;
    }

    dropStaleLargeDraw(plotContainer, settings);      // a draw of settings this load replaced does not keep the turn; will it fit next to the other panels? (utils/memory-guard-ui.js)
    const token = await memoryGate(plotContainer, settings, id, isGenePlot, nPoints, signal);
    if (token === null) return;
    reserved = token;

    // Show loading indicator
    loadingIndicator.show(plotContainer, 'full-plot');
    overlay = true;

    // Validate each axis (x, y, z, color) in settings.
    for (const axis of ['x', 'y', 'z', 'color']) {
      // Skip z-axis if not used.
      if (axis === 'z' && !settings.z) continue;
      const axisSettings = settings[axis];
      if (!axisSettings) {
        throw new Error(`No settings found for ${axis} axis`);
      }
      if (!axisSettings.type) {
        drawPlaceholder(plotContainer, Coverage.missing(GAP.UNAVAILABLE,
          `no data source is selected for the ${axis}-axis`,
          { source: `${axis}-axis`, unit: data.entities || 'values' }));
        return;
      }
      
      // For 'obsm'/'varm' type, ensure key and column are provided.
      if (axisSettings.type === 'obsm' || axisSettings.type === 'varm') {
        if (!axisSettings.key || axisSettings.key === '') {
          drawPlaceholder(plotContainer, Coverage.missing(GAP.UNAVAILABLE,
            `no ${axisSettings.type} key is selected for the ${axis}-axis`,
            { source: `${axis}-axis`, unit: data.entities || 'values' }));
          return;
        }
        if (axisSettings.column === undefined || axisSettings.column === null || axisSettings.column === '') {
          // Query the global dataset structure.
          const ds = await DataManager.getDatasetStructure();
          
          // Handle both obsm and varm
          const dfCollection = axisSettings.type === 'obsm' ? ds?.obsm?.dataframes : ds?.varm?.dataframes;
          if (ds && dfCollection && dfCollection[axisSettings.key]) {
            const df = dfCollection[axisSettings.key];
            if (df.columns && df.columns.length > 0) {
              if (axis === 'x') {
                axisSettings.column = df.columns[0];
              } else if (axis === 'y') {
                axisSettings.column = df.columns.length >= 2 ? df.columns[1] : df.columns[0];
              } else if (axis === 'z') {
                axisSettings.column = df.columns.length >= 3 ? df.columns[2] : df.columns[0];
              } else if (axis === 'color') {
                axisSettings.column = df.columns.length >= 4 ? df.columns[3] : df.columns[0];
              }
            } else {
              axisSettings.column = '0';
            }
          } else {
            axisSettings.column = '0';
          }
        }
      }
    }

    // Millions of cells: typed arrays and single-colour traces (large-plot.js).
    // Its notice is cleared here and put back once a large draw succeeds.
    if (!isGenePlot) {
      const nCells = (DataManager.getCells() || []).length;
      // one decision, for the panel: large above the threshold unless the panel says normal and the plot is within its ceiling and fits
      // in memory (the gate that held it back says so: __azNormalHeld)
      const large = drawPath(settings, nCells).large || plotContainer.__azNormalHeld === 'memory';
      // above the threshold the controls are limited; a normal plot above it keeps all of them but the table filter (`normal`)
      updateLargePlotControls(container, nCells > largePlotPoints(), largePlotPoints(), await DataManager.getDatasetStructure(),
        { n: nCells, threeDMax: threeDAskAbove(), ...opacityExtra(settings, nCells), normal: nCells > largePlotPoints() && !large });
      if (large) {
        const refusal = largePlotRefusal(settings, nCells, { granted: !!settings.z && triedFor(id, nCells, true) });
        if (refusal) {
          // The regular path cannot draw this many points (the tab runs out
          // of memory). Say what is not available and keep any plot drawn.
          if (Array.isArray(plotContainer.data) && plotContainer.data.length) {
            plotContainer.__azRefused = true;     // a change to any setting draws again (plot-update.js updatePlotElements)
            setStatusTag(plotContainer, 'refused', { text: 'Not drawn: see why', severity: 'warning',
              title: refusal, pop: { text: refusal, actions: [['subset-regular', 'Subset\u2026']] } });
          } else {
            drawPlaceholder(plotContainer, Coverage.missing(GAP.UNAVAILABLE, refusal,
              { source: 'large-plot mode', unit: 'cells', total: nCells }), 'cells');
          }
          return;
        }
        // a 3D plot: can this browser draw it on the typed path? (utils/disc-canary.js, once per page)
        if (settings.z && !(await large3dAvailable(plotContainer, nCells))) return;
        plotContainer.__azRefused = false;
        setStatusTag(plotContainer, 'refused', null);
        await createLargePlot(plotContainer, settings, data, container, id, signal);
        drawn = true;
        // this size was drawn: a new largest of its dimensions is kept in this browser (memory-guard.js readTried); a plot the user
        // chose to try says so in its strip
        noteDrawn(nCells, !!settings.z);
        setStatusTag(plotContainer, 'tried', triedTag(plotContainer));
        plotContainer.__azDrawnDataset = DataManager.getCurrentDataset();
        recordLoad({ n: nCells, seconds: (performance.now() - started) / 1000, large: true });
        // no marker in large-plot mode, but the line that the focus is not shown
        noteFocusOutside(plotContainer, data, settings, 'cells');
        // again after the draw: panel code that ran meanwhile may have reset a toggle
        updateLargePlotControls(container, true, largePlotPoints(), await DataManager.getDatasetStructure(),
          { n: nCells, threeDMax: threeDAskAbove(), ...opacityExtra(settings, nCells) });
        return;
      }
    }
    // a plot that was large and is regular now (a subset) keeps no large-plot hover, cursor or index,
    // and no scene: a react into the drawn large plot keeps its WebGL groups for good (95.6M points
    // cut to 100k: 3.8 GB of ArrayBuffers held by a plot of 100k), so the regular plot is drawn from
    // nothing. The large plot stays on screen until then: drawPlot releases it in the same task that
    // draws the new one, so no frame is blank
    if (plotContainer.__isLarge && plotContainer._fullLayout) plotContainer.__releaseBeforeDraw = true;
    plotContainer.__isLarge = false;
    cancelIndexBuild(plotContainer);
    plotContainer.__azRefused = false;
    setStatusTag(plotContainer, 'refused', null);
    setStatusTag(plotContainer, 'large', null);
    // every tried draw is tagged and recorded, a regular one too (a doomed plot of a few thousand points can be tried: amendment 1)
    setStatusTag(plotContainer, 'tried', !isGenePlot ? triedTag(plotContainer) : null);
    // a normal plot above the large-plot threshold (Plot Options, Drawing mode) says so in its strip
    setStatusTag(plotContainer, 'normal', !isGenePlot && nPoints > largePlotPoints() ? normalPlotTag(nPoints) : null);
    clearLarge3dLookTags(plotContainer);
    setStatusTag(plotContainer, 'focus', null);
    setStatusTag(plotContainer, UNS_PALETTE_TAG, null);

    // Reset cached data without changing its reference. Until this load
    // finishes, `data.generation` is null: the series are half-built, and
    // incremental updates (a table filter, a focus change) must leave them
    // alone (isPlotDataCurrent in plot-update.js).
    const generation = DataManager.getDatasetGeneration();
    // the cells these series are of: a part step keeps the generation
    const subsetKey = DataManager.getSubsetParam();
    Object.keys(data).forEach(key => delete data[key]);
    data.generation = null;
    
    // Set up the appropriate entity list (cells or genes)
    if (isGenePlot) {
      const genes = DataManager.getGenes();
      Object.assign(data, {
        x: null,
        y: null,
        z: null,
        color: null,
        genes: genes,
        entities: "genes",
        coverage: null
      });
    } else {
      // the names, or a token per cell when the names are fetched when needed
      // (hover and click ask for the name; DataManager.getCellsForPanel)
      // above the large-plot threshold the names stay on the server: a normal plot is given a token per cell (amendment 2, 2.1)
      const cells = DataManager.getCellsForPanel({ tokens: !isGenePlot && nPoints > largePlotPoints() });
      Object.assign(data, {
        x: null,
        y: null,
        z: null,
        color: null,
        cells: cells,
        entities: "cells",
        coverage: null
      });
    }

    // Determine the plot type for loading the appropriate data
    const plotType = isGenePlot ? 'genes' : 'cells';
    
    // Check for abort before starting data loading
    check(signal);
    
    // Axes of one obsm matrix (an embedding's x and y) are read together in
    // one request; each axis load below then finds its column cached.
    const axesTogether = readAxesTogether(settings, plotType, signal);

    // Build an array of promises to load axis and color data concurrently.
    const loadPromises = [
      (async () => {
        // Check for abort signal at each async step
        check(signal);
        await axesTogether;
        const xData = await loadAxisData(settings.x, plotType, plotContainer, { signal, axis: 'x' });
        commitOrStop(signal, () => { data.x = xData; });
      })(),
      (async () => {
        check(signal);
        await axesTogether;
        const yData = await loadAxisData(settings.y, plotType, plotContainer, { signal, axis: 'y' });
        commitOrStop(signal, () => { data.y = yData; });
      })()
    ];

    if (settings.z) {
      loadPromises.push(
        (async () => {
          check(signal);
          await axesTogether;
          const zData = await loadAxisData(settings.z, plotType, plotContainer, { signal, axis: 'z' });
          commitOrStop(signal, () => { data.z = zData; });
        })()
      );
    }

    // Load color data concurrently.
    loadPromises.push(
      (async () => {
          check(signal);
          // A colour column that cannot be read must not destroy an otherwise
          // usable plot. Before this, any failing axis rejected Promise.all and
          // the whole panel became an error box -- so a broken colour column
          // hid the perfectly good x/y scatter behind it. Draw the points, fall
          // back to a constant colour, and STATE that the colour is missing.
          let colorData;
          try {
            colorData = await loadAxisData(settings.color, plotType, plotContainer, { role: 'colour', panel: settings, signal });
          } catch (colorError) {
            if (isAbort(colorError)) throw colorError;
            console.warn('Colour data unavailable; plotting uncoloured:', colorError);
            const n = (DataManager[isGenePlot ? 'getGenes' : 'getCells']() || []).length;
            // Every point is still drawn in the fallback colour, so this
            // coverage must not drag the panel's merged `shown` to zero and
            // claim no cells are on screen -- the same class of lie in the
            // opposite direction. That is what `ROLE.DESCRIBES` says, and
            // saying it lets the loader's REAL reason survive: a colour column
            // absent from the dataset now reads "not in this dataset" here
            // exactly as it does on the table, instead of being flattened to a
            // generic read failure by a hand-built substitute.
            colorData = {
              values: Array(n).fill(1),
              type: 'constant',
              categories: null,
              coverage: (colorError.coverage
                || classifyError(colorError, {
                     unit: isGenePlot ? 'genes' : 'cells',
                     source: 'color', total: n
                   })).asDescribing()
            };
          }
          commitOrStop(signal, () => {
            data.color = colorData.values;
            data.colorType = colorData.type;
            applyLogColor(data, settings);
            data.colorCategories = colorData.categories;
            // a provider's own colours, one per category (a grouping's); the dataset's are read from uns at the draw
            data.colorColours = colorData.colours || null;
            data.colorRankOf = colorData.rankOf || null;
            // each category's place in the legend, a grouping's display order (null: the order the categories came in)
            data.colorLegendRank = colorData.legendRank || null;
            data.colorIds = colorData.ids || null;
            data.colorRanked = !!colorData.ranked;
            data.colorGroupNames = colorData.groupNames || null;
            // what the legend calls the points without a category: a provider's own words ('Not in any group'), else 'NA'
            data.colorMissingLabel = colorData.missingLabel || null;
            // the cells of a group that is turned off in the grouping are not drawn: 1 = leave out (createFilterMask)
            data.colorHide = colorData.hide || null;
            data.colorHideInfo = colorData.hideInfo || null;
            data.colorCoverage = colorData.coverage || null;
            // Update any color control UI in the container.
            updateColorControlsVisibility(container, data.colorType, id);
          });
      })()
    );

    // Add table filter
    loadPromises.push(
      (async () => {
        check(signal);
        await updateTableEntities(data, settings, plotContainer);
      })()
    );

    try {
      // Wait until all data is loaded or one of them is aborted
      await Promise.all(loadPromises).catch(error => {
        // If this is an abort error, capture it but don't throw yet
        // This prevents multiple abort errors from cascading
        if (isAbort(error)) {
          console.debug('Data loading aborted in one of the load promises');
        } else {
          // For non-abort errors, rethrow immediately
          throw error;
        }
      });
      
      // Single check for abortion after all promises complete or fail
      check(signal);
      // The dataset changed while this load was in flight: its series belong
      // to the previous dataset. Drop them; the load started for the new
      // dataset draws the plot.
      if (DataManager.getDatasetGeneration() !== generation) {
        throw abortError('Plot data is from a previous dataset');
      }
    } catch (error) {
      // an abort leaves with the one standard message; anything else as it is
      throw isAbort(error) ? abortError('Plot creation aborted') : error;
    }

    // Combine every series' coverage into the panel's. A series whose loader
    // returned no coverage becomes UNREPORTED here rather than disappearing --
    // that is what stops a new axis type from silently reintroducing the gap.
    const unit = isGenePlot ? 'genes' : 'cells';
    commitOrStop(signal, () => {
      data.coverage = panelLoadCoverage(data, settings, unit);
      data.generation = generation;
      data.subsetKey = subsetKey;
    });

    // Validate that x and y axes have data.
    if (data.x && data.x.values && data.x.values.length > 0 &&
        data.y && data.y.values && data.y.values.length > 0) {
      // Taken now: `data` is the panel's one object, and a newer load of the panel wipes and refills it
      // (above) while this one is in the awaits below.
      const nDrawn = data.x.values.length;
      console.log(`Creating plot with ${nDrawn} data points`);
      // True once a newer load (it aborted this one's signal), or a closing panel, has taken `data` over: its
      // series are no longer this load's, and the newer load draws and finishes the plot (steps below included).
      // (a subset change takes `data` over without aborting loads, so the generation is still compared; the signal
      // half is the commit point)
      const superseded = () => commitWrite(signal, () => data.generation !== generation) !== false;
      const hoverExtra = await loadHoverColumns(settings, isGenePlot ? 'genes' : 'cells', plotContainer, signal);
      commitOrStop(signal, () => { data.hoverExtra = hoverExtra; });
      await nextTask(signal); await createPlot(container, plotContainer, settings, data, id, isFirstLoad);   // F8: a task turn first, so queued edits replace this draw
      drawn = true;
      commitWrite(signal, () => { plotContainer.__azDrawnDataset = DataManager.getCurrentDataset(); });
      if (superseded()) return;
      await applyHoverInfo(plotContainer, data, settings);
      if (superseded()) return;
      await applyLogColorbar(plotContainer, data, settings);
      if (superseded()) return;
      await sortTracesByColor(plotContainer, settings);
      if (superseded()) return;
      updateColorControlsVisibility(container, data.colorType, id);
      // a normal plot above the threshold is not recorded: it would bend the regular fit of the time estimate (and the large one)
      if (!isGenePlot && !(nPoints > largePlotPoints())) recordLoad({ n: nDrawn, seconds: (performance.now() - started) / 1000 });
      if (!isGenePlot && plotContainer.__azTriedDraw) noteDrawn(nPoints, !!settings.z);
    } else {
      console.error('Insufficient data for plotting');
      const nx = data.x && data.x.values ? data.x.values.length : 0;
      const ny = data.y && data.y.values ? data.y.values.length : 0;
      // Say WHICH axis is empty and WHY, not just that the plot is empty.
      let cov = data.coverage;
      if (nx === 0) cov = cov.withGap(GAP.EMPTY, 'the x-axis series has no values', 'x-axis');
      if (ny === 0) cov = cov.withGap(GAP.EMPTY, 'the y-axis series has no values', 'y-axis');
      drawPlaceholder(plotContainer, cov, unit);
    }
  } catch (error) {
    if (error && error.name === 'AllocationProbeError') {
      // the browser could not hold the plot's buffers (utils/alloc-probe.js):
      // nothing was requested; the panel says so and offers a subset
      console.warn(`${error.message} [probe: n=${error.n}, panel ${id}, grant ${JSON.stringify(grantOf(id))}, `
        + `failed ${error.failed} (${error.failedBytes} B), ${error.cause ? error.cause.message : 'no error'}]`);
      showProbeFailure(plotContainer, error);
    } else if (isAbort(error)) {
      // Skip error display for abort errors - they're expected during cancellation
      if (window.Config && window.Config.DEBUG_MODE) {
        console.debug('Plot loading was aborted:', error.message);
      }
    } else if (error && error.name === 'SourceUnavailable' && error.notice && getSource(error.type)) {
      // an axis from a provider (a gene score) that cannot be drawn yet: its placeholder says why, with the way out
      getSource(error.type).placeholder(plotContainer, error.notice);
    } else {
      console.error('Error loading plot data:', error);

      // clear data
      plotContainer.data = [];
      
      // Create a more detailed error message
      // `suggestedActions` used to live here too. Its only writer was the
      // focused-cell arm below, which no longer exists, so it was left always
      // empty and still concatenated into the hint markup -- an inert branch in
      // a change whose whole subject is inert branches.
      let errorDetails = '';
      
      // Check if the error is related to a specific axis
      if (error.message && error.message.includes('Failed to load data for')) {
        // Extract the axis information
        const axisInfo = error.message.match(/\((.*?)\)/);
        if (axisInfo && axisInfo[1]) {
          const [type, key, column] = axisInfo[1].split('.');
          
          // Create a more user-friendly error message
          if (type && key) {
            errorDetails = `<br><br><strong>Failed data:</strong> ${escapeHtml(type)} "${escapeHtml(key)}"`;
            if (column) {
              errorDetails += `, column "${escapeHtml(column)}"`;
            }
            
            // Add potential solutions based on the error type
            errorDetails += '<br><br><strong>Possible solutions:</strong><ul>';
            
            if (type === 'layer') {
              errorDetails += '<li>Check if the selected layer exists in the dataset</li>';
              errorDetails += '<li>Verify that the specified cell/gene is valid</li>';
            } else if (type === 'obsm' || type === 'varm') {
              errorDetails += '<li>Check if the embedding or reduction exists</li>';
              errorDetails += '<li>Verify that the column index or name is valid</li>';
            } else if (type === 'obsp' || type === 'varp') {
              // Reaching here now means the MATRIX itself could not be read.
              // An absent or unfocused cell/gene no longer arrives as an error
              // at all -- it renders the plot and states itself in the coverage
              // notice -- so the advice that used to live here ("ensure a
              // cell/gene is focused", plus a block keyed on the message
              // "Focused cell not found") described a failure this code no
              // longer produces, and pointed at a matrix that had loaded fine.
              // Stale advice on a real failure is worse than none: it sends the
              // reader to the wrong question.
              errorDetails += '<li>Check if the connectivity matrix exists in this dataset</li>';
              errorDetails += '<li>Check the server log for a read error on this key</li>';
            } else if (type === 'obs' || type === 'var') {
              errorDetails += '<li>Check if the column name exists in the obs/var table</li>';
            }
            
            errorDetails += '</ul>';
          }
        }
      }
      
      // Only update the UI for actual errors, not abort errors.
      // The classification carried on the error says WHY; the existing
      // troubleshooting hints are kept underneath it as the "what to do next".
      const unit = data && data.entities === 'genes' ? 'genes' : 'cells';
      // A large plot whose request got no answer ("Load failed" in Safari): say what it
      // probably was and offer the way out, instead of the browser's two words.
      const nCellsNow = unit === 'cells' ? (DataManager.getCells() || []).length : 0;
      if (nCellsNow > largePlotPoints() && isNetworkFailure(error)) {
        const others = otherPlotCount(id);
        const say = loadFailureText(nCellsNow, others);
        drawPlaceholder(plotContainer, null, 'cells', { say: { severity: 'error', ...say },
          actions: [['redraw', 'Try again'], ['subset-half', 'Half the cells'], ['subset', 'Subset\u2026'], ['close-others', 'Close other plots']] });
        noteOutOfMemory(id);
        return;
      }
      const coverage = error.coverage || Coverage.missing(GAP.FAILED, error.message || 'unknown error',
        { source: 'plot data', unit });
      drawPlaceholder(plotContainer, coverage, unit);
      // a reload must not draw this again by itself (session-manager.js, the restore marker)
      if (isOutOfMemory(error) || coverage.gaps.some(g => g.kind === 'memory')) noteOutOfMemory(id);
      // out of memory: the data is there, and the placeholder says what helps
      if (errorDetails && !coverage.gaps.some(g => g.kind === 'memory')) {
        const extra = document.createElement('div');
        extra.className = 'coverage-placeholder__hints';
        extra.innerHTML = errorDetails;
        plotContainer.appendChild(extra);
      }
    }
  } finally {
    // Always hide the loading indicator in the finally block to ensure it happens
    // regardless of success, error or abortion; once, and only if this load
    // showed it: a newer load of the panel may have its own up by now
    if (overlay) loadingIndicator.hide(plotContainer, 'full-plot');
    if (reserved) {
      // a tried draw keeps its marker a while after its first full frame (memory-guard-ui.js settleTried)
      if (drawn && plotContainer.__azTriedDraw) settleTried(id); else unmark();
      if (drawn && plotContainer.isConnected) {
        commit(id, null, reserved);
      } else {
        cancel(id, reserved);
        // drawn into a panel closed meanwhile: free it now, not at GC
        if (drawn) releasePlot(plotContainer);
      }
    }
  }
}

/**
 * The browser memory check before a plot is drawn: every way a plot is
 * drawn passes here (a new, duplicated, reopened or restored panel, a subset
 * change, a full redraw). A heavy draw first waits for its turn (one heavy
 * draw at a time, in the order asked: memory-guard.js DrawTurns), so that it
 * is checked against what the plots drawn before it hold. A plot that would
 * not fit next to them is not drawn, and the panel says why and what helps:
 * fewer cells, closing the other plots, or drawing it anyway; a plot that
 * was being drawn when the previous page died waits for "Draw anyway". With
 * ui.memory.enforce warn it is drawn, with a warning tag.
 * @returns {Promise<number|null>} null when refused; else the draw's ledger
 *   token (0: the check failed and nothing was reserved)
 */
/** Whether a 3D plot of n points is drawn translucent, by depth blending: a large one is opaque above the translucency cap. */
function translucent3d(settings, isGenePlot, n, large = n > largePlotPoints()) {
  if (!settings.z || isGenePlot) return false;
  return (large ? large3dOpacity(settings, n, Config.DEFAULTS) : Number(settings.pointOpacity)) < 1;
}

/** The strip tag of a plot the user chose to try (amendment 1): it is larger than what was tested or estimated to fit. Null when it was not tried. */
function triedTag(plotContainer) {
  if (!plotContainer.__azTriedDraw) return null;
  const text = 'This plot is larger than what was tested or estimated to fit. You chose to try it.';
  return { text: 'Drawn on request', severity: 'notice', title: text, pop: { text, actions: [['subset', 'Subset\u2026']] } };
}

/** What the controls need to know about the opacity of a large 3D plot (large-plot-controls.js): off above the translucency cap. */
function opacityExtra(settings, n) {
  const off = !!settings.z && aboveTranslucencyCap(n, Config.DEFAULTS);
  return { opacityOff: off ? opacityTip(Config.DEFAULTS) : null };
}

/**
 * A 3D Cell Plot above the 3D ceiling is not drawn: with no plot on screen the placeholder says so, with the ways out; a plot on
 * screen stays, and its strip says it was not drawn. The ways out: the most cells the memory guard would draw (up to the ceiling),
 * a subset, and 3D off.
 */
function refuseAboveThreeD(plotContainer, container, settings, nCells) {
  // this refusal is the one gate of the plot: what a try risks is said with it, and Try anyway asks nothing more
  const sentence = threeDRefusal(nCells);
  const lines = panelTryLines(nCells, settings, { ceiling: 0 });
  const refusal = [sentence, ...lines].join(' ');
  const colour = colourKind(settings, null);
  const fit = fittingCells(m => drawCheck({ id: plotContainer.__azPanelId, kind: 'cell-plot', n: m, large: m > largePlotPoints(),
    colour, threeD: true }), Math.min(nCells - 1, threeDMaxPoints()), threeDMaxPoints());
  const actions = [];
  if (fit >= 1) actions.push([`subset-n:${fit}`, `Show ${fit.toLocaleString('en-US')} cells`]);
  actions.push(['subset', 'Subset\u2026'], ['3d-off', 'Turn 3D off'], ['try-anyway', 'Try anyway']);
  updateLargePlotControls(container, true, largePlotPoints(), null, { n: nCells, threeDMax: threeDAskAbove() });
  if (Array.isArray(plotContainer.data) && plotContainer.data.length) {
    plotContainer.__azRefused = true;     // a change to any setting draws again (plot-update.js updatePlotElements)
    setStatusTag(plotContainer, 'refused', { text: 'Not drawn: see why', severity: 'warning', title: refusal, pop: { text: refusal, actions } });
  } else {
    // the sentence and each line of what a try risks are lines of their own (a coverage reason is one sentence)
    drawPlaceholder(plotContainer, null, 'cells', { actions, say: { severity: 'warning', headline: 'Not drawn: 3D is drawn only on request', lines: [sentence, ...lines] } });
  }
}

async function memoryGate(plotContainer, settings, id, isGenePlot, n, signal = null) {
  const unit = isGenePlot ? 'genes' : 'cells';
  const large = !isGenePlot && drawPath(settings, n).large;
  plotContainer.__azNormalHeld = null;       // set below when the memory guard holds a normal plot back (amendment 2, 3.2)
  plotContainer.__azNormalWhy = '';
  let structure = null;
  try { structure = await DataManager.getDatasetStructure(); } catch { /* colour kind unknown: numeric, the costliest */ }
  const p = {
    id, kind: isGenePlot ? 'gene-plot' : 'cell-plot', n, large, colour: colourKind(settings, structure),
    threeD: !!settings.z,
    // a normal plot above the large-plot threshold: charged by the regular model, whatever its size (amendment 2, 5)
    normal: !isGenePlot && !large && n > largePlotPoints(),
    // a translucent 3D plot is drawn by depth blending, whose render targets cost by device pixel (memory-guard.js oit)
    translucent: translucent3d(settings, isGenePlot, n, large),
    pixels: Math.round((plotContainer.clientWidth || 0) * (plotContainer.clientHeight || 0) * (window.devicePixelRatio || 1) ** 2),
    livePlot: !!(plotContainer._fullLayout && Array.isArray(plotContainer.data) && plotContainer.data.length)
  };
  let ticket = await takeTurn(id, p, signal);
  // closed while it waited
  if (!plotContainer.isConnected) { releaseTurn(ticket); return null; }
  p.livePlot = !!(plotContainer._fullLayout && Array.isArray(plotContainer.data) && plotContainer.data.length);
  const override = takeOverride(id);
  const crashed = override ? null : crashedDrawing(id);
  // a plot the user chose to try (this page only): a load that was answered "load all" counts for 2D plots, and is copied to the panel
  if (!isGenePlot && !triedFor(id, n, !!settings.z) && loadGranted(n, !!settings.z)) grantTry(id, { n, threeD: false });
  const granted = !isGenePlot && triedFor(id, n, !!settings.z);
  let result;
  try {
    result = drawCheck(p);
  } catch (error) {
    // the guard must never be why a plot is not drawn
    console.warn('Browser memory check failed; drawing without it', error);
    releaseTurn(ticket);
    return 0;
  }
  // a normal plot the guard blocks is drawn large instead, and says why (never refused for being normal): when the large plot fits
  if (p.normal && result.verdict === 'block' && !override && !crashed && !granted) {
    const asLarge = drawCheck({ ...p, large: true, normal: false, translucent: translucent3d(settings, false, n, true) });
    if (asLarge.verdict !== 'block') {
      plotContainer.__azNormalHeld = 'memory';
      plotContainer.__azNormalWhy = result.why || 'does not fit';
      releaseTurn(ticket);
      Object.assign(p, { large: true, normal: false, translucent: translucent3d(settings, false, n, true) });
      ticket = await takeTurn(id, p, signal);
      result = asLarge;
    }
  }
  let refusal = null;
  if (crashed && crashed.tried && !isGenePlot) {
    // the tab ended while the user tried this plot: it is not drawn again by itself, nor made smaller by itself (amendment 1, 3.2)
    const fit = fitOfPlot(plotContainer, settings, p, n);
    const in3d = crashed.threeD ? ' in 3D' : '';
    refusal = { text: 'Not drawn: the tab ended last time', headline: 'Not drawn: the tab ended last time',
      why: `The browser tab ended while it tried this plot of ${Number(crashed.n || n).toLocaleString('en-US')} points${in3d}.`,
      actions: [...(p.normal ? [['draw-large', 'Use large-plot mode']] : []),
        ...(fit >= 1 ? [[`subset-n:${fit}`, `Show ${fit.toLocaleString('en-US')} cells`]] : []), ['subset', 'Subset\u2026'],
        ...(settings.z ? [['3d-off', 'Turn 3D off']] : []), ['try-anyway', 'Try anyway']], risk: null, extra: panelTryLines(n, settings) };
  } else if (crashed) {
    refusal = { text: 'Not drawn: the tab ended last time', headline: 'Not drawn: the tab ended last time',
      why: `The browser tab ended (most likely out of memory) while it drew this plot of ${Number(crashed.n || n).toLocaleString('en-US')} points. `
        + 'Draw it anyway, or show fewer cells first.' };
    refusal.actions = [...(p.normal ? [['draw-large', 'Use large-plot mode']] : []), ...refusalActions(isGenePlot)];
    refusal.risk = DRAW_ANYWAY_RISK;
  } else if (result.verdict === 'block' && !override && !granted) {
    // in the panel one line of numbers (the buttons are the advice); the whole sentence in the tooltip
    const panel = refusalPanel({ result, kind: p.kind, n, anyway: 'Draw anyway',
      checkAt: m => { const lg = !isGenePlot && drawPath(settings, m).large; return drawCheck({ ...p, n: m, large: lg, normal: !isGenePlot && !lg && m > largePlotPoints(), translucent: translucent3d(settings, isGenePlot, m, lg) }); },
      ...(p.threeD && !isGenePlot ? { cap: threeDMaxPoints() } : {}), tryAnyway: !isGenePlot });
    refusal = { text: panel.hopeless ? 'Not drawn: too many points' : `Not drawn: ${bindingLabel(result.binding)}`, headline: panel.headline,
      why: panel.why, full: panel.hopeless ? panel.why : refusalText(result, MEMORY_ADVICE), actions: panel.actions,
      // a plot that can be tried carries what a try risks here: this refusal is the one gate (Try anyway asks nothing more)
      ...(panel.actions.some(a => a[0] === 'try-anyway') ? { risk: null, extra: panelTryLines(n, settings) } : { risk: panel.risk }) };
  }
  if (refusal) {
    releaseTurn(ticket);
    // no plot of this dataset yet: the placeholder says it (with the ways
    // out); a plot of it drawn before stays, and its strip says this one was not drawn
    if (!showsThisDataset(plotContainer)) {
      drawPlaceholder(plotContainer, null, unit, { actions: refusal.actions,
        say: { severity: 'warning', headline: refusal.headline, lines: [refusal.why, refusal.risk, ...(refusal.extra || [])].filter(Boolean) } });
    } else {
      setStatusTag(plotContainer, 'memory', { text: refusal.text, severity: 'warning', title: refusal.full || refusal.why,
        pop: { text: [refusal.why, refusal.risk, ...(refusal.extra || [])].filter(Boolean).join(' '), actions: refusal.actions } });
    }
    return null;
  }
  setStatusTag(plotContainer, 'memory', result.verdict === 'warn'
    ? { text: 'Over the memory budget', severity: 'warning', title: result.why,
        pop: { text: refusalText(result, 'It is drawn anyway (ui.memory.enforce: warn); the tab may run out of memory.'),
          actions: refusalActions(isGenePlot).filter(([a]) => a !== 'draw-anyway') } }
    : null);
  const token = reserve(id, p);
  bindTurn(token, ticket);
  // a draw the guard did not clear writes the marker, as one that is close to the ceiling does: Draw anyway past a block, a draw over the
  // budget with enforcement off, and a plot the user chose to try (which teaches no margin, and keeps its marker a while: settleTried)
  const aboveLine = granted && !!settings.z && n > threeDAskAbove();
  const tried = granted && (result.verdict === 'block' || aboveLine);
  plotContainer.__azTriedDraw = tried;
  markIfRisky(result, { panel: id, n, action: 'draw', threeD: !!settings.z, ...(tried ? { tried: true } : {}) },
    { force: tried || result.verdict !== 'ok' });
  return token;
}

/** The most cells (a nice number, up to the 3D ceiling for a 3D plot) of this plot that the guard lets through; 0 when none. */
function fitOfPlot(plotContainer, settings, p, n) {
  const cap = settings.z ? threeDMaxPoints() : Infinity;
  return fittingCells(m => { const lg = drawPath(settings, m).large; return drawCheck({ ...p, n: m, large: lg, normal: !lg && m > largePlotPoints(), translucent: translucent3d(settings, false, m, lg) }); },
    Math.min(n - 1, cap), cap);
}

/**
 * Whether the plot on screen is of the open dataset: after a switch, the
 * previous dataset's plot must not stay under the new dataset's name.
 */
export function showsThisDataset(plotContainer) {
  return !!(plotContainer._fullLayout && Array.isArray(plotContainer.data) && plotContainer.data.length
    && plotContainer.__azDrawnDataset === DataManager.getCurrentDataset());
}

/**
 * The ways out of a plot the guard did not draw, as [action, label]: fewer
 * cells (a Cell Plot), the other plots closed, or the draw at the user's risk.
 * The strip offers each only where it applies (main.js _statusActionAvailable).
 */
export function refusalActions(isGenePlot = false) {
  const fewer = isGenePlot ? [] : [['subset-half', 'Half the cells'], ['subset', 'Subset\u2026']];
  return [...fewer, ['close-others', 'Close other plots'], ['draw-anyway', 'Draw anyway']];
}


/**
 * Creates a Plotly plot.
 *
 * @param {HTMLElement} container - DOM element that holds the panel.
 * @param {HTMLElement} plotContainer - DOM element that holds the plot.
 * @param {Object} settings - Object with plot configuration (axes, colors, palettes, etc).
 * @param {Object} data - Data object containing x, y (and optionally z), cells/genes, color, etc.
 * @param {string|number} id - An identifier used to connect the plot to UI controls.
 * @param {boolean} isFirstLoad - Flag indicating if this is the first load of the panel.
 *
 * @returns {Promise<void>}
 */
/**
 * Create a filter mask and statistics for data points based on various criteria
 * 
 * @param {Object} data - Data object containing all data values
 * @param {Object} settings - Plot settings
 * @returns {Object} - Object containing indexMask and filter statistics
 */
/**
 * The coverage of a colour the dataset's structure says is not there, or null.
 * A known gap, stated without a request (it would 404) and without an error
 * in the console: the points are drawn grey and the panel says why, whatever
 * reloaded the plot.
 * @param {Object} structure  the dataset structure, or null
 * @param {{type: string, key: string, column?: string}} series
 * @param {{unit: string, total: number|null}} spec
 * @returns {Coverage|null}
 */
export function knownMissingSource(structure, series, { unit, total }) {
  if (!sourceKeyMissing(structure, series.type, series.key)) return null;
  const what = series.type === 'obs' || series.type === 'var' ? 'column' : 'key';
  return Coverage.missing(GAP.UNAVAILABLE, `No ${series.type} ${what} '${series.key}' in this dataset.`,
    { source: seriesSource(series), unit, total });
}

/**
 * How a series is named in a coverage line: `obs.leiden`, `obsm.X_umap.0`.
 * @param {{type: string, key: string, column?: string}} series
 */
export function seriesSource(series) {
  const provider = getSource(series.type);
  if (provider) return provider.titleOf(series);
  return `${series.type}.${series.key}` + (series.column ? `.${series.column}` : '');
}

/**
 * A cell panel's coverage with the cells the subset (or its part) does not
 * show counted in: the total becomes the dataset's, as in the header's
 * "Cells: 50 of 200", and one reason says where the rest are.
 * @param {Coverage} coverage
 * @param {string} [unit]  'cells' (the default) or 'genes', which no subset limits
 * @returns {Coverage}
 */
export function withSubsetCoverage(coverage, unit = 'cells') {
  if (unit !== 'cells') return coverage;
  return coverage.withOutside(DataManager.getCellsNotInSubset(), outsideDetail(DataManager.getSubset()));
}

/**
 * The panel's LOAD coverage, assembled from the series CURRENTLY IN `data`.
 *
 * This is a function, and exported, for one reason: `data.coverage` used to be
 * written at exactly one place -- the full render -- while `data[axis]` is
 * replaced without it on the incremental paths (`plot-update.js`'s
 * `refocusAxisOnEntity`, `listeners.js`'s axis dropdown). So on every
 * incremental render `data.coverage` described the PREVIOUS x while `data.x`
 * held the new one, and anything reading the two together was comparing a
 * series against a statement about a different series.
 *
 * That was not hypothetical. It made the suppression in `classifyFilterStats`
 * delete a filter line on the strength of the FRESH axis while the sentence
 * that was supposed to replace it came from the STALE panel value, which did
 * not carry it -- so picking an unfocused `obsp` column on x produced the
 * headline "No cells shown (of 200)" and NO reason at all, while the loader
 * had produced a perfectly good one. Silence, which is the defect this whole
 * module exists to end.
 *
 * Both paths now call this for x/y/z, so those cannot drift again.
 *
 * `colorCoverage` had the same one-writer/two-readers shape until
 * `loadColorDataAndUpdatePlot` (the incremental colour path: colour dropdown,
 * colour refocus) started writing it too (settylab/annzarro#40). Before that,
 * after switching to a healthy colour column the panel still announced the
 * OLD column's failure, and a refocus onto an entity the colour matrix does
 * not cover left the plot grey with no reason given.
 *
 * @param {Object} data  The panel's data object; reads `x`/`y`/`z`.coverage
 *   and `colorCoverage`.
 * @param {Object} settings  Reads `z` (present or not) and `color.type`.
 * @param {string} unit  'cells' | 'genes'.
 * @returns {Coverage}
 */
export function panelLoadCoverage(data, settings, unit) {
  const axisCoverages = ['x', 'y', 'z'].map(axis => {
    if (axis === 'z' && !settings.z) return null;
    const series = data[axis];
    if (!series) return null;
    return series.coverage || Coverage.unreported(unit);
  }).filter(Boolean);
  if (settings.color && settings.color.type && settings.color.type !== 'none') {
    // Colour DESCRIBES the points; it does not decide which of them Plotly
    // draws. A short or failed colour array drops no points, so its `shown`
    // must not enter the panel's minimum. See ROLE in utils/coverage.js.
    axisCoverages.push((data.colorCoverage || Coverage.unreported(unit)).asDescribing());
  }
  return Coverage.merge(axisCoverages, unit);
}

/**
 * The relayout that puts the 2D axes where they belong for these settings and points: a zoom or pan the user chose
 * comes first (the axes stay where the user put them; returning autorange here reset that view on every recolour);
 * otherwise the axes are fitted (autorange, reversed when flipped) between the bounds of ALL the points (fitKeys), so
 * the range does not depend on the marker size, on what Hide NaN / Hide Outliers or a table filter removed, or on
 * what a legend click hides.
 * @param {Object} data - plot data (x.values, y.values)
 * @param {Object} settings
 * @param {{x: number, y: number}} [lengths] - the axis lengths in px the bounds are for; [extents] the ones they are over (the graph's own, once drawn)
 * @returns {Object|null} relayout keys, or null for 3D plots
 */
export function stableAxisRanges(data, settings, lengths, extents = fitExtents(data)) {
  if (settings.z) return null;
  const kept = keptViewRanges(settings);
  if (kept) return kept;
  return { 'xaxis.autorange': autorangeValue(settings, 'x'), 'yaxis.autorange': autorangeValue(settings, 'y'), ...fitKeys(extents, lengths) };
}

/**
 * Hover labels: the configured hoverInfo columns, numbers to 4 significant
 * digits.
 *
 * `hoverInfo` ([{type, key, column?}], saved in configs and links) was never
 * read: every trace had a hard-coded name / x / y / c template, and c came
 * out raw (3.347795285435495e-8). Now each data trace gets one template
 * (x, y, z and colour as %{..:.4~g}, the category for categorical traces)
 * plus a per-point `hovertext` with the hoverInfo columns. Points are matched
 * to rows by their name (trace.text), so any trace split works.
 */
export async function loadHoverColumns(settings, plotType, plotContainer = null, signal = null) {
  const wanted = (Array.isArray(settings.hoverInfo) ? settings.hoverInfo : [])
    .filter(h => h && h.type && h.key && h.key !== '_index');
  const out = [];
  const datasetPath = DataManager.getCurrentDataset();
  const structure = wanted.length ? await DataManager.getDatasetStructure(datasetPath).catch(() => null) : null;
  const shown = plotType === 'genes' ? DataManager.getGenes() : DataManager.getCells();
  const points = shown && typeof shown.length === 'number' ? shown.length : 0;
  for (const h of wanted) {
    // a categorical column's labels: only if they fit the browser
    const count = (h.type === 'obs' || h.type === 'var') && !h.column ? categoryCount(structure, h.type, h.key) : null;
    if (count !== null && !(await hoverLabelsFit(datasetPath, h.type, h.key, count, points, plotContainer, signal))) continue;
    try {
      const provider = getSource(h.type);
      if (provider) {
        // a provider's series beside the columns (a signature's score, a grouping), in a plot whose picker lists it;
        // read only when ready (the plot draws again when it is)
        if (!hoverSources(plotType === 'genes' ? 'gene-plot' : 'cell-plot').includes(provider)) continue;
        const series = plotSeries(await provider.load(h, { host: plotContainer, role: `hover:${h.key}:${h.column || ''}:${h.layer || ''}`,
          axis: null, expected: points, unit: plotType === 'genes' ? 'genes' : 'cells', signal }));
        out.push({ label: provider.hover.label(h), values: series.values });
        continue;
      }
      const loaded = await loadAxisData({ type: h.type, key: h.key, column: h.column || '' }, plotType, null, { signal });
      if (loaded && Array.isArray(loaded.values)) {
        out.push({ label: h.column ? `${h.key}.${h.column}` : h.key, values: loaded.values });
      }
    } catch (err) {
      if (isAbort(err)) throw err;
      if (err && err.name === 'SourceUnavailable') continue;     // the plot draws again when the score is ready
      console.warn(`Hover column ${h.type}.${h.key} not loaded:`, err && err.message);
    }
  }
  return out;
}

export function formatHoverValue(v) {
  if (v === null || v === undefined) return 'NA';
  if (typeof v === 'number') {
    if (!Number.isFinite(v)) return 'NA';
    return Number.isInteger(v) ? String(v) : String(Number(v.toPrecision(4)));
  }
  return String(v);
}

export function hoverTemplateFor(trace, settings, data) {
  let t = '%{text}<br>x: %{x:.4~g}<br>y: %{y:.4~g}';
  if (settings.z) t += '<br>z: %{z:.4~g}';
  if (trace.marker && Array.isArray(trace.marker.color) && trace.marker.colorscale !== undefined) {
    t += data.colorLog ? '<br>log10 c: %{marker.color:.4~g}' : '<br>c: %{marker.color:.4~g}';
  } else if (Array.isArray(trace._azLabels)) {
    // a colour group's trace (many categories): each point's category is in hovertext
    return t + '%{hovertext}<extra></extra>';
  } else if (data.colorType === 'categorical' && trace.name && trace.name !== 'Not in table') {
    t += `<br>${trace.name}`;
  }
  if (data.hoverExtra && data.hoverExtra.length) t += '%{hovertext}';
  return t + '<extra></extra>';
}

function sameHovertext(a, b) {
  if (a === null) return b === undefined || b === null;
  if (!Array.isArray(b) || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

export async function applyHoverInfo(plotContainer, data, settings) {
  if (!plotContainer || !Array.isArray(plotContainer.data) || typeof Plotly === 'undefined') return;
  const names = data[data.entities] || [];
  const extra = data.hoverExtra || [];
  const rowOf = extra.length ? new Map(names.map((n, i) => [n, i])) : null;
  const templates = [], hovertexts = [], hoverinfos = [], indices = [];
  plotContainer.data.forEach((trace, i) => {
    if (!trace || !Array.isArray(trace.text) || (typeof trace.name === 'string' && trace.name.includes('Focused'))) return;
    // "No hover" (settings.hoverOff): no label, the click still focuses. A
    // hovertemplate overrides hoverinfo, so it is emptied too.
    const off = hoverIsOff(settings.hoverOff);
    const template = off ? '' : hoverTemplateFor(trace, settings, data);
    const hoverinfo = off ? 'none' : 'all';
    const labels = Array.isArray(trace._azLabels) ? trace._azLabels : null;
    // a point is found by the id the data holds (a name, or a token when the
    // names are fetched when needed), which customdata keeps in step with it
    const ids = Array.isArray(trace.customdata) ? trace.customdata : trace.text;
    const hovertext = rowOf || labels ? ids.map((name, j) => {
      const r = rowOf ? rowOf.get(name) : undefined;
      const own = labels ? `<br>${plotlyText(labels[j])}` : '';
      return own + (r === undefined ? '' : extra.map(e => `<br>${plotlyText(e.label)}: ${plotlyText(formatHoverValue(e.values[r]))}`).join(''));
    }) : null;
    // A restyle recomputes the whole figure (1.3 s at 1M points with a
    // colour each): only traces whose hover changes are restyled.
    if (template === (trace.hovertemplate || '') && hoverinfo === (trace.hoverinfo || 'all')
        && sameHovertext(hovertext, trace.hovertext)) return;
    indices.push(i);
    templates.push(template);
    hovertexts.push(hovertext);
    hoverinfos.push(hoverinfo);
  });
  if (!indices.length) return;
  const update = { hovertemplate: templates, hoverinfo: hoverinfos };
  if (hovertexts.some(h => h !== null)) update.hovertext = hovertexts.map((h, k) => h || plotContainer.data[indices[k]].hovertext || null);
  try {
    await Plotly.restyle(plotContainer, update, indices);
  } catch (err) {
    console.warn('Hover labels not updated:', err && err.message);
  }
}

/**
 * Draw the strongest colour values on top.
 *
 * scattergl draws points in array order, so in a dense core a few large
 * values were buried under hundreds of small ones. For continuously
 * coloured traces the point arrays are reordered weakest first (missing
 * values first, so they sit at the bottom): the top end of the colour bar
 * last, i.e. by |colour| on a centred or diverging map and by position on
 * the bar on any other (utils/color-scales.js strongOnTopKey). On by default;
 * settings.sortByColor = false keeps data order.
 *
 * Incremental updates write arrays in DATA order, so updatePlotElements
 * calls unsortTraces first and sortTracesByColor last; the permutation lives
 * on the trace (_azOrder) only in between.
 */
const SORTED_ATTRS = ['x', 'y', 'z', 'text', 'customdata', 'hovertext', 'marker.color'];

function _get(trace, attr) {
  return attr === 'marker.color' ? (trace.marker && trace.marker.color) : trace[attr];
}

/**
 * The per-point arrays of a trace that do not have the trace's length (its customdata's, else its x's): [{ attr, length }].
 * The arrays pair by POSITION, so any difference puts values on the wrong points. Empty when the trace is whole.
 */
export function misalignedArrays(trace) {
  const list = (a) => Array.isArray(a) || (ArrayBuffer.isView(a) && !(a instanceof DataView));
  if (!trace || trace.mode !== 'markers' || !list(trace.customdata)) return [];
  const n = trace.customdata.length;
  const bad = [];
  for (const attr of SORTED_ATTRS) {
    const arr = _get(trace, attr);
    if (list(arr) && arr.length !== n) bad.push({ attr, length: arr.length, expected: n });
  }
  return bad;
}

/** What a figure's point traces say is out of step, one line per trace; '' when every trace is whole. */
export function misalignedReport(gd) {
  const lines = [];
  for (const [i, t] of (gd && gd.data ? gd.data : []).entries()) {
    const bad = misalignedArrays(t);
    if (bad.length) lines.push(`trace ${i} ${t.name}: ${bad.map(b => `${b.attr} ${b.length} of ${b.expected}`).join(', ')}`);
  }
  return lines.join('; ');
}

function _permuted(trace, order) {
  const n = order.length;
  const update = {};
  const bad = misalignedArrays(trace);
  if (bad.length) throw new Error(`Cell Plot arrays out of step: ${bad.map(b => `${b.attr} ${b.length} of ${b.expected}`).join(', ')}`);
  for (const attr of SORTED_ATTRS) {
    const arr = _get(trace, attr);
    // x and y of a table-filtered trace are typed (takeAt): permute them too, keeping their kind, or the colour would move alone
    if (ArrayBuffer.isView(arr) && !(arr instanceof DataView) && arr.length === n) { update[attr] = [takeAt(arr, order)]; continue; }
    if (!Array.isArray(arr) || arr.length !== n) continue;
    const out = [];
    for (let k = 0; k < n; k++) out.push(arr[order[k]]);
    update[attr] = [out];
  }
  return update;
}

/**
 * Point indexes by key ascending (|colour| by default; Strong on top passes
 * colorSortKey's), missing values and non-finite keys first, ties in index
 * order. A comparison sort took 120-310 ms at 1M points; this is a stable
 * radix sort of the keys as float64 bits (for keys >= 0 the bit patterns
 * sort as the numbers do), 16 bits per pass, a pass skipped when all points
 * share its digit (the low bits of float32 data are zero). A key below 0
 * falls back to a comparison sort.
 */
export function colorSortOrder(colors, key = (v) => (typeof v === 'number' && Number.isFinite(v) ? Math.abs(v) : -Infinity)) {
  const n = colors.length;
  const keys = new Float64Array(n);
  const words = new Uint32Array(keys.buffer);   // little endian: low word at 2i
  const has = new Uint8Array(n);
  let src = new Uint32Array(n);
  let missing = 0;
  for (let i = 0; i < n; i++) {
    const k = key(colors[i]);
    if (Number.isFinite(k)) {
      if (k < 0) return _comparisonSortOrder(colors, key);
      keys[i] = k + 0;      // -0 sorts as 0
      has[i] = 1;
    } else src[missing++] = i;
  }
  const order = new Array(n).fill(0);
  for (let k = 0; k < missing; k++) order[k] = src[k];
  let m = 0;
  for (let i = 0, k = missing; i < n; i++) {
    if (has[i]) src[k + m++] = i;
  }
  src = src.subarray(missing);
  let dst = new Uint32Array(m);
  const count = new Uint32Array(65537);
  for (let pass = 0; pass < 4; pass++) {
    const word = pass >> 1, shift = (pass & 1) * 16;
    count.fill(0);
    for (let k = 0; k < m; k++) count[((words[2 * src[k] + word] >>> shift) & 0xffff) + 1]++;
    if (count.some(c => c === m)) continue;
    for (let d = 0; d < 65536; d++) count[d + 1] += count[d];
    for (let k = 0; k < m; k++) {
      const i = src[k];
      dst[count[(words[2 * i + word] >>> shift) & 0xffff]++] = i;
    }
    const t = src; src = dst; dst = t;
  }
  for (let k = 0; k < m; k++) order[missing + k] = src[k];
  return order;
}

function _comparisonSortOrder(colors, key) {
  const keys = colors.map(key);
  return colors.map((_, i) => i).sort((a, b) => keys[a] - keys[b] || a - b);
}

/**
 * Strong on top's key for these colour values under the panel's settings
 * (utils/color-scales.js strongOnTopKey): the drawn range is the set
 * Min/Max, else the values' own.
 */
export function colorSortKey(colors, settings, trace = null) {
  let min = settings.colorMin, max = settings.colorMax;
  if (min == null || max == null) {
    let lo = Infinity, hi = -Infinity;
    for (const v of colors) if (typeof v === 'number' && Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
    if (min == null) min = lo;
    if (max == null) max = hi;
  }
  // the map as the trace draws it, else as the settings name it
  const m = (trace && trace.marker) || {};
  const scale = typeof m.colorscale === 'string' ? m.colorscale : settings.colorScale;
  return strongOnTopKey({ scale, centred: !!settings.centeringActive, min, max });
}

/**
 * Whether strong-on-top reorders points: on (the default) in a 2D plot. In
 * 3D depth decides which points are in front, so the sort means nothing
 * there and is skipped; settings.sortByColor is kept for 2D.
 */
export function colorSortApplies(settings) {
  return !!settings && settings.sortByColor !== false && !settings.z;
}

export async function sortTracesByColor(gd, settings) {
  if (!gd || !Array.isArray(gd.data) || !colorSortApplies(settings) || typeof Plotly === 'undefined') return;
  for (let i = 0; i < gd.data.length; i++) {
    const t = gd.data[i];
    if (t && t.type === 'scatter3d') continue;
    const colors = t && t.marker && t.marker.color;
    if (!Array.isArray(colors) || t.marker.colorscale === undefined || t._azOrder) continue;
    const order = colorSortOrder(colors, colorSortKey(colors, settings, t));
    if (order.every((v, k) => v === k)) continue;
    try {
      await Plotly.restyle(gd, _permuted(t, order), [i]);
      gd.data[i]._azOrder = order;
    } catch (err) {
      if (/arrays out of step/.test(err && err.message)) console.error(err.message, `(${gd.id || 'plot'}, colour sort skipped)`);
      else console.warn('Colour sort skipped:', err && err.message);
    }
  }
}

export async function unsortTraces(gd) {
  if (!gd || !Array.isArray(gd.data) || typeof Plotly === 'undefined') return;
  for (let i = 0; i < gd.data.length; i++) {
    const t = gd.data[i];
    if (!t || !t._azOrder) continue;
    const order = t._azOrder;
    const inverse = new Array(order.length);
    order.forEach((orig, pos) => { inverse[orig] = pos; });
    delete t._azOrder;
    try {
      await Plotly.restyle(gd, _permuted(t, inverse), [i]);
    } catch (err) {
      if (/arrays out of step/.test(err && err.message)) console.error(err.message, `(${gd.id || 'plot'}, colour unsort skipped)`);
      else console.warn('Colour unsort skipped:', err && err.message);
    }
  }
}

/**
 * Log colour scale (settings.color.log, floor settings.color.logFloor): the
 * colour values are replaced by log10(max(v, floor)), the raw ones kept in
 * data.colorRaw, and the colour bar is labelled in original units.
 */
export function applyLogColor(data, settings) {
  data.colorLog = null;
  // a typed array too: a gene score's values (float32) came back linear under Log when recoloured into a plot
  if (!settings.color || !settings.color.log || data.colorType !== 'numerical'
      || !(Array.isArray(data.color) || ArrayBuffer.isView(data.color))) return;
  data.colorRaw = data.color;
  const { values, floor } = logColorValues(data.color, settings.color.logFloor ?? null);
  data.color = values;
  data.colorLog = { floor };
}

export async function applyLogColorbar(gd, data, settings) {
  if (!gd || !Array.isArray(gd.data) || typeof Plotly === 'undefined') return;
  // a typed array too (a gene score's float32 values): the log ticks were left off a score recoloured into the plot
  const idx = gd.data.findIndex(t => t && t.marker && (Array.isArray(t.marker.color) || ArrayBuffer.isView(t.marker.color))
    && t.marker.colorscale !== undefined);
  if (idx < 0) return;
  const update = {};
  if (data.colorLog) {
    // over the drawn range: the set Min/Max, else the data's
    let lo = settings.colorMin, hi = settings.colorMax;
    if (lo == null || hi == null) {
      const finite = data.color.filter(v => Number.isFinite(v));
      if (lo == null) lo = finite.length ? arrayMin(finite) : NaN;
      if (hi == null) hi = finite.length ? arrayMax(finite) : NaN;
    }
    const ticks = logColorbarTicks(lo, hi);
    update['marker.colorbar.tickvals'] = [ticks ? ticks.tickvals : null];
    update['marker.colorbar.ticktext'] = [ticks ? ticks.ticktext : null];
  } else {
    update['marker.colorbar.tickvals'] = [null];
    update['marker.colorbar.ticktext'] = [null];
  }
  try {
    await Plotly.restyle(gd, update, [idx]);
  } catch (err) {
    console.warn('Log colour bar not updated:', err && err.message);
  }
}

/**
 * Whether an axis value is a point Plotly can place: a number, or a category
 * label (string, boolean). Missing is null, undefined, NaN or ''. A label is
 * not a number, so `isNaN('ENSG0001')` is true and counted the whole axis of
 * a text column as "no value" while the plot drew every point.
 */
export function hasAxisValue(v) {
  if (v == null || v === '') return false;
  return typeof v === 'number' ? !Number.isNaN(v) : true;
}

/** Whether a mask drops any point (null: none). */
export function maskDrops(indexMask) {
  if (!indexMask) return false;
  for (let i = 0; i < indexMask.length; i++) if (!indexMask[i]) return true;
  return false;
}

/**
 * The identity of the mask a trace's arrays were written under: the number of points kept and a hash of which. 'all' when it drops
 * none (the trace holds every point). A write of ONE per-point array is allowed only when the current mask has the trace's identity.
 */
export function maskSignature(indexMask) {
  if (!maskDrops(indexMask)) return 'all';
  let h = 2166136261, kept = 0;
  for (let i = 0; i < indexMask.length; i++) {
    if (indexMask[i]) { kept++; h = Math.imul(h ^ (i + 1), 16777619); }
  }
  return `${kept}:${(h >>> 0).toString(16)}`;
}

export function createFilterMask(data, settings) {
  // Initialize filter statistics
  const filterStats = {
    xNaN: 0,
    yNaN: 0,
    zNaN: 0,
    colorNaN: 0,
    colorOutliers: 0,
    offHidden: 0,
    tableFiltered: 0,
    total: data.x?.values?.length || 0,
    filtered: 0,
    hideNaNActive: settings.hideNaN === true,
    hideOutliersActive: settings.hideOutliers === true,
    tableFilterActive: settings.tableFilter && settings.tableFilter !== 'none',
    // Cells of the dataset that were never loaded: outside the cell subset
    notInSubset: data.entities === 'cells' ? DataManager.getCellsNotInSubset() : 0
  };

  const totalPts = data.x.values.length;
  if (totalPts === 0) return { indexMask: null, filterStats };

  // 1. Build per-axis masks & NaN-counts (loops: at 1M points the
  // map/filter/every closures were 50 ms of a recolour)
  const validMask = (values) => {
    const mask = new Array(values.length);
    let bad = 0;
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      const ok = hasAxisValue(v);
      mask[i] = ok;
      if (!ok) bad++;
    }
    return { mask, bad };
  };
  const xValid = validMask(data.x.values);
  const xMask = xValid.mask;
  filterStats.xNaN = xValid.bad;

  const yValid = validMask(data.y.values);
  const yMask = yValid.mask;
  filterStats.yNaN = yValid.bad;

  let zMask = null;
  if (settings.z && data.z?.values) {
    const zValid = validMask(data.z.values);
    zMask = zValid.mask;
    filterStats.zNaN = zValid.bad;
  }

  // Table filtering uses pre-populated tableEntities and tableFilterMask
  const hasTableFilter = settings.tableFilter && settings.tableFilter !== 'none';
  const tableEntities = data.tableEntities;
  // A filter that is not applied yet draws no points, whatever "Remove" says (updateTableEntities)
  const removesOthers = !!settings.removeNonTableEntries || !!data.tableFilterUnresolved;
  
  // Calculate table filtering statistics
  if (hasTableFilter && tableEntities) {
    if (removesOthers) {
      const entityType = data.entities; // 'cells' or 'genes'
      // Calculate how many entities are not in the table when we want to remove them
      const nonTableCount = data[entityType].filter(entity => !tableEntities.has(entity)).length;
      filterStats.tableFiltered = nonTableCount;
    } else {
      // Don't count as filtered since they're just grayed out, not removed
      filterStats.tableFiltered = 0;
    }
  } else {
    filterStats.tableFiltered = 0;
  }
  
  // tableFilterMask is now created and managed in updateTableEntities function
  const tableFilterMask = data.tableFilterMask;

  // 4. Build color masks & stats (for numerical coloring)
  let colorValidMask = null;
  let colorRangeMask = null;

  if (data.colorType === 'numerical' && isList(data.color)) {
    // If table filtering is active, we only apply outlier filtering to table entities
    const applyToAll = !hasTableFilter || !tableEntities;
    
    // a) "valid number" mask - count NaNs for statistics
    if (settings.hideNaN) {
      if (applyToAll) {
        // Apply to all data points
        colorValidMask = Array.from(data.color, v => v != null && !isNaN(v));
      } else {
        // Apply only to table entities
        colorValidMask = Array(totalPts).fill(true);
        
        // Mark NaN values within table entities as false
        data[data.entities].forEach((entity, i) => {
          if (tableEntities.has(entity)) {
            if (data.color[i] == null || isNaN(data.color[i])) {
              colorValidMask[i] = false;
            }
          }
        });
      }
      
      // Count what the mask REMOVES, not every NaN in the array. With a table
      // filter the mask only applies to table entities, and counting the
      // whole array printed "2 filtered out" under "5 of 6 shown"
      // (settylab/annzarro#37).
      filterStats.colorNaN = colorValidMask.filter(keep => !keep).length;
    }

    // b) "in-range" mask for outliers
    if (settings.hideOutliers) {
      const numericVals = Array.from(data.color).filter(v => !isNaN(v));
      const cmin = settings.colorMin ?? arrayMin(numericVals);
      const cmax = settings.colorMax ?? arrayMax(numericVals);

      if (applyToAll) {
        // Apply to all data points
        colorRangeMask = Array.from(data.color, v =>
          v == null        // always keep null
          || isNaN(v)      // always keep NaN
          || (v >= cmin && v <= cmax)
        );
      } else {
        // Apply only to table entities
        colorRangeMask = Array(totalPts).fill(true);
        
        // Mark outliers within table entities as false
        data[data.entities].forEach((entity, i) => {
          if (tableEntities.has(entity)) {
            const v = data.color[i];
            if (v != null && !isNaN(v) && (v < cmin || v > cmax)) {
              colorRangeMask[i] = false;
            }
          }
        });
      }
      
      // Count what the mask removes; see colorNaN above.
      filterStats.colorOutliers = colorRangeMask.filter(keep => !keep).length;
    }
  }

  // Categorical colour: Hide NaN hides points with no category. It used to
  // act on numerical colours only, so on a categorical colour it did nothing.
  // Without Hide NaN those points are drawn under NA (processCategories).
  if (data.colorType === 'categorical' && isList(data.color) && settings.hideNaN) {
    const applyToAll = !hasTableFilter || !tableEntities;
    colorValidMask = Array.from(data.color, (v, i) =>
      !isMissingCategory(v) || (!applyToAll && !tableEntities.has(data[data.entities][i])));
    // What the mask removes, as for numerical colours (settylab/annzarro#37).
    filterStats.colorNaN = colorValidMask.filter(keep => !keep).length;
  }

  // The cells of a group that is turned off in a grouping this plot uses as its colour or an axis are not drawn
  // (utils/group-shown-codes.js hiddenCells): a mask of its own, counted apart from Hide NaN's
  const hides = [data.colorHide, data.x && data.x.hide, data.y && data.y.hide, settings.z && data.z && data.z.hide].filter((h) => h && h.length === totalPts);
  let offMask = null;
  if (hides.length) {
    offMask = new Array(totalPts);
    for (let i = 0; i < totalPts; i++) { let keep = true; for (let h = 0; h < hides.length && keep; h++) keep = !hides[h][i]; offMask[i] = keep; }
    filterStats.offHidden = offMask.filter((k) => !k).length;
    filterStats.offInfo = (data.colorHideInfo && data.colorHide ? data.colorHideInfo : null)
      || [data.x, data.y, data.z].map((a) => a && a.hide && a.hideInfo).find(Boolean) || null;
  }

  // 5. Gather only the masks we need for explicit filtering
  const masks = [xMask, yMask];
  if (offMask) masks.push(offMask);
  if (zMask) masks.push(zMask);
  
  // Only apply these filters if the corresponding settings are enabled
  if (colorValidMask && settings.hideNaN) masks.push(colorValidMask);
  if (colorRangeMask && settings.hideOutliers) masks.push(colorRangeMask);
  if (tableFilterMask && removesOthers) masks.push(tableFilterMask);

  // 6. Build the final indexMask
  // (a point passes when every mask has it)
  const indexMask = new Array(totalPts);
  let kept = 0;
  let shown = 0;   // kept, and not greyed out by a table link: what the automatic point style counts
  for (let i = 0; i < totalPts; i++) {
    let keep = true;
    for (let m = 0; m < masks.length && keep; m++) keep = !!masks[m][i];
    indexMask[i] = keep;
    if (keep) {
      kept++;
      if (!tableFilterMask || tableFilterMask[i]) shown++;
    }
  }
  filterStats.shown = shown;

  // 7. Compute filtered count
  filterStats.filtered = totalPts - kept;

  // 8. Each hidden point once, under the first reason that applies, so the
  // reasons the panel names add up to `filtered` (classifyFilterStats)
  const only = { coords: 0, table: 0, nan: 0, outliers: 0, off: 0 };
  const table = tableFilterMask && removesOthers ? tableFilterMask : null;
  const nan = colorValidMask && settings.hideNaN ? colorValidMask : null;
  const outliers = colorRangeMask && settings.hideOutliers ? colorRangeMask : null;
  for (let i = 0; i < totalPts; i++) {
    if (indexMask[i]) continue;
    if (!xMask[i] || !yMask[i] || (zMask && !zMask[i])) only.coords++;
    else if (table && !table[i]) only.table++;
    else if (nan && !nan[i]) only.nan++;
    else if (outliers && !outliers[i]) only.outliers++;
    else if (offMask && !offMask[i]) only.off++;
  }
  filterStats.exclusive = only;

  return { indexMask, filterStats };
}

/**
 * Updates the table entities Set in the data object based on the current table selection
 * Also creates tableFilterMask for filtering operations
 * 
 * A CLOSED table's filter is applied by name (utils/closed-table.js): its
 * row indexes belong to the cells it was closed on. Cells it never had are
 * not shown, and the plot's status line says the filter is out of date.
 *
 * @param {Object} data - Data object to update with tableEntities
 * @param {Object} settings - Plot settings containing tableFilter
 * @param {HTMLElement} [plotContainer] - where to say a closed table's filter is out of date
 * @returns {Promise<boolean>} - Promise resolving to true if tableEntities changed, false otherwise
 */
export async function updateTableEntities(data, settings, plotContainer = null) {
  // Check if table filtering is active
  const hasTableFilter = settings.tableFilter && settings.tableFilter !== 'none';
  const wasUnresolved = !!data.tableFilterUnresolved;
  // the plot that asks for the table's filter (utils/table-resolver.js keeps who wants what)
  const dependant = (settings.id || (plotContainer && plotContainer.id || '').replace(/^plot-container-/, '')) || null;
  const stale = (s, resolver = null) => {
    data.tableFilterStale = s;
    if (plotContainer) {
      // a closed table whose filter is for other cells is being built again (or cannot be: it says so)
      const extra = resolver && resolver.state !== 'ready' && resolver.state !== 'idle' && resolver.state !== 'missing'
        ? describeUnresolved(resolver, s ? s.name : '') : null;
      const actions = [['reopen-table', 'Reopen table'], ['table-filter-off', 'Stop filtering']];
      if (extra) for (const a of extra.actions) if (a[0] === 'build-filter' || a[0] === 'retry-filter') actions.unshift(a);
      const text = s ? (extra && resolver.state !== 'building' && resolver.state !== 'waiting' ? `${s.text}. ${extra.text}` : s.text) : '';
      setStatusTag(plotContainer, 'table-stale', s ? { text: 'Table filter out of date', severity: 'warning', title: text,
        pop: { text, actions } } : null);
    }
  };
  
  // A filter by a closed table whose rows are not known (restored from a link or a panel set: only its
  // configuration came back) is NOT applied yet. It draws no points, and says so with a notice over the
  // plot and a tag in its strip, never the grey of a filter that nothing passes. Not in large-plot mode,
  // which applies no table filter at all.
  const largeMode = () => !!data.large || (data.entities === 'cells' && (DataManager.getCells() || []).length > largePlotPoints());
  const titleOf = (id) => {
    const p = window.PanelManager && window.PanelManager.getPanel(id);
    return (p && p.getTitle && p.getTitle()) || id;
  };
  const unresolved = (u) => {
    data.tableFilterUnresolved = u && !largeMode() ? u : null;
    const shown = data.tableFilterUnresolved;
    if (!plotContainer) return;
    // what the resolver says of the filter: waiting, building, Build filter, refused, failed, a cycle
    const said = shown ? describeUnresolved(shown.status || { state: 'idle' }, shown.name, titleOf) : null;
    setStatusTag(plotContainer, 'table-unresolved', said
      ? { text: said.tag, severity: 'warning', title: said.text, pop: { text: said.text, actions: said.actions } } : null);
    setFilterNotice(plotContainer, said
      ? { state: 'unresolved', headline: said.headline, text: said.text, actions: said.actions } : null);
  };

  // If no table filter is active, remove any existing tableEntities and tableFilterMask
  if (!hasTableFilter) {
    stale(null);
    noCellPasses(plotContainer, data, settings, null);
    unresolved(null);
    TableResolver.reassess();        // a build only this plot wanted ends
    // Always treat switching to "none" as a change that needs visual update
    if (data.tableEntities || data.tableFilterMask) {
      delete data.tableEntities;
      delete data.tableFilterMask;
      return true; // Indicate that we changed the data
    } else {
      return true; // Still indicate a change to force visual update
    }
  }
  
  // Save current state for comparison
  const currentTableEntities = data.tableEntities;
  
  // Try to get the table panel from PanelManager
  const tablePanel = window.PanelManager && window.PanelManager.getPanel(settings.tableFilter);
  if (!tablePanel) {
    console.warn(`Table panel ${settings.tableFilter} not found`);
    unresolved(null);
    return false;
  }
  
  // Get the table settings which contains currentEntries property
  const tableConfig = tablePanel.getConfig && tablePanel.getConfig();
  if (!tableConfig || !Array.isArray(tableConfig.currentEntries)) {
    console.warn("Table has no current entries configuration");
    return false;
  }
  
  // Create a new Set of table entities
  let newTableEntities = new Set();
  const entityType = data.entities; // 'cells' or 'genes'
  const entities = entityType === 'cells' ? DataManager.getCells() : DataManager.getGenes();
  // An OPEN table that has not published its rows yet (being opened, or it could not be) is read as a
  // closed one: its closed selection, if it has one, serves until it publishes; else the plot waits
  const gated = TableResolver.gate(settings.tableFilter);
  // a gene signature has no rows to freeze: its genes are its recipe, so closed it filters as open.
  // It is never queued in the table resolver (the host only knows Cell and Gene Tables).
  const closed = !tablePanel.selectionIsLive && (!!(window.PanelManager && window.PanelManager.getActivePanels
    && !window.PanelManager.getActivePanels().includes(tablePanel)) || !!gated);
  let outOfDate = false;      // a closed table's filter that does not know these cells: unresolved, not "no cell"

  if (closed) {
    // by name, on the cells shown now. A plot holding tokens (names fetched
    // when needed) loads the names once for this: the closed filter is kept
    // as names
    const tokens = entityType === 'cells' && entities instanceof RemoteNames
      && RemoteNames.isToken((data[entityType] || [])[0]);
    let passing, unknown;
    // a table that holds its rows for a score has no rows to apply, whatever it kept when it was closed
    const noRows = !tableConfig.closedSelection || !!(gated && gated.reason === 'score');
    const tableName = (tablePanel.getTitle && tablePanel.getTitle()) || settings.tableFilter;
    // Rows to apply: none (restored from a link, a panel set or a step, or never loaded). Ask the
    // resolver, which builds them in the background when it may; a plot in large-plot mode applies
    // no table filter and asks for nothing.
    const asks = !largeMode() && !gated;
    const resolved = noRows ? (gated || (asks ? TableResolver.need(settings.tableFilter, dependant) : { state: 'idle' })) : null;
    unresolved(noRows ? { table: settings.tableFilter, name: tableName, status: resolved } : null);
    if (noRows) {
      passing = new Set();
      unknown = 0;
    } else if (tokens) {
      const selection = tableConfig.closedSelection || null;
      const names = selection ? await entities.all() : [];
      const found = selectionOnCells(selection, names);
      unknown = selection ? found.unknown : (data[entityType] || []).length;
      passing = new Set();
      names.forEach((name, i) => { if (found.passing.has(name)) passing.add(entities.tokenAt(i)); });
    } else {
      ({ passing, unknown } = selectionOnCells(tableConfig.closedSelection || null, data[entityType] || []));
    }
    newTableEntities = passing;
    const name = tableName;
    outOfDate = unknown > 0;
    // other cells than the table's rows were for: build the filter again for these (the old tag stays
    // until it is, or says why it cannot be)
    const rebuilt = unknown > 0 && !largeMode() && !gated ? TableResolver.need(settings.tableFilter, dependant) : null;
    stale(unknown > 0 ? { table: settings.tableFilter, name, unknown, text: staleText(name, unknown, entityType) } : null, rebuilt);
  } else {
    stale(null);
    unresolved(null);
    // Get entity names based on indices in the table; a plot holding tokens
    // (names fetched when needed) is filtered by the rows' tokens
    const byToken = entityType === 'cells' && RemoteNames.isToken((data[entityType] || [])[0]) &&
      entities instanceof RemoteNames;
    tableConfig.currentEntries.forEach(index => {
      if (entities && index < entities.length) {
        const entityName = byToken ? entities.tokenAt(index) : entities[index];
        if (entityName) {
          newTableEntities.add(entityName);
        }
      }
    });
  }
  
  // A filter that resolves to no cells is its own state (not "Filter not applied yet"). A filter
  // that is not applied yet (a closed table with no rows) or out of date has not resolved to
  // anything: that state takes precedence.
  noCellPasses(plotContainer, data, settings,
    newTableEntities.size === 0 && !outOfDate && !data.tableFilterUnresolved ? ((tablePanel.getTitle && tablePanel.getTitle()) || settings.tableFilter) : null);

  // Compare with existing tableEntities to see if they've changed
  let changed = false;
  if (!currentTableEntities || tableSetsDiffer(currentTableEntities, newTableEntities)) {
    // Store the new Set in the data object
    data.tableEntities = newTableEntities;
    
    // Also create a tableFilterMask for filtering operations
    const entities = data[entityType];
    if (entities && entities.length > 0) {
      // Create a boolean mask that includes only entities present in the table
      data.tableFilterMask = entities.map(entity => newTableEntities.has(entity));
    } else {
      data.tableFilterMask = null;
    }
    
    changed = true;
  }
  // Filter not applied yet, or applied now: the plot is drawn again even when the cells that pass are the same (none)
  if (wasUnresolved !== !!data.tableFilterUnresolved) changed = true;
  
  return changed;
}

/**
 * What the plot says when the table that filters it passes no cell: the
 * title of the table, or null when some cell passes (or there is no filter).
 * With the excluded cells greyed, every cell is drawn grey and the strip
 * carries a tag; with them removed nothing is drawn (createPlot draws the
 * placeholder). Never "Filter not applied": the filter
 * is resolved and says no cell.
 * @param {HTMLElement|null} plotContainer
 * @param {Object} data
 * @param {Object} settings
 * @param {string|null} title - the table's title when no cell passes, else null
 */
function noCellPasses(plotContainer, data, settings, title) {
  data.tableFilterEmpty = title;
  if (!plotContainer) return;
  const unit = data.entities === 'genes' ? 'genes' : 'cells';
  const text = title === null ? null : emptyFilterText(unit, title);
  plotContainer.__azTableEmpty = text;
  // greyed: every cell is drawn grey (as a hand-made filter that nothing passes always did) and
  // the strip says why; removed: createPlot draws the placeholder instead
  setStatusTag(plotContainer, 'table-empty', text && !settings.removeNonTableEntries
    ? { text: 'No ' + unit + ' pass', severity: 'warning', title: text,
        pop: { text, actions: [['reopen-table', 'Open table'], ['table-filter-off', 'Stop filtering']] } }
    : null);
}

/** "No cells pass 'Table 1'": the state of a filter that no cell passes. */
export function emptyFilterText(unit, title) {
  return `No ${unit} pass '${title}'.`;
}

/**
 * Helper function to compare two Sets
 * @private
 */
function tableSetsDiffer(set1, set2) {
  // Check if sizes differ first (quick check)
  if (set1.size !== set2.size) return true;
  
  // Compare contents
  for (const item of set1) {
    if (!set2.has(item)) return true;
  }
  
  return false;
}

/**
 * Apply a filter mask to data
 * 
 * @param {Object} data - Data object containing all data values
 * @param {Array<boolean>} indexMask - Boolean mask indicating which points to keep
 * @returns {Object} - Filtered data object
 */
export function applyFilterMask(data, indexMask) {
  if (!indexMask) return data;
  
  const entityType = data.entities;
  const entities = data[entityType];

  let kept = 0;
  for (let i = 0; i < indexMask.length; i++) if (indexMask[i]) kept++;
  const keep = new Uint32Array(kept);
  for (let i = 0, k = 0; i < indexMask.length; i++) if (indexMask[i]) keep[k++] = i;
  // plain, as before: names, and the 3D scene's z
  const pick = (values) => {
    const out = new Array(keep.length);
    for (let k = 0; k < keep.length; k++) out[k] = values[keep[k]];
    return out;
  };

  // x and y are cut as typed arrays when they are numbers (Plotly takes them as they are)
  const filteredData = {
    ...data,
    x: { ...data.x, values: takeAt(data.x.values, keep) },
    y: { ...data.y, values: takeAt(data.y.values, keep) }
  };

  if (data.z) {
    filteredData.z = { ...data.z, values: pick(data.z.values) };
  }

  // the colour stays a plain array: several readers of a trace's marker.color test Array.isArray (the colour bar, the hover, the aesthetics menu)
  if (data.color) filteredData.color = pick(data.color);
  filteredData[entityType] = pick(entities);
  
  // Generate proper customdata with entity names
  // This provides direct access to the entity names for click handlers
  filteredData.customdata = pick(entities);
  
  // Keep track of the mask
  filteredData.indexMask = indexMask;

  return filteredData;
}

/**
 * Filter data points based on various criteria
 * 
 * @param {Object} data - Data object containing all data values
 * @param {Object} settings - Plot settings
 * @returns {Object} - Object containing filtered data and filter statistics
 */
export function filterDataPoints(data, settings) {
  // First create the mask and statistics
  const { indexMask, filterStats } = createFilterMask(data, settings);
  
  // Then apply the mask to the data
  const filteredData = applyFilterMask(data, indexMask);
  
  // Add the statistics to the result
  filteredData.filterStats = filterStats;
  
  return { data: filteredData, filterStats };
}

/**
 * The Cell/Gene Plot layout from the panel's settings: axes, grid, zero lines,
 * fonts, margins, colours and interaction, with the settings' defaults filled
 * in. Shared by the regular path (createPlot) and large-plot mode
 * (large-plot.js), so the two look the same.
 * @param {Object} settings  panel settings (defaults are written into it)
 * @param {Object|null} data  the panel's series, for stable axis ranges under
 *   Hide NaN / Hide Outliers; null to skip that
 * @param {HTMLElement} [gd]  the graph it is for: it keeps the extents of the points its axes are fitted to (axis-fit.js)
 * @param {Object} [points]  the series x and y the fit is over, when `data` is null (large-plot mode)
 * @returns {Object} Plotly layout
 */
export function buildPlotLayout(settings, data, gd = null, points = data) {
  const defaults = (window.Config && window.Config.DEFAULTS && window.Config.DEFAULTS.PLOT_AESTHETICS) || {};

  // Apply default aesthetic settings if not already set
  initializeAestheticsSettings(settings);
  
  // Ensure ALL aesthetic settings are set explicitly
  settings.showGrid = settings.showGrid !== undefined ? settings.showGrid : defaults.SHOW_GRID || true;
  settings.showAxisTitles = settings.showAxisTitles !== undefined ? settings.showAxisTitles : defaults.SHOW_AXIS_TITLES || true;
  settings.showAxisLabels = settings.showAxisLabels !== undefined ? settings.showAxisLabels : defaults.SHOW_AXIS_LABELS || true;
  settings.showAxisLines = settings.showAxisLines !== undefined ? settings.showAxisLines : defaults.SHOW_AXIS_LINES || true;
  settings.showZeroLines = settings.showZeroLines !== undefined ? settings.showZeroLines : defaults.SHOW_ZERO_LINES || false;
  settings.showLegend = settings.showLegend !== undefined ? settings.showLegend : defaults.SHOW_LEGEND || true;
  
  // Colours are not filled in: an unset one follows the app theme (utils/plot-theme.js)
  
  // Fonts and sizing
  settings.fontSize = settings.fontSize || defaults.FONT_SIZE || 12;
  settings.fontFamily = settings.fontFamily || defaults.FONT_FAMILY || DEFAULT_FONT;
  
  // Margins with fallbacks
  if (!settings.margins) {
    settings.margins = defaults.MARGINS || { l: 80, r: 80, t: 30, b: 60, pad: 4 };
  }
  
  // Export options
  settings.exportWidth = settings.exportWidth || defaults.EXPORT_WIDTH || 1200;
  settings.exportHeight = settings.exportHeight || defaults.EXPORT_HEIGHT || 800;
  settings.scaleExport = settings.scaleExport !== undefined ? settings.scaleExport : defaults.SCALE_EXPORT ?? true;
  
  // Legend settings
  settings.legendPosition = settings.legendPosition || defaults.LEGEND_POSITION || 'right';
  
  // Interaction settings
  settings.enableZoom = settings.enableZoom !== undefined ? settings.enableZoom : defaults.ENABLE_ZOOM || true;
  settings.enablePan = settings.enablePan !== undefined ? settings.enablePan : defaults.ENABLE_PAN || true;
  settings.showHoverInfo = settings.showHoverInfo !== undefined ? settings.showHoverInfo : defaults.SHOW_HOVER_INFO || true;

  // a zoom saved without its fields: kept only if it shows any of these points
  if (data) adoptUnrecordedViewport(settings, data);
  // Build layout with our pure helper
  const layout = createLayout(settings);
  // A zoom the user chose is kept
  // Without data (large-plot mode builds its layout before it has loaded any) the zoom the user
  // chose still applies: with autorange off, or a flipped axis ('reversed') would be refitted over it
  const pinned = data ? stableAxisRanges(data, settings) : keptViewRanges(settings);
  if (pinned && pinned['xaxis.range']) layout.xaxis = { ...layout.xaxis, range: pinned['xaxis.range'], autorange: false };
  if (pinned && pinned['yaxis.range']) layout.yaxis = { ...layout.yaxis, range: pinned['yaxis.range'], autorange: false };
  // The bounds the fit stays between, with or without a zoom (Reset axes fits to them); not in 3D, whose margin is fixed
  if (points && !settings.z) setFitBounds(layout, points);
  if (gd) noteExtent(gd, points && !settings.z ? fitExtents(points) : null);
  
  // Ensure font and color settings are applied to the layout globally
  layout.font = {
    family: settings.fontFamily,
    size: settings.fontSize,
    color: plotColour(settings, 'textColor')
  };
  layout.modebar = modebarColours(settings);      // Plotly draws its toolbar in a fixed grey otherwise
  
  // Initialize settings with defaults if not set
  settings.axisLineWidth = settings.axisLineWidth || defaults.AXIS_LINE_WIDTH || 1;
  settings.gridLineWidth = settings.gridLineWidth || defaults.GRID_LINE_WIDTH || 1;
  settings.zeroLineWidth = settings.zeroLineWidth || defaults.ZERO_LINE_WIDTH || 1;
  settings.showBackdrop = settings.showBackdrop !== undefined ? settings.showBackdrop : defaults.SHOW_BACKDROP;
  
  // Apply line width settings
  layout.xaxis = layout.xaxis || {};
  layout.yaxis = layout.yaxis || {};
  layout.xaxis.linewidth = settings.axisLineWidth;
  layout.yaxis.linewidth = settings.axisLineWidth;
  layout.xaxis.gridwidth = settings.gridLineWidth;
  layout.yaxis.gridwidth = settings.gridLineWidth;
  layout.xaxis.zerolinewidth = settings.zeroLineWidth;
  layout.yaxis.zerolinewidth = settings.zeroLineWidth;
  
  // Apply text color to all axis title fonts and tick fonts
  if (settings.z) { // 3D plot
    // Make sure all required objects exist
    layout.scene = layout.scene || {};
    layout.scene.xaxis = layout.scene.xaxis || {};
    layout.scene.yaxis = layout.scene.yaxis || {};
    layout.scene.zaxis = layout.scene.zaxis || {};
    
    // Initialize and set title fonts with proper color
    layout.scene.xaxis.title = layout.scene.xaxis.title || { text: '', font: {} };
    layout.scene.yaxis.title = layout.scene.yaxis.title || { text: '', font: {} };
    layout.scene.zaxis.title = layout.scene.zaxis.title || { text: '', font: {} };
    
    if (typeof layout.scene.xaxis.title === 'string') {
      const text = layout.scene.xaxis.title;
      layout.scene.xaxis.title = { text: text, font: {} };
    }
    if (typeof layout.scene.yaxis.title === 'string') {
      const text = layout.scene.yaxis.title;
      layout.scene.yaxis.title = { text: text, font: {} };
    }
    if (typeof layout.scene.zaxis.title === 'string') {
      const text = layout.scene.zaxis.title;
      layout.scene.zaxis.title = { text: text, font: {} };
    }
    
    // Set font properties including color
    layout.scene.xaxis.title.font = layout.scene.xaxis.title.font || {};
    layout.scene.yaxis.title.font = layout.scene.yaxis.title.font || {};
    layout.scene.zaxis.title.font = layout.scene.zaxis.title.font || {};
    
    layout.scene.xaxis.title.font.family = settings.fontFamily;
    layout.scene.yaxis.title.font.family = settings.fontFamily;
    layout.scene.zaxis.title.font.family = settings.fontFamily;
    
    layout.scene.xaxis.title.font.size = settings.fontSize + 2;
    layout.scene.yaxis.title.font.size = settings.fontSize + 2;
    layout.scene.zaxis.title.font.size = settings.fontSize + 2;
    
    layout.scene.xaxis.title.font.color = plotColour(settings, 'textColor');
    layout.scene.yaxis.title.font.color = plotColour(settings, 'textColor');
    layout.scene.zaxis.title.font.color = plotColour(settings, 'textColor');
    
    // Initialize and set tick fonts
    layout.scene.xaxis.tickfont = layout.scene.xaxis.tickfont || {};
    layout.scene.yaxis.tickfont = layout.scene.yaxis.tickfont || {};
    layout.scene.zaxis.tickfont = layout.scene.zaxis.tickfont || {};
    
    layout.scene.xaxis.tickfont.family = settings.fontFamily;
    layout.scene.yaxis.tickfont.family = settings.fontFamily;
    layout.scene.zaxis.tickfont.family = settings.fontFamily;
    
    layout.scene.xaxis.tickfont.size = settings.fontSize;
    layout.scene.yaxis.tickfont.size = settings.fontSize;
    layout.scene.zaxis.tickfont.size = settings.fontSize;
    
    layout.scene.xaxis.tickfont.color = plotColour(settings, 'textColor');
    layout.scene.yaxis.tickfont.color = plotColour(settings, 'textColor');
    layout.scene.zaxis.tickfont.color = plotColour(settings, 'textColor');
    
    // Apply line width settings for 3D
    layout.scene.xaxis.linewidth = settings.axisLineWidth;
    layout.scene.yaxis.linewidth = settings.axisLineWidth;
    layout.scene.zaxis.linewidth = settings.axisLineWidth;
    
    layout.scene.xaxis.gridwidth = settings.gridLineWidth;
    layout.scene.yaxis.gridwidth = settings.gridLineWidth;
    layout.scene.zaxis.gridwidth = settings.gridLineWidth;
    
    layout.scene.xaxis.zerolinewidth = settings.zeroLineWidth;
    layout.scene.yaxis.zerolinewidth = settings.zeroLineWidth;
    layout.scene.zaxis.zerolinewidth = settings.zeroLineWidth;
    
    // Apply zero line visibility and color
    layout.scene.xaxis.zeroline = settings.showZeroLines;
    layout.scene.yaxis.zeroline = settings.showZeroLines;
    layout.scene.zaxis.zeroline = settings.showZeroLines;
    layout.scene.xaxis.zerolinecolor = plotColour(settings, 'zeroLineColor');
    layout.scene.yaxis.zerolinecolor = plotColour(settings, 'zeroLineColor');
    layout.scene.zaxis.zerolinecolor = plotColour(settings, 'zeroLineColor');

    // Grid and axis colours from the first draw (an unset one is the app theme's)
    for (const axis of [layout.scene.xaxis, layout.scene.yaxis, layout.scene.zaxis]) {
      axis.gridcolor = plotColour(settings, 'gridColor');
      axis.linecolor = plotColour(settings, 'axisColor');
      axis.tickcolor = plotColour(settings, 'axisColor');
      axis.color = plotColour(settings, 'axisColor');
    }
    
  } else { // 2D plot
    // Make sure all required objects exist
    layout.xaxis = layout.xaxis || {};
    layout.yaxis = layout.yaxis || {};
    
    // Initialize and set title fonts with proper color
    layout.xaxis.title = layout.xaxis.title || { text: '', font: {} };
    layout.yaxis.title = layout.yaxis.title || { text: '', font: {} };
    
    if (typeof layout.xaxis.title === 'string') {
      const text = layout.xaxis.title;
      layout.xaxis.title = { text: text, font: {} };
    }
    if (typeof layout.yaxis.title === 'string') {
      const text = layout.yaxis.title;
      layout.yaxis.title = { text: text, font: {} };
    }
    
    // Set font properties including color
    layout.xaxis.title.font = layout.xaxis.title.font || {};
    layout.yaxis.title.font = layout.yaxis.title.font || {};
    
    layout.xaxis.title.font.family = settings.fontFamily;
    layout.yaxis.title.font.family = settings.fontFamily;
    
    layout.xaxis.title.font.size = settings.fontSize + 2;
    layout.yaxis.title.font.size = settings.fontSize + 2;
    
    layout.xaxis.title.font.color = plotColour(settings, 'textColor');
    layout.yaxis.title.font.color = plotColour(settings, 'textColor');
    
    // Initialize and set tick fonts
    layout.xaxis.tickfont = layout.xaxis.tickfont || {};
    layout.yaxis.tickfont = layout.yaxis.tickfont || {};
    
    layout.xaxis.tickfont.family = settings.fontFamily;
    layout.yaxis.tickfont.family = settings.fontFamily;
    
    layout.xaxis.tickfont.size = settings.fontSize;
    layout.yaxis.tickfont.size = settings.fontSize;
    
    layout.xaxis.tickfont.color = plotColour(settings, 'textColor');
    layout.yaxis.tickfont.color = plotColour(settings, 'textColor');
    
    // Apply zero line visibility and color
    layout.xaxis.zeroline = settings.showZeroLines;
    layout.yaxis.zeroline = settings.showZeroLines;
    layout.xaxis.zerolinecolor = plotColour(settings, 'zeroLineColor');
    layout.yaxis.zerolinecolor = plotColour(settings, 'zeroLineColor');

    // Grid and axis colours from the first draw (an unset one is the app theme's)
    for (const axis of [layout.xaxis, layout.yaxis]) {
      axis.gridcolor = plotColour(settings, 'gridColor');
      axis.linecolor = plotColour(settings, 'axisColor');
      axis.tickcolor = plotColour(settings, 'axisColor');
      axis.color = plotColour(settings, 'axisColor');
    }
  }

  // Apply aesthetic settings from the settings object
  if (settings) {
    // Apply margin settings if defined
    if (settings.margins) {
      layout.margin = settings.margins;
    }

    // Apply background color settings
    if (plotColour(settings, 'bgColor')) {
      layout.paper_bgcolor = plotColour(settings, 'bgColor');
      layout.plot_bgcolor = plotColour(settings, 'bgColor');
      
      // For 3D plots, also set the scene background and backdrop colors
      if (settings.z) {
        layout.scene = layout.scene || {};
        layout.scene.bgcolor = plotColour(settings, 'bgColor');
        
        // Set backdrop color for each axis
        layout.scene.xaxis = layout.scene.xaxis || {};
        layout.scene.yaxis = layout.scene.yaxis || {};
        layout.scene.zaxis = layout.scene.zaxis || {};
        
        layout.scene.xaxis.showbackground = settings.showBackdrop;
        layout.scene.yaxis.showbackground = settings.showBackdrop;
        layout.scene.zaxis.showbackground = settings.showBackdrop;
        layout.scene.xaxis.backgroundcolor = plotColour(settings, 'backdropColor');
        layout.scene.yaxis.backgroundcolor = plotColour(settings, 'backdropColor');
        layout.scene.zaxis.backgroundcolor = plotColour(settings, 'backdropColor');
      }
    }

    // Apply axis visibility settings
    if (settings.showAxisTitles === false) {
      if (settings.z) {
        if (layout.scene && layout.scene.xaxis && layout.scene.xaxis.title) layout.scene.xaxis.title.text = '';
        if (layout.scene && layout.scene.yaxis && layout.scene.yaxis.title) layout.scene.yaxis.title.text = '';
        if (layout.scene && layout.scene.zaxis && layout.scene.zaxis.title) layout.scene.zaxis.title.text = '';
      } else {
        if (layout.xaxis && layout.xaxis.title) layout.xaxis.title.text = '';
        if (layout.yaxis && layout.yaxis.title) layout.yaxis.title.text = '';
      }
    }
    
    // Apply tick label visibility
    if (settings.showAxisLabels === false) {
      if (settings.z) {
        if (layout.scene && layout.scene.xaxis) layout.scene.xaxis.showticklabels = false;
        if (layout.scene && layout.scene.yaxis) layout.scene.yaxis.showticklabels = false;
        if (layout.scene && layout.scene.zaxis) layout.scene.zaxis.showticklabels = false;
      } else {
        if (layout.xaxis) layout.xaxis.showticklabels = false;
        if (layout.yaxis) layout.yaxis.showticklabels = false;
      }
    }
    
    // Apply axis line visibility
    if (settings.showAxisLines === false) {
      if (settings.z) {
        if (layout.scene && layout.scene.xaxis) layout.scene.xaxis.showline = false;
        if (layout.scene && layout.scene.yaxis) layout.scene.yaxis.showline = false;
        if (layout.scene && layout.scene.zaxis) layout.scene.zaxis.showline = false;
      } else {
        if (layout.xaxis) layout.xaxis.showline = false;
        if (layout.yaxis) layout.yaxis.showline = false;
      }
    }

    // Apply legend settings
    if (settings.showLegend === false) {
      layout.showlegend = false;
    }

    // Apply interaction settings
    if (settings.showHoverInfo === false) {
      layout.hovermode = false;
    }

    if (settings.enableZoom === false) {
      if (settings.z) {
        layout.scene = layout.scene || {};
      } else {
        layout.xaxis = layout.xaxis || {};
        layout.yaxis = layout.yaxis || {};
        layout.xaxis.fixedrange = true;
        layout.yaxis.fixedrange = true;
      }
    }
  }

  // Apply additional aesthetic settings to the layout before plotting
  // Update grid and zero line visibility based on settings
  if (settings.z) { // 3D plot
    layout.scene = layout.scene || {};
    layout.scene.xaxis = layout.scene.xaxis || {};
    layout.scene.yaxis = layout.scene.yaxis || {};
    layout.scene.zaxis = layout.scene.zaxis || {};
    
    // Apply grid visibility
    layout.scene.xaxis.showgrid = settings.showGrid;
    layout.scene.yaxis.showgrid = settings.showGrid;
    layout.scene.zaxis.showgrid = settings.showGrid;
    
    // Apply zero line visibility
    layout.scene.xaxis.zeroline = settings.showZeroLines;
    layout.scene.yaxis.zeroline = settings.showZeroLines;
    layout.scene.zaxis.zeroline = settings.showZeroLines;
  } else { // 2D plot
    // Apply grid visibility
    layout.xaxis.showgrid = settings.showGrid;
    layout.yaxis.showgrid = settings.showGrid;
    
    // Apply zero line visibility
    layout.xaxis.zeroline = settings.showZeroLines;
    layout.yaxis.zeroline = settings.showZeroLines;
  }

  // drawPlot reacts into a graph already drawn: what the user changed there
  // (zoom, camera, a category hidden from the legend) is kept while this is
  // the same, i.e. on other cells of the same dataset
  layout.uirevision = DataManager.getCurrentDataset() || 'view';
  // the categories hidden with the legend are kept for the same colour column only
  layout.legend = { ...(layout.legend || {}), uirevision: legendUirevision(layout.uirevision, settings.color) };
  // each axis the type of its field; the zoom kept only for the same field
  applyAxisKinds(layout, settings, data, layout.uirevision);

  // tick marks, labels and count of every axis (plot-options.js)
  for (const [path, value] of Object.entries(tickKeys(settings, axisPaths(settings)))) {
    const keys = path.split('.');
    const leaf = keys.pop();
    const holder = keys.reduce((o, k) => (o[k] = o[k] || {}), layout);
    holder[leaf] = value;
  }

  return layout;
}

export async function createPlot(container, plotContainer, settings, data, id, isFirstLoad = false) {
  
  
  // Determine if this is a gene plot or cell plot
  const isGenePlot = settings && settings.highlightFocusedGene !== undefined;
  const entityKey = isGenePlot ? 'genes' : 'cells';
  const entities = data[entityKey];
  const highlightKey = isGenePlot ? 'highlightFocusedGene' : 'highlightFocusedCell';

  const unit = isGenePlot ? 'genes' : 'cells';
  // The panel's coverage starts from whatever the loaders reported. An absent
  // one is UNREPORTED, not "fine" -- see static/js/utils/coverage.js.
  let loadCoverage = (data.coverage instanceof Coverage)
    ? data.coverage : Coverage.unreported(unit);

  // Validate required data
  if (!data.x || !data.y) {
    drawPlaceholder(plotContainer, loadCoverage.withGap(GAP.EMPTY,
      'the x or y series was never loaded', 'axes'), unit);
    return;
  }
  if (!entities || entities.length === 0) {
    drawPlaceholder(plotContainer, loadCoverage.withGap(GAP.UNAVAILABLE,
      `this dataset supplied no ${unit} names, so points cannot be identified`,
      `${unit} names`), unit);
    return;
  }
  // The table that filters this plot passes no cell and the cells it excludes are
  // removed: nothing to draw. Say so, with what undoes it.
  if (settings.removeNonTableEntries && data.tableFilterEmpty != null
      && settings.tableFilter && settings.tableFilter !== 'none') {
    drawPlaceholder(plotContainer, null, unit, {
      say: { severity: 'warning', headline: emptyFilterText(unit, data.tableFilterEmpty),
             lines: [`0 of ${entities.length} ${unit} shown`] },
      actions: [['reopen-table', 'Open table'], ['table-filter-off', 'Stop filtering']]
    });
    return;
  }
  if (entities.length !== data.x.values.length) {
    console.warn(
      `${isGenePlot ? 'Gene' : 'Cell'} names count (${entities.length}) doesn't match data points count (${data.x.values.length})`
    );
    // This truncation used to be console-only. It changes what is on screen,
    // so it is a gap and the user is told.
    if (entities.length > data.x.values.length) {
      data[entityKey] = entities.slice(0, data.x.values.length);
      loadCoverage = loadCoverage.withGap(GAP.FAILED,
        `${unit} names (${entities.length}) and data points (${data.x.values.length}) disagree; `
        + 'the surplus names were dropped', `${unit} names`,
        entities.length - data.x.values.length);
    } else {
      loadCoverage = loadCoverage.withGap(GAP.FAILED,
        `only ${entities.length} ${unit} names are available for ${data.x.values.length} data points`,
        `${unit} names`, data.x.values.length - entities.length);
    }
  }

  // Create filter mask to gather statistics and handle filtering
  const { indexMask, filterStats } = createFilterMask(data, settings);
  // automatic size and opacity follow the points that are left to draw
  followDrawnPoints(plotContainer, settings, filterStats.shown, id);

  // What the loaders could not supply, plus what the filters removed. This is
  // the single value every draw call below is required to carry.
  // Per AXIS, not per panel: only the series that loaded x can explain x.
  const axisCoverage = {
    x: data.x && data.x.coverage, y: data.y && data.y.coverage,
    z: data.z && data.z.coverage
  };
  const panelCoverage = withSubsetCoverage(Coverage.merge(
    [loadCoverage, classifyFilterStats(filterStats, unit, { axisCoverage })],
    unit
  ), unit);
  
  // Apply the filter mask only if explicit filtering is enabled
  let filteredData = data;
  // (the cells of a group turned off in a grouping the plot uses are dropped the same way: filterStats.offHidden)
  // ONE rule, shared with the incremental update (plot-update.js): the mask applies whenever it drops a point. It always holds the
  // points with no x, y or z; testing the settings only left those in the trace, and every later write under the mask then
  // disagreed with the arrays drawn here (colours and positions on the wrong cells)
  if (maskDrops(indexMask) || data.tableFilterUnresolved) {
    filteredData = applyFilterMask(data, indexMask);
  }
  // the mask these arrays were written under: a lone write of one array is only allowed under the same mask (updateNow)
  plotContainer.__azMask = maskSignature(indexMask);
  // what this graph was drawn for: an incremental update would not undo a filter that was not applied
  plotContainer.__drawnUnresolved = !!data.tableFilterUnresolved;
  
  // Prepare base trace (works for numerical and constant coloring)
  const baseTrace = {
    type: settings.z ? 'scatter3d' : 'scattergl',
    mode: 'markers',
    name: POINTS,
    x: filteredData.x.values,
    y: filteredData.y.values,
    text: DataManager.cellLabels(filteredData[entityKey]),
    customdata: filteredData[entityKey],
    showlegend: false,
    hovertemplate:
      `%{text}<br>x: %{x}<br>y: %{y}` +
      (settings.z ? `<br>z: %{z}` : '') +
      (filteredData.colorType === 'numerical' ? `<br>c: %{marker.color}` : '') +
      `<extra></extra>`,
    marker: {
      size: settings.pointSize,
      opacity: settings.pointOpacity
    }
  };
  if (settings.z && filteredData.z) {
    baseTrace.z = filteredData.z.values;
  }

  const layout = buildPlotLayout(settings, data, plotContainer);

  // A graph already drawn stays, and the new points are drawn into it
  clearForDraw(plotContainer);

  // Branch for different color types
  if (filteredData.colorType === 'categorical') {
    // Remove colorscale if present
    delete baseTrace.marker.colorscale;

    // Derive the unique category values
    const catValues = filteredData.colorCategories || sortedDistinct(filteredData.color);
    const colorKey = `${settings.color.key}_colors`;
    const datasetPath = DataManager.getCurrentDataset();
    
    try {
      // a provider's colours are its own; a column's are stored in uns
      let customColors = filteredData.colorColours || null;
      const response = customColors ? null : await DataManager.loadUns({
        datasetPath: datasetPath,
        unsKey: colorKey
      });
      if (response && response.data) {
        customColors = Array.isArray(response.data)
          ? response.data
          : [response.data];
      }
      
      // Process categories using the uns (custom) colors if available.
      // The processCategories function now handles both table filtering modes:
      // 1. When removeNonTableEntries is true, only table entities are shown
      // 2. When removeNonTableEntries is false, non-table entities are shown in gray
      const categoricalTraces = processCategories(settings, filteredData, catValues, customColors);
      
      // Set up the legend (Show Legend off: none, as when it is switched off in Plot Options)
      layout.showlegend = settings.showLegend !== false;
      layout.legend = { 
        ...(layout.legend || {}), 
        title: { 
          text: colourTitle(settings.color),
          font: { 
            size: legendTitleFontSize(settings),
            family: settings.fontFamily || DEFAULT_FONT,
            color: plotColour(settings, 'textColor')
          }
        }
      };

      // Position the legend based on settings
      const position = settings.legendPosition || 'right';
      const posConfig = getPositioningByLocation(position);
      
      layout.legend.orientation = posConfig.legendOrientation;
      layout.legend.x = posConfig.legendX;
      layout.legend.y = posConfig.legendY;
      layout.legend.xanchor = posConfig.legendXanchor;
      layout.legend.yanchor = posConfig.legendYanchor;
      legendOptionsIntoLayout(layout, settings);
      
      // Create the plot with categorical traces
      await drawPlot(
        plotContainer,
        categoricalTraces,
        layout,
        window.plotlyDefaultConfig || {
          responsive: false,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: [...MODEBAR_REMOVE]
        },
        panelCoverage,
        unit
      );
      notePaletteSource(plotContainer, categoricalTraces.paletteSource, categoricalTraces.paletteColours);
      if (settings.categoryPalette === 'uns' && !filteredData.colorColours) {
        setStatusTag(plotContainer, UNS_PALETTE_TAG,
          unsPaletteTag(customColors, categoricalTraces.categoryCount));
      }
      
      // Attach click handler and highlight focused entity if needed
      attachClickHandler(plotContainer, categoricalTraces, filteredData, settings);
      if (settings[highlightKey]) {
        highlightFocusedEntity(plotContainer, filteredData, settings);
      }
      return;
    } catch (error) {
      console.warn(`Error fetching custom colors from uns.${colorKey}:`, error);
      
      // Fallback: process without custom colors
      const categoricalTraces = processCategories(settings, filteredData, catValues);
      
      await drawPlot(
        plotContainer,
        categoricalTraces,
        layout,
        window.plotlyDefaultConfig || {
          responsive: false,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: [...MODEBAR_REMOVE]
        },
        panelCoverage,
        unit
      );
      
      attachClickHandler(plotContainer, categoricalTraces, filteredData, settings);
      if (settings[highlightKey]) {
        highlightFocusedEntity(plotContainer, filteredData, settings);
      }
      return;
    }
  } else if (filteredData.colorType === 'numerical') {
    // Check if table filtering is active but entries are not being removed
    if (settings.tableFilter && settings.tableFilter !== 'none' && 
        filteredData.tableEntities) {
      
      // For numerical coloring with table filtering, we need to create two traces:
      // 1. A trace for all entities not in the table (colored gray)
      // 2. A trace for entities in the table (colored by their numeric values)
      
      const entityKey = filteredData.entities === 'cells' ? 'cells' : 'genes';
      const tableEntities = filteredData.tableEntities;
      
      // Create arrays for table and non-table entities
      const tableIndices = [];
      const nonTableIndices = [];
      
      // Separate indices into table and non-table
      filteredData[entityKey].forEach((entity, idx) => {
        if (tableEntities.has(entity)) {
          tableIndices.push(idx);
        } else {
          nonTableIndices.push(idx);
        }
      });
      
      // Update color sliders with the loaded data while preserving saved settings
      updateColorSliderUI(container, filteredData, settings, id, isFirstLoad);
      
      let cmin = settings.colorMin;
      let cmax = settings.colorMax;
      
      // If either setting is not defined (i.e. null or undefined), compute valid values and update only the missing one.
      if (cmin == null || cmax == null) {
        const validValues = filteredData.color.filter(v => !isNaN(v));
      
        if (cmin == null) {
          cmin = arrayMin(validValues);
        }
        if (cmax == null) {
          cmax = arrayMax(validValues);
        }
      }
      
      // Common colorbar settings for table entities
      const colorbarSettings = colourBar(settings, colourTitle(settings.color));
      
      const traces = [];
      
      // 1. Create trace for non-table entities (colored gray) - draw first (bottom layer)
      // Only do this when we're NOT removing non-table entries completely
      if (!settings.removeNonTableEntries && nonTableIndices.length > 0) {
        const nonTableTrace = {
          type: settings.z ? 'scatter3d' : 'scattergl',
          mode: 'markers',
          name: 'Not in table',
          text: DataManager.cellLabels(nonTableIndices.map(idx => filteredData[entityKey][idx])),
          customdata: nonTableIndices.map(idx => filteredData[entityKey][idx]),
          hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                        (settings.z ? `<br>z: %{z}` : '') + 
                        `<extra></extra>`,
          x: takeAt(filteredData.x.values, nonTableIndices),
          y: takeAt(filteredData.y.values, nonTableIndices),
          marker: {
            ...greyMarker(settings, nonTableIndices.length),
          },
          showlegend: false
        };
        
        // Add z-axis values for 3D plots if applicable
        if (settings.z && filteredData.z) {
          nonTableTrace.z = nonTableIndices.map(idx => filteredData.z.values[idx]);
        }
        
        traces.push(nonTableTrace);
      }
      
      // 2. Create trace for table entities (colored normally) - draw second (top layer)
      if (tableIndices.length > 0) {
        // For table entities, apply outlier and NaN filtering if enabled
        const tableFilteredIndices = tableIndices.filter(idx => {
          // Only apply outlier and NaN filtering to table entities
          let keepPoint = true;
          
          // Apply color NaN filtering if enabled
          if (settings.hideNaN && (filteredData.color[idx] === null || isNaN(filteredData.color[idx]))) {
            keepPoint = false;
          }
          
          // Apply outlier filtering if enabled
          if (keepPoint && settings.hideOutliers) {
            const colorVal = filteredData.color[idx];
            if (colorVal !== null && !isNaN(colorVal)) {
              const cmin = settings.colorMin ?? arrayMin(filteredData.color.filter(v => !isNaN(v)));
              const cmax = settings.colorMax ?? arrayMax(filteredData.color.filter(v => !isNaN(v)));
              if (colorVal < cmin || colorVal > cmax) {
                keepPoint = false;
              }
            }
          }
          
          return keepPoint;
        });
        
        const tableTrace = {
          type: settings.z ? 'scatter3d' : 'scattergl',
          mode: 'markers',
          name: IN_TABLE,
          _azTable: true,             // the points in the table (plot-update.js tells the grouping by it)
          text: DataManager.cellLabels(tableFilteredIndices.map(idx => filteredData[entityKey][idx])),
          customdata: tableFilteredIndices.map(idx => filteredData[entityKey][idx]),
          hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                        (settings.z ? `<br>z: %{z}` : '') + 
                        `<br>c: %{marker.color}<extra></extra>`,
          x: takeAt(filteredData.x.values, tableFilteredIndices),
          y: takeAt(filteredData.y.values, tableFilteredIndices),
          marker: {
            size: settings.pointSize,
            opacity: settings.pointOpacity,
            color: tableFilteredIndices.map(idx => filteredData.color[idx]),
            colorscale: plotlyColorscale(settings.colorScale),
            reversescale: settings.colorReversed,
            cmin: cmin,
            cauto: false,   // as a restyle of cmin leaves it (plotly-batch.js implied edits): one value for both paths
            cmax: cmax,
            showscale: settings.showLegend !== false,     // Show Legend off hides the colour bar too
            colorbar: colorbarSettings
          },
          showlegend: false
        };
        
        // Add z-axis values for 3D plots if applicable
        if (settings.z && filteredData.z) {
          tableTrace.z = tableFilteredIndices.map(idx => filteredData.z.values[idx]);
        }
        
        traces.push(tableTrace);
      }
      
      await drawPlot(
        plotContainer,
        traces,
        layout,
        window.plotlyDefaultConfig || {
          responsive: false,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: [...MODEBAR_REMOVE]
        },
        panelCoverage,
        unit
      );
      
      attachClickHandler(plotContainer, traces, filteredData, settings);
    } 
    // Standard numerical coloring (no table filtering or entries being removed)
    else {
      // Numerical coloring branch.
      baseTrace.marker.color = filteredData.color;
      baseTrace.marker.colorscale = plotlyColorscale(settings.colorScale);
      baseTrace.marker.reversescale = settings.colorReversed;
      baseTrace.marker.showscale = settings.showLegend !== false;     // Show Legend off hides the colour bar too
      
      // Update color sliders with the loaded data while preserving saved settings
      updateColorSliderUI(container, filteredData, settings, id, isFirstLoad);
      
      let cmin = settings.colorMin;
      let cmax = settings.colorMax;
      
      // If either setting is not defined (i.e. null or undefined), compute valid values and update only the missing one.
      if (cmin == null || cmax == null) {
        const validValues = filteredData.color.filter(v => !isNaN(v));
      
        if (cmin == null) {
          cmin = arrayMin(validValues);
        }
        if (cmax == null) {
          cmax = arrayMax(validValues);
        }
      }
      
      baseTrace.marker.cmin = cmin;
      baseTrace.marker.cauto = false;   // as a restyle of cmin leaves it: an equal min and max drew otherwise
      baseTrace.marker.cmax = cmax;
      baseTrace.marker.colorbar = colourBar(settings, colourTitle(settings.color));
  
      await drawPlot(
        plotContainer,
        [baseTrace],
        layout,
        window.plotlyDefaultConfig || {
          responsive: false,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: [...MODEBAR_REMOVE]
        },
        panelCoverage,
        unit
      );
      attachClickHandler(plotContainer, [baseTrace], filteredData, settings);
    }
  } else if (filteredData.colorType === 'constant') {
    // Check if table filtering is active but entries are not being removed
    if (settings.tableFilter && settings.tableFilter !== 'none' && 
        filteredData.tableEntities) {
      
      // For constant coloring with table filtering, we need to create two traces:
      // 1. A trace for entities in the table (colored normally)
      // 2. A trace for entities not in the table (colored lighter gray)
      
      const entityKey = filteredData.entities === 'cells' ? 'cells' : 'genes';
      const tableEntities = filteredData.tableEntities;
      
      // Create arrays for table and non-table entities
      const tableIndices = [];
      const nonTableIndices = [];
      
      // Separate indices into table and non-table
      filteredData[entityKey].forEach((entity, idx) => {
        if (tableEntities.has(entity)) {
          tableIndices.push(idx);
        } else {
          nonTableIndices.push(idx);
        }
      });
      
      const traces = [];
      
      // 1. Create trace for non-table entities (lighter gray) - draw first (bottom layer)
      // Only do this when we're NOT removing non-table entries completely
      if (!settings.removeNonTableEntries && nonTableIndices.length > 0) {
        const nonTableTrace = {
          type: settings.z ? 'scatter3d' : 'scattergl',
          mode: 'markers',
          name: 'Not in table',
          text: DataManager.cellLabels(nonTableIndices.map(idx => filteredData[entityKey][idx])),
          customdata: nonTableIndices.map(idx => filteredData[entityKey][idx]),
          hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                        (settings.z ? `<br>z: %{z}` : '') + 
                        `<extra></extra>`,
          x: takeAt(filteredData.x.values, nonTableIndices),
          y: takeAt(filteredData.y.values, nonTableIndices),
          marker: {
            ...greyMarker(settings, nonTableIndices.length)
          },
          showlegend: false
        };
        
        // Add z-axis values for 3D plots if applicable
        if (settings.z && filteredData.z) {
          nonTableTrace.z = nonTableIndices.map(idx => filteredData.z.values[idx]);
        }
        
        traces.push(nonTableTrace);
      }
      
      // 2. Create trace for table entities (normal constant color) - draw second (top layer)
      if (tableIndices.length > 0) {
        // For constant coloring, also apply outlier and NaN filtering if enabled
        const tableFilteredIndices = tableIndices.filter(idx => {
          // Only apply NaN filtering to table entities (outlier filtering doesn't apply to constant coloring)
          let keepPoint = true;
          
          // Apply x/y NaN filtering if enabled
          if (settings.hideNaN) {
            if (!hasAxisValue(filteredData.x.values[idx]) || !hasAxisValue(filteredData.y.values[idx])) {
              keepPoint = false;
            }
          }
          
          return keepPoint;
        });
        
        const tableTrace = {
          type: settings.z ? 'scatter3d' : 'scattergl',
          mode: 'markers',
          name: IN_TABLE,
          _azTable: true,
          text: DataManager.cellLabels(tableFilteredIndices.map(idx => filteredData[entityKey][idx])),
          customdata: tableFilteredIndices.map(idx => filteredData[entityKey][idx]),
          hovertemplate: `%{text}<br>x: %{x}<br>y: %{y}` + 
                        (settings.z ? `<br>z: %{z}` : '') + 
                        `<extra></extra>`,
          x: takeAt(filteredData.x.values, tableFilteredIndices),
          y: takeAt(filteredData.y.values, tableFilteredIndices),
          marker: {
            size: settings.pointSize,
            opacity: settings.pointOpacity,
            color: constantColour(settings)
          },
          showlegend: true
        };
        
        // Add z-axis values for 3D plots if applicable
        if (settings.z && filteredData.z) {
          tableTrace.z = tableFilteredIndices.map(idx => filteredData.z.values[idx]);
        }
        
        traces.push(tableTrace);
      }
      
      await drawPlot(
        plotContainer,
        traces,
        layout,
        window.plotlyDefaultConfig || {
          responsive: false,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: [...MODEBAR_REMOVE]
        },
        panelCoverage,
        unit
      );
      
      attachClickHandler(plotContainer, traces, filteredData, settings);
    }
    // Standard constant coloring (no table filtering or entries being removed)
    else {
      // Constant coloring branch.
      baseTrace.marker.color = constantColour(settings);
      delete baseTrace.marker.colorscale;
      console.log('Using constant color for all points');
      
      await drawPlot(
        plotContainer,
        [baseTrace],
        layout,
        window.plotlyDefaultConfig || {
          responsive: false,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: [...MODEBAR_REMOVE]
        },
        panelCoverage,
        unit
      );
      attachClickHandler(plotContainer, [baseTrace], filteredData, settings);
    }
  }
  if (settings[highlightKey]) {
    highlightFocusedEntity(plotContainer, filteredData, settings);
  }
}