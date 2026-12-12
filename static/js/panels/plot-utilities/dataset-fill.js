/**
 * What the page picks from the dataset when a plot leaves it open: the axes, Equal aspect and the colour. One pure rule, shared by the panel (panel-ui-make.js)
 * and the "What will change" card (app/kept-filter.js), so the card predicts what opening does (design-0100-view-diff.md 11.1). No DOM, no fetch.
 */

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
export function fillFromDataset(plotType, settings, datasetStructure) {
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
  return out;
}

