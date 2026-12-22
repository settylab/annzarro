/**
 * Table Event Listeners
 * This file contains functions to set up event listeners for table panels
 */
import { exportTableToCsv } from './table-data.js';

/**
 * Set up event listeners for table panels
 * @param {Object} options - Options for setting up listeners
 * @param {string} options.id - Panel ID
 * @param {Object} options.dataTable - DataTable instance
 * @param {Function} options.refreshTable - Function to refresh the table
 * @returns {Function} - Removes every listener this call registered
 */
export function setupTableEventListeners({ id, dataTable, refreshTable }) {
    // Every document-level listener below is registered with this signal, so
    // the cleanup removes all of them. The panels call this on EVERY refresh;
    // without the removal each refresh stacked another full set, and one
    // 'refreshTable' event then ran N refreshes against N stale DataTables.
    const controller = new AbortController();
    const signal = controller.signal;

    // columns added or removed outside the panel's own Columns list (a line's derived column nothing uses any more)
    document.addEventListener('columnsUpdated', async (e) => {
        if (e.detail.id === id) {
            try {
                await refreshTable();
            } catch (error) {
                // Handle AbortError gracefully, don't log it as an error
                if (error && error.name !== 'AbortError') {
                    console.error('Error refreshing table after columns update:', error);
                }
            }
        }
    }, { signal });

    // Listen for export CSV request
    document.addEventListener('exportTableToCsv', (e) => {
        if (e.detail.id === id && dataTable) {
            exportTableToCsv(dataTable);
        }
    }, { signal });

    // Listen for refresh table request
    document.addEventListener('refreshTable', (e) => {
        if (e.detail.id === id) {
            refreshTable();
        }
    }, { signal });

    // Return a cleanup function that can be called when refreshing the table
    return function cleanupListeners() {
        controller.abort();
        // Remove SearchBuilder event listener if dataTable exists
        if (dataTable && dataTable.table) {
            $(dataTable.table().node()).off('searchBuilder.dtsb');
        }
    };
}
