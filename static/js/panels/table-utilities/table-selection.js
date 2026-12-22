/**
 * The selection a table keeps of its rows, for the panels that filter by it while it has no rows of its own to give: closed, being
 * opened, or open again and still reading the columns its filter wants. With the selection goes what it came from, so it is used only
 * while the table's cells, search and conditions would give the same rows.
 */
import { DataManager } from '../../data-manager.js';
import { freezeSelection, cellsKeyOf } from '../../utils/closed-table.js';
import { conditionsOf, usedColumns } from '../../utils/score-column.js';
import { tableHalfOf } from '../../utils/table-source.js';
import { getColumnKey } from '../../utils/column-key.js';
import { getColumnDisplayName } from './column-read.js';
import { TableColumns } from './table-columns.js';

/** tableId -> the selection of a closed panel: a reopened one is made anew from its configuration, which holds no rows. */
const KEPT = new Map();

/** The panel closes: its selection waits for the panel that takes its place (none: nothing waits). */
export function keepForReopen(tableId, selection) {
    if (selection && selection.basis) KEPT.set(tableId, selection);
    else KEPT.delete(tableId);
}

/**
 * A table panel is made: the selection its closed one kept is taken over, when its settings and cells still give it.
 * @param {string} tableId
 * @param {Object} settings - the panel's settings
 * @param {'cells'|'genes'} rows
 */
export function takeKept(tableId, settings, rows) {
    const selection = KEPT.get(tableId);
    KEPT.delete(tableId);
    if (!selection) return;
    TableColumns.use(tableId, rows);
    if (selection.basis === selectionBasis(tableId, settings)) settings.closedSelection = selection;
}

/**
 * What a selection of a table's rows comes from: the cells, the search and the conditions, and the columns they read. Null when a
 * provider's column is among those, since its values can change under an unchanged setting (a signature edited, a grouping recut).
 * @param {string} tableId
 * @param {Object} settings - the table panel's settings
 */
export function selectionBasis(tableId, settings) {      // export-unused-ok: tests/js/table-freeze.test.mjs
    const columns = settings.columns || [];
    const text = settings.searchText || '';
    const filter = settings.searchBuilderConfig;
    const read = text ? columns : usedColumns(columns, filter, getColumnKey, getColumnDisplayName);
    if (read.some((column) => tableHalfOf(column))) return null;
    const tree = (node) => (node.criteria ? [node.logic || 'AND', node.criteria.map(tree)] : [node.origData, node.condition, node.value]);
    const cells = TableColumns.rowsOf(tableId) === 'genes' ? '' : (DataManager.getCells() || []).length;
    return JSON.stringify([cellsKeyOf(DataManager.getCurrentDataset(), DataManager.getSubsetParam(), cells), text,
        text ? [settings.searchRegex === true, settings.searchSmart !== false, settings.searchCaseInsensitive !== false] : null,
        conditionsOf(filter).length ? tree(filter) : null, read.map((c) => [c.type, c.key, c.column, c.layer, c.expr, c.formula])]);
}

/** Whether the selection a table kept is still what its filter, its search and its cells give: readers may go on using it. */
export function selectionStands(tableId, settings) {
    const basis = settings.closedSelection && settings.closedSelection.basis;
    return !!basis && basis === selectionBasis(tableId, settings);
}

/**
 * Turn a table's live views of its DataTable (`currentEntries`,
 * `searchBuilderConfig`, `searchText`, getters defined by initializeDataTable) into plain
 * values, before the DataTable is destroyed.
 *
 * Other panels read them from a closed table: a plot whose table filter is
 * this table keeps showing the rows that passed it, and the panel set keeps
 * its filter. Through the getters they kept the destroyed DataTable, and
 * every row of its data, alive for as long as the closed panel was kept for
 * Reopen. The values are the same; only the rows are let go.
 *
 * Row indexes only mean something for the cells the rows were loaded for, so
 * the filter is also kept as names (`closedSelection`): a plot filtered by
 * the closed table uses them after a subset or part change.
 * @param {Object} settings - the table panel's settings
 * @param {Object} [opts]
 * @param {ArrayLike<string>} [opts.rowNames] - the name of each row, in row order
 * @param {number} [opts.rows] - rows the table had
 */
export function freezeTableState(settings, { rowNames = null, rows = 0 } = {}) {
    for (const key of ['currentEntries', 'searchBuilderConfig', 'searchText']) {
        const desc = Object.getOwnPropertyDescriptor(settings, key);
        if (!desc || !desc.get) continue;
        let value;
        try {
            value = settings[key];
        } catch {
            value = key === 'currentEntries' ? [] : key === 'searchText' ? '' : {};
        }
        Object.defineProperty(settings, key, {
            value: key === 'currentEntries' ? Array.from(value || []) : value,
            writable: true, configurable: true, enumerable: desc.enumerable
        });
    }
    // the filter as names, for the cells of any later subset or part
    // (utils/closed-table.js); never copied into a config (toJSON)
    if (rowNames) {
        const selection = freezeSelection(settings.currentEntries, rowNames, rows);
        settings.closedSelection = keptSelection(selection, settings);
    }
}

/**
 * A closed table's selection as its settings hold it (utils/closed-table.js): the rows that passed, by name, for
 * whoever filters by the table. Derived, so it is never copied into a config, a link or a panel set (toJSON).
 * With it goes what it comes from (selectionBasis).
 * @param {{passing, seen}|null} selection
 * @param {Object} settings - the table panel's settings
 */
export function keptSelection(selection, settings) {
    if (!selection) {
        KEPT.delete(settings.id);
        return null;
    }
    return { ...selection, basis: selectionBasis(settings.id, settings), toJSON: () => undefined };
}
