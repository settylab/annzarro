/**
 * `loadTableData` as the tests of what a table reads want it: the table's data, once its columns have ended their reads.
 * The table is drawn before its columns are there (panels/table-utilities/table-columns.js); a test that asks what was read, or
 * what the coverage of the columns says, waits for the reads first.
 */
import { loadTableData } from '../../../static/js/panels/table-utilities/table-data.js';
import { TableColumns } from '../../../static/js/panels/table-utilities/table-columns.js';

export async function loadSettled(settings, rows, signal = null) {
    const id = settings.id || settings._tableId || '';
    TableColumns.release(id);          // a table of its own each time: the store keeps a column's values for the table
    const data = await loadTableData(settings, rows, signal);
    await TableColumns.settle(id, settings.columns || [], rows, signal);
    return { ...data, coverage: TableColumns.coverageOf(id, settings.columns || [], data.entityIndex.length, rows) };
}
