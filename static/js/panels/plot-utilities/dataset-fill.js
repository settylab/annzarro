/**
 * Whether a dataset has at least one entry in a matrix collection (obsm/varm).
 * @param {Object} datasetStructure - Structure of the loaded dataset
 * @param {string} collection - 'obsm' or 'varm'
 * @returns {boolean}
 */
function hasMatrixEntries(datasetStructure, collection) {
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

/** The keys the dataset lists for a source type, as the key menu shows them: more than ten are sorted. */
// export-unused-ok: held by the Node tests
export function keyList(type, structure) {
  let keys;
  if (type === 'obs' || type === 'var') keys = structure?.[type]?.columns || Object.keys(structure?.[type] || {});
  else if (type === 'obsm') keys = Object.keys(structure?.obsm?.dataframes || {});
  else if (type === 'layer') keys = layerKeys(structure);
  else keys = structure?.[type]?.keys || [];
  return keys.length > 10 ? [...keys].sort((a, b) => a.localeCompare(b)) : keys;
}

/** The first key a menu offers when none is chosen: for an annotation, not `_index` and not a blocked one if there is another. */
export function firstKey(keys, blocked = null) {
  return keys.find(k => k !== '_index' && !(blocked && blocked.has(k))) || keys[0] || '';
}

/** The column a matrix axis starts on: by position (x 0, y 1, z 2), `_index` skipped; with no listed columns, the position as text. */
export function positionalColumn(axis, columns) {
  const at = { x: 0, y: 1, z: 2 }[axis] || 0;
  if (!columns.length) return String(at);
  const idx = columns[at] === '_index' && columns.length > at + 1 ? at + 1 : at;
  return columns[idx] || columns[0];
}

/**
 * What an axis row settles on for `reference` (absent, `{}`, or a type with no usable key): the type the dataset offers, the first key its menu lists, the
 * column by position. Only the dataset's own x/y types are completed (obs, var, obsm, varm); a provider's source comes back as it was, and a key the
 * dataset lacks is kept as written ("not in this dataset"). The axis rows call the same helpers for their last resort (design 0100-view-diff 12.2).
 * @param {'cells'|'genes'} plotType
 * @param {'x'|'y'|'z'} axis
 * @param {?Object} reference
 * @param {Object} structure
 * @param {?Set<string>} [blocked] - keys the menu greys out
 */
// export-unused-ok: held by the Node tests (fillFromDataset is the page's way in)
export function completeAxis(plotType, axis, reference, structure, blocked = null) {
  const ref = reference && typeof reference === 'object' ? reference : {};
  const type = ref.type || defaultAxisType(plotType, structure);
  if (!['obs', 'var', 'obsm', 'varm'].includes(type)) return reference;
  const keys = keyList(type, structure);
  const kept = ref.key && (keys.includes(ref.key) || !keyExistsInStructure(structure, ref.key));
  const key = kept ? ref.key : firstKey(keys, type === 'obs' || type === 'var' ? blocked : null);
  if (type === 'obs' || type === 'var') return { ...ref, type, key, column: '' };
  const columns = sortColumnNames(structure?.[type]?.dataframes?.[key]?.columns || []);
  const column = columns.includes(ref.column) || (!columns.length && ['0', '1', '2'].includes(ref.column)) ? ref.column : positionalColumn(axis, columns);
  return { ...ref, type, key, column };
}

/**
 * What the page picks from the dataset when a plot leaves it open: the axes, Equal aspect and the colour. One pure rule, shared by the panel (panel-ui-make.js)
 * and the "What will change" card (app/kept-filter.js), so the card predicts what opening does (design-0100-view-diff.md 11.1). No DOM, no fetch.
 */

import { layerKeys, keyExistsInStructure, sortColumnNames } from '../../utils/structure-keys.js';

// Annotation columns that are numeric in a typical scanpy/anndata object, in
// the order we would rather plot them. Used only when the matrix source is
// absent, so a dataset without varm (or obsm) still opens on something real.
const PREFERRED_ANNOTATION_AXES = {
  genes: ['means', 'mean', 'dispersions_norm', 'dispersions', 'variances_norm', 'variances',
          'mean_counts', 'total_counts', 'n_cells_by_counts', 'n_cells', 'pct_dropout_by_counts'],
  cells: ['total_counts', 'n_genes_by_counts', 'n_genes', 'n_counts', 'pct_counts_mt']
};

/**
 * Default x/y (and possibly z) axes for a new plot.
 *
 * Prefers a matrix embedding (X_umap, then X_pca, then the first entry); when
 * there is no usable one, falls back to two distinct annotation columns.
 * @param {string} plotType - Either 'cells' or 'genes'
 * @param {Object} datasetStructure - Structure of the loaded dataset
 * @returns {{x: Object, y: Object, z?: Object}|null} null when nothing usable exists
 */
// export-unused-ok: held by the Node tests (fillFromDataset is the page's way in)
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
export function fillFromDataset(plotType, settings, datasetStructure, blocked = null) {
  const isGenePlot = plotType === 'genes';
  const have = settings || {};
  const out = {};
  // TODO(gap B, view-diff): with no varm and fewer than two usable annotation columns the page still ends on var/_index for both axes (a second fallback after this rule); awaiting the design's ruling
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
  // an axis of a built plot always has a source: what neither the chooser nor the configuration gave is what the axis rows settle on (completeAxis)
  for (const axis of ['x', 'y']) {
    const now = out[axis] || have[axis];
    if (!now || !now.type || !now.key) {
      const done = completeAxis(plotType, axis, now, datasetStructure, blocked);
      if (done && done.type && done.key) out[axis] = done;
    }
  }
  return out;
}


/** The table a plot filters by once built: the written id when it names a registered table of the plot's kind, else `none` (updateTableFilterSelect calls it). */
export function settlePlotSource(tableFilter, ids) {
  return tableFilter && tableFilter !== 'none' && ids.includes(tableFilter) ? tableFilter : 'none';
}
