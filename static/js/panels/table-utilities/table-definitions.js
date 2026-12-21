/**
 * The DataTables column of each kind of table column, made at once from what the entry (table-columns.js) holds: a provider's source (a gene
 * score, a group's statistic), or a column of the dataset or a derived one. A cell is the reader's: the value at the row's position, or the word
 * for the state the column is in. A column that has no values yet gets the type its saved condition has, so the filter builder holds the condition as
 * it was saved; the table is built again when the values are there.
 */
import { VALUE_LIST_MAX } from '../../utils/categories.js';
import { TEXT_ONLY_TYPE, TEXT_ONLY_NUM_TYPE, moreDistinctThan, impossibleDayType } from '../../utils/search-builder.js';
import { getSource } from '../../utils/source-registry.js';
import { tableHalfOf } from '../../utils/table-source.js';
import { conditionsOf, namesByTitle } from '../../utils/score-column.js';
import { getColumnDisplayName } from './column-read.js';
import { TableColumns } from './table-columns.js';

/** An attribute value or header markup: the characters that would end it escaped. */
export function escapeAttr(text) {
    return String(text).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/**
 * The DataTables column of a source (a gene-signature score, or a provider's series). Its `data` is a key no row
 * has (the row objects stay as they are); the cell is the reader's: the value at the row's position, or the word
 * for the state the source is in (utils/score-column.js). A numerical column is filtered and sorted by number, a
 * categorical one by its label (typed, as the name of a cell is).
 * @param {Object} column - `{type, key, column, label}`
 * @param {string} columnKey
 * @param {{render: Function}} reader - panels/table-utilities/table-columns.js
 */
function sourceDefinition(column, columnKey, reader) {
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

/** The type a condition was saved with on a column: by its data key, or by its title when the saved key is not one of the table's. */
function savedTypeOf(config, key, title, keys) {
    return conditionsOf(config).filter(node => typeof node.type === 'string' && (node.origData === key || namesByTitle(node, keys, title)))
        .map(node => node.type)[0] || null;
}

/** What a condition of a saved type is held as while its column has no values: typed text, typed numbers, or a date. */
const heldType = (saved) => (/^num/.test(saved) || saved === TEXT_ONLY_NUM_TYPE ? TEXT_ONLY_NUM_TYPE : saved === 'date' ? 'date' : TEXT_ONLY_TYPE);

/**
 * The SearchBuilder type a column's values call for: a column with more values than its "Equals" lists (a barcode, the Cell ID, a float
 * column) is filtered by typing, a numeric one keeping the number conditions; text that is a date no calendar has is a date.
 * @param {{vec: ?ArrayLike<number>, codes: ?ArrayLike<number>, categories: ?string[]}} reader
 * @param {Object|undefined} filter - the saved filter
 * @param {string} key
 * @returns {string|null}
 */
function searchTypeOf(reader, filter, key) {
    if (reader.vec) return moreDistinctThan(reader.vec, VALUE_LIST_MAX) ? TEXT_ONLY_NUM_TYPE : null;
    if (!reader.codes) return null;
    return reader.categories.length > VALUE_LIST_MAX ? TEXT_ONLY_TYPE : impossibleDayType(reader.categories, filter, key);
}

/**
 * A column of the dataset or a derived one. `held` collects the type a condition was saved with, for a column that has no values yet.
 * @param {Object} column
 * @param {string} key
 * @param {{reader: Object, snap: Object}} entry
 * @param {Object|undefined} filter - the saved filter
 * @param {{booleans: string[], held: Map<string, string>}} out
 */
function datasetDefinition(column, key, entry, filter, out) {
    const { reader } = entry;
    const name = getColumnDisplayName(column);
    const def = { title: escapeAttr(name), searchBuilderTitle: name, data: key, defaultContent: '', className: 'dt-center',
        render: (data, type, row, meta) => reader.render(type, meta.row) };
    if (reader.vec || reader.codes) {
        if (entry.snap && entry.snap.boolean) {
            // Yes/No for display, filtering and type detection, so a SearchBuilder "Equals Yes" matches
            out.booleans.push(key);
            def.type = 'string';
        } else {
            const type = searchTypeOf(reader, filter, key);
            if (type) def.searchBuilderType = type;
        }
    } else {
        const saved = savedTypeOf(filter, key, name, out.keys);
        if (saved) { def.searchBuilderType = heldType(saved); out.held.set(key, saved); }
    }
    return def;
}

/**
 * The DataTables column for a table column.
 * @returns {Object}
 */
export function columnDefinition(column, key, entry, filter, out) {
    return tableHalfOf(column) ? sourceDefinition(column, key, entry.reader) : datasetDefinition(column, key, entry, filter, out);
}

/**
 * A column's values arrived in a table that is drawn: its type is looked at again (the table typed it empty), and so is its SearchBuilder type.
 * @param {Object} dataTable - DataTables API instance
 * @param {number} idx - the column's position
 * @param {{reader: Object, snap: Object, key: string, column: Object}} entry
 * @param {Object|undefined} filter - the saved filter
 */
export function retype(dataTable, idx, entry, filter) {
    const st = dataTable.settings()[0];
    const col = st.aoColumns[idx];
    if (!col || tableHalfOf(entry.column)) return;
    const { reader } = entry;
    col.sType = entry.snap && entry.snap.boolean ? 'string' : null;
    $.fn.dataTable.ext.oApi._fnColumnTypes(st);
    col.searchBuilderType = (reader.vec || reader.codes) ? searchTypeOf(reader, filter, entry.key) || undefined : undefined;
}

/**
 * The filter as the user saved it: a condition on a column that had no values when the table was built was held as typed text (or
 * typed numbers), and says the type it was saved with again.
 * @param {Object} details - the SearchBuilder's getDetails()
 * @param {Map<string, string>|undefined} held - data key -> the saved type
 */
export function heldAsSaved(details, held) {
    if (!held || !held.size || !details) return details;
    const walk = (node) => {
        if (!node || typeof node !== 'object') return node;
        if (Array.isArray(node.criteria)) return { ...node, criteria: node.criteria.map(walk) };
        return held.has(node.origData) ? { ...node, type: held.get(node.origData) } : node;
    };
    return walk(details);
}

/** Whether a column a condition was saved for, and has no values yet, is still being read. */
export const heldPending = (id, held) => !!held && [...held.keys()].some((key) => {
    const entry = TableColumns.entries(id).find((e) => e.key === key);
    return !!entry && entry.reader.view.kind === 'pending';
});
