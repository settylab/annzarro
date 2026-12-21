/**
 * Utilities for loading and processing table data
 */
import { notify } from '../../utils/notify.js';
import { refuseFile } from '../../utils/load-scope.js';
import { removedColumnsNotice } from '../../utils/notice-rules.js';
import { isBooleanColumn, renderBoolean, searchBuilderPreDefined, TEXT_ONLY_TYPE, TEXT_ONLY_NUM_TYPE, manyValuesType, impossibleDayType, textOnlyConditions, textOnlyNumConditions, failedFilterNotice, rebuildWithoutFilter, retryWith, markLogicButtons, fastSelectConditions, installCriteriaChanges } from '../../utils/search-builder.js';
import { VALUE_LIST_MAX } from '../../utils/categories.js';
import { isDerived, derivedValues, derivedColumn, sameExpr, sameColumn, numberCriterion, addCriterion, configDepth, referencedKeys, orphanedDerived } from '../../utils/line-select.js';
import { DataManager } from '../../data-manager.js';
import { RemoteNames } from '../../utils/remote-names.js';
import { populateColumnsCellTable, populateColumnsGeneTable, setupColumnSelectionEvents, syncSelectedColumns, cellTableSources, geneTableSources } from './table-ui-make.js'
import { freezeSelection } from '../../utils/closed-table.js';
import { getColumnKey } from '../../utils/column-key.js';
import { TableResolver } from '../../utils/table-resolver.js';
import { lineSelectButton } from './line-select-ui.js';
import { isScoreColumn } from '../../utils/score-column.js';
import { tableHalfOf, rowsOf } from '../../utils/table-source.js';
import { getSource } from '../../utils/source-registry.js';
import { TableScores } from './table-scores.js';
import { bindScoreColumns, FILTER_COLUMNS } from './table-score-ui.js';
import {
    Coverage, GAP, ROLE, classifyColumn, classifyValues, classifyMatrixColumn,
    classifyError, missingEntity, unreadableCell, classifyFocusRow
} from '../../utils/coverage.js';

/**
 * Load data for a table
 * @param {Object} settings - The table settings
 * @param {string} entityType - Type of entities ('cells' or 'genes')
 * @param {AbortSignal} [signal] - Optional abort signal to allow cancellation
 * @returns {Promise<Object>} - The table data with column definitions
 */
export async function loadTableData(settings, entityType, signal = null) {
    try {
        // Check if already aborted
        if (signal && signal.aborted) {
            throw new DOMException('Table data loading aborted', 'AbortError');
        }
        
        // Load entity index based on entity type. Cells whose names are
        // fetched when needed (huge datasets) are rows with a token in place
        // of the name; the Cell ID column shows the names of the rows on the
        // page (showCellNames), and a sort, search or export on the names
        // loads them all once (loadAllCellNames).
        const entityIndex = entityType === 'cells'
            ? DataManager.getCellsForPanel()
            : DataManager.getGenes();
        
        if (!entityIndex || entityIndex.length === 0) {
            const err = new Error(`No ${entityType} found in dataset`);
            // This one genuinely RESTRICTS: with no entity names there are no
            // rows at all, so "nothing shown" is the truth rather than a lie.
            err.coverage = Coverage.missing(GAP.UNAVAILABLE,
                `this dataset supplied no ${entityType} names`,
                { source: `${entityType} names`, unit: entityType });
            throw err;
        }
        // One entry per requested column. A column that never lands in this
        // list has not been classified, and Coverage.merge turns that into a
        // visible UNREPORTED rather than an absence nobody notices.
        const columnCoverages = [];
        const booleanColumns = [];   // data keys of Yes/No columns (search-builder.js)
        
        // Check if aborted after fetching entity index
        if (signal && signal.aborted) {
            throw new DOMException('Table data loading aborted after entity index fetch', 'AbortError');
        }
        
        // First initialize the data array with the entity index
        const data = entityIndex.map(entity => ({ "_index": entity }));
        
        // Create basic column definitions with entity index
        const columnDefinitions = [{
            title: entityType === 'cells' ? 'Cell ID' : 'Gene ID',
            data: '_index',
            className: 'dt-center entity-index',
            render: function(data, type) {
                // a token: the name if it is in the browser, else filled in
                // when the row is shown. Live, not captured: the rows are
                // replaced in place on a part step with the same column.
                if (RemoteNames.isToken(data)) {
                    const cells = DataManager.getCells();
                    const name = cells instanceof RemoteNames ? cells.peek(RemoteNames.tokenIndex(data)) : undefined;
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
        
        // Only process additional columns if specified
        if (settings.columns && settings.columns.length > 0) {
            // For each column, load the data and create column definitions
            for (const column of settings.columns) {
                // Check for abort before loading each column
                if (signal && signal.aborted) {
                    throw new DOMException(`Table data loading aborted before loading column ${getColumnKey(column)}`, 'AbortError');
                }
                
                // A source's column (a gene-signature score, a provider's series) is not loaded here: the table is
                // built at once and the column fills in place when the series is there
                // (panels/table-utilities/table-score-ui.js). Its cells are read from the series by row, so no row
                // object gets a property for it.
                if (isScoreColumn(column) && rowsOf(column) === entityType) {
                    columnCoverages.push(Coverage.complete(entityIndex.length, entityType));
                    columnDefinitions.push(scoreColumnDefinition(column, getColumnKey(column),
                        TableScores.readerOf(settings.id || settings._tableId || '', column)));
                    continue;
                }

                // Load data based on column type
                const loaded = await loadColumnData(column, entityType, signal);
                const columnData = loaded.values;
                
                // Check if aborted after loading column data
                if (signal && signal.aborted) {
                    throw new DOMException(`Table data loading aborted after loading column ${getColumnKey(column)}`, 'AbortError');
                }
                
                // Add column data to the data object. EXACTLY ONE coverage is
                // pushed per requested column: pushing the loader's verdict here
                // and a second one below would count one bad column twice in the
                // notice.
                const columnKey = getColumnKey(column);
                if (Array.isArray(columnData) && columnData.length === entityIndex.length) {
                    columnCoverages.push(loaded.coverage);
                    data.forEach((row, i) => {
                        row[columnKey] = columnData[i];
                    });
                    
                    // Add column definition
                    const displayName = getColumnDisplayName(column);
                    if (isBooleanColumn(columnData)) {
                        // Yes/No for display, filtering and type detection, so
                        // a SearchBuilder "Equals Yes" matches (it saw raw
                        // booleans, typed the column num, and kept 0 rows)
                        booleanColumns.push(columnKey);
                        columnDefinitions.push({
                            title: escapeAttr(displayName),   // the header is markup: the name as text
                            searchBuilderTitle: displayName,   // SearchBuilder lists it as text
                            data: columnKey,
                            className: 'dt-center',
                            type: 'string',
                            render: renderBoolean
                        });
                        continue;
                    }
                    columnDefinitions.push({
                        title: escapeAttr(displayName),   // the header is markup: the name as text
                            searchBuilderTitle: displayName,   // SearchBuilder lists it as text
                        data: columnKey,
                        className: 'dt-center',
                        render: function(data, type) {
                            if (type === 'display') {
                                // Format based on data type
                                if (data === null || data === undefined) {
                                    return '<span class="text-muted">N/A</span>';
                                } else if (typeof data === 'number') {
                                    return data.toFixed(4).replace(/\.?0+$/, '');
                                } else if (typeof data === 'boolean') {
                                    return data ? 'Yes' : 'No';
                                }
                                // a value of the dataset: shown as text, not parsed as markup
                                return escapeAttr(data);
                            }
                            return data;
                        }
                    });
                } else {
                    // The column is DROPPED from the table here. That used to be
                    // console-only: the user saw a table simply missing a column
                    // they had asked for, with no indication why.
                    console.error(`Column data length (${columnData?.length}) doesn't match entity count (${entityIndex.length}) for ${columnKey}`);
                    // When the loader already said WHY -- absent from the
                    // dataset, failed read, unfindable cell -- that reason is
                    // the news and stands as the column's one coverage. Only a
                    // length mismatch the loader thought was fine needs its own.
                    columnCoverages.push(
                        loaded.coverage.isComplete
                            ? Coverage.missing(GAP.FAILED,
                                `returned ${Array.isArray(columnData) ? columnData.length : 0} values for ${entityIndex.length} ${entityType}, `
                                + 'so the column was left out of the table',
                                { source: columnKey, unit: entityType, total: entityIndex.length,
                                  role: ROLE.DESCRIBES })
                            : loaded.coverage);
                }
            }
        }
        
        // Final abort check before returning
        if (signal && signal.aborted) {
            throw new DOMException('Table data loading aborted before completion', 'AbortError');
        }
        
        // A column with more distinct values than VALUE_LIST_MAX (the Cell
        // ID, a barcode, a float column of a gene table) is filtered by
        // typing: SearchBuilder's "Equals" dropdown would hold one option per
        // row. A numeric one keeps the number conditions (manyValuesType).
        columnDefinitions.forEach(def => {
            if (def.searchBuilderType) return;       // a score column: numbers, filtered by typing
            const values = def.data === '_index' ? entityIndex : data.map(row => row[def.data]);
            const type = manyValuesType(values, VALUE_LIST_MAX) || impossibleDayType(values, settings.searchBuilderConfig, def.data);
            if (type) def.searchBuilderType = type;
        });

        return {
            coverage: Coverage.merge(
                columnCoverages.length ? columnCoverages : [Coverage.complete(entityIndex.length, entityType)],
                entityType
            ),
            data: data,
            columns: columnDefinitions,
            booleanColumns: booleanColumns,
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
 * The DataTables column of a source (a gene-signature score, or a provider's series). Its `data` is a key no row
 * has (the row objects stay as they are); the cell is the reader's: the value at the row's position, or the word
 * for the state the source is in (utils/score-column.js). A numerical column is filtered and sorted by number, a
 * categorical one by its label (typed, as the name of a cell is).
 * @param {Object} column - `{type, key, column, label}`
 * @param {string} columnKey
 * @param {{render: Function}} reader - panels/table-utilities/table-scores.js
 */
function scoreColumnDefinition(column, columnKey, reader) {
    const categorical = (getSource(column.type) || {}).valueType === 'categorical';
    // a provider whose categories are few enough to list says so: its "Equals" lists them (a grouping's groups, CAT-6)
    const half = tableHalfOf(column);
    const listed = categorical && !!half && half.listsCategories === true;
    return {
        title: escapeAttr(getColumnDisplayName(column)),   // the header is markup: the name as text
        searchBuilderTitle: getColumnDisplayName(column),   // SearchBuilder lists it as text
        data: columnKey,
        defaultContent: '',
        className: 'dt-center az-score-col',
        type: categorical ? 'string' : 'num',
        searchBuilderType: listed ? 'string' : categorical ? TEXT_ONLY_TYPE : TEXT_ONLY_NUM_TYPE,
        render: (data, type, row, meta) => reader.render(type, meta.row)
    };
}

/**
 * Load data for a specific column
 * @param {Object} column - The column configuration
 * @param {string} entityType - Type of entities ('cells' or 'genes')
 * @param {AbortSignal} [signal] - Optional abort signal to allow cancellation
 * @returns {Promise<Array>} - The column data
 */
async function loadColumnData(column, entityType, signal = null) {
    if (isDerived(column)) return loadDerivedColumn(column, entityType, signal);
    const { type, key, column: columnName } = column;
    const source = `${type}.${key}` + (columnName ? `.${columnName}` : '');
    const expected = entityType === 'cells'
        ? (DataManager.getCells() || []).length
        : (DataManager.getGenes() || []).length;

    // A table column DESCRIBES rows that are on screen regardless of whether it
    // could be read: 75,000 rows do not vanish because one column is missing.
    // Without this the panel's merged `shown` fell to 0 and the notice read
    // "No cells shown (of 75,000)" above a fully populated table.
    const opts = { unit: entityType, source, role: ROLE.DESCRIBES };

    try {
        const loaded = await _loadColumnValues(column, entityType, signal);

        // A response body, when there is one, is classified as a body -- NOT as
        // the array extracted from it. `response.data[key]` is `undefined` both
        // when the column is absent from the dataset and when the read failed,
        // so extracting first destroys the one discriminator the server gives
        // us. This is the whole reason the plot and the table used to give
        // opposite answers for one response.
        if (loaded.response) {
            return {
                values: loaded.values,
                coverage: classifyColumn({
                    column: loaded.column, response: loaded.response,
                    expected, ...opts
                })
            };
        }

        // Paths with no response body to inspect say for themselves what they
        // could not find; everything else goes through the same value
        // classifier the plot uses.
        if (loaded.unresolved) {
            // A placeholder the panel should have pinned when it was made
            // (pinFocusPlaceholders). Reading the current focus here would
            // make the column follow it, so it is reported, not guessed.
            return {
                values: loaded.values,
                coverage: Coverage.missing(GAP.UNREPORTED,
                    `this column names no ${loaded.unresolved}: it is a "focused ${loaded.unresolved}" `
                    + `placeholder that was not resolved to a ${loaded.unresolved} -- remove it and add `
                    + `the ${loaded.unresolved} you want`,
                    { ...opts, total: expected })
            };
        }
        if (loaded.unavailable) {
            // One sentence, shared with the plot -- see missingEntity().
            const { kind, name, cell } = loaded.unavailable;
            return {
                values: loaded.values,
                coverage: kind === 'cell'
                    ? unreadableCell(cell || (name ? { name } : null), { ...opts, total: expected })
                    : missingEntity(kind, name, { ...opts, total: expected })
            };
        }
        if (loaded.matrixKey !== undefined) {
            // obsm/varm/obsp/varp/layer bodies carry no key-presence signal,
            // so they go through the matrix rule the plot uses. Reading this
            // identical body by a different rule is what once made the table
            // say "failed to read" (error) beside the plot's "not in this
            // dataset" (warning), on one page.
            // A slice taken AT one entity (obsp/varp row, layer row/column)
            // carries `slice`, so an all-blank one names that entity and the
            // fix -- the same sentence the plot gives (classifyFocusRow).
            return {
                values: loaded.values,
                coverage: loaded.slice
                    ? classifyFocusRow({
                        values: loaded.values, expected, key: loaded.matrixKey,
                        ...loaded.slice, ...opts
                    })
                    : classifyMatrixColumn({
                        values: loaded.values, expected, key: loaded.matrixKey, ...opts
                    })
            };
        }
        if (loaded.unsupported) {
            // Nobody taught the table to load this column type. That is a
            // defect in our code, and UNREPORTED is what says so out loud
            // rather than dressing it up as missing data.
            return {
                values: loaded.values,
                coverage: Coverage.missing(GAP.UNREPORTED,
                    `the table does not know how to load a "${type}" column`,
                    { ...opts, total: expected })
            };
        }

        return {
            values: loaded.values,
            coverage: classifyValues({ values: loaded.values, expected, ...opts })
        };
    } catch (error) {
        if (error && error.name === 'AbortError') throw error;
        console.error(`Error loading column data for ${source}:`, error);
        // The all-null fallback is kept -- the table still renders -- but the
        // reason now travels with it instead of being logged and dropped.
        return {
            values: Array(expected).fill(null),
            coverage: (error.coverage ? error.coverage.asDescribing() : null)
                || classifyError(error, { ...opts, total: expected })
        };
    }
}

/**
 * A derived column of the line-selection tool: y - m*x of two columns of this
 * table's rows (utils/line-select.js). Its sources are read like any column,
 * so a source that is missing or unreadable says so in the coverage, and the
 * derived values are null where a source value is.
 * @param {Object} column - {type: 'derived', key, expr: {y, x, m}}
 * @param {string} entityType - 'cells' or 'genes'
 * @param {AbortSignal} [signal]
 * @returns {Promise<{values: Array, coverage: Object}>}
 */
async function loadDerivedColumn(column, entityType, signal = null) {
    const { y, x, m } = column.expr;
    const ly = await loadColumnData(y, entityType, signal);
    const lx = await loadColumnData(x, entityType, signal);
    const expected = entityType === 'cells'
        ? (DataManager.getCells() || []).length
        : (DataManager.getGenes() || []).length;
    const source = column.key;
    const readable = (l) => Array.isArray(l.values) && l.values.length === expected;
    if (!readable(ly) || !readable(lx)) {
        return {
            values: Array(expected).fill(null),
            coverage: Coverage.merge([ly.coverage, lx.coverage], entityType)
        };
    }
    const values = derivedValues(ly.values, lx.values, m);
    const sources = [ly.coverage, lx.coverage];
    return {
        values,
        coverage: sources.every(c => c.isComplete)
            ? classifyValues({ values, expected, unit: entityType, source, role: ROLE.DESCRIBES })
            : Coverage.merge(sources, entityType)
    };
}

/**
 * Fetch one table column's raw values, together with the PROVENANCE its caller
 * needs to classify them. Throws on failure.
 *
 * Returns `{ values, response?, column?, unavailable?, unsupported? }`:
 *
 *   - `response` + `column` -- an obs/var body, to be classified as a body.
 *     Returning `response.data[key]` alone would collapse "the column is not in
 *     this dataset" (key ABSENT) and "the read failed" (key present, empty)
 *     into one indistinguishable `undefined`, which is precisely how the table
 *     came to contradict the plot about the same server response.
 *   - `unavailable` -- `{kind, name, cell?}` for a cell/gene that is not in
 *     THIS dataset (or, `cell` from DataManager.locateCell, a cell outside the
 *     subset that an older server cannot read). It used to return a full-length array of nulls, which the
 *     classifier could only read as "legitimately blank"; the sentence is now
 *     built by `missingEntity`, shared with the plot.
 *   - `matrixKey` -- this came from an obsm/varm/obsp/varp/layer member, whose
 *     body has no key-presence signal (see `classifyMatrixColumn`).
 *   - `slice` -- `{kind, name, focused}` when that read was taken AT one cell
 *     or gene (obsp/varp row, layer row/column), for `classifyFocusRow`.
 *   - `unsupported` -- an unrecognised column type; a defect in this function.
 *
 * Callers must go through `loadColumnData`, which attaches the Coverage.
 */
async function _loadColumnValues(column, entityType, signal = null) {
    const { type, key, column: columnName } = column;

    // obsp/varp answer with a LIST OF ROWS. Reaching straight for `data[0]`
    // turns an empty body -- `{"data": []}`, the server's measured shape for an
    // absent key -- into `undefined`, which is indistinguishable from a
    // malformed row and classifies as a read failure. That is B1's
    // extract-before-classify shape one level down, and it made the table say
    // "failed to read" where the plot said "not in this dataset" for the same
    // body. An empty body stays an empty ARRAY so `classifyMatrixColumn` can
    // recognise it.
    const firstRow = (body) =>
        (Array.isArray(body) && body.length > 0) ? body[0] : [];

    try {
        // Check if already aborted before any data loading
        if (signal && signal.aborted) {
            throw new DOMException(`Table column data loading aborted for ${type}.${key}.${columnName}`, 'AbortError');
        }
        
        // Load data based on column type and entity type
        if (entityType === 'cells') {
            // Cell table data
            if (type === 'obs') {
                const obsData = await DataManager.loadObs({
                    signal,
                    columns: [key]
                });
                return { values: obsData.data ? obsData.data[key] : undefined,
                         response: obsData, column: key };
            } else if (type === 'obsm') {
                const obsmData = await DataManager.loadObsm({
                    signal,
                    obsmKey: key,
                    columnName: columnName
                });
                return { values: obsmData.data, matrixKey: key };
            } else if (type === 'obsp') {
                // The named cell; a cell the subset does not show is read by
                // its dataset row (DataManager.locateCell)
                if (FOCUSED_CELL_COLUMNS.has(columnName)) return unresolvedPlaceholder('cell', DataManager.getCells().length);
                const name = columnName;
                const cell = await DataManager.locateCell(name);
                if (DataManager.cellRowParams(cell)) {
                    const obspData = await DataManager.loadObsp({ obspKey: key, cell, signal });
                    return { values: firstRow(obspData.data), matrixKey: key,
                             slice: { kind: 'cell', name, focused: false } };
                }
                return {
                    values: Array(DataManager.getCells().length).fill(null),
                    unavailable: { kind: 'cell', name, cell }
                };
            } else if (type === 'layer') {
                if (FOCUSED_GENE_COLUMNS.has(columnName)) {
                    return unresolvedPlaceholder('gene', DataManager.getCells().length);
                } else {
                    // For fixed gene in layer
                    const geneIndex = DataManager.getGeneIndex(columnName);
                    
                    if (geneIndex >= 0) {
                        const layerData = await DataManager.loadLayer({
                            signal,
                            layerName: key,
                            cols: [geneIndex]
                        });
                        return { values: layerData.data, matrixKey: key,
                                 slice: { kind: 'gene', name: columnName, focused: false } };
                    }
                    return {
                        values: Array(DataManager.getCells().length).fill(null),
                        unavailable: { kind: 'gene', name: columnName }
                    };
                }
            }
        } else {
            // Gene table data
            if (type === 'var') {
                const varData = await DataManager.loadVar({
                    signal,
                    columns: [key]
                });
                return { values: varData.data ? varData.data[key] : undefined,
                         response: varData, column: key };
            } else if (type === 'varm') {
                const varmData = await DataManager.loadVarm({
                    signal,
                    varmKey: key,
                    columnName: columnName
                });
                return { values: varmData.data, matrixKey: key };
            } else if (type === 'varp') {
                if (FOCUSED_GENE_COLUMNS.has(columnName)) {
                    return unresolvedPlaceholder('gene', DataManager.getGenes().length);
                } else {
                    // For fixed gene in varp
                    const geneIndex = DataManager.getGeneIndex(columnName);
                    
                    if (geneIndex >= 0) {
                        const varpData = await DataManager.loadVarp({
                            signal,
                            varpKey: key,
                            rows: [geneIndex]
                        });
                        return { values: firstRow(varpData.data), matrixKey: key,
                                 slice: { kind: 'gene', name: columnName, focused: false } };
                    }
                    return {
                        values: Array(DataManager.getGenes().length).fill(null),
                        unavailable: { kind: 'gene', name: columnName }
                    };
                }
            } else if (type === 'layer') {
                // The named cell's expression row; also for a cell the
                // subset does not show (see obsp above)
                if (FOCUSED_CELL_COLUMNS.has(columnName)) return unresolvedPlaceholder('cell', DataManager.getGenes().length);
                const name = columnName;
                const cell = await DataManager.locateCell(name);
                if (DataManager.cellRowParams(cell)) {
                    const layerData = await DataManager.loadLayer({ layerName: key, cell, signal });
                    return { values: layerData.data, matrixKey: key,
                             slice: { kind: 'cell', name, focused: false } };
                }
                return {
                    values: Array(DataManager.getGenes().length).fill(null),
                    unavailable: { kind: 'cell', name, cell }
                };
            }
        }
        
        return { values: [], unsupported: true };
    } catch (error) {
        // Rethrow -- including aborts. The all-null fallback and the reason for
        // it now live together in loadColumnData's catch. Swallowing here is
        // what turned a read failure into a column of "N/A" that looked exactly
        // like data which is legitimately absent.
        console.error(`Error loading column data for ${type}.${key}.${columnName}:`, error);
        throw error;
    }
}

const FOCUSED_CELL_COLUMNS = new Set(['focused_cell', '_focused_cell']);
const FOCUSED_GENE_COLUMNS = new Set(['focused_gene', '_focused_gene']);

/** All-null values for a placeholder column that names no entity. */
function unresolvedPlaceholder(kind, n) {
    return { values: Array(n).fill(null), unresolved: kind };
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
        renames.set(getColumnKey(col), { key: getColumnKey(to), title: `${to.key}: ${name}` });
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
 * Get display name for a column
 *
 * A column picked from a cell or gene is named after it ("connectivities:
 * HSPC_Old_1#..."). A placeholder column from an older session is pinned to
 * a name when its panel is made (pinFocusPlaceholders); one that reaches here
 * names no entity and says so.
 * @param {Object} column - The column object
 * @returns {string} - The display name
 */
export function getColumnDisplayName(column) {
    if (isDerived(column)) {
        return column.key;
    } else if (isScoreColumn(column)) {
        return tableHalfOf(column).label(column);
    } else if (column.type === 'obs' || column.type === 'var') {
        return `${column.key}`;
    } else if (column.type === 'obsm' || column.type === 'varm') {
        return `${column.key}:${column.column}`;
    } else if (column.type === 'obsp' || column.type === 'varp' || column.type === 'layer') {
        // a cell the subset does not show is still a column, and says so
        const notShown = name => (DataManager.cellShown(name) === false ? ' (not shown)' : '');
        if (FOCUSED_CELL_COLUMNS.has(column.column)) {
            return `${column.key}: no cell (unresolved placeholder)`;
        } else if (FOCUSED_GENE_COLUMNS.has(column.column)) {
            return `${column.key}: no gene (unresolved placeholder)`;
        } else if (column.column) {
            return `${column.key}: ${column.column}${notShown(column.column)}`;
        }
        return `${column.key}`;
    }
    return `${column.type}:${column.key}:${column.column}`;
}

/**
 * Initialize DataTables instance
 * @param {HTMLElement} tableContainer - The container for the table
 * @param {Object} tableData - The table data
 * @param {Object} settings - The table settings
 * @param {string} entityType - Type of entities ('cells' or 'genes')
 * @returns {Object} - The DataTables instance
 */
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
        settings.closedSelection = keptSelection(selection);
    }
}

/**
 * A closed table's selection as its settings hold it (utils/closed-table.js): the rows that passed, by name, for
 * whoever filters by the table. Derived, so it is never copied into a config, a link or a panel set (toJSON).
 * @param {{passing, seen}|null} selection
 */
export function keptSelection(selection) {
    return selection ? { ...selection, toJSON: () => undefined } : null;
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
    freezeTableState(settings, opts);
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
                if (/^ao.*Callback$/.test(key) && Array.isArray(st[key])) st[key].length = 0;
            }
            // the options as given, and the copies DataTables made of them
            // (`aoColumns`, `aaData`): their render functions close over the rows
            if (st.oInit) {
                for (const key of ['data', 'aaData', 'columns', 'aoColumns']) st.oInit[key] = null;
            }
            for (const key of ['aoData', 'aoColumns', 'aiDisplay', 'aiDisplayMaster', 'aoHeader', 'aoFooter', 'aoPreSearchCols']) {
                if (Array.isArray(st[key])) st[key].length = 0;
            }
            st._panelSettings = null;
        }
        // handlers and data of every element of the table, the original <table>
        // (restored where it was, outside the wrapper) included
        for (const el of [node, tableNode]) if (el) $(el).find('*').addBack().off().removeData();
    }
}

/**
 * Keep a table free of derived columns (the line filter's `y - m*x`, utils/line-select.js) that no
 * condition uses any more. SearchBuilder says every change of its conditions (a condition deleted
 * or its column changed, a group deleted, Clear All) on its container; each time, the derived
 * columns still named by the filter are worked out, and any other is removed from the table's
 * columns and from the column chooser's list, with ONE rebuild of the table (the same event the
 * Apply Changes button sends). Nothing else changes: a table with no derived column, or none
 * orphaned, does nothing here. Ordinary columns, the axes a line added included, always stay.
 * @param {HTMLElement} tableContainer
 * @param {Object} dataTable - DataTables API instance
 * @param {Object} settings - the panel's settings (columns, id)
 */
function watchDerivedColumns(tableContainer, dataTable, settings) {
    const $box = $(tableContainer);
    $box.off('.azDerived');
    const check = () => {
        if (!Array.isArray(settings.columns) || !settings.columns.some(isDerived)) return;
        let details;
        try {
            details = dataTable.searchBuilder.getDetails();
        } catch {
            return;
        }
        const gone = orphanedDerived(settings.columns, referencedKeys(details), getColumnKey);
        if (!gone.length) return;
        settings.columns = settings.columns.filter(c => !gone.includes(c));
        syncSelectedColumns(settings.id, settings);
        document.dispatchEvent(new CustomEvent('columnsUpdated', { detail: { id: settings.id, columns: settings.columns } }));
    };
    // a deleted condition or group, a column changed (SearchBuilder's events on its box)
    $box.on('dtsb-redrawContents.azDerived dtsb-dropCriteria.azDerived dtsb-clearContents.azDerived change.azDerived', (e) => {
        if (e.target && e.target.closest && e.target.closest('.dtsb-searchBuilder')) check();
    });
    // Clear All says nothing on the box; the filter it empties redraws the table
    dataTable.off('draw.dt.azDerived').on('draw.dt.azDerived', check);
}

/**
 * The `smart` flag DataTables is given: smart search splits the term at
 * spaces and wraps each word as ^(?=.*?WORD).*$, which breaks a regular
 * expression (`Mid|Old` became (?=.*?Mid|Old), so Old matched only at the
 * start of a row). A regular expression is searched as written.
 * @param {boolean} regex
 * @param {boolean} smart - the Smart Search button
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
export function initializeDataTable(tableContainer, tableData, settings, entityType, { headless = false, retry = false } = {}) {
    trackSearchBuilder();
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
        columns: tableData.columns,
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
        lengthChange: false, // Hide default length selector as we have our own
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
        // SearchBuilder on its own full-width row, the text search on a slim
        // full-width row below it. Side by side (9/3 columns by VIEWPORT
        // width), a table in a split panel squeezed both, and the search box
        // and its label overflowed onto the builder.
        dom: '<"row az-sb-row"<"col-12"Q>><"row az-search-row"<"col-12"f>>' +
             '<"row az-table-row"<"col-sm-12"tr>>' +
             '<"row"<"col-sm-12 col-md-7"i><"col-sm-12 col-md-5"p>>',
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
        autoWidth: true, // essential for column name alignment with content
        // Use Bootstrap 5 styling
        language: {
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
                    exportOptions: { orthogonal: 'export', format: { header: (data, idx, node) => (node && node.dataset && node.dataset.exportTitle) || data } },
                    filename: function() {
                        // 'this' here refers to the DataTable API instance.
                        // Return the dynamically set property or fallback to a default name.
                        return `${settings.title.replace(/\s+/g, '_')}_${new Date().toISOString().slice(0,10)}`;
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
                preDefined: searchBuilderPreDefined(settings.searchBuilderConfig, tableData.booleanColumns || []),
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
                    add: 'Add Condition',
                    button: {
                        0: '<i class="fas fa-filter"></i> Filter',
                        _: '<i class="fas fa-filter"></i> Filters (%d)'
                    },
                    clearAll: 'Clear All',
                    condition: 'Condition',
                    data: 'Column',
                    "delete": 'Delete',
                    deleteTitle: 'Delete filtering rule',
                    left: '<i class="fas fa-angle-left"></i>',
                    logicAnd: 'AND',
                    logicOr: 'OR',
                    right: '<i class="fas fa-angle-right"></i>',
                    title: {
                        0: 'Advanced Search',
                        _: 'Advanced Search (%d)'
                    },
                    value: 'Value'
                }
            },
        initComplete: function() {
            // The DataTable instance is available as 'this' in the callback
            const api = this.api();

            // Add event handlers for entity selection
            // the name is text the user can select and copy, so it stays a span; Enter and Space do what a click does
            api.on('keydown', '.entity-index-value', function(e) {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this.click(); }
            });
            api.on('click', '.entity-index-value', function() {
                // attr, not .data(): the name is filled in after the row is drawn
                const entity = this.getAttribute('data-entity');
                const token = this.getAttribute('data-token');
                if (entityType === 'cells') {
                    if (token && !entity) {
                        DataManager.nameOfCell(token).then(name => { if (name) DataManager.setFocusedCell(name); }).catch(() => {});
                    } else {
                        DataManager.setFocusedCell(entity);
                    }
                } else {
                    DataManager.setFocusedGene(entity);
                }
            });
            
            // Access the search container - find it relative to the table container
            const tableContainer = this.api().table().container();

            // For Bootstrap 5 integration, the search input is in a different location
            const $searchInput = $(tableContainer).find('div.dataTables_filter input');
            
            // If search input found, create a wrapper and add buttons
            if ($searchInput.length) {
                console.log('Found search input for custom buttons');
                
                // Find the search container in Bootstrap 5 integration
                const $searchParent = $(tableContainer).find('div.dataTables_filter');
                
                // Create the search options container 
                const $searchOptions = $('<div class="dt-search-options"></div>');
                
                // Generate unique IDs for buttons based on table ID or a random number
                const tableId = this.api().table().node().id || Math.floor(Math.random() * 10000);
                const btnRegexId = `btnRegex_${tableId}`;
                const btnSmartId = `btnSmart_${tableId}`;
                const btnCaseId = `btnCase_${tableId}`;
                
                // Add the search control buttons with tooltips - initial state matching our variables
                // Using more intuitive symbols that match the functionality
                $searchOptions.append(`
                    <button id="${btnRegexId}" class="dt-search-option btn btn-sm${useRegex ? ' active' : ''}" 
                            title="Regular Expression Mode">
                        .*
                    </button>
                    <button id="${btnSmartId}" class="dt-search-option btn btn-sm${useSmart ? ' active' : ''}"${useRegex ? ' disabled' : ''}
                            title="${useRegex ? 'Smart search does not apply to a regular expression' : 'Smart Search (default)'}">
                        <i class="fas fa-magic"></i>
                    </button>
                    <button id="${btnCaseId}" class="dt-search-option btn btn-sm${!useCaseInsensitive ? ' active' : ''}" 
                            title="Case Sensitive">
                        Aa
                    </button>
                `);
                
                // the line-selection tool (line-select-ui.js), before the search box
                const lineButton = settings.id ? lineSelectButton(settings.id, entityType) : null;

                // For Bootstrap 5 integration, we need to create a container
                // that works with the Bootstrap layout
                const $container = $('<div class="dt-search-container d-flex align-items-center mb-2"></div>');
                
                // In Bootstrap 5 integration, we need to restructure the search area
                const $label = $searchParent.find('label');
                
                if ($label.length) {
                    // Save the label text
                    const labelText = $label.text();
                    
                    // Create a new label with proper Bootstrap 5 styling
                    const $newLabel = $('<label class="form-label me-2 dt-search-label"></label>').text(labelText);
                    
                    // Clear the parent and build our new structure
                    $searchParent.empty();
                    
                    // One slim row: label, input (takes the width), options
                    $container.removeClass('mb-2').addClass('az-search-line');
                    const $inputGroup = $('<div class="input-group input-group-sm flex-grow-1"></div>');
                    $inputGroup.append($searchInput);
                    $searchOptions.attr('aria-label', 'Search options');
                    if (lineButton) $container.append(lineButton);
                    $container.append($newLabel, $inputGroup, $searchOptions);
                    
                    // Add the container to the search parent
                    $searchParent.append($container);
                } else {
                    // Just append the search options after the input
                    $searchOptions.insertAfter($searchInput);
                    if (lineButton) $(lineButton).insertBefore($searchInput);
                }
                
                // 5) A small helper to re-draw with current flags. Smart
                // search does not apply to a regular expression: DataTables
                // would split it at spaces and put each word in a lookahead,
                // ^(?=.*?Mid|Old).*$, where `Old` then matches only at the
                // start, so `Mid|Old` found only Mid.
                function applySearch() {
                    const term = $searchInput.val();
                    api.search(term, useRegex, searchSmart(useRegex, useSmart), useCaseInsensitive).draw();
                    $(`#${btnSmartId}`).prop('disabled', useRegex)
                        .attr('title', useRegex ? 'Smart search does not apply to a regular expression' : 'Smart Search (default)');
                }
    
                // 6) Wire up clicks
                $(`#${btnRegexId}`).on('click', function() {
                    useRegex = !useRegex;
                    keepToggles();
                    $(this).toggleClass('active', useRegex);
                    applySearch();
                });
                
                $(`#${btnSmartId}`).on('click', function() {
                    useSmart = !useSmart;
                    keepToggles();
                    $(this).toggleClass('active', useSmart);
                    applySearch();
                });
                
                $(`#${btnCaseId}`).on('click', function() {
                    useCaseInsensitive = !useCaseInsensitive;
                    keepToggles();
                    // Treating button as "Case Sensitive" - active when useCaseInsensitive is false
                    $(this).toggleClass('active', !useCaseInsensitive);
                    applySearch();
                });

                $searchInput.on('input', function() {
                    applySearch();
                });
                
            }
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
        tableOptions.autoWidth = false;
        delete tableOptions.buttons;
        delete tableOptions.initComplete;
    }

    // Initialize the DataTable with Bootstrap 5 styling
    let dataTable;
    try {
        // Add Bootstrap 5 specific classes and styling
        tableOptions.classes = {
            sTable: 'table table-striped table-hover',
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
            tableOptions.dom = '<"row az-sb-row"<"col-12"Q>><"row az-search-row"<"col-12"f>>' +
                               '<"row az-table-row"<"col-sm-12"tr>>' +
                               '<"row"<"col-sm-12 col-md-7"i><"col-sm-12 col-md-5"p>>';
        }
        
        // Initialize with SearchBuilder extension explicitly; it applies the
        // saved conditions (preDefined) in the same pass. No rebuild after
        // it: that rebuilt the filter from its own getDetails() and ran the
        // search over every row a second time (6 s at 484,125 rows).
        installCriteriaChanges($.fn.dataTable.Criteria);
        dataTable = $(table).DataTable(tableOptions);
        // From here on, edits of the filter drop a line filter's derived column that nothing uses any
        // more. Attached after the table was built, so the conditions it was built from never purge.
        if (!headless) watchDerivedColumns(tableContainer, dataTable, settings);
        // what releaseTable lets go of: the options object (its `data` and `columns` are
        // captured by DataTables' own callbacks) and the box the derived-column handlers sit on
        dataTable.settings()[0]._azOptions = tableOptions;
        dataTable.settings()[0]._azBox = tableContainer;
        
        if (!headless) setTimeout(() => markLogicButtons($, tableContainer), 100);
        
    } catch (error) {
        console.error('Error initializing DataTable with SearchBuilder criteria:', error);
        // a saved filter that cannot be built is dropped: built again with an empty, working filter editor
        const rebuilt = retry ? null : rebuildWithoutFilter(settings, error, tableContainer,
            retryWith(initializeDataTable, tableContainer, tableData, settings, entityType, { headless, retry: true }));
        if (rebuilt) return rebuilt;
        failedFilterNotice(tableContainer, error);
        dataTable = $(table).DataTable();
    }

    // a background build reads the rows from the DataTable itself and leaves the settings alone
    if (headless) return dataTable;

    Object.defineProperty(settings, 'searchBuilderConfig', {
        configurable: true,
        get() {
          // this function will run each time someone does `settings.searchBuilderConfig`
          try {
            return dataTable.searchBuilder ? dataTable.searchBuilder.getDetails() : {};
          } catch (error) {
            console.warn('Failed to get searchBuilder details, returning empty object', error);
            return {};
          }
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

    // Keep track of previous entries to detect changes
    let previousEntries = [];
    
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
        showCellNames(dataTable);
    }

    // Add event listeners for data redraw (after search/filter changes)
    dataTable.on('draw.dt', function() {
        // Get the current entries (deep copy since toArray() is already made in the getter)
        const currentEntries = [...settings.currentEntries];
        
        // Check if the entries have changed
        let entriesChanged = false;
        
        if (previousEntries.length !== currentEntries.length) {
            entriesChanged = true;
        } else {
            // Compare the entries arrays - they should be in the same order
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
    
    // Initialize previousEntries with a deep copy
    previousEntries = [...settings.currentEntries];

    // The gene-signature score columns say what state they are in, and fill in place from here on
    bindScoreColumns(dataTable, settings, tableContainer);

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

/** An attribute value: the characters that would end it escaped. */
function escapeAttr(text) {
    return String(text).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/**
 * Write the names of the cells on the page into their Cell ID spans: those
 * in the browser at once, the others after one request for exactly these.
 * @param {Object} dataTable - DataTables API instance
 */
export function showCellNames(dataTable) {
    const cells = DataManager.getCells();
    if (!(cells instanceof RemoteNames)) return Promise.resolve();
    let body;
    try {
        body = dataTable.table().body();
    } catch {
        return Promise.resolve();
    }
    const fill = () => {
        for (const span of body.querySelectorAll('.entity-index-value[data-token]')) {
            const name = cells.peek(RemoteNames.tokenIndex(span.getAttribute('data-token')));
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
    const cells = DataManager.getCells();
    if (!(cells instanceof RemoteNames) || cells.allLoaded || !cells.canLoadAll) return false;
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
    const cells = DataManager.getCells();
    if (!(cells instanceof RemoteNames) || cells.allLoaded) return true;
    const container = dataTable.table().container();
    container.classList.add('az-names-loading');
    let note = container.querySelector('.az-names-note');
    if (!note) {
        note = document.createElement('div');
        note.className = 'az-names-note small text-muted';
        container.insertBefore(note, container.firstChild);
    }
    note.textContent = 'Loading all cell names to search and sort on them...';
    try {
        await cells.all();
    } catch (error) {
        note.textContent = `Cell names could not be loaded: ${error && error.message ? error.message : error}`;
        container.classList.remove('az-names-loading');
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
 * them. False when the columns differ (the caller rebuilds the table).
 * @param {Object} dataTable - DataTables API instance
 * @param {{data: Array, columns: Array}} tableData - from loadTableData
 * @returns {boolean} whether the rows were replaced
 */
export function replaceRowsInPlace(dataTable, tableData) {
    if (!dataTable || !tableData || !Array.isArray(tableData.data) || !tableData.data.length) return false;
    const have = (dataTable.settings()[0].aoColumns || []).map(c => `${c.mData}|${c.sTitle}`);
    const want = (tableData.columns || []).map(c => `${c.data}|${c.title}`);
    if (have.length !== want.length || have.some((h, i) => h !== want[i])) return false;
    dataTable.clear();
    dataTable.rows.add(tableData.data);
    dataTable.draw(false);
    return true;
}

/**
 * Put a drawn line into a table's settings (the line-selection tool,
 * utils/line-select.js): the columns it needs, and its condition on the
 * filter, joined to the conditions already there by an outer AND. The table
 * is rebuilt from the settings by the caller (refreshTable).
 *
 * A slanted line adds its two axes' columns and the derived column y - m*x
 * (an identical one already in the table is reused); a horizontal line only
 * the y column, a vertical one only the x column, with the condition on
 * that column itself.
 *
 * @param {Object} settings - the table panel's settings
 * @param {{x: Object, y: Object, cond: Object}} line - the axes' columns
 *     ({type, key, column}) and lineCondition() of the line
 * @returns {{columns: Object[], column: Object}} the columns added or found, and the one
 *     the condition is on
 */
export function applyLineToSettings(settings, { x, y, cond }) {
    // the filter as values (the DataTable's live view goes with the rebuild)
    freezeTableState(settings);
    const columns = Array.isArray(settings.columns) ? settings.columns.slice() : [];
    const found = [];
    const ensure = (ref) => {
        const have = columns.find(c => sameColumn(c, ref));
        if (have) { found.push(have); return have; }
        const added = { type: ref.type, key: ref.key, column: ref.column };
        columns.push(added);
        found.push(added);
        return added;
    };
    let target;
    if (cond.kind === 'horizontal') {
        target = ensure(y);
    } else if (cond.kind === 'vertical') {
        target = ensure(x);
    } else {
        ensure(x);
        ensure(y);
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
        found.push(derived);
        target = derived;
    }
    const value = cond.kind === 'slope' ? cond.b : cond.value;
    settings.columns = columns;
    settings.searchBuilderConfig = addCriterion(settings.searchBuilderConfig,
        numberCriterion(getColumnDisplayName(target), getColumnKey(target), cond.op, value));
    return { columns: found, column: target };
}

/**
 * The column chooser after columns were added from outside it: it lists them
 * and ticks them, so the next tick in the chooser keeps them (the chooser
 * rebuilds the table's columns from its ticks).
 * @param {Object} settings - the table panel's settings
 * @param {string} tableRows - 'cells' or 'genes'
 */
export async function settleColumnChooser(settings, tableRows) {
    await refreshColumnChooser(settings, tableRows);
    syncSelectedColumns(settings.id, settings);
}

/**
 * Rebuild a table's column chooser: its lists of focused and locked entities
 * change with the focus and with every lock in every plot.
 * @param {Object} panelSettings - The table panel's settings
 * @param {string} tableRows - The table's rows ('cells' or 'genes')
 */
export async function refreshColumnChooser(panelSettings, tableRows) {
    if (!panelSettings?.id) return;
    const datasetStructure = await DataManager.getDatasetStructure(DataManager.getCurrentDataset());
    if (!datasetStructure) return;
    // Which tabs exist depends on the TABLE, not on the focus.
    const sources = tableRows === 'cells' ? cellTableSources() : geneTableSources();

    //Make everything blank to start fresh
    for (const source of sources) {
        const contentContainer = document.getElementById(`${source.id}-content-${panelSettings.id}`);
        if (contentContainer == null) return;
        // the add row's choice goes with the rebuild (table-ui-make.js buildEntityTab puts it back)
        const addState = contentContainer.querySelector('.az-entity-add');
        contentContainer.__keptAdd = addState && addState.__state ? addState.__state() : null;
        contentContainer.innerHTML = '';

        // a search field only on the long column lists (see createDataTabs)
        if (['obs', 'obsm', 'var', 'varm'].includes(source.id)) {
            const searchContainer = document.createElement('div');
            searchContainer.className = 'input-group input-group-sm mb-2';

            const searchIcon = document.createElement('span');
            searchIcon.className = 'input-group-text';
            searchIcon.innerHTML = '<i class="fas fa-search"></i>';

            const searchInput = document.createElement('input');
            searchInput.type = 'text';
            searchInput.className = 'form-control column-search';
            searchInput.placeholder = `Search ${source.label.toLowerCase()}...`;
            searchInput.setAttribute('data-tab', source.id);

            searchContainer.appendChild(searchIcon);
            searchContainer.appendChild(searchInput);
            contentContainer.appendChild(searchContainer);
        }

        //Add back the checkboxList element
        const checkboxList = document.createElement('div');
        checkboxList.className = 'checkbox-list';
        contentContainer.appendChild(checkboxList);
    }

    //Add them back
    if (tableRows === 'cells') {
        populateColumnsCellTable(sources, datasetStructure, panelSettings.id, panelSettings);
    }
    else {
        populateColumnsGeneTable(sources, datasetStructure, panelSettings.id, panelSettings);
    }

    // Set up event listeners for column selection
    setupColumnSelectionEvents(panelSettings.id, panelSettings, tableRows);
}

/**
 * Update table when focus changes
 *
 * Only the column chooser is rebuilt, since it offers the new focused
 * entity. The table itself never changes: every column names its cell or
 * gene (issue #9), so a focus change cannot move a column, its values or the
 * filter conditions on it.
 * @param {Object} dataTable - The DataTables instance
 * @param {string} entity - The focused entity
 * @param {string} entityType - Which focus changed ('cells' or 'genes')
 * @param {string} [tableEntityType] - The table's own rows ('cells' or 'genes').
 *     Defaults to the opposite of `entityType`, the only pairing that existed
 *     before tables listened to both foci.
 */
export async function updateTableOnFocusChange(dataTable, entity, entityType, tableEntityType) {
    const panelSettings = dataTable.settings()[0]._panelSettings;
    if (!panelSettings || !panelSettings.columns) {
        return;
    }
    const tableRows = tableEntityType || (entityType === 'genes' ? 'cells' : 'genes');
    await refreshColumnChooser(panelSettings, tableRows);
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
        const blocked = owner && owner.id ? TableScores.entries(owner.id).find(e => !e.reader.view.exportable) : null;
        if (blocked) {
            notify('CSV export is not available', blocked.reader.view.exportNote, 'warning');
            return;
        }
        const old = () => refuseFile(owner && owner.id ? document.getElementById(`table-container-${owner.id}`) : null);
        if (old()) return;
        // the file names every row: names of cells fetched when needed are loaded for it
        let table = dataTable;
        if (typeof table.api === 'function') table = table.api();
        const cellTable = table.column && table.column(0).header() && table.column(0).header().textContent === 'Cell ID';
        if (cellTable && DataManager.cellNamesOnDemand() && table.table) {
            await loadAllCellNames(table);
            if (old()) return;          // a change made while the names were read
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