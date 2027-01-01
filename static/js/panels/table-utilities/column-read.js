/**
 * Reading the values of one table column from the dataset, with the Coverage that says what is missing and why (the plot's
 * sentences, utils/coverage.js). The store (table-columns.js) calls these for every column of a table, one request each;
 * a derived column (the line tool, utils/line-select.js) reads its two sources the same way.
 */
import { DataManager } from '../../data-manager.js';
import { isDerived, derivedValues } from '../../utils/line-select.js';
import { isScoreColumn } from '../../utils/score-column.js';
import { tableHalfOf } from '../../utils/table-source.js';
import {
    Coverage, GAP, ROLE, classifyColumn, classifyValues, classifyMatrixColumn,
    classifyError, missingEntity, unreadableCell, classifyFocusRow
} from '../../utils/coverage.js';

/**
 * Load data for a specific column
 * @param {Object} column - The column configuration
 * @param {string} entityType - Type of entities ('cells' or 'genes')
 * @param {AbortSignal} [signal] - Optional abort signal to allow cancellation
 * @returns {Promise<Array>} - The column data
 */
export async function loadColumnData(column, entityType, signal = null) {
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

export const FOCUSED_CELL_COLUMNS = new Set(['focused_cell', '_focused_cell']);
export const FOCUSED_GENE_COLUMNS = new Set(['focused_gene', '_focused_gene']);

/** All-null values for a placeholder column that names no entity. */
function unresolvedPlaceholder(kind, n) {
    return { values: Array(n).fill(null), unresolved: kind };
}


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
    if (column.name) {
        return column.name;              // the user's own (table-view.js rename)
    } else if (column.formula) {
        return column.formula.text;      // as it was written
    } else if (isDerived(column)) {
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
 * The series a column's values make, the form its reader holds (table-columns.js): numbers as one Float64Array (a missing value is NaN, the
 * precision the values came with), Yes/No as codes over ['No', 'Yes'], anything else as codes over its distinct texts.
 * @param {ArrayLike<*>} values
 * @param {boolean} [names] - what a column without a single value is one of: names (true) or numbers
 * @returns {{values: Float64Array}|{codes: Uint32Array, categories: string[], MISSING: number, rank?: number[], boolean?: boolean}}
 */
export function seriesOfValues(values, names = false) {
    const n = values.length;
    let numbers = true, booleans = true, seen = false;
    for (let i = 0; i < n && (numbers || booleans); i++) {
        const v = values[i];
        if (v === null || v === undefined) continue;
        seen = true;
        if (typeof v !== 'number') numbers = false;
        if (typeof v !== 'boolean') booleans = false;
    }
    if (numbers && (seen ? !booleans : !names)) {
        const out = new Float64Array(n);
        for (let i = 0; i < n; i++) { const v = values[i]; out[i] = v === null || v === undefined ? NaN : v; }
        return { values: out };
    }
    const codes = new Uint32Array(n);
    if (booleans && seen) {
        for (let i = 0; i < n; i++) { const v = values[i]; codes[i] = v === null || v === undefined ? 2 : v ? 1 : 0; }
        return { codes, categories: ['No', 'Yes'], MISSING: 2, rank: [0, 1], boolean: true };
    }
    const index = new Map();
    const categories = [];
    for (let i = 0; i < n; i++) {
        const v = values[i];
        if (v === null || v === undefined) { codes[i] = 0xFFFFFFFF; continue; }
        const text = typeof v === 'string' ? v : String(v);
        let at = index.get(text);
        if (at === undefined) { at = categories.length; index.set(text, at); categories.push(text); }
        codes[i] = at;
    }
    return { codes, categories, MISSING: 0xFFFFFFFF };
}
