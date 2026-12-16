/**
 * The plan of a staged headless export: which plots a set has, and the set with those plots closed.
 *
 * A headless export draws one plot at a time. So the set is applied with every plot (Cell Plot, Gene Plot, Cell-Gene Plot, Cell
 * Count Plot) on the closed list, where the app already keeps a panel by its id and its saved settings, and each plot is opened,
 * drawn, exported and closed in turn (app/headless.js `stage`, `unstage`). Every other panel keeps the state the set saved: a
 * table, a Gene Signature, a Cell Grouping or a Gene Set Analysis that was open is opened by the load itself and stays open, one
 * saved closed is registered closed, as a normal load does. Nothing is pressed.
 *
 * Pure: no page, no DOM. `uses` is read from the saved configurations alone (utils/panel-references.js `referencesWithin`).
 */

import { collectTileIds, panelTypeFromTileId } from './deeplink.js';
import { referencesWithin } from './panel-references.js';
import panelTypes from '../panels/panel-types.json' with { type: 'json' };

/** The panels that draw a Plotly graph and have an image export: the registry's `plot: true` (panels/panel-types.json, appendix row J18). */
export const PLOT_TYPES = Object.freeze(panelTypes.filter((t) => t.plot === true).map((t) => t.type)); // export-unused-ok: the Node test pins the four plot types

/**
 * The title a plot with none saved has when it is opened with the layout: its panel's own default. Registering a closed panel names it
 * differently ("Cell Plot 1", the closed list's unique name), and the title is in the recipe, so a staged plot is given the one the open
 * path gives it (a test compares the two for the plot types).
 */
export const OPEN_TITLES = Object.freeze({ 'cell-plot': 'Cell Plot', 'gene-plot': 'Gene Plot', 'cell-gene': 'Cell-Gene Plot 1', 'cell-count': 'Cell Count Plot 1' }); // export-unused-ok: app/headless.js stage reads it

/**
 * `hierarchy` without the tiles in `drop`: an emptied split goes, a split left with one child is that child, the sizes of the
 * rest are scaled to fill the split again.
 * @param {Array<Object>} nodes
 * @param {Set<string>} drop - tile ids
 * @returns {Array<Object>} a new forest; the input is not changed
 */
export function pruneHierarchy(nodes, drop) { // export-unused-ok: the Node test pins the layout the closed plots leave behind
    const walk = (node) => {
        if (!node || typeof node !== 'object') return null;
        if (node.type === 'tile') return drop.has(node.id) ? null : node;
        if (node.type !== 'split' || !Array.isArray(node.children)) return node;
        const kept = [];
        node.children.forEach((child, i) => {
            const out = walk(child);
            if (out) kept.push({ child: out, pane: Array.isArray(node.panes) ? node.panes[i] : null });
        });
        if (!kept.length) return null;
        if (kept.length === 1) return kept[0].child;
        const total = kept.reduce((sum, k) => sum + (k.pane && Number.isFinite(k.pane.percentage) ? k.pane.percentage : 0), 0);
        const panes = kept.map((k) => (k.pane && total > 0 && Number.isFinite(k.pane.percentage)
            ? { ...k.pane, percentage: Math.round((k.pane.percentage / total) * 1000) / 10 } : (k.pane || { percentage: 100 / kept.length })));
        return { ...node, panes, children: kept.map((k) => k.child) };
    };
    return (Array.isArray(nodes) ? nodes : []).map(walk).filter(Boolean);
}

/** `plan` cut to the panels `only` names and what they read, through what those read. The input is not changed. */
function onlyPlan(plan, only) {
    const view = (plan && plan.view) || {};
    const layout = view.layout && typeof view.layout === 'object' ? view.layout : null;
    const configs = layout && layout.panelConfigs && typeof layout.panelConfigs === 'object' ? layout.panelConfigs : {};
    const closed = (plan && plan.closedPanels) || [];
    const panels = new Map();
    const add = (id, type, config) => { if (id && !panels.has(id)) panels.set(id, { id, type: type || panelTypeFromTileId(id), config: config || {} }); };
    (layout ? collectTileIds(layout.hierarchy) : []).forEach((id) => add(id, null, configs[id]));
    Object.entries(configs).forEach(([id, config]) => add(id, null, config));
    closed.forEach((p) => add(p.id, p.type, p.config));

    const { uses } = referencesWithin([...panels.values()]);
    const kept = new Set();
    const queue = only.filter((id) => panels.has(id));
    while (queue.length) {
        const id = queue.pop();
        if (kept.has(id)) continue;
        kept.add(id);
        queue.push(...(uses.get(id) || []));
    }
    const drop = new Set([...panels.keys()].filter((id) => !kept.has(id)));
    const cut = { ...plan, closedPanels: closed.filter((p) => kept.has(p.id)) };
    if (layout) {
        cut.view = { ...view, layout: { ...layout, hierarchy: pruneHierarchy(layout.hierarchy, drop),
            panelConfigs: Object.fromEntries(Object.entries(configs).filter(([id]) => kept.has(id))) } };
    }
    return cut;
}

/**
 * @param {{datasetPath: string|null, view: Object, closedPanels: Array, legacy: boolean}} plan - from panelSetToView
 * @param {{plotTypes?: string[], only?: string[]|null}} [options] - `only`: plot ids; the plan then holds these plots and the panels
 *   they read (transitively) and no other panel of the set, open or closed (an agent's drawing opens nothing it did not ask for)
 * @returns {{plan: Object, plots: Array<{id: string, type: string, open: boolean, uses: string[], titled: boolean, config: Object}>}}
 *   `plan` is the set with its open plots moved to the closed list (the input is not changed); `plots` lists the plots
 *   in layout order, open ones first and then the closed ones in the order the set lists them; `uses` names the panels
 *   of the set (tables, groupings, signatures) that a plot reads.
 */
export function stagePlan(given, { plotTypes = PLOT_TYPES, only = null } = {}) {
    const plan = only ? onlyPlan(given, only) : given;
    const view = (plan && plan.view) || {};
    const layout = view.layout && typeof view.layout === 'object' ? view.layout : null;
    const configs = layout && layout.panelConfigs && typeof layout.panelConfigs === 'object' ? layout.panelConfigs : {};
    const openIds = layout ? collectTileIds(layout.hierarchy) : [];
    const open = new Set(openIds);

    /** every panel of the set: the layout's, then the closed ones a legacy set lists apart */
    const panels = new Map();
    const add = (id, type, config) => { if (id && !panels.has(id)) panels.set(id, { id, type: type || panelTypeFromTileId(id), config: config || {} }); };
    openIds.forEach((id) => add(id, null, configs[id]));
    Object.entries(configs).forEach(([id, config]) => add(id, null, config));
    ((plan && plan.closedPanels) || []).forEach((p) => add(p.id, p.type, p.config));

    const isPlot = (p) => plotTypes.includes(p.type);
    const plotsOpen = openIds.filter((id) => panels.has(id) && isPlot(panels.get(id)));
    const plotsClosed = [...panels.values()].filter((p) => isPlot(p) && !open.has(p.id)).map((p) => p.id);
    const { uses } = referencesWithin([...panels.values()]);

    const plots = [...plotsOpen.map((id) => [id, true]), ...plotsClosed.map((id) => [id, false])].map(([id, isOpen]) => ({
        id, type: panels.get(id).type, open: isOpen, uses: uses.get(id) || [], titled: typeof panels.get(id).config.title === 'string' && panels.get(id).config.title !== '',
        config: { ...panels.get(id).config, id }
    }));

    const dropped = new Set(plotsOpen);
    if (!layout || !dropped.size) return { plan, plots };
    const staged = { ...plan, view: { ...view, layout: { ...layout, hierarchy: pruneHierarchy(layout.hierarchy, dropped),
        panelConfigs: { ...configs } } } };
    return { plan: staged, plots };
}
