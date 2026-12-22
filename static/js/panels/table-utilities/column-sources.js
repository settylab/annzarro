/**
 * What can be added to a table, by source: the columns of the dataset (obs, obsm, obsp, layers; var, varm, varp) as the groups of a tick
 * list, the providers (a gene score, a group statistic, utils/table-source.js) with their own line of controls, and the column each row
 * stands for. A column is stored as `{type, key, column}`, a provider's with its layer, title and fields.
 */
import { DataManager } from '../../data-manager.js';
import { tabChoices } from './panel-tracker.js';
import { tableHalfOf, tableProviders } from '../../utils/table-source.js';
import { sameColumn } from '../../utils/line-select.js';
import { subOf } from '../../utils/score-column.js';

/** The provider sources after the built-in ones, by each provider's `table.tabOrder` (Gene score, then Cell groupings). */
function inTabOrder(providers) {
    const rank = (p) => (typeof p.table.tabOrder === 'number' ? p.table.tabOrder : 100);
    return [...providers].sort((a, b) => rank(a) - rank(b));
}

export function cellTableSources() {
    return [
        { id: 'obs', label: 'obs', title: 'Cell annotations' },
        { id: 'obsm', label: 'obsm', title: 'Dimensions of an embedding or table per cell' },
        { id: 'obsp', label: 'obsp', title: 'Values between a cell and the others' },
        { id: 'layer', label: 'layers', title: 'Values of a gene in an expression layer' },
        ...inTabOrder(tableProviders()).map((p) => ({ id: p.type, label: p.table.tab, title: p.table.tab, provider: p }))
    ];
}

export function geneTableSources() {
    return [
        { id: 'var', label: 'var', title: 'Gene annotations' },
        { id: 'varm', label: 'varm', title: 'Dimensions of an embedding or table per gene' },
        { id: 'varp', label: 'varp', title: 'Values between a gene and the others' },
        { id: 'layer', label: 'layers', title: 'Values of a cell in an expression layer' },
        ...tableProviders('gene-table').map((p) => ({ id: p.type, label: p.table.tab, title: p.table.tab, provider: p }))
    ];
}

/** Whether two column references are one column of the table. */
export function sameTableColumn(a, b) {
    if (a.type !== b.type || a.key !== b.key) return false;
    const half = tableHalfOf(a);
    if (!half) return sameColumn(a, b);
    if (half.chooser.identity) return half.chooser.identity(a) === half.chooser.identity(b);
    return subOf(a) === subOf(b) && half.chooser.layerOf(a) === half.chooser.layerOf(b);
}

const byName = (a, b) => a.localeCompare(b);

/** The matrices or layers a pairwise or layer source reads, or []. */
export function matricesOf(rows, source, structure, columns) {
    const choices = tabChoices(rows, source, structure, columns);
    return choices ? choices.keys : [];
}

/**
 * The groups of a built-in source, each `{heading, items: [{ref, text, note?}], all?, short?, word?}`.
 * @param {string} source - obs | var | obsm | varm | layer | obsp | varp
 * @param {{rows: 'cells'|'genes', structure: Object, columns: Object[], matrix?: ?string}} o
 */
export function groupsOf(source, { rows, structure, columns, matrix = null }) {
    if (source === 'obs' || source === 'var') {
        const names = (structure?.[source]?.columns || []).filter((name) => name !== '_index');       // the ID column shows it
        return [{ heading: source, items: [...names].sort(byName).map((key) => ({ ref: { type: source, key, column: '' }, text: key })) }];
    }
    if (source === 'obsm' || source === 'varm') {
        return Object.entries(structure?.[source]?.dataframes || {}).map(([key, df]) => ({
            heading: `${source} \u00b7 ${key}`, all: true, short: key, word: 'dimensions',
            items: (df.columns || []).map((name, i) => ({ ref: { type: source, key, column: name || String(i) }, text: `${key}:${name || i}` }))
        }));
    }
    const choices = tabChoices(rows, source, structure, columns);
    if (!choices) return [];
    const key = choices.keys.includes(matrix) ? matrix : choices.keys[0];
    if (key === undefined) return [];
    const item = (name, note) => ({ ref: { type: source, key, column: name }, text: name, note });
    const known = choices.entities.map((e) => item(e.name, e.note));
    const seen = new Set(choices.entities.map((e) => e.name));
    // every name the browser holds; names fetched when needed (huge datasets) are not listed
    const all = choices.kind === 'gene' ? DataManager.getGenes() : DataManager.getCells();
    const rest = Array.isArray(all) ? all.filter((name) => !seen.has(name)).map((name) => item(name)) : [];
    return [{ heading: `${source === 'layer' ? 'layers' : source} \u00b7 ${key}`, items: [...known, ...rest] }];
}

/**
 * The column a provider's row stands for.
 * @param {Object} provider
 * @param {Object} entity
 * @param {{column: string, layer?: string, extra?: Object}} option - what `chooser.options` or the add line gives
 */
export function providerColumn(provider, entity, { column, layer, extra }) {
    return { type: provider.type, key: entity.id, column, label: entity.title, ...(layer ? { layer } : {}), ...(extra || {}) };
}
