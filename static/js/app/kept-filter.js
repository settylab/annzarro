/**
 * "What will change" on the cards that open a view here (Open link…, Load): the view on screen against what would open, and what the user's kept
 * filter holds for other datasets (design-0100-filter-intent, F3: a view with a filter of its own replaces it, and the card says so).
 */
import { DataManager } from '../data-manager.js';
import { PanelManager } from '../panel-manager.js';
import { findDormant } from '../subset-levels.js';
import { changesFor } from '../ui/change-card.js';
import { sameDatasetPath } from '../utils/deeplink.js';
import { storableSessionStyles, isStyleOnly } from '../utils/session-style.js';
import { builtinStyle } from '../panels/plot-utilities/plot-aesthetics-menu.js';
import { fillFromDataset } from '../panels/plot-utilities/dataset-fill.js';

/** The obs columns of the open dataset as the subset dialog lists them (`_index` is not a column of the filter). */
async function columnsOfOpen() {
    const structure = await DataManager.getDatasetStructure(DataManager.getCurrentDataset());
    const info = (structure.obs && structure.obs.columns_info) || {};
    return ((structure.obs && structure.obs.columns) || []).filter(name => name !== '_index')
        .map(name => ({ name, nCategories: info[name] && typeof info[name].n_categories === 'number' ? info[name].n_categories : null }));
}

/** The tables and signatures in the order the page registered them (the registry's order, which a capture does not keep): gene tables, signatures, cell tables. */
function sourceOrder() {
    const pm = PanelManager;
    return pm ? ['gene-table', 'gene-signature', 'cell-table'].flatMap(type => pm.getPanelsByType(type).map(p => p.getId())) : undefined;
}

/**
 * @param {string} datasetPath - the dataset the view opens
 * @param {?Object} view - the view that would open
 * @param {Array} [panels] - the panels of a set with no layout
 * @param {?Object[]} keptWhere - the kept filter's conditions (the intent's `where`)
 * @param {{captureView: Function}} sessionManager - the session manager (given, so that this module loads without the page)
 * @returns {DocumentFragment}
 */
export function changesOnScreen(datasetPath, view, panels, keptWhere, sessionManager) {
    const open = DataManager.getCurrentDataset();
    const dormant = Array.isArray(keptWhere) && keptWhere.length ? async () => findDormant(keptWhere, await columnsOfOpen()) : undefined;
    // what the dataset fills into a plot that omits its axes: the page's own rule, from the open dataset's structure (cached: every open panel was built from it),
    // and only when the incoming view is for that dataset
    const fill = open && sameDatasetPath(open, datasetPath)
        ? async () => { const structure = await DataManager.getDatasetStructure(open); return (type, config) => fillFromDataset(type === 'gene-plot' ? 'genes' : 'cells', config, structure); }
        : undefined;
    return changesFor(open ? { dataset: open, view: sessionManager.captureView(), dormant, fill, sessionStyles: storableSessionStyles() || {}, siteStyle: builtinStyle(), sourceOrder: sourceOrder() } : null,
        { dataset: datasetPath, view, origin: 'view', panels: view && view.layout ? undefined : panels, styleOnly: isStyleOnly({ view }) });
}
