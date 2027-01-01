/**
 * The DOM of a table panel: the toolbar (Columns, the table's own buttons, Export CSV) over the table.
 */
import { DataManager } from '../../data-manager.js';
import { createFilterBar } from './table-filter-bar.js';
import { syncControlsWithDataset } from '../../utils/controls-visibility.js';
import { nameDefaultSub } from '../../utils/score-column.js';
import { getColumnKey } from '../../utils/column-key.js';
import { middleEllipsis } from '../../utils/plot-titles.js';
import { noDatasetScreenHtml } from '../../utils/no-dataset-screen.js';

/** Why there is no CSV: the button is on only while a table stands that can answer it (table-score-ui.js). */
export const NO_TABLE = 'Available when the table is shown';

/**
 * A column's name in a card: at most 34 characters, shortened in the middle so the distinguishing end stays visible.
 * @param {string} name
 * @returns {string}
 */
export function shortColumnName(name, maxChars = 34) {
    return middleEllipsis(String(name), s => Array.from(s).length <= maxChars);
}

/**
 * Creates the basic table panel HTML structure.
 *
 * @param {HTMLElement} container - The DOM element into which the panel will be rendered.
 * @param {string} id - A unique identifier for the panel instance.
 * @param {Object} settings - Optional settings object with controlsVisible property
 * @param {'cells'|'genes'} rows - what the table's rows are
 * @returns {{ tableContainer: HTMLElement, controlsContainer: HTMLElement, columnsButton: HTMLElement, loadingScreen: HTMLElement }}
 */
export function createTablePanelStructure(container, id, settings = {}, rows = 'cells') {
    // Determine if controls should be visible (default to true if not specified)
    const controlsDisplay = settings.controlsVisible !== false ? 'flex' : 'none';

    container.innerHTML = `
        <div class="table-panel">
            ${noDatasetScreenHtml(id)}
            <div class="table-controls" style="display: ${controlsDisplay};">
                <div class="az-table-bar" role="toolbar" aria-label="Table">
                    <button type="button" class="btn btn-sm btn-outline-primary az-columns-btn" id="columns-btn-${id}"><i class="fas fa-bars az-bar-short" aria-hidden="true"></i><span class="az-bar-long">Columns</span> <span class="az-columns-count">0</span> <span aria-hidden="true">&#9662;</span></button>
                    <div class="action-buttons">
                        <button type="button" class="btn btn-sm btn-outline-primary" id="export-csv-${id}" aria-label="Export CSV"><i class="fas fa-file-csv" aria-hidden="true"></i> <span class="az-bar-long">Export </span>CSV</button>
                    </div>
                </div>
            </div>
            <div class="az-filter-line" hidden></div>
            <div class="table-container" id="table-container-${id}"></div>
        </div>
    `;
    const csv = container.querySelector(`#export-csv-${CSS.escape(id)}`);
    if (csv) {
        Object.assign(csv, { disabled: true, title: NO_TABLE });
        csv.addEventListener('click', () => { document.dispatchEvent(new CustomEvent('exportTableToCsv', { detail: { id } })); });
    }

    createFilterBar(id, rows, { after: container.querySelector(`#columns-btn-${CSS.escape(id)}`), line: container.querySelector('.az-filter-line') });

    // Don't check dataset loading status here - we'll do it in the init method
    // to avoid any DOM-related errors during initialization
    return {
        tableContainer: document.getElementById(`table-container-${id}`),
        controlsContainer: container.querySelector('.table-controls'),
        columnsButton: document.getElementById(`columns-btn-${id}`),
        loadingScreen: document.getElementById(`loading-screen-${id}`)
    };
}

/**
 * Checks if a dataset is loaded and updates UI accordingly
 * @param {string} id - The panel ID
 * @returns {boolean} - Whether a dataset is loaded
 */
export function checkDatasetLoadingStatus(id) {
    const isDatasetLoaded = DataManager.isDatasetLoaded();
    const loadingScreen = document.getElementById(`loading-screen-${id}`);
    
    if (loadingScreen) {
        loadingScreen.style.display = isDatasetLoaded ? 'none' : 'flex';
    }
    
    // Find controls container directly
    const tablePanel = document.getElementById(`table-container-${id}`)?.closest('.table-panel');
    const controlsContainer = tablePanel?.querySelector('.table-controls');
    
    syncControlsWithDataset(controlsContainer, isDatasetLoaded);
    
    return isDatasetLoaded;
}

/**
 * What a dataset (or a link) leaves to be said of the saved columns before the table is built: a score column made before
 * aggregations existed names its signature only, and gets the default one.
 * @param {Object} settings - Panel settings
 */
export function settleSavedColumns(settings) {
    for (const column of Array.isArray(settings.columns) ? settings.columns : []) nameDefaultSub(column, settings.searchBuilderConfig, getColumnKey);
}
