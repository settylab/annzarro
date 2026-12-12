import { DataManager } from '../../data-manager.js';
import * as $ from '../../utils/jquery-helpers.js';
import { updatePlotElements } from './plot-update.js';
import { formatRangeValue, colorBoundToData, lockedColorRange } from '../../utils/array-stats.js';
import { SLIDER_STEPS, pointSizeScale, opacityScale, quantileScale, mirroredScale, trackValue, thumbHolds } from '../../utils/slider-scales.js';
import { colorBoundText } from './color-bound.js';
export { colorBoundText, sliderScale, colorSliderValue } from './color-bound.js';
import { layerKeys, keyExistsInStructure, sortColumnNames } from '../../utils/structure-keys.js';
import { noteDatasetLayers } from '../../utils/score-source.js';
import { refreshHoverGroups } from './hover-columns.js';
import { fillChoiceSelect } from '../../utils/pair-selects.js';
import { fillSections } from '../../utils/group-picker.js';
import { aggregateProviders, setSections, isAggregate, displayTypeIn, isGroupingSetting, groupingEntry, GROUPING_ENTRY, heldSet, aggregateOf, membersOf } from '../../utils/axis-aggregate.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { createAggregationButton } from '../../ui/aggregation-button.js';
import { thresholdFields } from '../../utils/threshold-line.js';
import { getSource, paletteLabelOf, CELL_BUILT_IN_TYPES, GENE_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { setPaletteFirst } from '../../ui/palette-select.js';
import { Config } from '../../config.js';
import { largeThreshold, textObsColumns, limitTextAxisOptions, limitSetOptions } from './large-plot-controls.js';
import { scaleDirection } from '../../utils/color-scales.js';

// Annotation columns that are numeric in a typical scanpy/anndata object, in
// the order we would rather plot them. Used only when the matrix source is
// absent, so a dataset without varm (or obsm) still opens on something real.
const PREFERRED_ANNOTATION_AXES = {
  genes: ['means', 'mean', 'dispersions_norm', 'dispersions', 'variances_norm', 'variances',
          'mean_counts', 'total_counts', 'n_cells_by_counts', 'n_cells', 'pct_dropout_by_counts'],
  cells: ['total_counts', 'n_genes_by_counts', 'n_genes', 'n_counts', 'pct_counts_mt']
};

/**
 * Whether a dataset has at least one entry in a matrix collection (obsm/varm).
 * @param {Object} datasetStructure - Structure of the loaded dataset
 * @param {string} collection - 'obsm' or 'varm'
 * @returns {boolean}
 */
export function hasMatrixEntries(datasetStructure, collection) {
  const entry = datasetStructure?.[collection];
  return Object.keys(entry?.dataframes || {}).length > 0 || (entry?.keys?.length || 0) > 0;
}

/**
 * The source a fresh x/y/z axis starts on: the matrix collection (varm for
 * gene plots, obsm for cell plots) when the dataset has one, otherwise the
 * annotation dataframe (var / obs). Defaulting to an EMPTY varm left the axis
 * with no key, and initializeUIState then threw "No key selected".
 * @param {string} plotType - Either 'cells' or 'genes'
 * @param {Object} datasetStructure - Structure of the loaded dataset
 * @returns {string}
 */
export function defaultAxisType(plotType, datasetStructure) {
  const matrix = plotType === 'genes' ? 'varm' : 'obsm';
  const annotation = plotType === 'genes' ? 'var' : 'obs';
  return hasMatrixEntries(datasetStructure, matrix) ? matrix : annotation;
}

/**
 * Default x/y (and possibly z) axes for a new plot.
 *
 * Prefers a matrix embedding (X_umap, then X_pca, then the first entry); when
 * there is no usable one, falls back to two distinct annotation columns.
 * @param {string} plotType - Either 'cells' or 'genes'
 * @param {Object} datasetStructure - Structure of the loaded dataset
 * @returns {{x: Object, y: Object, z?: Object}|null} null when nothing usable exists
 */
export function chooseDefaultAxes(plotType, datasetStructure) {
  const isGenePlot = plotType === 'genes';
  const collection = isGenePlot ? 'varm' : 'obsm';
  const dataframeCollection = datasetStructure?.[collection]?.dataframes;

  if (dataframeCollection && Object.keys(dataframeCollection).length > 0) {
    const dataframeKeys = Object.keys(dataframeCollection);
    // Try UMAP first, then look for a key starting with "X_umap", then try PCA, then use the first available key
    const defaultKey =
      dataframeKeys.includes("X_umap") ? "X_umap" :
      dataframeKeys.find(k => k.startsWith("X_umap")) ||
      (dataframeKeys.includes("X_pca") ? "X_pca" : dataframeKeys[0]);
    const columns = dataframeCollection[defaultKey]?.columns || [];
    if (columns.length >= 2) {
      const axes = {
        x: { type: collection, key: defaultKey, column: columns[0] },
        y: { type: collection, key: defaultKey, column: columns[1] }
      };
      if (columns.length >= 3) {
        axes.z = { type: collection, key: defaultKey, column: columns[2] };
      }
      return axes;
    }
    console.warn(`No usable columns in ${collection} dataframe "${defaultKey}"`);
  } else {
    console.warn(`No ${collection} dataframes available`);
  }

  // Fall back to the annotation dataframe (var / obs).
  const annotation = isGenePlot ? 'var' : 'obs';
  const available = (datasetStructure?.[annotation]?.columns || []).filter(c => c !== '_index');
  const preferred = PREFERRED_ANNOTATION_AXES[plotType] || [];
  const ordered = [
    ...preferred.filter(c => available.includes(c)),
    ...available.filter(c => !preferred.includes(c))
  ];
  if (ordered.length < 2) return null;
  return {
    x: { type: annotation, key: ordered[0], column: '' },
    y: { type: annotation, key: ordered[1], column: '' }
  };
}

/**
 * What the page fills into a plot's settings from the dataset, as an object of the keys it sets (never mutates `settings`). The one rule
 * the panel (panel-ui-make.js) and the "What will change" card (through `env.fill` of schema/opened-form.js) share, so the card predicts what opening does.
 *
 * An axis is filled when it is absent or has no type; `equalAspect: true` only for a cell plot whose x AND y were both filled from one `obsm`
 * key and that did not say; `z` when the dataset gives a third column and `z` is undefined (a written null stays); `color` when absent or of
 * type none: `highly_variable` (gene plot), else `leiden`, `louvain` or the first column holding "cluster" (cell plot), marked `auto`. An `auto`
 * colour whose column the dataset lacks is dropped first (the key is then listed as undefined) and chosen again.
 * @param {'cells'|'genes'} plotType
 * @param {Object} settings
 * @param {Object} datasetStructure
 * @returns {Object} key -> value; a key whose value is undefined is to be removed
 */
export function fillFromDataset(plotType, settings, datasetStructure) {
  const isGenePlot = plotType === 'genes';
  const have = settings || {};
  const out = {};
  const defaults = chooseDefaultAxes(plotType, datasetStructure);
  if (defaults) {
    const fillX = !have.x || !have.x.type;
    const fillY = !have.y || !have.y.type;
    if (fillX) out.x = defaults.x;
    if (fillY) out.y = defaults.y;
    if (fillX && fillY && !isGenePlot && have.equalAspect === undefined
        && defaults.x.type === 'obsm' && defaults.x.key === defaults.y.key) out.equalAspect = true;
    if (defaults.z && have.z === undefined) out.z = defaults.z;
  }
  let color = have.color;
  if (color && color.auto) {
    const columns = datasetStructure?.[color.type]?.columns;
    if (Array.isArray(columns) && !columns.includes(color.key)) { color = undefined; out.color = undefined; }
  }
  if (!color || color.type === 'none') {
    let found = null;
    if (isGenePlot) {
      if (datasetStructure?.var?.columns?.includes('highly_variable')) found = { type: 'var', key: 'highly_variable', column: '', auto: true };
    } else {
      const obsColumns = datasetStructure?.obs?.columns;
      const name = Array.isArray(obsColumns) && (obsColumns.includes('leiden') ? 'leiden' : obsColumns.includes('louvain') ? 'louvain' : obsColumns.find(c => c.includes('cluster')));
      if (name) found = { type: 'obs', key: name, column: '', auto: true };
    }
    if (found) out.color = found;
  }
  return out;
}

/** What a cell's label adds when the subset does not show it. */
export const NOT_SHOWN = ' (not shown)';

/**
 * The label of an axis column option that follows the focused cell or gene.
 * One wording everywhere: the menus said "Focused cell to X" when built and
 * "Focused cell X" after a focus change (cell-plot.js / gene-plot.js).
 * @param {'cells'|'genes'} entity
 * @param {string} name
 * @returns {string}
 */
export function focusedOptionLabel(entity, name, locked = false) {
  // a locked axis names the entity it is locked to, and says so; and a cell
  // the subset does not show, so (main.js relabels once that is known)
  const label = `${locked ? 'Locked' : 'Focused'} ${entity === 'cells' ? 'cell' : 'gene'} ${name}`;
  return entity === 'cells' && DataManager.cellShown(name) === false ? `${label}${NOT_SHOWN}` : label;
}

/**
 * Populates only the key selector for a given axis.
 * @param {Object} settings - Axis settings object (will be updated)
 * @param {HTMLSelectElement} keySelect - The key select dropdown
 * @param {Object} datasetStructure - Structure of the loaded dataset
 * @param {{consumer: string, roles: string[]}|null} [use] - the panel type and roles the select serves: the obs list
 *   ends with the entities of providers listed under obs for them (a grouping, UX 5)
 */
export function populateKeySelector(settings, keySelect, datasetStructure, use = null) {
    const type = settings.type || 'layer';
    let keyOptions = [];
    const $keySelect = jQuery(keySelect);
    $keySelect.prop('disabled', false);
    delete keySelect.dataset.reason;
    // a Count Plot's `grouping` entry has no key list: the row reads [grouping] [name], and no layer box stands there greyed
    if (use && use.grouping) keySelect.hidden = false;
    if (use && use.grouping && isGroupingSetting(settings)) {
      keySelect.hidden = true;
      $keySelect.prop('disabled', true);
      return;
    }

    // a set (a signature, a group) is read on a layer: its row lists the layers, the one it is read on chosen
    if (use && use.aggregate && isAggregate(settings)) {
      // every layer, graded for the aggregation the set holds: one it cannot be computed on is disabled, its reason the title
      const menu = aggregateOf(settings).aggregate.layers(settings);
      fillChoiceSelect(keySelect, menu.options.map(o => ({ value: o.value, text: o.text, disabled: !!o.disabled, title: o.title || '' })), menu.chosen);
      // a set that reads no layer (a cell grouping) keeps the one the row had, and the select says why it cannot change
      $keySelect.prop('disabled', !!menu.disabled);
      if (menu.disabled && menu.title) { keySelect.dataset.reason = menu.title; keySelect.title = menu.title; }
      return;
    }
  
    // Initialize the settings history if it doesn't exist
    if (!settings.history) {
      settings.history = {};
    }
    
    // Initialize the type history if it doesn't exist
    if (!settings.history[type]) {
      settings.history[type] = { key: null };
    }
  
    switch (type) {
      case 'none': {
        keyOptions = [{ value: '', text: 'N/A', selected: false }];
        $keySelect.prop('disabled', true);
        break;
      }
      case 'obs': {
        let columns = datasetStructure.obs?.columns || Object.keys(datasetStructure.obs || {});
        // Sort columns alphabetically if there are more than 10
        if (columns.length > 10) {
          columns = [...columns].sort((a, b) => a.localeCompare(b));
        }
        keyOptions = columns.map(col => ({ value: col, text: col }));
        break;
      }
      case 'obsm': {
        let keys = Object.keys(datasetStructure.obsm?.dataframes || {});
        // Sort keys alphabetically if there are more than 10
        if (keys.length > 10) {
          keys = [...keys].sort((a, b) => a.localeCompare(b));
        }
        keyOptions = keys.map(key => ({ value: key, text: key }));
        break;
      }
      case 'obsp': {
        let keys = datasetStructure.obsp?.keys || [];
        // Sort keys alphabetically if there are more than 10
        if (keys.length > 10) {
          keys = [...keys].sort((a, b) => a.localeCompare(b));
        }
        keyOptions = keys.map(key => ({ value: key, text: key }));
        break;
      }
      case 'layer': {
        // X first, then the layers (layerKeys): X was not offered at all
        let keys = layerKeys(datasetStructure);
        // Sort keys alphabetically if there are more than 10
        if (keys.length > 10) {
          keys = [...keys].sort((a, b) => a.localeCompare(b));
        }
        keyOptions = keys.map(key => ({ value: key, text: key }));
        break;
      }
      case 'var': {
        let columns = datasetStructure.var?.columns || Object.keys(datasetStructure.var || {});
        // Sort columns alphabetically if there are more than 10
        if (columns.length > 10) {
          columns = [...columns].sort((a, b) => a.localeCompare(b));
        }
        keyOptions = columns.map(col => ({ value: col, text: col }));
        break;
      }
      case 'varm':
      case 'varp': {
        let keys = datasetStructure[type]?.keys || [];
        // Sort keys alphabetically if there are more than 10
        if (keys.length > 10) {
          keys = [...keys].sort((a, b) => a.localeCompare(b));
        }
        keyOptions = keys.map(key => ({ value: key, text: key }));
        break;
      }
      default: {
        // a provider's source (utils/source-registry.js): its entities, open or closed, and what the setting holds
        const provider = getSource(type);
        if (provider) keyOptions = provider.keyEntries(provider.entities(), settings);
        else console.warn(`Unsupported type in populateKeySelector: ${type}`);
      }
    }
  
    // Use jQuery to populate the select element
    if (keyOptions.length) {
      $.createSelect(keyOptions, $keySelect);
    } else {
      $.createSelect([{ value: '', text: 'No options available' }], $keySelect);
    }
  
    const keyValues = $keySelect.find('option').map(function() {
      return jQuery(this).val();
    }).get();
    
    // First check if current selection is valid
    if (keyValues.includes(settings.key)) {
      // Current key is valid, keep it
    }
    // If not, try to restore previously used key for this type
    else if (settings.history[type].key && keyValues.includes(settings.history[type].key)) {
      settings.key = settings.history[type].key;
    } 
    // Last resort: use first available key, but avoid _index if possible
    else {
      const wanted = settings.key;
      if (wanted && !getSource(type) && !keyExistsInStructure(datasetStructure, wanted)) {
        // A key the dataset does not have at all (a deep link or panel set
        // from another dataset) is KEPT, listed as missing: the select
        // and the loader state the gap ('not in this dataset') instead of the
        // plot silently showing some other column. No notice on top.
        $.createSelect([...keyOptions, { value: wanted, text: `${wanted} (not in this dataset)` }], $keySelect);
      } else if (type === 'obs' || type === 'var') {
        // The user switched the type menu: take a key of the new type,
        // avoiding _index if there are other options
        const blocked = keySelect.__blockedKeys;
        const nonIndexKey = keyValues.find(k => k !== '_index' && !(blocked && blocked.has(k)));
        settings.key = nonIndexKey || keyValues[0] || '';
      } else {
        settings.key = keyValues[0] || '';
      }
    }
    
    // Set the select value using jQuery
    $.setSelectValue($keySelect, settings.key, false);
    // a provider's list may hold no entity: that line is not a choice
    if (getSource(type)) $keySelect.find('option[value=""]').prop('disabled', true);
}

/**
 * The menus of every plot that read a provider's source, up to date: sources were added, removed or renamed, or what
 * one offers changed. Each key list, third menu and Hover picker keeps its choice and has its options rebuilt.
 */
function refreshSourceMenus() {
  if (typeof document === 'undefined') return;
  setTimeout(() => syncSelectTitles(), 60);
  // each provider's entities, asked once for every menu
  const entities = new Map();
  const entitiesOf = (provider) => {
    if (!entities.has(provider)) entities.set(provider, provider.entities());
    return entities.get(provider);
  };
  /** The provider an axis select reads, and the setting it holds: the plot's own, else what the select shows. */
  const axisOf = (select) => {
    const panel = select.closest('.plot-panel');
    const type = panel && panel.querySelector(`select.axis-type-select[data-axis="${select.dataset.axis}"]`);
    const provider = type ? getSource(type.value) : null;
    if (!provider) return null;
    const tile = select.closest('.tile');
    const plot = tile && window.PanelManager ? window.PanelManager.getPanel(tile.dataset.tileId) : null;
    const held = plot && plot.getConfig ? plot.getConfig()[select.dataset.axis] : null;
    return { provider, setting: held && held.type === provider.type ? held : null };
  };
  for (const keySelect of document.querySelectorAll('select.axis-key-select')) {
    const axis = axisOf(keySelect);
    if (!axis) continue;
    const current = keySelect.value;
    const options = axis.provider.keyEntries(entitiesOf(axis.provider), axis.setting || { type: axis.provider.type, key: current });
    const same = options.length === keySelect.options.length
      && options.every((o, i) => keySelect.options[i].value === o.value && keySelect.options[i].textContent === o.text);
    if (same) continue;
    $.createSelect(options, jQuery(keySelect));
    $.setSelectValue(jQuery(keySelect), current, false);
    jQuery(keySelect).find('option[value=""]').prop('disabled', true);
  }
  // the item picker of every row on a layer lists the sets now (one was made, renamed or deleted), and the layer list is
  // graded for the aggregation its set holds
  for (const select of document.querySelectorAll('select.axis-column-select')) {
    const row = select.__aggregate ? select.__row : null;
    const grouping = !!row && row.use.grouping && isGroupingSetting(row.settings);
    if (!row || !(row.settings.type === 'layer' || isAggregate(row.settings) || grouping)) continue;
    if (grouping) populateGroupingItems(row.settings, select, row.use);
    else populateLayerItems(row.settings, select, row.plotType, row.use);
    const key = select.closest('.axis-selector') && select.closest('.axis-selector').querySelector('.axis-key-select');
    if (key && (isAggregate(row.settings) || grouping)) populateKeySelector(row.settings, key, row.structure, row.use);
  }
  // the method and layer selects of every provider axis follow its source's grading (an impossible pair held stays, labelled)
  for (const select of document.querySelectorAll('select.axis-column-select')) {
    const axis = axisOf(select);
    if (axis && axis.setting && axis.provider.subKeyMenu) fillSubKeySelect(select, axis.provider.subKeyMenu(axis.setting));
    if (axis && axis.setting && select.__layerSelect) fillLayerSelect(select.__layerSelect, axis.provider, axis.setting);
  }
  // the Hover pickers list what each provider offers, after the columns
  for (const select of document.querySelectorAll('select.hover-columns-select')) {
    const owner = select.closest('.tile');
    refreshHoverGroups(select, owner && /^gene-plot/.test(owner.dataset.tileId || '') ? 'genes' : 'cells');
  }
}
  
/**
 * Populates only the column selector based on current key.
 * @param {Object} settings - Axis settings object (will be updated)
 * @param {HTMLSelectElement} columnSelect - The column select dropdown
 * @param {string} axis - Axis name ('x', 'y', 'z', or 'color')
 * @param {string} plotType - Either 'cells' or 'genes'
 * @param {Object} datasetStructure - Structure of the loaded dataset
 */
/** Whether an obsp row works a large plot (color, x, y): its cell is the one clicked, and until one is there is nothing to choose. */
function needsClick(plotType, axis) {
  return plotType === 'cells' && ['x', 'y', 'color'].includes(axis) && (DataManager.getCells() || []).length > largeThreshold(Config.DEFAULTS);
}

/** The first entry of an obsp item list as the prompt of a large plot: a disabled "Click a cell first". */
function clickPrompt(select) {
  const prompt = select && select.options[0];
  if (!prompt) return;
  prompt.value = '';
  prompt.text = VOCABULARY.obspRow.clickFirst;
  prompt.disabled = true;
  prompt.title = VOCABULARY.obspRow.clickFirstTitle;
}

/**
 * The item list of an obsp axis after the focus moved: the focused cell's label, or on a large plot's color with no
 * cell, the "Click a cell first" prompt. Returns whether the prompt is shown.
 */
export function relabelObspItem(select, focused, plotType, axis, locked) {
  const first = select && select.options[0];
  if (!first) return false;
  if (!focused && needsClick(plotType, axis)) { clickPrompt(select); return true; }
  first.disabled = false;
  first.removeAttribute('title');
  first.value = focused || first.value;
  first.text = focusedOptionLabel('cells', focused, locked);
  return false;
}

export function populateColumnSelector(settings, columnSelect, axis, plotType, datasetStructure, use = null) {
  noteDatasetLayers(layerKeys(datasetStructure));
  // a layer belongs to a provider that has them (a gene score) only: another source has none
  const provider = getSource(settings.type);
  if (!(provider && provider.layered) && settings.layer) delete settings.layer;
  // the choice of a statistic of a group belongs to the provider that has one: another source holds none of it
  if (!(provider && provider.aggregate)) for (const field of ['stat', 'groupWas', 'follow']) delete settings[field];
  // Initialize the settings history if it doesn't exist
  if (!settings.history) {
    settings.history = {};
  }
  
  // Make sure we have the type defined
  const type = settings.type || (plotType === 'cells' ? 'obsm' : 'varm');
  
  // Initialize the type history if it doesn't exist
  if (!settings.history[type]) {
    settings.history[type] = { key: '', columns: {} };
  }
  
  // Initialize the columns object for this type if it doesn't exist
  if (!settings.history[type].columns) {
    settings.history[type].columns = {};
  }
  
  let columnOptions = [];
  let clickFirst = false;
  const $columnSelect = jQuery(columnSelect);
  $columnSelect.prop('disabled', false);

  // the item picker of a layer lists the focused gene or cell and then the sets, in sections, with the aggregation button
  // after it when a set is picked; any other source has neither
  const sets = !!(use && use.aggregate);
  if (use && use.grouping && isGroupingSetting(settings)) {
    populateGroupingItems(settings, columnSelect, use);
    return;
  }
  if (sets && (settings.type === 'layer' || isAggregate(settings))) {
    populateLayerItems(settings, columnSelect, plotType, use);
    return;
  }
  ensureAggregationButton(columnSelect, null);

  // a provider with layers (a gene score) has a fourth select, the layer, after the method; any other source has none
  const layerSelect = layerSelectFor(columnSelect, provider && provider.layerMenu ? provider : null);
  if (provider) {
    // level 3 is the provider's own menu (a score's methods: the method in `column`), or none
    const built = provider.subKeyMenu ? provider.subKeyMenu(settings) : null;
    if (!built) {
      $.createSelect([{ value: '', text: 'N/A' }], $columnSelect);
      $columnSelect.prop('disabled', true);
      settings.column = '';
      return;
    }
    if (built.adopt) {
      settings.column = built.adopt.column;
      if (built.adopt.layer) settings.layer = built.adopt.layer; else delete settings.layer;
    }
    fillSubKeySelect($columnSelect[0], built);
    if (layerSelect) fillLayerSelect(layerSelect, provider, settings);
    return;
  }

  switch (type) {
    case 'obs':
    case 'var': {
      columnOptions = [{ value: '', text: 'N/A' }];
      $columnSelect.prop('disabled', true);
      break;
    }
    case 'obsm': {
      const df = datasetStructure.obsm?.dataframes?.[settings.key];
      let columns = df?.columns || [];
      if (columns.length > 0) {
        // Sort columns alphabetically if there are more than 10
        columns = sortColumnNames(columns);
        columnOptions = columns.map(col => ({ value: col, text: col }));
        
        // Try to use previously saved column for this key
        if (settings.history[type]?.columns?.[settings.key] && columns.includes(settings.history[type].columns[settings.key])) {
          settings.column = settings.history[type].columns[settings.key];
        } else if (!columns.includes(settings.column)) {
          // Fall back to positional mapping if no history or not in available columns
          const axisIndexMap = { x: 0, y: 1, z: 2 };
          let idx = axisIndexMap[axis] || 0;
          
          // Skip _index column if possible
          if (columns[idx] === "_index" && columns.length > idx + 1) {
            idx += 1;
          } else if (idx === 0 && columns[0] === "_index" && columns.length > 1) {
            // If we're about to default to index 0 and it's "_index", use the next one
            settings.column = columns[1];
            return;
          }
          
          settings.column = columns[idx] || columns[0];
        }
      } else {
        columnOptions = Array.from({ length: 3 }, (_, i) => ({ value: i.toString(), text: i.toString() }));
        if (!['0', '1', '2'].includes(settings.column)) {
          settings.column = axis === 'x' ? '0' : axis === 'y' ? '1' : '2';
        }
      }
      break;
    }
    case 'varm': {
      const df = datasetStructure.varm?.dataframes?.[settings.key];
      let columns = df?.columns || [];
      if (columns.length > 0) {
        // Sort columns alphabetically if there are more than 10
        columns = sortColumnNames(columns);
        columnOptions = columns.map(col => ({ value: col, text: col }));
        
        // Try to use previously saved column for this key
        if (settings.history[type]?.columns?.[settings.key] && columns.includes(settings.history[type].columns[settings.key])) {
          settings.column = settings.history[type].columns[settings.key];
        } else if (!columns.includes(settings.column)) {
          // Fall back to positional mapping if no history or not in available columns
          const axisIndexMap = { x: 0, y: 1, z: 2 };
          let idx = axisIndexMap[axis] || 0;
          
          // Skip _index column if possible
          if (columns[idx] === "_index" && columns.length > idx + 1) {
            idx += 1;
          } else if (idx === 0 && columns[0] === "_index" && columns.length > 1) {
            // If we're about to default to index 0 and it's "_index", use the next one
            settings.column = columns[1];
            return;
          }
          
          settings.column = columns[idx] || columns[0];
        }
      } else {
        columnOptions = Array.from({ length: 3 }, (_, i) => ({ value: i.toString(), text: i.toString() }));
        if (!['0', '1', '2'].includes(settings.column)) {
          settings.column = axis === 'x' ? '0' : axis === 'y' ? '1' : '2';
        }
      }
      break;
    }
    case 'obsp': {
      // obsp/varp/layer "columns" are entity names chosen by focus, not a
      // listed set, so a remembered value is only gated on the lock. There is
      // no `columns` array in scope here (it is block-scoped to obsm/varm);
      // referencing one threw a ReferenceError when an axis returned to obsp.
      let focused;
      if (settings.column && settings.type === 'obsp' && settings.locked) {
        focused = settings.column;
      } else if (settings.history[type]?.columns?.[settings.key] && settings.history[type]?.locked) {
        settings.column = settings.history[type].columns[settings.key];
        focused = settings.column;
      } else {
        focused = DataManager.getFocusedCell();
        settings.column = focused;
      }
      clickFirst = !focused && needsClick(plotType, axis);
      columnOptions = focused ? 
        [{ value: focused, text: focusedOptionLabel('cells', focused, !!(settings.locked || settings.history[type]?.locked)) }] : 
        [{ value: '', text: clickFirst ? 'Click a cell first' : 'Select a focused cell first' }];
      break;
    }
    case 'varp': {
      let focused;
      if (settings.column && settings.type === 'varp' && settings.locked) {
        focused = settings.column;
      } else if (settings.history[type]?.columns?.[settings.key] && settings.history[type]?.locked) {
        settings.column = settings.history[type].columns[settings.key];
        focused = settings.column;
      } else {
        focused = DataManager.getFocusedGene();
        settings.column = focused;
      }
      columnOptions = focused ? 
        [{ value: focused, text: focusedOptionLabel('genes', focused, !!(settings.locked || settings.history[type]?.locked)) }] : 
        [{ value: '', text: 'Select a focused gene first' }];
      break;
    }
    case 'layer': {
      let focused;
      if (plotType === 'cells') {
        if (settings.column && settings.type === 'layer' && settings.locked) {
          focused = settings.column;
        } else if (settings.history[type]?.columns?.[settings.key] && settings.history[type]?.locked) {
          settings.column = settings.history[type].columns[settings.key];
          focused = settings.column;
        } else {
          focused = DataManager.getFocusedGene();
          settings.column = focused;
        }
        columnOptions = focused ? 
          [{ value: focused, text: focusedOptionLabel('genes', focused, !!(settings.locked || settings.history[type]?.locked)) }] : 
          [{ value: '', text: 'Select a focused gene first' }];
      } else if (plotType === 'genes') {
        if (settings.column && settings.type === 'layer' && settings.locked) {
          focused = settings.column;
        } else if (settings.history[type]?.columns?.[settings.key] && settings.history[type]?.locked) {
          settings.column = settings.history[type].columns[settings.key];
          focused = settings.column;
        } else {
          focused = DataManager.getFocusedCell();
          settings.column = focused;
        }
        columnOptions = focused ? 
          [{ value: focused, text: focusedOptionLabel('cells', focused, !!(settings.locked || settings.history[type]?.locked)) }] : 
          [{ value: '', text: 'Select a focused cell first' }];
      }
      break;
    }
  }

  // Use jQuery to populate the select element
  $.createSelect(columnOptions, $columnSelect);
  if (clickFirst) clickPrompt($columnSelect[0]);

  const colValues = $columnSelect.find('option').map(function() {
    return jQuery(this).val();
  }).get();
  
  // First check if current column selection is valid
  if (!colValues.includes(settings.column)) {
    settings.column = $columnSelect.val() || '';
  }
  
  // Set the select value using jQuery
  $.setSelectValue($columnSelect, settings.column, false);
}

/**
 * Shows or hides a loading indicator for a dropdown
 * @param {HTMLElement} dropdown - The select element
 */
export function showDropdownLoading(dropdown) {
  if (!dropdown) return;
  const $dropdown = jQuery(dropdown);
  $dropdown.html('<option value="">Loading... </option>');
  $dropdown.prop('disabled', true);
}

/**
 * The item picker of a row on a layer: the focused gene (Cell Plot) or cell (Gene Plot), then the sets in separate
 * sections, each with its heading. The chosen entry is the set the setting holds, else the focused item; a long list has
 * a filter field beside it that finds a set by every name it has (utils/group-picker.js).
 */
function populateLayerItems(settings, columnSelect, plotType, use) {
  const asSet = isAggregate(settings);
  const entity = plotType === 'cells' ? 'genes' : 'cells';
  const focusedNow = () => (plotType === 'cells' ? DataManager.getFocusedGene() : DataManager.getFocusedCell());
  let focused;
  if (asSet) {
    focused = focusedNow();
  } else if (settings.column && settings.type === 'layer' && settings.locked) {
    focused = settings.column;
  } else if (settings.history?.layer?.columns?.[settings.key] && settings.history.layer.locked) {
    settings.column = settings.history.layer.columns[settings.key];
    focused = settings.column;
  } else {
    focused = focusedNow();
    settings.column = focused;
  }
  const locked = !asSet && !!(settings.locked || settings.history?.layer?.locked);
  const sections = [];
  if (focused) sections.push({ heading: plotType === 'cells' ? VOCABULARY.aggregation.sections.genes : VOCABULARY.aggregation.sections.cells,
    entries: [{ value: focused, text: focusedOptionLabel(entity, focused, locked) }] });
  // a row with the `grouping` entry lists its groupings there, not under layer
  sections.push(...setSections(use.consumer, use.roles, !!use.numeric, !!use.grouping));
  const loose = focused ? [] : [{ value: '', text: `Select a focused ${plotType === 'cells' ? 'gene' : 'cell'} first` }];
  // a set that is gone stays where it was chosen, marked, so the plot keeps its setting and says why (the notice over it)
  const held = asSet ? heldSet(settings) : '';
  if (held && !sections.some(g => g.entries.some(e => e.value === held))) {
    loose.push({ value: held, text: `${settings.label || settings.key} (deleted)` });
  }
  fillSections(columnSelect, { loose, sections, chosen: asSet ? heldSet(settings) : (focused || '') });
  columnSelect.disabled = false;
  ensureMemberSelect(columnSelect, asSet ? settings : null);
  ensureAggregationButton(columnSelect, asSet ? settings : null);
}

/**
 * The item select of a row on the `grouping` entry (0.8.2 UX 4.6): the Cell Groupings (and, in a row that takes them, the Cell
 * Tables) by title, then "New grouping…". Its provider (utils/cell-group-source.js `countEntry`) says what it holds; the row has no aggregation
 * button and no layer.
 */
function populateGroupingItems(settings, columnSelect, use) {
  const { loose, sections, tail, chosen } = groupingEntry().content(settings, { tables: !!(use && use.tables) });
  fillSections(columnSelect, { loose, sections, tail, chosen });
  columnSelect.disabled = false;
  ensureMemberSelect(columnSelect, null);
  ensureAggregationButton(columnSelect, null);
}

/**
 * The select of a set's members after the item picker (a grouping's groups, by their names, in the grouping's order): its
 * own native select of the row's size, sharing the item column's width with it. None for a set with no members (a
 * signature) or a single item. A choice is handed to the column select's listeners, like every change of the row.
 */
function ensureMemberSelect(columnSelect, settings) {
  const menu = settings ? membersOf(settings) : null;
  let select = columnSelect.__member || null;
  if (!menu) {
    if (select) { select.remove(); columnSelect.__member = null; }
    return;
  }
  if (!select) {
    select = document.createElement('select');
    select.className = 'form-select form-select-sm axis-member-select';
    select.dataset.axis = columnSelect.dataset.axis || '';
    select.setAttribute('aria-label', 'Group');
    select.addEventListener('change', () => {
      columnSelect.__touched = 'member';
      columnSelect.__memberValue = select.value;
      columnSelect.dispatchEvent(new Event('change', { bubbles: true }));
    });
    columnSelect.__member = select;
  }
  if (select.previousElementSibling !== columnSelect) columnSelect.after(select);
  fillChoiceSelect(select, menu.options.map(o => ({ value: o.value, text: o.text, disabled: !!o.disabled, title: o.title || '' })), menu.chosen);
}

/**
 * The aggregation button after a set's item picker (ui/aggregation-button.js): the aggregation's symbol, and the menu of every
 * aggregation of the set held, each as a symbol and a name. None for a single item. A choice is handed to the column
 * select's own listeners, like every change of the row.
 */
function ensureAggregationButton(columnSelect, settings) {
  let made = columnSelect.__agg || null;
  // no button for a set that is not an aggregate either: a grouping is the group each cell is in
  const provider = settings && isAggregate(settings) ? aggregateOf(settings) : null;
  if (!provider || !provider.aggregate.methods(settings)) {
    if (made) { made.destroy(); columnSelect.__agg = null; }
    return;
  }
  if (!made) {
    made = createAggregationButton({
      label: () => { const row = columnSelect.__row; return (row && row.use.aggLabel && row.use.aggLabel(row.settings)) || VOCABULARY.aggregation.label; },
      axis: columnSelect.dataset.axis || '',
      methods: () => {
        const row = columnSelect.__row;
        const provider = row && aggregateOf(row.settings);
        return provider ? provider.aggregate.methods(row.settings) : null;
      },
      // Expressed above is set where the set is made: the menu names its level and links there, with no box (aggregation-hover-082.md 7.2)
      fields: () => {
        const row = columnSelect.__row;
        const owner = row && aggregateOf(row.settings);
        const t = owner && owner.aggregate.threshold ? owner.aggregate.threshold(row.settings) : null;
        return t ? thresholdFields({ label: VOCABULARY.cellGene.sources.above, owner: t }) : [];
      },
      onPick: (value) => {
        columnSelect.__touched = 'agg';
        columnSelect.__aggValue = value;
        columnSelect.dispatchEvent(new Event('change', { bubbles: true }));
      }
    });
    columnSelect.__agg = made;
  }
  const anchor = columnSelect.__member || columnSelect;
  if (made.button.previousElementSibling !== anchor) anchor.after(made.button);
  made.update();
}

/** The built-in sources of a type menu, by the entity a value belongs to. */
const BUILT_IN_TYPES = Object.freeze({ cells: CELL_BUILT_IN_TYPES, genes: GENE_BUILT_IN_TYPES });

/**
 * What a type menu lists: no source for a colour, the built-in sources of the consumer's entity, then the providers
 * the consumer accepts for every one of its roles (utils/source-registry.js).
 * @param {'cells'|'genes'} plotType - the entity a value belongs to
 * @param {string} consumer - the panel type, e.g. 'cell-plot'
 * @param {string[]} roles - e.g. ['x'], ['color']
 * @param {boolean} [grouping] - the row has the `grouping` entry (a Count Plot's)
 * @returns {Array<{value: string, text: string}>}
 */
export function typeChoices(plotType, roles, grouping = false) {
  return [
    ...(roles.includes('color') ? [{ value: 'none', text: 'None (constant)' }] : []),
    // a set (a signature, a gene table, a grouping) is no source of its own on a row: it is picked in the item list of a layer
    ...BUILT_IN_TYPES[plotType === 'genes' ? 'genes' : 'cells'].map(type => ({ value: type, text: type })),
    // a Cell Plot's or Count Plot's row (0.8.2) has one more entry, last, for the groupings (and in a Count Plot the cell tables)
    ...(grouping ? [{ value: GROUPING_ENTRY, text: VOCABULARY.aggregation.groupingEntry.entry }] : [])
  ];
}

/** Put a type menu's choices in its select, unless it lists them already (a provider may register late). */
function fillTypeSelect(select, choices) {
  if (select.options.length === choices.length && choices.every((c, i) => select.options[i].value === c.value)) return;
  select.innerHTML = '';
  for (const c of choices) select.appendChild(new Option(c.text, c.value));
  select.disabled = false;
}

/**
 * Function to set up axis selector.
 * @param {HTMLElement} container - The root DOM element containing the selector elements.
 * @param {string} axis - Axis name (x, y, z, color)
 * @param {Object} settings - Axis settings (will be updated)
 * @param {string} plotType - Either 'cells' or 'genes'
 * @param {Object} datasetStructure - Dataset structure as returned from DataManager
 * @param {{consumer: string, roles: string[], aggregate?: boolean, numeric?: boolean, aggLabel?: Function}} use - the panel type the
 *   selects belong to and the roles the source fills (['x'], ['color']): the type menu lists what that consumer accepts for them
 */
export function setupAxisSelector(container, axis, settings, plotType, datasetStructure, { consumer, roles, aggregate = false, numeric = false, aggLabel = null, grouping = false, tables = false }) {
    // A hidden z row (3D off) has no setting: nothing to fill. Turning 3D on makes the setting and fills the row then
    if (!settings) return;
    const $container = jQuery(container);
    const $typeSelect = $container.find(`.axis-type-select[data-axis="${axis}"]`);
    const $keySelect = $container.find(`.axis-key-select[data-axis="${axis}"]`);
    const $columnSelect = $container.find(`.axis-column-select[data-axis="${axis}"]`);
  
    if (!$typeSelect.length || !$keySelect.length || !$columnSelect.length) {
      console.error(`Missing select elements for ${axis} axis`);
      return;
    }
    // an axis row of a plot picks sets in its item picker (utils/axis-aggregate.js): only where the consumer has some
    const sets = aggregate && aggregateProviders(consumer, roles, numeric).length > 0;
    // `numeric`: a row that takes a number per cell lists no grouping; `aggLabel(setting)`: what the aggregation button of the row's set is called
    // `grouping`: the row has the `grouping` entry (UX 4.6, a Cell Plot's and a Count Plot's), for a row that takes groups, not a number;
    // `tables`: that entry also lists the cell tables (a Count Plot's)
    const use = { consumer, roles, aggregate: sets, numeric, aggLabel, grouping: sets && grouping && !numeric, tables: !!tables };
    $keySelect[0].__aggregate = sets;
    $columnSelect[0].__aggregate = sets;
    $columnSelect[0].__row = { settings, axis, plotType, use, structure: datasetStructure };
    fillTypeSelect($typeSelect[0], typeChoices(plotType, roles, use.grouping));
    
    // Show loading indicators while initializing
    showDropdownLoading($keySelect);
    showDropdownLoading($columnSelect);
  
    // Initialize if completely empty
    if (!settings.type) {
      // Default to 'none' for color, otherwise varm/obsm when present, else var/obs
      settings.type = axis === 'color' ? 'none' : defaultAxisType(plotType, datasetStructure);
    }
    
    // Initialize other required fields
    settings.key = settings.key || '';
    settings.column = settings.column || '';
    
    // Set the UI value
    $.setSelectValue($typeSelect, sets ? displayTypeIn(settings, use) : settings.type, false);
  
    // Populate dropdowns which will replace loading indicators
    // A Cell Plot above the large-plot threshold draws axes from numbers only: label columns
    // are listed greyed, and are not taken as the key when the type changes (large-plot-controls.js)
    const large = plotType === 'cells' && (axis === 'x' || axis === 'y')
      && (DataManager.getCells() || []).length > largeThreshold(Config.DEFAULTS);
    $keySelect[0].__blockedKeys = large && settings.type === 'obs' ? textObsColumns(datasetStructure) : null;
    $keySelect[0].dataset.keyType = settings.type;
    populateKeySelector(settings, $keySelect[0], datasetStructure, use);
    limitTextAxisOptions($keySelect[0], large, textObsColumns(datasetStructure));
    populateColumnSelector(settings, $columnSelect[0], axis, plotType, datasetStructure, use);
    limitSetOptions($columnSelect[0], large || (plotType === 'cells' && axis === 'z' && (DataManager.getCells() || []).length > largeThreshold(Config.DEFAULTS)), axis);
    setTimeout(() => syncSelectTitles(), 60);
    
    // Add or update the refocus and lock buttons for layer, obsp, and varp types
    const $axisSelector = $columnSelect.closest('.axis-selector');
    if ($axisSelector.length) {
      // Check if the type requires the special buttons
      const needsSpecialButtons = ['layer', 'obsp', 'varp'].includes(settings.type);
      
      // Get existing buttons container if it exists
      let $buttonsContainer = $axisSelector.find(`.axis-special-buttons-${axis}`);
      
      // If container exists but buttons not needed, remove it
      if ($buttonsContainer.length && !needsSpecialButtons) {
        $buttonsContainer.remove();
        return;
      }
      
      // If buttons are needed but container doesn't exist, create it
      if (needsSpecialButtons && !$buttonsContainer.length) {
        $buttonsContainer = $.createElement('div', {
          class: `axis-special-buttons-${axis}`
        });
        
        // Create refocus button
        // Classes + data-axis, not ids: 'refocus-x' / 'lock-color' repeated in
        // every plot panel on the page (duplicate DOM ids)
        const $refocusButton = $.createElement('button', {
          class: 'btn btn-sm btn-outline-secondary axis-refocus-btn',
          title: 'Refocus to current selection',
          'data-axis': axis,
          'data-type': settings.type
        }, '<i class="fas fa-crosshairs"></i>');
        $buttonsContainer.append($refocusButton);
        
        // Create lock button
        const $lockButton = $.createElement('button', {
          class: 'btn btn-sm btn-outline-secondary axis-lock-btn',
          'data-axis': axis,
          'data-type': settings.type
        });
        $buttonsContainer.append($lockButton);
        
        // Add container to DOM
        $axisSelector.append($buttonsContainer);
      } 
      
      // If buttons are needed and container exists, update button properties
      if (needsSpecialButtons && $buttonsContainer.length) {
        // Initialize the locked state if not already set
        if (settings.locked === undefined) {
          settings.locked = false;
        }
        
        // Get references to buttons
        const $refocusButton = $buttonsContainer.find('.axis-refocus-btn');
        const $lockButton = $buttonsContainer.find('.axis-lock-btn');
        
        // Update data type attribute for both buttons
        if ($refocusButton.length) {
          $refocusButton.attr('data-type', settings.type);
        }
        
        if ($lockButton.length) {
          $lockButton.attr('data-type', settings.type);
          
          // Apply the right classes based on locked state
          $.updateButtonState($lockButton, settings.locked, 'btn-primary active', 'btn-outline-secondary');
          
          // Update title and icon
          if (settings.locked) {
            $lockButton.attr('title', 'Unlock (follow focused element)');
            $lockButton.html('<i class="fas fa-lock"></i>');
          } else {
            $lockButton.attr('title', 'Lock (keep current selection)');
            $lockButton.html('<i class="fas fa-lock-open"></i>');
          }
        }
        
        // Show refocus button if locked and there's a different focus available
        if ($refocusButton.length) {
          const shouldShowRefocus = settings.locked && (
            (settings.type === 'layer' && plotType === 'cells' && DataManager.getFocusedGene() && DataManager.getFocusedGene() !== settings.column) ||
            (settings.type === 'layer' && plotType === 'genes' && DataManager.getFocusedCell() && DataManager.getFocusedCell() !== settings.column) ||
            (settings.type === 'obsp' && DataManager.getFocusedCell() && DataManager.getFocusedCell() !== settings.column) ||
            (settings.type === 'varp' && DataManager.getFocusedGene() && DataManager.getFocusedGene() !== settings.column)
          );
          
          $.showHide($refocusButton, shouldShowRefocus, 'inline-flex');
        }
      }
    }
  
    console.log(`Axis '${axis}' setup complete with type='${settings.type}' key='${settings.key}' and column='${settings.column}'`);
}

/**
 * Which colour-toolbar controls apply to which colour type, by element id
 * prefix (the panel id is appended).
 *
 * Hide NaN acts on categorical colours too (points with no category), and
 * Equal aspect is about the axes, not the colour. The categorical branch used
 * to hide the whole toolbar, so both were unreachable there: a Hide NaN left
 * on from a numerical colour or a restored view kept hiding points that the
 * user could not show again from that panel.
 */
export const COLOR_TOOLBAR_CONTROLS = Object.freeze({
  numerical: Object.freeze(['center-colormap', 'reverse-colormap', 'lock-range', 'hide-outliers',
    'hide-nan', 'equal-aspect', 'sort-by-color', 'log-color', 'log-floor']),
  categorical: Object.freeze(['hide-nan', 'equal-aspect'])
});

/**
 * Show exactly the toolbar controls that apply to `colorType`. A shown control
 * gets no inline display, so the layout in styles.css places it.
 */
function applyColorToolbar($container, colorType, id) {
  const shown = COLOR_TOOLBAR_CONTROLS[colorType] || [];
  for (const name of COLOR_TOOLBAR_CONTROLS.numerical) {
    const $el = $container.find(`#${name}-${id}`);
    if (!$el.length) continue;
    $el.attr('style', shown.includes(name) ? '' : 'display: none !important');
  }
}

/** The source type a plot's colour reads now, or null. */
function colourTypeOf(id) {
  const plot = typeof window !== 'undefined' && window.PanelManager ? window.PanelManager.getPanel(id) : null;
  const colour = plot && typeof plot.getConfig === 'function' ? plot.getConfig().color : null;
  return colour && colour.type ? colour.type : null;
}

/**
 * Updates the visibility of color controls based on the current color type,
 * using elements within the provided container.
 *
 * @param {HTMLElement} container - The container element that holds the color control elements.
 * @param {string} colorType - The type of color control ('numerical', 'categorical', or 'none').
 * @param {string|number} id - The unique identifier used for element IDs.
 */
export function updateColorControlsVisibility(container, colorType, id) {
  const $container = jQuery(container);
  const $colorRangeContainer = $container.find(`#color-range-container-${id}`);
  const $colorScaleSelect = $container.find(`#color-scale-${id}`);
  const $categoryPaletteSelect = $container.find(`#category-palette-${id}`);
  const $colorMinInput = $container.find(`#color-min-${id}`);
  const $colorMaxInput = $container.find(`#color-max-${id}`);
  const $colorMinSlider = $container.find(`#color-min-slider-${id}`);
  const $colorMaxSlider = $container.find(`#color-max-slider-${id}`);
  const $numericalLabel = $container.find(`#numerical-color-label-${id}`);
  const $categoricalLabel = $container.find(`#categorical-color-label-${id}`);

  const $colorMinSliderContainer = $colorMinSlider.closest('.color-min-slider-container');
  const $colorMaxSliderContainer = $colorMaxSlider.closest('.color-max-slider-container');

  if (!$colorRangeContainer.length) return;

  // The controls grid drops the Colour group's area when it is hidden (styles.css)
  const grid = $colorRangeContainer[0]?.closest?.('.ctl-grid');
  if (grid) grid.classList.toggle('ctl-no-colour', colorType !== 'numerical' && colorType !== 'categorical');

  if (colorType === 'numerical') {
    // Show numerical color controls
    $colorRangeContainer.css('display', '');
    $.showHide($colorScaleSelect, true, '');
    $.showHide($container.find(`#color-scale-picker-${id}`), true, '');
    $.showHide($categoryPaletteSelect, false);
    $.showHide($container.find(`#category-palette-picker-${id}`), false);
    $.showHide($numericalLabel, true, '');
    $.showHide($categoricalLabel, false);
    $.showHide($colorMinInput, true, '');
    $.showHide($colorMaxInput, true, '');
    $.showHide($colorMinSlider, true, '');
    $.showHide($colorMaxSlider, true, '');
    
    // Show slider containers with Min/Max labels
    $.showHide($colorMinSliderContainer, true, '');
    $.showHide($colorMaxSliderContainer, true, '');
    
    // Every toolbar control applies to a numerical colour
    applyColorToolbar($container, 'numerical', id);
    
    // Show the entire color range inputs section
    const $colorRangeInputs = $container.find('.color-range-inputs');
    $.showHide($colorRangeInputs, true, '');
    
  } else if (colorType === 'categorical') {
    // Show categorical color controls
    $colorRangeContainer.css('display', '');
    $.showHide($colorScaleSelect, false);
    $.showHide($container.find(`#color-scale-picker-${id}`), false);
    
    $.showHide($categoryPaletteSelect, true, '');
    $.showHide($container.find(`#category-palette-picker-${id}`), true, '');
    // the first option says where its colours come from: a source's own (a grouping's), else the dataset's uns
    const paletteMenu = $categoryPaletteSelect[0];
    if (paletteMenu) {
      const grouping = !!paletteLabelOf(colourTypeOf(id));
      paletteMenu.dataset.paletteGrouping = grouping ? '1' : '';
      setPaletteFirst(paletteMenu, grouping ? 'grouping' : (paletteMenu.dataset.paletteSource === 'dataset' ? 'dataset' : 'default'));
    }
    
    $.showHide($colorMinInput, false);
    $.showHide($colorMaxInput, false);
    $.showHide($colorMinSlider, false);
    $.showHide($colorMaxSlider, false);
    
    // Hide slider containers with Min/Max labels
    $.showHide($colorMinSliderContainer, false);
    $.showHide($colorMaxSliderContainer, false);
    
    // Only the controls that apply to categories: Hide NaN, Equal aspect
    applyColorToolbar($container, 'categorical', id);
    
    // Hide the entire color range inputs section
    const $colorRangeInputs = $container.find('.color-range-inputs');
    $.showHide($colorRangeInputs, false);
    
    // Show/hide labels
    $.showHide($numericalLabel, false);
    $.showHide($categoricalLabel, true, '');
    
  } else {
    // For 'none' type, hide the entire color controls
    $.showHide($colorRangeContainer, false);
  }
}

/**
 * Show the panel's point size and opacity: the log-scale tracks and the
 * number boxes beside them. A value outside a track's range (e.g. size 0.1
 * from an older link) pins the thumb to that end; the box shows it as is.
 */
export function showPointStyle(id, settings) {
  const show = (name, scale, value, auto, what, note = '') => {
    const tip = (auto ? `${what}: auto, follows the number of points drawn, after subset and filters; in view when zoomed (not the panel size)` : `${what} (set)`) + note;
    const $slider = jQuery(`#${name}-${id}`);
    if ($slider.length) $slider.val(trackValue(scale, value)).attr('title', `${tip} (log scale)`);
    const $input = jQuery(`#${name}-input-${id}`);
    if ($input.length) $input.val(value).toggleClass('is-auto', !!auto).attr('title', tip);
    const $auto = jQuery(`#${name}-auto-${id}`);
    if ($auto.length) {
      $auto.toggleClass('active', !!auto).attr('aria-pressed', String(!!auto)).attr('title', auto
        ? `${what} is automatic: it follows the number of points drawn, after subset and filters; in view when zoomed, not the panel size${note}`
        : `Make the ${what.toLowerCase()} automatic again: follow the number of points drawn (in view when zoomed)${note}`);
    }
  };
  show('point-size', pointSizeScale, settings.pointSize, settings.autoPointSize, 'Marker size');
  // 3D: automatic opacity is 1 (utils/point-style.js); a chosen one is kept, with this warning
  show('point-opacity', opacityScale, settings.pointOpacity, settings.autoPointOpacity, 'Marker opacity',
    settings.z ? '. In 3D, overlapping translucent points blend by depth, whichever is drawn first; only where the browser lacks float render targets do they blend in draw order, and the plot says so (automatic is 1)' : '');
}

/**
 * The "Strong on top" toggle: disabled in 3D, where depth decides which
 * points are in front (plot-make.js colorSortApplies), and shown with its
 * 2D state, which applies again when the plot returns to 2D.
 */
export function showColorSortControl(id, settings) {
  const $button = jQuery(`#sort-by-color-${id}`);
  if (!$button.length) return;
  const is3D = !!settings.z;
  $button.prop('disabled', is3D).attr('title', is3D
    ? 'In 3D, depth decides which points are in front'
    : 'Draw the largest |colour| values on top');
  $.updateButtonState($button, settings.sortByColor !== false);
}

/**
 * The Map menu's button: the map as drawn, low on the left, Reverse included (ui/map-picker.js, stops by name from
 * utils/color-scales.js). The Reverse button's tooltip says which way a sequential map now runs.
 */
export function showScalePreview($container, id, settings) {
  const direction = scaleDirection(settings.colorScale, settings.colorReversed);
  $container.find(`#reverse-colormap-${id}`).attr('title', direction
    ? `Flip the map end for end (now ${direction}, low to high)` : 'Flip the map end for end');
  const host = ($container.find(`#color-scale-picker-${id}`)[0]) || document.getElementById(`color-scale-picker-${id}`);
  if (host && host._mapPicker) host._mapPicker.set({ value: settings.colorScale, reversed: !!settings.colorReversed });
}

/**
 * The scales of the colour min and max sliders (slider-scales.js), or null
 * when no value is finite. Both move in quantile space; centred at 0 they
 * move over |value|, the min thumb mirrored, so min = -max position for
 * position as the centring handlers require.
 */
export function colorSliderScales(values, centered) {
  if (!centered) {
    const scale = quantileScale(values);
    return scale && { min: scale, max: scale };
  }
  const abs = quantileScale(values, { transform: Math.abs });
  return abs && { min: mirroredScale(abs), max: abs };
}

/** Whether the user's focus is on this slider's thumb. */
const isBeingMoved = ($slider) => !!$slider[0] && document.activeElement === $slider[0];

/** Put a colour min/max thumb on `value`; outside the data it pins to an end. */
export function showColorBound($slider, value, side) {
  const scale = $slider.data('scale');
  // a redraw leaves the thumb where the user put it when it already stands for this value; a typed or loaded value places it
  if (scale && thumbHolds(scale, $slider.val(), value)) return;
  $slider.val(scale ? trackValue(scale, value, side) : value);
}

/**
 * Give the colour sliders their scales and show settings.colorMin/colorMax
 * on them and in the number boxes. A constant column has nothing to slide
 * over: the sliders are disabled, the boxes still take a typed range.
 */
function showColorRange($container, id, scales, settings) {
  const $colorMinSlider = $container.find(`#color-min-slider-${id}`);
  const $colorMaxSlider = $container.find(`#color-max-slider-${id}`);
  const $colorMinInput = $container.find(`#color-min-${id}`);
  const $colorMaxInput = $container.find(`#color-max-${id}`);
  if ($colorMinSlider.length && $colorMaxSlider.length) {
    $colorMinSlider.data('scale', scales.min);
    $colorMaxSlider.data('scale', scales.max);
    $colorMinSlider.attr({ min: 0, max: SLIDER_STEPS, step: 1 }).prop('disabled', !!scales.max.constant);
    $colorMaxSlider.attr({ min: 0, max: SLIDER_STEPS, step: 1 }).prop('disabled', !!scales.max.constant);
    // a thumb the user is moving stays where it is: the redraw of an earlier step must not take it back
    if (!isBeingMoved($colorMinSlider)) showColorBound($colorMinSlider, settings.colorMin, 'low');
    if (!isBeingMoved($colorMaxSlider)) showColorBound($colorMaxSlider, settings.colorMax, 'high');
  }
  if ($colorMinInput.length) $colorMinInput.val(colorBoundText(settings, settings.colorMin, scales.min));
  if ($colorMaxInput.length) $colorMaxInput.val(colorBoundText(settings, settings.colorMax, scales.max));
}

/**
 * Updates the color slider UI controls based on current settings.
 *
 * For numerical data the sliders move over percentiles of data.color (an
 * Array or a typed array; slider-scales.js samples a long one), while
 * settings and the number boxes keep colour values:
 *   - If settings.lockColorRange is false, resets the range to the data's
 *     min and max.
 *   - During first load (a restored link or session) or with a locked range,
 *     keeps the provided colorMin/colorMax and fills a missing one from the data.
 *
 * @param {HTMLElement} container - The container element that holds the color controls.
 * @param {Object} data - The data object (data.color: the coloured values).
 * @param {Object} settings - The plot settings object. Should include centeringActive, lockColorRange, colorMin, colorMax.
 * @param {string|number} id - Unique identifier used to construct element selectors.
 * @param {boolean} isFirstLoad - Flag indicating if this is the first load of the panel.
 */
export function updateColorSliderUI(container, data, settings, id, isFirstLoad = false) {
  const $container = jQuery(container);

  // If centering is active, apply it; the button says what is drawn
  if (settings.centeringActive) {
    applyCentering(container, data, settings, id);
    showCenterButton($container, id, settings);
    return;
  }
  if (!data || !data.color || typeof data.color === 'string') return;
  const scales = colorSliderScales(data.color, false);
  if (!scales) return;
  const dataMin = scales.max.min, dataMax = scales.max.max;

  if (!settings.lockColorRange && !isFirstLoad) {
    settings.colorMin = dataMin;
    settings.colorMax = dataMax;
  } else {
    // First load (e.g. a restored deep link or session) or a locked
    // range: keep the provided values, but fill a missing one from the
    // data -- that is what the plot itself does for cmin/cmax
    // (plot-make.js), so the settings now say what is drawn.
    if (settings.colorMin == null) settings.colorMin = dataMin;
    if (settings.colorMax == null) settings.colorMax = dataMax;
    if (settings.lockColorRange) drawLockedRange(settings, dataMin, dataMax);
  }
  showCenterButton($container, id, settings);
  // Show them in the boxes too, not only on the sliders: the boxes would
  // otherwise keep the template's "0" and "100" after a restore whose
  // config had no colorMin/colorMax, while the plot is coloured over the
  // data range.
  showColorRange($container, id, scales, settings);
}

/**
 * Applies centering to the color scale.
 *
 * If centering is active, finds the absolute maximum among the valid color
 * values and, unless the range is locked, sets colorMin to -absMax and
 * colorMax to absMax. The sliders then move over percentiles of |value|,
 * the min slider mirrored (colorSliderScales).
 *
 * @param {HTMLElement} container - The container element holding the color controls.
 * @param {Object} data - The data object (data.color: the coloured values).
 * @param {Object} settings - The settings object (must include settings.centeringActive).
 * @param {string|number} id - Unique identifier used for element selectors.
 */
export function applyCentering(container, data, settings, id) {
  if (!data || !data.color || typeof data.color === 'string') return;
  if (!settings.centeringActive) return;
  const scales = colorSliderScales(data.color, true);
  if (!scales) return;
  const absMax = scales.max.max;

  // Not locked: the data's symmetric range. Locked: the locked limits'
  // (drawLockedRange), the limits kept for when Center goes off.
  if (!settings.lockColorRange) {
    settings.colorMin = -absMax;
    settings.colorMax = absMax;
  } else {
    const plain = colorSliderScales(data.color, false).max;
    drawLockedRange(settings, plain.min, plain.max);
  }
  showColorRange(jQuery(container), id, scales, settings);
}

/**
 * Draw a locked range under Log and Center at 0 (array-stats.js
 * lockedColorRange). The limits as typed are kept in
 * settings.colorLockedLimits (data units, so Log does not change them; saved
 * with the panel) while the drawn range differs from them, and dropped once
 * it is them again. Center at 0 keeps them as it starts; Log as it is
 * clicked (listeners.js).
 * @param {number} dataMin - the data's low end, drawn units
 * @param {number} dataMax - the data's high end, drawn units
 */
export function drawLockedRange(settings, dataMin, dataMax) {
  const log = !!(settings.color && settings.color.log);
  if (!settings.colorLockedLimits) {
    if (!settings.centeringActive) return;
    settings.colorLockedLimits = [colorBoundToData(settings.colorMin, log), colorBoundToData(settings.colorMax, log)];
  }
  const { min, max, exact } = lockedColorRange(settings.colorLockedLimits,
    { log, centred: !!settings.centeringActive, floor: dataMin, top: dataMax });
  settings.colorMin = min;
  settings.colorMax = max;
  if (exact) delete settings.colorLockedLimits;
}

/**
 * The Center at 0 button's state and tooltip. On a locked range it says the
 * range drawn and the limits kept; a locked range of 0 to 0 has nothing to
 * centre and disables it (while off). Under Log it centres log10 values.
 */
export function showCenterButton($container, id, settings) {
  const on = !!settings.centeringActive, locked = !!settings.lockColorRange;
  const log = !!(settings.color && settings.color.log);
  const text = v => colorBoundText(settings, v);
  const range = `${text(settings.colorMin)} to ${text(settings.colorMax)}`;
  const kept = settings.colorLockedLimits;
  const keptText = kept ? `locked limits ${formatRangeValue(kept[0])} to ${formatRangeValue(kept[1])}` : '';
  // the boxes show what is drawn; their tooltip, the limits kept
  for (const which of ['min', 'max']) {
    $container.find(`#color-${which}-${id}`).attr('title', kept
      ? `Drawn ${range}; ${keptText} come back when ${on ? 'Center at 0' : 'Log'} is off` : '');
  }
  const $button = $container.find(`#center-colormap-${id}`);
  if (!$button.length) return;
  const nothing = locked && !on && settings.colorMin === 0 && settings.colorMax === 0;
  let title;
  if (nothing) title = `Nothing to centre: the locked range is ${range}. Change Min/Max or unlock the range`;
  else if (on && locked) title = `Centred on the locked range: ${range}`
    + (kept ? ` (${keptText} come back when Center at 0 is off)` : '') + ' - click to disable';
  else if (on) title = 'Centering active - click to disable';
  else title = 'Center color scale at 0';
  if (log) title += '. Under Log: log10 0, i.e. symmetric in decades around 1';
  $.updateButtonState($button, on);
  $button.prop('disabled', nothing).attr('title', title);
}

/**
 * Updates the table filter select dropdown with available tables
 * @param {HTMLElement} container - The container element that holds the select
 * @param {string} id - The panel ID
 * @param {string} entityType - 'cells' or 'genes'
 * @param {string|null} value - Optional value to set the select to
 */
export function updateTableFilterSelect(container, id, entityType, value = null) {
  const $container = jQuery(container);
  
  // The ID in the DOM may include a prefix like "cell-plot-" or "gene-plot-"
  // First try looking for the table filter dropdown directly using the exact id
  let $tableFilterSelect = $container.find(`#table-filter-${id}`);
  
  // If not found, try a more flexible selector that matches the class
  if (!$tableFilterSelect.length) {
    $tableFilterSelect = $container.find('.table-filter-select');
  }
  
  // If still not found, try looking for any dropdown containing "table-filter"
  if (!$tableFilterSelect.length) {
    $tableFilterSelect = $container.find('select[id*="table-filter"]');
  }
  
  // Log a warning but continue processing
  if (!$tableFilterSelect.length) {
    console.warn(`Table filter select not found for panel ${id} - searched in container:`, $container);
  }
  
  // Get all table panels from PanelManager
  const tableType = entityType === 'cells' ? 'cell-table' : 'gene-table';
  const tablePanels = window.PanelManager ? window.PanelManager.getPanelsByType(tableType) : [];
  // a gene signature filters genes like a gene table does: its genes are its recipe
  if (entityType !== 'cells' && window.PanelManager) {
    tablePanels.push(...window.PanelManager.getPanelsByType('gene-signature'));
  }
  
  // Can't proceed if no dropdown and no table panels
  if (!$tableFilterSelect.length && (!tablePanels || !tablePanels.length)) {
    return;
  }
  
  // Update the dropdown if found
  if ($tableFilterSelect.length) {
    // Get the current selection
    const currentValue = value || $tableFilterSelect.val();
    
    // Clear all options except the first one (None)
    $tableFilterSelect.find('option:not([value="none"])').remove();
    
    // Add options for each table panel
    tablePanels.forEach(panel => {
      const panelId = panel.getId();
      const title = panel.getTitle();
      const $option = jQuery('<option></option>')
        .val(panelId)
        .text(title);
        
      $tableFilterSelect.append($option);
    });
    
    // Check if the current table filter is still available
    const isCurrentTableAvailable = currentValue && 
      currentValue !== 'none' && 
      $tableFilterSelect.find(`option[value="${currentValue}"]`).length > 0;
    
    if (isCurrentTableAvailable) {
      // Keep the same table selected if still available
      $tableFilterSelect.val(currentValue);
    } else {
      // Default to None if previous table is no longer available
      $tableFilterSelect.val('none');
      
      // Get panel to call onDataUpdate if needed
      // Only when a table was really selected and is gone: re-selecting
      // 'none' over 'none' changed nothing, but asked every plot for an
      // update, and a large plot redraws on any update. That was a second
      // full draw of every large plot right after its first (+2.7 s at 50M
      // cells by gene, v0.3.0).
      const panel = window.PanelManager ? window.PanelManager.getPanel(id) : null;
      if (panel && panel.onDataUpdate && currentValue && currentValue !== 'none') {
        // store new tableFilter in settings of the panel
        panel.setConfig({ tableFilter: 'none' });
        // Call onDataUpdate with tableChanged event, passing empty data to avoid issues with id property
        panel.onDataUpdate('tableChanged', {});
      }
    }
    
    console.log(`Updated table filter dropdown for panel ${id} with ${tablePanels.length} table options`);
  } else {
    // If dropdown not found but we have panel data, try to update settings directly
    const panel = window.PanelManager ? window.PanelManager.getPanel(id) : null;
    if (panel) {
      // Get the current settings
      const settings = panel.getConfig ? panel.getConfig() : {};
      if (settings) {
        // Check if the current table filter is still available
        const currentTableFilter = settings.tableFilter;
        const tableIds = tablePanels.map(panel => panel.getId());
        const isCurrentTableAvailable = currentTableFilter && 
          currentTableFilter !== 'none' && 
          tableIds.includes(currentTableFilter);
        
        if (!isCurrentTableAvailable && currentTableFilter && currentTableFilter !== 'none') {
          // Reset to 'none' since the table is no longer available
          settings.tableFilter = 'none';
          console.log(`Reset table filter for panel ${id} to 'none'`);
          
          // Call onDataUpdate with tableChanged event if available
          if (panel.onDataUpdate) {
            panel.setConfig({ tableFilter: 'none' });
            // Pass empty data object to avoid null reference issues
            panel.onDataUpdate('tableChanged', {});
          }
        }
      }
    }
  }
}


/** Fill a select with a provider's third menu (subKeyMenu): graded entries, an impossible one disabled with its reason. */
function fillSubKeySelect(select, built) {
  fillChoiceSelect(select, built.options.map(o => ({ value: o.value, text: o.text, disabled: !!o.disabled, title: o.title || '', alt: o.alt || '' })), built.chosen);
}

/** Fill a provider's layer select (layerMenu) for what the setting holds. */
function fillLayerSelect(select, provider, settings) {
  const built = provider.layerMenu(settings);
  select.hidden = !built;
  select.disabled = !built;
  if (built) fillChoiceSelect(select, built.options, built.chosen);
}

/**
 * The layer select after a column select, made when a provider has layers (`layerMenu`) and removed when not. A
 * change of it is a change of the pair: it is handed to the column select's own listeners (the plot's, the count
 * plot's), which call takeSubKey, so every consumer of the axis selects takes it without a listener of its own.
 * @param {HTMLSelectElement} columnSelect
 * @param {Object|null} provider
 * @returns {HTMLSelectElement|null}
 */
function layerSelectFor(columnSelect, provider) {
  let select = columnSelect.__layerSelect || null;
  if (!provider) {
    if (select) { select.remove(); columnSelect.__layerSelect = null; }
    return null;
  }
  if (!select) {
    select = document.createElement('select');
    select.className = 'form-select form-select-sm axis-layer-select';
    select.dataset.axis = columnSelect.dataset.axis || '';
    const named = columnSelect.getAttribute('aria-label');
    select.setAttribute('aria-label', named ? named.replace(/column$/, 'layer') : 'Layer');
    select.addEventListener('change', () => {
      columnSelect.__touched = 'layer';
      columnSelect.dispatchEvent(new Event('change', { bubbles: true }));
    });
    columnSelect.__layerSelect = select;
  }
  if (select.previousElementSibling !== columnSelect) columnSelect.after(select);
  return select;
}

/** Say once, beside the selects, that the other select moved ("Layer changed to logged: ..."); '' clears it. */
export function sayPair(columnSelect, text) {
  const selector = columnSelect.closest('.axis-selector') || columnSelect.parentNode;
  if (!selector) return;
  let note = selector.nextElementSibling && selector.nextElementSibling.classList.contains('axis-pair-note') ? selector.nextElementSibling : null;
  if (!text) { if (note) note.remove(); return; }
  if (!note) {
    note = document.createElement('div');
    note.className = 'axis-pair-note form-text';
    note.setAttribute('role', 'status');
    selector.after(note);
  }
  note.textContent = text;
}

/**
 * A choice in a provider's method or layer select, as the setting stores it: the method in `column`, the layer beside
 * it. The select the user touched wins (the layer select marks itself, layerSelectFor); the other moves only when its
 * value became impossible, and the move is said once beside the selects.
 * @param {Object} settings - the axis setting, rewritten in place
 * @param {HTMLSelectElement} select - its column (method) select
 * @returns {boolean} whether the setting changed
 */
export function takeSubKey(settings, select) {
  const provider = getSource(settings.type);
  const touched = select.__touched === 'layer' ? 'layer' : 'method';
  select.__touched = null;
  if (!provider || !provider.subKeyMenu) return false;
  const layerSelect = select.__layerSelect || null;
  if (provider.settingAfter) {
    // a provider whose selects are a cell choice and a layer, with the statistic in the aggregation button (a group's statistic): it says what each touch writes
    const value = touched === 'layer' ? layerSelect.value : select.value;
    const next = provider.settingAfter(settings, touched === 'method' ? 'column' : touched, value);
    if (!next) return false;
    const { say, ...fields } = next;
    let changed = false;
    for (const [field, to] of Object.entries(fields)) {          // undefined removes a field
      if (JSON.stringify(settings[field]) === JSON.stringify(to)) continue;
      changed = true;
      if (to === undefined) delete settings[field]; else settings[field] = to;
    }
    fillSubKeySelect(select, provider.subKeyMenu(settings));
    if (layerSelect) fillLayerSelect(layerSelect, provider, settings);
    sayPair(select, say || '');
    return changed;
  }
  if (provider.pairAfter && layerSelect) {
    const value = touched === 'layer' ? layerSelect.value : select.value;
    const next = provider.pairAfter(settings, touched, value);
    const changed = settings.column !== next.column || (settings.layer || '') !== (next.layer || '');
    settings.column = next.column;
    if (next.layer) settings.layer = next.layer; else delete settings.layer;
    fillSubKeySelect(select, provider.subKeyMenu(settings));
    fillLayerSelect(layerSelect, provider, settings);
    sayPair(select, next.say);
    return changed;
  }
  const built = provider.subKeyMenu(settings);
  const picked = built && built.options.find(o => o.value === select.value);
  if (!picked) return false;
  settings.column = picked.column;
  if (picked.layer) settings.layer = picked.layer; else delete settings.layer;
  return true;
}

/** Every axis select says its full text when hovered: a narrow panel cuts the visible one. */
function syncSelectTitles(root = document) {
  for (const select of root.querySelectorAll('.axis-selector select')) {
    const text = select.selectedOptions && select.selectedOptions[0] ? select.selectedOptions[0].textContent : '';
    // a select that says why it cannot change keeps that (a cell grouping reads no layer)
    if (select.dataset.reason) { if (select.title !== select.dataset.reason) select.title = select.dataset.reason; continue; }
    if (text && select.title !== text) select.title = text;
  }
}
if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
  // sources were added, removed or renamed, or what one offers changed
  document.addEventListener('annzarro:panels-changed', () => refreshSourceMenus());
  document.addEventListener('change', (e) => {
    const select = e.target && e.target.closest ? e.target.closest('.axis-selector select') : null;
    // the row is found now: the select may be gone in 60 ms (a score's layer select, when the type changes)
    const row = select ? select.closest('.axis-selector') : null;
    const root = row ? row.parentNode : null;
    if (root) setTimeout(() => syncSelectTitles(root), 60);
  });
}
