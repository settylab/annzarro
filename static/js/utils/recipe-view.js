/**
 * The saved view a figure's recipe carries (main.js _figureRecipe): the exported plot and the panels it is drawn from,
 * made the same from every window. A figure is handed on:
 *   - the plot, and every panel it reads, directly or through another one (utils/panel-references.js), each WHOLE but
 *     for what LEFT_OUT names: a setting nobody thought of is carried, so it never draws another picture. No other panel
 *     goes in. A table that only filters comes without its title, and without the columns its filter does not use;
 *   - the focused cell and gene only where the picture draws them or follows them;
 *   - the store by its file name and digests: no folder, no field names;
 *   - the automatic point size and opacity are what a figure is DRAWN with, not what a tile resolved for its window: the
 *     exported panel carries the values of this export (`shown`), the others stay "automatic" with no number;
 *   - the panes' pixel sizes are the window's; their percentages are the view.
 */
import { referencesOf } from './panel-references.js';
import { panelTypeFromTileId } from './deeplink.js';
import { sharedStore } from './shared-store.js';
import { getColumnKey } from './column-key.js';

const isObject = (x) => !!x && typeof x === 'object' && !Array.isArray(x);
const only = (object, keys) => Object.fromEntries(keys.filter((key) => object[key] !== undefined).map((key) => [key, object[key]]));

/**
 * What a panel's settings hold and a figure never does, at any depth: the choices remembered for other data (`history`),
 * the fields shown on hovering (`hoverInfo`), an answer given to a question (`consent`), the names kept for other
 * datasets (`namesOf`) and the rows a live panel holds by name (no saved view does: deeplink.js DERIVED_CONFIG_KEYS).
 * A panel's own bookkeeping (a key starting `_`) is no setting.
 */
// export-unused-ok: the Node test holds a panel against it
export const LEFT_OUT = Object.freeze(['history', 'hoverInfo', 'consent', 'namesOf',
    'currentEntries', 'filteredCells', 'closedSelection', 'filteredGenes']);

/** `value` without what LEFT_OUT names, copied. */
function forgetful(value) {
    if (Array.isArray(value)) return value.map(forgetful);
    if (!isObject(value)) return value;
    return Object.fromEntries(Object.entries(value).filter(([k]) => !LEFT_OUT.includes(k) && !k.startsWith('_')).map(([k, v]) => [k, forgetful(v)]));
}

/** The column keys the conditions of a table's filter name. */
function filtered(node, out = []) {
    if (!isObject(node)) return out;
    if (Array.isArray(node.criteria)) node.criteria.forEach((n) => filtered(n, out));
    else if (typeof node.origData === 'string') out.push(node.origData);
    return out;
}

/** A table that only filters: without its title and, having no search, without the columns its filter does not use. */
function onlyFilters(table) {
    delete table.title;
    // a search reads every column; without one only the columns the filter names change what passes
    if (Array.isArray(table.columns) && !table.searchText) {
        const named = filtered(table.searchBuilderConfig);
        table.columns = table.columns.filter((column) => named.includes(getColumnKey(column)));
    }
}

/** The exported panel and those it reads. */
function wanted(configs, mine) {
    const out = new Map();
    const read = new Set([mine]);                  // read for more than a filter
    const queue = configs[mine] ? [mine] : [];
    while (queue.length) {
        const id = queue.shift();
        if (out.has(id)) continue;
        const cfg = forgetful(configs[id]);
        out.set(id, cfg);
        for (const ref of referencesOf(cfg, panelTypeFromTileId(id))) {
            if (ref.remembered || !configs[ref.id]) continue;
            if (ref.via !== 'filter') read.add(ref.id);
            queue.push(ref.id);
        }
    }
    for (const [id, cfg] of out) if (!read.has(id) && /-table-/.test(id)) onlyFilters(cfg);
    return out;
}

/** The focused entities the picture draws (the highlight) or follows (an unlocked column of a matrix). */
function focus(panels, mine) {
    const need = { gene: false, cell: false };
    const type = panelTypeFromTileId(mine);
    const cfg = panels.get(mine) || {};
    if (type === 'cell-plot' && cfg.highlightFocusedCell !== false) need.cell = true;
    if (type === 'gene-plot' && cfg.highlightFocusedGene !== false) need.gene = true;
    const walk = (node, genes) => {
        if (!node || typeof node !== 'object') return;
        if (typeof node.type === 'string' && !node.locked) {
            if (node.type === 'obsp') need.cell = true;
            if (node.type === 'varp') need.gene = true;
            if (node.type === 'X' || node.type === 'layer') need[genes ? 'cell' : 'gene'] = true;
        }
        Object.values(node).forEach((v) => walk(v, genes));
    };
    for (const [id, panel] of panels) walk(panel, panelTypeFromTileId(id) === 'gene-plot');
    return need;
}

function cutConstants(constants, panels, mine) {
    if (!isObject(constants)) return undefined;
    const need = focus(panels, mine);
    const out = {};
    if (need.gene && constants.focusedGene) out.focusedGene = constants.focusedGene;
    if (need.cell && constants.focusedCell) out.focusedCell = constants.focusedCell;
    // the rows of the cells named above and of the cells a column is locked to
    const named = JSON.stringify([out.focusedCell, ...panels.values()]);
    const rows = Object.entries(constants.cellRows || {}).filter(([cell]) => named.includes(JSON.stringify(cell)));
    if (rows.length) out.cellRows = Object.fromEntries(rows);
    return out;
}

/** The tiles of the wanted panels, as they were placed; a split left with one child gives way to it. */
function cutTiles(nodes, panels) {
    const out = [];
    for (const node of nodes || []) {
        if (!isObject(node)) continue;
        if (node.type === 'tile') {
            if (panels.has(node.id)) out.push(only(node, ['type', 'id', 'controlsVisible']));
            continue;
        }
        if (node.type !== 'split') continue;
        const children = [], panes = [];
        (node.children || []).forEach((child, i) => {
            const [kept] = cutTiles([child], panels);
            if (!kept) return;
            children.push(kept);
            if (node.panes && node.panes[i]) panes.push(only(node.panes[i], ['percentage', 'controlsVisible']));
        });
        if (children.length === 1) out.push(children[0]);
        else if (children.length) out.push({ ...only(node, ['type', 'direction']), children, ...(panes.length ? { panes } : {}) });
    }
    return out;
}

/**
 * What of the data itself a figure's recipe still holds, because the picture hangs on it: a phrase for the notice at
 * the export, or null.
 * @param {Object} view - what recipeView made
 */
export function figureCarries(view) {
    const parts = [];
    const columns = [];
    const walk = (c) => { if (c && c.col) columns.push(c.col); [...((c && c.any) || []), ...((c && c.all) || [])].forEach(walk); };
    ((view && view.subset && view.subset.where) || []).forEach(walk);
    if (columns.length) parts.push(`the filter of the cells shown (${[...new Set(columns)].join(', ')})`);
    for (const [id, cfg] of Object.entries((view && view.layout && view.layout.panelConfigs) || {})) {
        if (cfg.searchText) parts.push(`a table's search text`);
        if (filtered(cfg.searchBuilderConfig).length) parts.push(`a table's filter`);
        const listed = [cfg.genes, cfg.down, cfg.subsettedCells, cfg.subsettedGenes].reduce((n, x) => n + (Array.isArray(x) ? x.length : 0), 0);
        if (listed) parts.push(`${listed} listed ${id.startsWith('cell-') && !cfg.genes ? 'cells' : 'genes'}`);
        if (Array.isArray(cfg.groupOverrides) && cfg.groupOverrides.length) parts.push('names given to groups');
    }
    const c = (view && view.constants) || {};
    if (c.focusedCell) parts.push('the focused cell');
    if (Object.keys(c.cellRows || {}).some((cell) => cell !== c.focusedCell)) parts.push('a cell a column is locked to');
    return parts.length ? [...new Set(parts)].join(', ') : null;
}

/**
 * @param {Object} view - as SessionManager.captureView makes it; it is not changed
 * @param {?string} mine - the exported panel's id
 * @param {?{pointSize?: number, pointOpacity?: number}} shown - what the export's figure was drawn with
 * @returns {Object} the view the recipe holds
 */
export function recipeView(view, mine, shown) {
    const layout = view && view.layout;
    if (!layout) return {};
    const panels = wanted(layout.panelConfigs || {}, mine);
    for (const [id, cfg] of panels) {
        const own = id === mine ? shown : null;
        if (cfg.autoPointSize) { if (own && own.pointSize !== undefined) cfg.pointSize = own.pointSize; else delete cfg.pointSize; }
        if (cfg.autoPointOpacity) { if (own && own.pointOpacity !== undefined) cfg.pointOpacity = own.pointOpacity; else delete cfg.pointOpacity; }
    }
    const out = only(view, ['v', 'annzarro']);
    const constants = cutConstants(view.constants, panels, mine);
    if (constants) out.constants = constants;
    if (view.subset !== undefined) out.subset = forgetful(view.subset);
    const type = mine ? panelTypeFromTileId(mine) : '';
    const style = view.sessionStyles && view.sessionStyles[type];
    if (isObject(style)) out.sessionStyles = { [type]: forgetful(style) };
    if (view.store) out.store = sharedStore(view.store, { folder: false });
    out.layout = { ...only(layout, ['v']), hierarchy: cutTiles(layout.hierarchy, panels),
        ...(layout.controlState ? { controlState: only(layout.controlState, [mine]) } : {}),
        panelConfigs: Object.fromEntries(panels) };
    return out;
}
