/**
 * The browser memory guard before a Cell or Gene Table loads its rows
 * (utils/memory-guard-ui.js tableCheck): a table of millions of rows holds
 * hundreds of bytes a row on the JS heap, so it counts next to the plots.
 * Refused, the table says why and offers the ways out a plot offers.
 */
import { DataManager } from '../../data-manager.js';
import { tableCheck, refusalPanel, takeOverride } from '../../utils/memory-guard-ui.js';
import { Config } from '../../config.js';
import { DEFAULT_LARGE_PLOT_POINTS } from '../../utils/subset-presets.js';
import { drawPlaceholder } from '../../utils/panel-surface.js';

/**
 * container -> the list of cells or genes the user loaded its table on although the guard said no. The table asks again on any other
 * list (other cells, another dataset, a Refresh), which ends it, and when it is opened anew, in a new container.
 */
const _loadedAnyway = new WeakMap();

/**
 * Whether the table `id` is refused its rows: its container says why then.
 * @param {HTMLElement} container - the table container
 * @param {string} id
 * @param {'cell-table'|'gene-table'} kind
 * @param {Function} [letGo] - frees the rows shown now (called before the refusal is drawn)
 * @returns {string} '' when it may load; else which buttons of the table lead out, for what depends on it
 */
export function tableRefused(container, id, kind, letGo = () => {}) {
    const list = kind === 'cell-table' ? DataManager.cellsHeld() : DataManager.genesHeld();
    if (takeOverride(id)) {
        if (list) _loadedAnyway.set(container, list);
        return '';
    }
    if (list && _loadedAnyway.get(container) === list) return '';       // the builds after it: a filter's column that comes later builds the table once more
    _loadedAnyway.delete(container);
    const rows = kind === 'cell-table' ? DataManager.getCells() : DataManager.getGenes();
    const n = Array.isArray(rows) ? rows.length : Number(rows && rows.length) || 0;
    let result;
    try {
        result = tableCheck({ id, kind, n });
    } catch (error) {
        // the guard must never be why a table is not shown
        console.warn('Browser memory check failed; loading the table without it', error);
        return '';
    }
    if (result.verdict !== 'block') return '';
    letGo();
    const unit = kind === 'cell-table' ? 'cells' : 'genes';
    const refusal = refusalPanel({ result, kind, n, checkAt: m => tableCheck({ id, kind, n: m }), anyway: 'Load anyway', cap: tableCellCap() });
    drawPlaceholder(container, null, unit, {
        actions: refusal.actions,
        say: { severity: 'warning', headline: refusal.headline, lines: [refusal.why, refusal.risk].filter(Boolean) }
    });
    const ways = refusal.actions.filter(([key]) => /^(subset-|draw-anyway)/.test(key)).map(([, label]) => label).reverse();
    if (ways.length) return `At the table, press ${ways.join(' or ')}.`;
    return unit === 'cells' ? 'Choose fewer cells, or close other plots.' : 'This browser has not enough memory for every gene of the dataset.';
}

/**
 * The most cells a table offers to show after a refusal: a client table of millions of rows holds
 * the page for tens of seconds, so it stops where plots switch to large-plot mode.
 */
function tableCellCap() {
    const v = Config.DEFAULTS && Config.DEFAULTS.LARGE_PLOT_POINTS;
    return typeof v === 'number' && v >= 1 ? v : DEFAULT_LARGE_PLOT_POINTS;
}
