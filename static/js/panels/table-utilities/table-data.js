/**
 * Utilities for loading and processing table data
 */
import { filterBarOf, takeTyped } from './table-filter-bar.js';
import { CONDITION_NAMES } from './condition-names.js';
import { notify } from '../../utils/notify.js';
import { conditionsOf, describeHeldRows } from '../../utils/score-column.js';
import { refuseFile } from '../../utils/load-scope.js';
import { removedColumnsNotice } from '../../utils/notice-rules.js';
import { asSaved, FAILED, namesIn, savedAsWritten, standsAsWritten } from '../../utils/saved-names.js';
import { blankAsNone, searchBuilderPreDefined, TEXT_ONLY_TYPE, TEXT_ONLY_NUM_TYPE, manyValuesType, impossibleDayType, textOnlyConditions, textOnlyNumConditions, failedFilterNotice, markLogicButtons, fastSelectConditions, installCriteriaChanges } from '../../utils/search-builder.js';
import { VALUE_LIST_MAX, categoryCount } from '../../utils/categories.js';
import { isDerived, derivedColumn, sameExpr, sameColumn, numberCriterion, addCriterion, configDepth, referencedKeys, orphanedDerived } from '../../utils/line-select.js';
import { DataManager } from '../../data-manager.js';
import { RemoteNames } from '../../utils/remote-names.js';
import { freezeTableState, keptSelection, selectionStands, keepForReopen } from './table-selection.js';
import { forget as forgetMemory } from '../../utils/memory-guard-ui.js';

export { keptSelection };
import { getColumnKey } from '../../utils/column-key.js';
import { TableResolver } from '../../utils/table-resolver.js';
import { bindNameFocus } from './name-focus.js';
import { TableColumns } from './table-columns.js';
import { bindColumns, FILTER_COLUMNS } from './table-score-ui.js';
import { columnDefinition, escapeAttr, heldAsSaved, heldPending, searchedAsWritten } from './table-definitions.js';
import { FOCUSED_CELL_COLUMNS, FOCUSED_GENE_COLUMNS, getColumnDisplayName } from './column-read.js';
import { Coverage, GAP } from '../../utils/coverage.js';
import { emptySubsetCoverage } from '../plot-utilities/subset-coverage.js';

/** The dataset's structure where a filter's names are asked of it (`tellKnown`), else null; a load that is given up ends the wait at once. */
async function structureFor(settings, entityType, signal) {
    if (entityType !== 'cells' || !DataManager.getSubset() || !settings.searchBuilderConfig?.criteria?.length) return null;
    const givenUp = () => new DOMException('Table data loading aborted before completion', 'AbortError');      // closed or built anew meanwhile
    const structure = await Promise.race([DataManager.getDatasetStructure(DataManager.getCurrentDataset()).catch(() => null),
        new Promise((done) => setTimeout(done, 1000, null)),      // read as the dataset was opened; the table does not wait for one that does not come
        new Promise((_, fail) => signal?.addEventListener('abort', () => fail(givenUp()), { once: true }))]);
    if (signal?.aborted) throw givenUp();
    return structure;
}

/** Tell each column's reader whether the names it holds are the whole column's: with a subset shown, only where as many were read as it has. */
function tellKnown(id, columns, entityType, structure) {
    const part = entityType === 'cells' && !!DataManager.getSubset();
    for (const column of columns) {
        const reader = TableColumns.entry(id, column).reader;
        const n = reader.names()?.filter((name) => name !== '').length;
        reader.known = !part ? 'all' : column.type === 'obs' && n && categoryCount(structure, 'obs', column.key) === n ? 'names' : '';
    }
}

/**
 * The columns take the values of the cells shown now, and what is known of their names in the same step: whatever has to be waited for is
 * waited for before it, while the table has its old values, so that no Cancel leaves old rows beside new values. `loadTableData` comes next.
 */
export const swapColumns = (settings, entityType, signal) => TableColumns.swap(settings.id, settings.columns, entityType, signal,
    structureFor(settings, entityType, signal), (structure) => tellKnown(settings.id, settings.columns, entityType, structure));

/**
 * The table's data: the rows (the names of the cells or genes) and a DataTables column for each of the table's columns, made at once
 * from what the columns' entries hold (table-columns.js). A column that is not read yet is drawn as "…" and fills in when it is there;
 * nothing here waits for a column. `heldTypes` names the columns that have no values yet but have a condition saved on them.
 * @param {Object} settings - The table settings
 * @param {string} entityType - Type of entities ('cells' or 'genes')
 * @param {AbortSignal} [signal] - Optional abort signal to allow cancellation
 * @param {?ArrayLike<string>} [known] - what `swapColumns` gave just before: the page's list the values were asked for
 * @returns {Promise<Object>} - The table data with column definitions
 */
export async function loadTableData(settings, entityType, signal = null, known = null) {
    try {
        if (signal && signal.aborted) {
            throw new DOMException('Table data loading aborted', 'AbortError');
        }
        // Cells whose names are fetched when needed (huge datasets) are rows with a token in place of the name; the Cell ID
        // column shows the names of the rows on the page (showCellNames), and a sort, search or export on the names
        // loads them all once (loadAllCellNames).
        const entityIndex = entityType === 'cells'
            ? DataManager.getCellsForPanel()
            : DataManager.getGenes();

        if (!entityIndex || entityIndex.length === 0) {
            const err = new Error(`No ${entityType} found in dataset`);
            // This one genuinely RESTRICTS: with no entity names there are no
            // rows at all, so "nothing shown" is the truth rather than a lie.
            err.coverage = emptySubsetCoverage(entityType) || Coverage.missing(GAP.UNAVAILABLE,
                `this dataset supplied no ${entityType} names`,
                { source: `${entityType} names`, unit: entityType });
            throw err;
        }
        const data = entityIndex.map(entity => ({ "_index": entity })), of = known || (entityType === 'cells' ? DataManager.cellsHeld() : DataManager.genesHeld());
        const columnDefinitions = [{
            title: entityType === 'cells' ? 'Cell ID' : 'Gene ID',
            data: '_index',
            className: 'entity-index',
            // a cell or a gene has a name, also where all of them are numbers; undefined while it is not in the browser
            nameAt: (row, { aoData }) => { const it = aoData[row]._aData._index; return RemoteNames.isToken(it) ? RemoteNames.listOf(it)?.peek(RemoteNames.tokenIndex(it)) : it; },
            render: function(data, type) {
                // a token: the name if it is in the browser, else filled in
                // when the row is shown. Live, not captured: the rows are
                // replaced in place on a part step with the same column.
                if (RemoteNames.isToken(data)) {
                    const name = RemoteNames.listOf(data)?.peek(RemoteNames.tokenIndex(data));
                    if (type === 'display') {
                        const text = name === undefined ? '' : escapeAttr(name);
                        return `<span class="entity-index-value" role="button" tabindex="0" data-token="${escapeAttr(data)}" data-entity="${text}">${text || '&hellip;'}</span>`;
                    }
                    return name === undefined ? '' : name;
                }
                // For display/filter/sort, use as-is
                if (type === 'display') {
                    return `<span class="entity-index-value" role="button" tabindex="0" data-entity="${escapeAttr(data)}">${escapeAttr(data)}</span>`;
                }
                return data;
            }
        }];
        // A column with more distinct values than VALUE_LIST_MAX (the Cell ID, a barcode) is filtered by typing:
        // SearchBuilder's "Equals" dropdown would hold one option per row.
        const idType = manyValuesType(entityIndex, VALUE_LIST_MAX) || impossibleDayType(entityIndex, settings.searchBuilderConfig, '_index');
        if (idType) columnDefinitions[0].searchBuilderType = idType;

        const id = settings.id || settings._tableId || '';
        TableColumns.use(id, entityType);
        const columns = [...(settings.columns || [])];
        const out = { booleans: [], held: new Map(), keys: new Set(columns.map(getColumnKey)) };
        // asked for while the structure is awaited; what an open table shows stays till then, and goes over to the new rows in one step
        for (const column of columns) if (!TableColumns.entry(id, column)) TableColumns.readerOf(id, column);
        const structure = known ? null : await structureFor(settings, entityType, signal);
        if (!known) TableColumns.adopt(id);
        for (const column of columns) TableColumns.readerOf(id, column);
        if (!known) tellKnown(id, columns, entityType, structure);
        for (const column of columns) {
            columnDefinitions.push(columnDefinition(column, getColumnKey(column), TableColumns.entry(id, column), settings.searchBuilderConfig, out));
        }
        return {
            coverage: TableColumns.coverageOf(id, columns, entityIndex.length, entityType),
            data, of,
            columns: columnDefinitions,
            booleanColumns: out.booleans,
            heldTypes: out.held,
            entityIndex: entityIndex
        };

    } catch (error) {
        // Only log non-abort errors
        if (!error || error.name !== 'AbortError') {
            console.error('Error loading table data:', error);
        } else {
            if (window.Config && window.Config.DEBUG_MODE) {
                console.debug('Table data loading was aborted:', error.message);
            }
        }
        throw error;
    }
}

/**
 * Pin the `focused_cell` / `focused_gene` placeholder columns of a restored
 * table to the entity focused right now, before the table is built.
 *
 * A table column depends on a cell or gene, never on the fact that the
 * entity was focused (issue #9). Columns chosen from the focus have stored
 * the entity's name since v0.4.0; only sessions, panel sets and view JSON
 * written earlier still hold a placeholder. Such a view is restored with its
 * focus first (main.js `_applyView`), so the entity focused when the panel
 * is made is the one the saved view showed. The placeholder becomes that
 * name, and its filter conditions are carried over to the renamed column
 * (SearchBuilder finds a column by its data key, `origData`).
 *
 * With nothing focused the placeholder named no entity and held no values.
 * It is removed, with the conditions on it: a column that names nothing can
 * never be filled, and keeping it would only keep a condition that hides
 * rows for no reason. The caller says so.
 *
 * @param {Array<Object>} columns - the table's columns
 * @param {{criteria?: Array, logic?: string}|undefined} searchBuilderConfig
 * @param {{cell?: string|null, gene?: string|null}} focus - the focus now
 * @returns {{columns: Array<Object>, searchBuilderConfig: Object|undefined,
 *            pinned: Array<{from: Object, to: Object}>, dropped: Array<Object>}}
 *     New objects; the inputs are not changed. `pinned` and `dropped` are
 *     empty when there was no placeholder.
 */
export function pinFocusPlaceholders(columns, searchBuilderConfig, { cell = null, gene = null } = {}) {
    const pinned = [];
    const dropped = [];
    if (!Array.isArray(columns)) return { columns, searchBuilderConfig, pinned, dropped };
    const renames = new Map();     // old data key -> {key, title} or null (dropped)
    const out = [];
    const has = (col) => out.some(c => c.type === col.type && c.key === col.key && c.column === col.column);
    for (const col of columns) {
        const kind = !col ? null : FOCUSED_CELL_COLUMNS.has(col.column) ? 'cell'
            : FOCUSED_GENE_COLUMNS.has(col.column) ? 'gene' : null;
        if (!kind) {
            out.push(col);
            continue;
        }
        const name = kind === 'cell' ? cell : gene;
        if (!name) {
            dropped.push(col);
            renames.set(getColumnKey(col), null);
            continue;
        }
        const to = { ...col, column: name };
        pinned.push({ from: col, to });
        renames.set(getColumnKey(col), { key: getColumnKey(to), title: col.name || `${to.key}: ${name}` });
        // the same entity already a column of this table: one column, both conditions
        if (!has(to)) out.push(to);
    }
    if (!renames.size) return { columns, searchBuilderConfig, pinned, dropped };
    return {
        columns: out,
        searchBuilderConfig: remapCriteria(searchBuilderConfig, renames),
        pinned, dropped
    };
}

/**
 * A SearchBuilder configuration with its conditions moved to renamed columns
 * (`renames`: old data key -> {key, title}) or removed (old key -> null).
 * A group left with no condition is removed too.
 */
function remapCriteria(config, renames) {
    if (!config || !Array.isArray(config.criteria)) return config;
    const walk = (nodes) => nodes.flatMap(node => {
        if (!node || typeof node !== 'object') return [node];
        if (Array.isArray(node.criteria)) {
            const criteria = walk(node.criteria);
            return criteria.length ? [{ ...node, criteria }] : [];
        }
        if (!renames.has(node.origData)) return [node];
        const to = renames.get(node.origData);
        return to ? [{ ...node, origData: to.key, data: to.title }] : [];
    });
    return { ...config, criteria: walk(config.criteria) };
}

// what tables removed while one view was restored, said once
let _removedColumns = [];
let _removedFlush = null;
function flushRemovedColumns() {
    const said = removedColumnsNotice(_removedColumns);
    _removedColumns = [];
    _removedFlush = null;
    if (said) notify(said.title, said.message, 'warning');
}

/**
 * Pin a table panel's placeholder columns (pinFocusPlaceholders) to the
 * current focus, in its settings, and say what was removed. Called once, when
 * the panel is made from saved settings.
 * @param {Object} settings - the panel's settings (columns, searchBuilderConfig)
 * @param {string} [title] - the panel title, for the notice
 */
export function pinPanelFocusPlaceholders(settings, title = 'Table') {
    const desc = Object.getOwnPropertyDescriptor(settings, 'searchBuilderConfig');
    const plain = !desc || !desc.get;
    const r = pinFocusPlaceholders(settings.columns,
        plain ? settings.searchBuilderConfig : undefined,
        { cell: DataManager.getFocusedCell() ?? null, gene: DataManager.getFocusedGene() ?? null });
    if (!r.pinned.length && !r.dropped.length) return r;
    settings.columns = r.columns;
    if (plain) settings.searchBuilderConfig = r.searchBuilderConfig;
    if (r.dropped.length) {
        _removedColumns.push({ title, keys: r.dropped.map(c =>
            `${c.key} (${FOCUSED_CELL_COLUMNS.has(c.column) ? 'focused cell' : 'focused gene'})`) });
        // the tables of one restore are pinned one after the other: one notice for all
        if (!_removedFlush) _removedFlush = setTimeout(flushRemovedColumns, 0);
    }
    return r;
}

export { getColumnKey };

/**
 * Initialize DataTables instance
 * @param {HTMLElement} tableContainer - The container for the table
 * @param {Object} tableData - The table data
 * @param {Object} settings - The table settings
 * @param {string} entityType - Type of entities ('cells' or 'genes')
 * @returns {Object} - The DataTables instance
 */
/**
 * A table panel closes: what other panels still read (a plot's table filter, the panel set) stays, as values, and the DataTable's rows,
 * the columns it wanted and its listeners go. Its filter is then its closed selection; nothing is rebuilt.
 * @param {Object|null} dataTable
 * @param {Object} settings - the panel's settings
 * @param {ArrayLike<string>} rowNames - the name of each row, in row order
 */
export function closeTable(dataTable, settings, rowNames) {
    if (dataTable) releaseTable(dataTable, settings, { rowNames, rows: dataTable.rows().count() });
    forgetMemory(settings.id);
    keepForReopen(settings.id, settings.closedSelection);
    TableColumns.release(settings.id);        // a closed table wants its columns only when something that filters by it needs them
    TableResolver.panelClosed(settings.id);
}

/**
 * The SearchBuilder window handlers of each DataTable, by its settings object.
 *
 * Every condition row SearchBuilder builds adds a `resize.dtsb` handler on
 * the window and never removes it, not even when the table is destroyed.
 * The handler holds the condition, the condition holds the table's settings
 * (`s.dt`), and the settings hold every row. jQuery gives no way to take off
 * "this table's" handlers, so each is recorded for the table whose condition
 * built it, as it is added (trackSearchBuilder).
 */
const ownedResize = new WeakMap();
const claimedResize = new WeakSet();
let tracking = false;

/** The `resize.dtsb` handlers on the window, as jQuery keeps them. */
function dtsbResizeHandlers() {
    const events = $._data(window, 'events');
    return ((events && events.resize) || []).filter(h => (h.namespace || '').split('.').includes('dtsb'));
}

/**
 * Record, once, which table each new `resize.dtsb` handler belongs to.
 * SearchBuilder adds one in the constructor of every Criteria and then calls
 * `_buildCriteria`, which is the first place a patch can see it from outside
 * (the constructor is reached through a private name, not the exported one).
 */
function trackSearchBuilder() {
    const Criteria = $.fn.dataTable && $.fn.dataTable.Criteria;
    if (tracking || !Criteria || typeof Criteria.prototype._buildCriteria !== 'function') return;
    tracking = true;
    const build = Criteria.prototype._buildCriteria;
    Criteria.prototype._buildCriteria = function (...args) {
        try {
            const settings = this.s.dt.settings()[0];
            for (const h of dtsbResizeHandlers()) {
                if (claimedResize.has(h)) continue;
                claimedResize.add(h);
                if (!ownedResize.has(settings)) ownedResize.set(settings, new Set());
                ownedResize.get(settings).add(h.handler);
            }
        } catch { /* the table is being built; an unclaimed handler is a small leak, never an error */ }
        return build.apply(this, args);
    };
}

/**
 * Destroy a table and let go of every row it held.
 *
 * `DataTable.destroy()` takes the table out of the page but not out of
 * memory: the rows stayed reachable from the settings object, and the
 * settings from several places that outlive the table (measured: about 13 MB
 * per table of 20,000 rows, one more with every open and close):
 *
 * 1. SearchBuilder's `resize.dtsb` window handlers, one per condition,
 *    through the condition's `s.dt` (taken off here for this table only);
 * 2. `oInit.data`, the array the table was given, and `oInit.columns`, whose
 *    render functions close over the column arrays;
 * 3. the column, row and display arrays of the settings;
 * 4. the jQuery handlers and data on the table's own elements (`.remove()`
 *    in jQuery, not `innerHTML`, which keeps them);
 * The Select extension keeps the last table's settings in a closure it registers for
 * ordering; the settings are hollowed (2, 3) rather than that closure replaced.
 *
 * The table's state other panels read (filter, search, passing rows) is kept
 * as values first (freezeTableState).
 * @param {Object} dataTable - DataTables API instance
 * @param {Object} settings - the table panel's settings
 * @param {Object} [opts] - freezeTableState's options
 */
export function releaseTable(dataTable, settings, opts = {}) {
    takeTyped(dataTable);
    // a table closed while its rows are held (a column its filter reads is not there) keeps no selection: those rows are not its filter's
    if (opts.rowNames && settings.id && TableColumns.gateFor(settings.id, settings)) opts = { ...opts, rowNames: null };
    if (!opts.rowNames && settings.id && !selectionStands(settings.id, settings)) settings.closedSelection = null;
    freezeTableState(settings, opts);
    if (settings.id) TableColumns.setShown(settings.id, null);
    let st = null;
    let node = null;
    let tableNode = null;
    try {
        st = dataTable.settings()[0];
        node = dataTable.table().container();
        tableNode = dataTable.table().node();
    } catch { /* already destroyed */ }
    try {
        dataTable.destroy();
    } finally {
        if (st) {
            for (const fn of ownedResize.get(st) || []) $(window).off('resize.dtsb', fn);
            ownedResize.delete(st);
            if (st._azOptions) for (const key of ['data', 'columns']) st._azOptions[key] = null;
            if (st._azBox) $(st._azBox).off('.azDerived');
            st._azOptions = st._azBox = st._azScoreSync = null;
            for (const key of Object.keys(st)) {
                if (/^ao.*(Callback|InitComplete)$/.test(key) && Array.isArray(st[key])) st[key].length = 0;
            }
            // the options as given, and the copies DataTables made of them
            // (`aoColumns`, `aaData`): their render functions close over the rows
            if (st.oInit) {
                for (const key of Object.keys(st.oInit)) st.oInit[key] = null;           // all of them: a callback or a button's filename closes over the panel
            }
            for (const key of ['aoData', 'aoColumns', 'aiDisplay', 'aiDisplayMaster', 'aoHeader', 'aoFooter', 'aoPreSearchCols']) {
                if (Array.isArray(st[key])) st[key].length = 0;
            }
            st._panelSettings = null;
            st._buttons = null;          // the buttons' config (a filename function) closes over the panel; DataTables' select ordering keeps `st`
        }
        // handlers and data of every element of the table, the original <table>
        // (restored where it was, outside the wrapper) included
        for (const el of [node, tableNode]) if (el) $(el).find('*').addBack().off().removeData();
    }
}

/**
 * Keep a table free of derived columns (the line filter's `y - m*x`, utils/line-select.js) that no
 * condition uses any more. SearchBuilder says every change of its conditions (a condition deleted
 * or its column changed, a group deleted, Clear all) on its container; each time, the derived
 * columns still named by the filter are worked out, and any other is removed from the table's
 * columns, with ONE rebuild of the table. Nothing else changes: a table with no derived column, or none
 * orphaned, does nothing here. Ordinary columns, the one a horizontal or vertical line added included, always stay.
 * @param {HTMLElement} tableContainer
 * @param {Object} dataTable - DataTables API instance
 * @param {Object} settings - the panel's settings (columns, id)
 */
function watchDerivedColumns(tableContainer, dataTable, settings) {
    // the builder's own box: it is in the Filter pop-over while that is open
    const $box = $(dataTable.searchBuilder?.container?.() || tableContainer);
    $box.off('.azDerived');
    const check = () => {
        if (!Array.isArray(settings.columns) || !settings.columns.some(isDerived) || dataTable.settings()[0]._azFilling) return;
        let details;
        try {
            details = dataTable.searchBuilder.getDetails();
        } catch {
            return;
        }
        const gone = orphanedDerived(settings.columns, referencedKeys(details), getColumnKey);
        if (!gone.length) return;
        settings.columns = settings.columns.filter(c => !gone.includes(c));
        document.dispatchEvent(new CustomEvent('columnsUpdated', { detail: { id: settings.id, columns: settings.columns } }));
    };
    // a deleted condition or group, a column changed (SearchBuilder's events on its box)
    $box.on('dtsb-redrawContents.azDerived dtsb-dropCriteria.azDerived dtsb-clearContents.azDerived change.azDerived', (e) => {
        if (e.target && e.target.closest && e.target.closest('.dtsb-searchBuilder')) check();
    });
    // Clear all says nothing on the box; the filter it empties redraws the table
    dataTable.off('draw.dt.azDerived').on('draw.dt.azDerived', check);
}

/**
 * The `smart` flag DataTables is given: smart search splits the term at
 * spaces and wraps each word as ^(?=.*?WORD).*$, which breaks a regular
 * expression (`Mid|Old` became (?=.*?Mid|Old), so Old matched only at the
 * start of a row). A regular expression is searched as written.
 * @param {boolean} regex
 * @param {boolean} smart - the Smart search button
 * @returns {boolean}
 */
export function searchSmart(regex, smart) {
    return !!smart && !regex;
}

/**
 * Build a DataTable from loaded rows.
 *
 * `headless`: the detached table of a background build (utils/table-resolver.js,
 * panels/table-utilities/table-background.js). It runs the same SearchBuilder and search code on the
 * same options, so it selects the same rows as an open table, but it is not a panel: no search box
 * or buttons, no sorting, no selection, no size watcher or timers, no event to other panels, and no
 * getters on `settings` (the caller passes a copy of its own). The caller reads the rows with
 * `dataTable.rows({search: 'applied'})` and lets it go with releaseTable.
 * @param {HTMLElement} tableContainer
 * @param {Object} tableData - from loadTableData
 * @param {Object} settings - the table's settings (searchText and the toggles, searchBuilderConfig)
 * @param {string} entityType - 'cells' or 'genes'
 * @param {{headless?: boolean}} [options]
 */
export function initializeDataTable(tableContainer, tableData, settings, entityType, { headless = false, rebuild = null } = {}) {
    trackSearchBuilder();
    const savedFilter = settings.searchBuilderConfig;      // as values: below it becomes the table's live view
    const builtFilter = savedAsWritten(savedFilter, namesIn(tableData.columns, true));
    FAILED.delete(savedFilter);
    // Clear the container and add a table element
    tableContainer.innerHTML = '<table class="table table-sm table-striped" style="width:100%"></table>';
    const table = tableContainer.querySelector('table');

    // State‐holders for our toggles:
    // (as saved with the panel, so a restored table selects the same rows)
    let useRegex          = settings.searchRegex === true;
    let useSmart          = settings.searchSmart !== false;
    let useCaseInsensitive = settings.searchCaseInsensitive !== false;
    // the settings hold the toggles as they stand: a link, a panel set and a reopened table read them there
    const keepToggles = () => {
        if (headless) return;
        settings.searchRegex = useRegex;
        settings.searchSmart = useSmart;
        settings.searchCaseInsensitive = useCaseInsensitive;
    };
    keepToggles();
    
    // Configure DataTables options
    const tableOptions = {
        data: tableData.data,
        columns: searchedAsWritten(tableData.columns),
        // rows become DOM nodes only when a page shows them: without this,
        // DataTables builds a <tr> for every row up front (GBs at 1M cells)
        deferRender: true,
        paging: true,
        ordering: true,
        // DataTables sorts on the first column unless told not to; for cells
        // whose names are fetched when needed that would load every name to
        // show the first page. The rows then start in dataset order, and
        // sorting on the Cell ID column loads the names (loadAllCellNames).
        order: tableData.data && tableData.data.length && RemoteNames.isToken(tableData.data[0]._index) ? [] : [[0, 'asc']],
        info: true,
        searching: true,
        lengthChange: true, // the rows per page, at the foot beside the pager
        pageLength: settings.pageLength || 25,
        lengthMenu: [10, 25, 50, 100, 250],
        // Default search options
        search: {
            // the search box as saved (Reopen, panel sets, share links)
            search:         settings.searchText || '',
            regex:          useRegex,
            smart:          searchSmart(useRegex, useSmart),
            caseInsensitive: useCaseInsensitive
        },
        // SearchBuilder's row is hidden: the builder is shown in the Filter pop-over, which keeps it there while open
        // (table-filter-bar.js). The search box is the pop-over's own, so DataTables makes none.
        dom: '<"row az-sb-row"<"col-12"Q>>' +
             '<"row az-table-row"<"col-sm-12"tr>>' +
             '<"row az-foot-row"<"col-12"<"az-foot-info"i>lp>>',
        responsive: false, // Never use responsive mode
        scrollX: true, // Always enable horizontal scrolling
        // The body's height is the panel's (styles.css overrides the inline
        // max-height DataTables sets from this); scrollY only has to be set for
        // DataTables to build a header and a scrolling body. It is the floor.
        scrollY: '170px',
        scrollCollapse: true,
        fixedHeader: false,
        select: true, // Enable row selection
        hover: true,
        stripe: true,
        // Off: DataTables' own widths render every row of every column to find the longest (seconds at a million rows).
        // table-widths.js gives each column one width from its values. The header and the rows stay in step without it:
        // scrollX sets the header cells to the body's at every draw and columns.adjust(), and the rows follow the header's
        // own scroll (table-score-ui.js).
        autoWidth: false,
        // Use Bootstrap 5 styling
        language: {
            lengthMenu: '_MENU_ rows',
            searchBuilder: {
                button: {
                    0: '<i class="fas fa-filter"></i> Filter',
                    1: '<i class="fas fa-filter"></i> Filters: 1',
                    _: '<i class="fas fa-filter"></i> Filters: %d'
                }
            }
        },
        // Configure buttons properly - include basic export functionality
        buttons: {
            buttons: [
                {
                    extend: 'csv',
                    text: 'CSV',
                    className: 'd-none', // Hidden button for programmatic use
                    // Export the data, not the display: the display rounds
                    // numbers to 4 decimals and wraps ids in HTML. The column
                    // renders return the raw value for any type but 'display'.
                    // a score column's header names its method and layer, always (the header cell carries it)
                    // a header's text; a cell as it is: the library's own formatter would change a name
                    // (a part in <...>, blanks at the edges, line ends)
                    exportOptions: { orthogonal: 'export', format: { header: (data, idx, node) => (node ? node.dataset.exportTitle || node.textContent : data), body: (data) => data } },
                    filename: function() {
                        // 'this' here refers to the DataTable API instance.
                        // Return the dynamically set property or fallback to a default name.
                        return `${(settings.title || 'Table').replace(/\s+/g, '_')}_${new Date().toISOString().slice(0,10)}`;
                      }
                }
            ]
        },
        searchBuilder: {
                // the columns a new condition can name: every one but those a provider keeps out of this table's
                // filter (a loop, operator decision 15). A selector of header cells, asked when a condition is made
                columns: FILTER_COLUMNS,
                // criteria AND top-level logic (an OR came back as AND), with
                // boolean conditions saved as num 'true' translated to Yes/No
                preDefined: searchBuilderPreDefined(builtFilter, tableData.booleanColumns || []),
                display: 'block', // Always display
                // "Equals" lists the values in one pass; typed for columns
                // with too many values to list (text, or numbers keeping
                // their number conditions)
                conditions: $.fn.dataTable.Criteria ? {
                    ...fastSelectConditions($.fn.dataTable.Criteria, $),
                    [TEXT_ONLY_TYPE]: textOnlyConditions($.fn.dataTable.Criteria),
                    [TEXT_ONLY_NUM_TYPE]: textOnlyNumConditions($.fn.dataTable.Criteria)
                } : {},
                // Limit depth to prevent overly complex queries; a line selection
                // can wrap a filter that has groups in one more
                depthLimit: Math.max(2, configDepth(settings.searchBuilderConfig)),
                layout: 'columns-2', // Modern layout with columns
                filterChanged: true, // Update table in real-time with changes
                greyscale: false, // Use full colors for better visibility
                i18n: {
                    add: 'Add condition',
                    conditions: CONDITION_NAMES,
                    button: {
                        0: '<i class="fas fa-filter"></i> Filter',
                        _: '<i class="fas fa-filter"></i> Filters (%d)'
                    },
                    clearAll: 'Clear all',
                    condition: 'Condition',
                    data: 'Column',
                    deleteTitle: 'Delete filtering rule',
                    left: '<i class="fas fa-angle-left"></i>',
                    logicAnd: 'AND',
                    logicOr: 'OR',
                    right: '<i class="fas fa-angle-right"></i>',
                    title: {
                        0: 'Advanced search',
                        _: 'Advanced search (%d)'
                    },
                    value: 'Value'
                }
            },
        // the filter is not run over rows that are held back for a column it names (utils/search-builder.js installHeldSearch)
        preDrawCallback: (st) => { st._azHeld = heldPending(settings.id, tableData.heldTypes); },
        initComplete: function() {
            // The DataTable instance is available as 'this' in the callback
            const api = this.api();

            // a row's name sets the focused cell or gene, by mouse and by keyboard
            bindNameFocus(api, entityType);
        }
    };
    
    if (headless) {
        // Only what the filter needs: SearchBuilder (Q) and the table (t). The search text, its toggles
        // and the conditions are options, applied as the table is made, as for an open table.
        tableOptions.dom = 'Qt';
        tableOptions.ordering = false;
        tableOptions.order = [];
        tableOptions.info = false;
        tableOptions.select = false;
        tableOptions.scrollX = false;
        tableOptions.scrollY = false;
        tableOptions.scrollCollapse = false;
        delete tableOptions.buttons;
        delete tableOptions.initComplete;
    }

    // Initialize the DataTable with Bootstrap 5 styling
    let dataTable;
    try {
        // Add Bootstrap 5 specific classes and styling
        tableOptions.classes = {
            sTable: 'dataTable table table-striped table-hover',
            sWrapper: 'dataTables_wrapper dt-bootstrap5',
            sFilterInput: 'form-control form-control-sm',
            sLengthSelect: 'form-select form-select-sm',
            sProcessing: 'dataTables_processing card'
        };
        
        // Bootstrap 5 pagination styling
        tableOptions.language = {
            ...tableOptions.language,
            paginate: {
                first: '<i class="fas fa-angle-double-left"></i>',
                previous: '<i class="fas fa-angle-left"></i>',
                next: '<i class="fas fa-angle-right"></i>',
                last: '<i class="fas fa-angle-double-right"></i>'
            }
        };
        
        // Ensure DOM includes SearchBuilder (Q) before filter (f)
        if (!tableOptions.dom.includes('Q')) {
            tableOptions.dom = '<"row az-sb-row"<"col-12"Q>>' +
                               '<"row az-table-row"<"col-sm-12"tr>>' +
                               '<"row az-foot-row"<"col-12"<"az-foot-info"i>lp>>';
        }
        
        // Initialize with SearchBuilder extension explicitly; it applies the
        // saved conditions (preDefined) in the same pass. No rebuild after
        // it: that rebuilt the filter from its own getDetails() and ran the
        // search over every row a second time (6 s at 484,125 rows).
        installCriteriaChanges($.fn.dataTable.Criteria, $.fn.dataTable.Group);
        dataTable = $(table).DataTable(tableOptions);
        // From here on, edits of the filter drop a line filter's derived column that nothing uses any
        // more. Attached after the table was built, so the conditions it was built from never purge.
        if (!headless) watchDerivedColumns(tableContainer, dataTable, settings);
        // what releaseTable lets go of: the options object (its `data` and `columns` are
        // captured by DataTables' own callbacks) and the box the derived-column handlers sit on
        dataTable.settings()[0]._azOptions = tableOptions;
        dataTable.settings()[0]._azBox = tableContainer;
        
        // the builder's box, which the Filter pop-over may hold by then
        const builderBox = dataTable.searchBuilder?.container?.();
        if (!headless) setTimeout(() => markLogicButtons($, builderBox || tableContainer), 100);
        
    } catch (error) {
        if (headless) throw error;          // who had it built says so
        console.error('Error initializing DataTable with SearchBuilder criteria:', error);
        dataTable = $(table).DataTable();
        if (conditionsOf(savedFilter).length) { FAILED.add(savedFilter); dataTable.clear().draw(); }       // held: no row passes a filter that is not applied
        else failedFilterNotice(tableContainer, error);
    }

    // a background build reads the rows from the DataTable itself and leaves the settings alone
    if (headless) return dataTable;

    Object.defineProperty(settings, 'searchBuilderConfig', {
        configurable: true,
        get() {
          // this function will run each time someone does `settings.searchBuilderConfig`
          try {
            if (FAILED.has(savedFilter)) return savedFilter;
            return dataTable.searchBuilder ? asSaved(heldAsSaved(blankAsNone(dataTable.searchBuilder.getDetails()), tableData.heldTypes, savedFilter), savedFilter, builtFilter) : {};
          } catch (error) {
            console.warn('Failed to get searchBuilder details, returning empty object', error);
            return {};
          }
        },
        // of a table that could not be built with its filter: another one, and it is built again (the same one handed back is no other)
        set: !FAILED.has(savedFilter) ? undefined : (value) => {
            if (value === savedFilter) return;
            Object.defineProperty(settings, 'searchBuilderConfig', { value, writable: true, configurable: true, enumerable: true });
            rebuild?.();
        }
      });

    // the search box's text, kept with the panel like its SearchBuilder
    Object.defineProperty(settings, 'searchText', {
        configurable: true,
        enumerable: true,
        get() {
          try {
            return dataTable.search() || '';
          } catch {
            return '';
          }
        }
      });

    // the rows per page are the table's own control: kept with the panel
    dataTable.on('length.dt', (e, st, length) => { settings.pageLength = length; });

    // Keep track of previous entries to detect changes
    let previousEntries = [];
    
    TableColumns.standOn(settings.id, tableData.of);
    Object.defineProperty(settings, 'currentEntries', {
        configurable: true,
        get() {
          // returns an array of the original-data indexes 
          // for every row that survives the current search/filter
          try {
            return dataTable
                .rows({ search: 'applied', order: 'applied' })
                .indexes()
                .toArray();
          } catch (error) {
            console.warn('Failed to get current entries, returning empty array', error);
            return [];
          }
        }
      });
    
    // Cell names fetched when needed: the Cell ID of the rows on the page
    // after every draw, and every name once something sorts or searches them
    if (entityType === 'cells') {
        dataTable.on('draw.dt', () => {
            showCellNames(dataTable);
            if (needsAllNames(dataTable)) loadAllCellNames(dataTable);
        });
        showCellNames(dataTable).then(() => dataTable.settings()[0]?._azFitNames?.());
        if (needsAllNames(dataTable)) loadAllCellNames(dataTable);         // a saved filter on them: no draw need come
    }

    // Initialize previousEntries with a deep copy
    previousEntries = [...settings.currentEntries];

    // The columns say what state they are in, and fill in place from here on
    bindColumns(dataTable, settings, tableContainer, { rebuild, entityType });
    filterBarOf(settings.id)?.adopt(dataTable, settings, searchSmart);

    // Add event listeners for data redraw (after search/filter changes). Registered after the columns' own draw listener, so a
    // panel told of the new rows finds them recorded as this filter's (table-columns.js setShown) and does not wait for more
    dataTable.on('draw.dt', function() {
        // Get the current entries (deep copy since toArray() is already made in the getter)
        const currentEntries = [...settings.currentEntries];
        // Check if the entries have changed; after an exchange the same numbers are of other cells
        const st = dataTable.settings()[0];
        let entriesChanged = st._azExchanged === true;
        st._azExchanged = false;
        if (previousEntries.length !== currentEntries.length) {
            entriesChanged = true;
        } else {
            for (let i = 0; i < currentEntries.length; i++) {
                if (currentEntries[i] !== previousEntries[i]) {
                    entriesChanged = true;
                    break;
                }
            }
        }
        
        // Only notify if entries actually changed
        if (entriesChanged && window.PanelManager && window.PanelManager.notifyPanels && settings.id) {
            // Update the previous entries with a deep copy
            previousEntries = [...currentEntries];
            
            // Notify panels when table selection changes
            window.PanelManager.notifyPanels('tableFiltered', { 
                id: settings.id,
                type: entityType 
            });
        }
    });
    
    // The opened table has its rows and its filter: the plots that read it may stop waiting
    // (utils/table-resolver.js), and are told next
    if (settings.id) TableResolver.panelPublished(settings.id);

    // Notify panels that table selection changed
    window.PanelManager.notifyPanels('tableFiltered', { 
        id: settings.id,
        type: entityType 
    });
    
    // The body follows the panel: CSS gives it the height, DataTables needs
    // telling when the width changes so the header columns stay over the body's.
    watchPanelSize(tableContainer, dataTable);

    // Return the DataTables instance
    return dataTable;
}

/** The list of names on the server the table's rows are of, which is not the page's while other cells are read; undefined where the rows hold names. */
const namesOf = (dataTable) => RemoteNames.listOf(dataTable.row(0).data()?._index);

/**
 * Write the names of the cells on the page into their Cell ID spans: those
 * in the browser at once, the others after one request for exactly these.
 * @param {Object} dataTable - DataTables API instance
 */
export function showCellNames(dataTable) {
    const cells = namesOf(dataTable);
    if (!cells) return Promise.resolve();
    let body;
    try {
        body = dataTable.table().body();
    } catch {
        return Promise.resolve();
    }
    const fill = () => {
        for (const span of body.querySelectorAll('.entity-index-value[data-token]')) {
            const token = span.getAttribute('data-token'), name = RemoteNames.listOf(token)?.peek(RemoteNames.tokenIndex(token));
            if (name !== undefined && span.getAttribute('data-entity') !== name) {
                span.setAttribute('data-entity', name);
                span.textContent = name;
            }
        }
    };
    fill();
    const missing = [];
    for (const span of body.querySelectorAll('.entity-index-value[data-token]')) {
        const i = RemoteNames.tokenIndex(span.getAttribute('data-token'));
        if (cells.peek(i) === undefined) missing.push(i);
    }
    if (!missing.length) return Promise.resolve();
    return cells.ensure(missing).then(fill, (error) => {
        console.warn('Cell names for the rows on the page not read:', error && error.message);
    });
}

/**
 * Whether the table's search, sort or filter involves the Cell ID column
 * while the names are not all in the browser: a search of the text, a sort
 * on the column, a column or SearchBuilder condition on it.
 * @param {Object} dataTable - DataTables API instance
 */
export function needsAllNames(dataTable) {
    const cells = namesOf(dataTable);
    if (!cells || cells.allLoaded || !cells.canLoadAll) return false;
    try {
        if (dataTable.search()) return true;
        if ((dataTable.order() || []).some(o => o[0] === 0)) return true;
        if (dataTable.column(0).search()) return true;
        if (dataTable.searchBuilder && JSON.stringify(dataTable.searchBuilder.getDetails() || {}).includes('"Cell ID"')) return true;
    } catch {
        return false;
    }
    return false;
}

/**
 * Load every cell name (once) and apply the sort, search or filter that
 * needs them: rows are read again, so the table orders and matches the names.
 * @param {Object} dataTable - DataTables API instance
 * @returns {Promise<boolean>} whether the names are all here now
 */
export async function loadAllCellNames(dataTable) {
    const cells = namesOf(dataTable);
    if (!cells || cells.allLoaded) return true;
    const container = dataTable.table().container();
    container.classList.add('az-names-loading');
    let note = container.querySelector('.az-names-note');
    if (!note) {
        note = document.createElement('div');
        note.className = 'az-names-note small text-muted';
        container.insertBefore(note, container.firstChild);
    }
    note.textContent = 'Loading all cell names to search and sort on them…';
    try {
        await cells.all();
    } catch (error) {
        note.textContent = `Cell names could not be loaded: ${error && error.message ? error.message : error}`;
        container.classList.remove('az-names-loading');
        dataTable.settings()[0]?._azHoldAgain?.();          // a filter on the names says so, and so do its plots
        return false;
    }
    try {
        dataTable.rows().invalidate('data');
        dataTable.draw(false);
    } finally {
        note.remove();
        container.classList.remove('az-names-loading');
    }
    return true;
}

/**
 * Re-align the header and body columns when the table's box changes size
 * (layout split, window resize), debounced to one adjust per burst.
 */
function watchPanelSize(container, dataTable) {
    if (!window.ResizeObserver || !container) return;
    let timer = null;
    const ro = new ResizeObserver(() => {
        clearTimeout(timer);
        timer = setTimeout(() => {
            try {
                if (container.isConnected) dataTable.columns.adjust();
            } catch { /* table destroyed meanwhile */ }
        }, 80);
    });
    ro.observe(container);
    dataTable.on('destroy.dt', () => { clearTimeout(timer); ro.disconnect(); });
}


/**
 * Put new rows into a table that has the same columns, keeping the table:
 * its search, sort order, page length and scroll stay where the user left
 * them. False when the columns differ, or what its filter means (the caller rebuilds the table).
 * @param {Object} dataTable - DataTables API instance
 * @param {{data: Array, columns: Array}} tableData - from loadTableData
 * @returns {boolean} whether the rows were replaced
 */
export function replaceRowsInPlace(dataTable, tableData, settings, view) {
    if (!dataTable || !tableData || !Array.isArray(tableData.data) || !tableData.data.length) return false;
    const have = (dataTable.settings()[0].aoColumns || []).map(c => `${c.mData}|${c.sTitle}`);
    const want = (tableData.columns || []).map(c => `${c.data}|${c.title}`);
    if (have.length !== want.length || have.some((h, i) => h !== want[i])) return false;
    if (!standsAsWritten(dataTable.searchBuilder?.getDetails(), settings.searchBuilderConfig, namesIn(tableData.columns, true))) {
        view.carry();
        filterBarOf(settings.id)?.keepFocus();      // the new table's filter has the field that is being typed in
        return false;
    }
    dataTable.clear();
    dataTable.rows.add(tableData.data);
    TableColumns.standOn(settings.id, tableData.of);
    dataTable.settings()[0]._azExchanged = true;
    dataTable.draw(false);
    return true;
}

/**
 * Put a drawn line into a table's settings (the line-selection tool,
 * utils/line-select.js): the column its condition is on, and the condition on the
 * filter, joined to the conditions already there by an outer AND. The table
 * is rebuilt from the settings by the caller (refreshTable).
 *
 * A slanted line adds only the derived column y - m*x (an identical one
 * already in the table is reused), which reads its two sources itself
 * (column-read.js); a horizontal line the y column, a vertical one the x
 * column, with the condition on that column itself.
 *
 * @param {Object} settings - the table panel's settings
 * @param {{x: Object, y: Object, cond: Object}} line - the axes' columns
 *     ({type, key, column}) and lineCondition() of the line
 * @returns {Object} the column the condition is on, added or found
 */
export function applyLineToSettings(settings, { x, y, cond }) {
    // the filter as values (the DataTable's live view goes with the rebuild)
    freezeTableState(settings);
    const columns = Array.isArray(settings.columns) ? settings.columns.slice() : [];
    const ensure = (ref) => {
        const have = columns.find(c => sameColumn(c, ref));
        if (have) return have;
        const added = { type: ref.type, key: ref.key, column: ref.column };
        columns.push(added);
        return added;
    };
    let target;
    if (cond.kind === 'horizontal') {
        target = ensure(y);
    } else if (cond.kind === 'vertical') {
        target = ensure(x);
    } else {
        let derived = derivedColumn(y, x, cond.m, getColumnDisplayName);
        const same = columns.find(c => sameExpr(c, derived));
        if (same) {
            derived = same;
        } else {
            // another expression under the same name: told apart by a number
            const base = derived.key;
            for (let n = 2; columns.some(c => c.type === 'derived' && c.key === derived.key); n++) {
                derived = { ...derived, key: `${base} (${n})` };
            }
            columns.push(derived);
        }
        target = derived;
    }
    const value = cond.kind === 'slope' ? cond.b : cond.value;
    settings.columns = columns;
    settings.searchBuilderConfig = addCriterion(settings.searchBuilderConfig,
        numberCriterion(getColumnDisplayName(target), getColumnKey(target), cond.op, value));
    return target;
}

/**
 * Export table data to CSV using DataTables built-in export functionality
 * @param {Object} dataTable - The DataTables instance
 */
export async function exportTableToCsv(dataTable) {
    try {
        // a score column that is not ready has no values to write: say which, and write nothing
        const live = typeof dataTable.api === 'function' ? dataTable.api() : dataTable;
        const owner = live.settings()[0]._panelSettings;
        const old = () => refuseFile(owner && owner.id ? document.getElementById(`table-container-${owner.id}`) : null);
        // rows of other cells than the page's: no file, by the sentence of every reader of them
        const others = () => !!(owner && owner.id && TableColumns.ofOtherCells(owner.id)) && (old() || (notify('Not downloaded', TableColumns.otherRows(owner.id), 'warning'), true));
        // rows held while the filter waits or is refused are not the filter's: no file, by the words that stand over the table
        const held = () => {
            const gate = owner && owner.id ? TableColumns.gateFor(owner.id, owner, { own: true }) : null;
            const words = gate && describeHeldRows(gate);
            if (words) notify('Not downloaded', `${words.headline} ${words.text}`, 'warning');
            return !!words;
        };
        if (others()) return;
        const blocked = owner && owner.id ? TableColumns.entries(owner.id).find(e => !e.reader.view.exportable) : null;
        if (blocked) {
            notify('CSV export is not available', blocked.reader.view.exportNote, 'warning');
            return;
        }
        if (old() || held()) return;
        // the file names every row: names of cells fetched when needed are loaded for it
        let table = dataTable;
        if (typeof table.api === 'function') table = table.api();
        const cellTable = table.column && table.column(0).header() && table.column(0).header().textContent === 'Cell ID';
        if (cellTable && DataManager.cellNamesOnDemand() && table.table) {
            await loadAllCellNames(table);
            if (others() || old() || held()) return;          // a change made while the names were read
        }
        // Get DataTables API object
        let api;
        if (typeof dataTable.api === 'function') {
            api = dataTable.api();
        } else {
            // When using jQuery object directly
            api = dataTable;
        }
        api.button('.buttons-csv').trigger()
    } catch (error) {
        console.error('Error exporting table to CSV:', error);
        notify('CSV export failed', error.message || 'The table could not be turned into a file.', 'error');
    }
}