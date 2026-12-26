/**
 * The keys the Cell Table and the Gene Table share: the DataTable's own state as the panels save it (table-utilities/).
 * Their defaults are the `_settings` literals of the two panels.
 */
import { string, number, boolean, object, list, dataRef } from './vocabulary.js';

/** The type of a column the table computes itself (utils/line-select.js): of no slot, so no other panel takes one. */
const COMPUTED = 'derived';

/** What a table's column holds beside a data reference: the user's own name, and how a computed column is computed (one of the two). */
function columnKeys(columnSlots) {
    const operand = (doc, extra) => dataRef(doc, columnSlots, { computed: COMPUTED, role: 'any', ...extra });
    return {
        name: string('The column\'s title, the user\'s own; absent: the title the table gives it.', { nullable: true, plots: 'none', why: 'a title; a filter finds its column by the column\'s key first' }),
        formula: object('`derived`: the formula the column is computed by.', {
            f: string('The formula with its operands as `$0`, `$1`, in the order of `of`: + - * / ^, brackets, abs, sqrt, exp, log, log2, log10, log1p, min, max. The check reads only its operands: a formula that cannot be read fails on the page.', { plots: 'none', why: 'no plot reads a computed column' }),
            of: list('The operands.', operand('A column of the dataset, or `{col: <column key>}` for another column of this table.', { keys: {
                col: string('The key of another column of this table.', { plots: 'none', why: 'no plot reads a computed column' }) } })),
            text: string('The formula as it was written; the column\'s title when it has no `name`.', { plots: 'none', why: 'a title' })
        }),
        expr: object('`derived`: y - m * x, the line of the selection tool.', {
            y: operand('The column y.'),
            x: operand('The column x.'),
            m: number('The slope m.', { plots: 'none', why: 'no plot reads a computed column' })
        })
    };
}

/** The keys both tables have; `columns` takes the slots of its table (`columnSlots` of each descriptor). */
export function tableKeys(columnSlots) {
    return {
        columns: list('The extra columns after the index, each a data reference (a provider column such as a score or a grouping also fits), or a column the table computes (`derived`).',
            dataRef('One column.', columnSlots, { computed: COMPUTED, role: 'any', keys: columnKeys(columnSlots) }), { default: [], plots: 'data', label: 'Extra columns' }),
        searchBuilderEnabled: boolean('Whether the filter builder is on; always on.', { default: true, plots: 'none', why: 'the filter builder is always on; the filter is `searchBuilderConfig`', label: 'Filter builder' }),
        responsive: boolean('Whether the table is responsive; off: it uses the panel\'s size.', { default: false, plots: 'none', why: 'the table is built with `responsive: false` whatever this says; it changes nothing', label: 'Responsive layout' }),
        fixedHeader: boolean('Whether the header stays while scrolling; not used: the table is built without a fixed header whatever this says.', { default: true, plots: 'none', why: 'the table is built with `fixedHeader: false` whatever this says; it changes nothing', label: 'Fixed header' }),
        searchBuilderConfig: object('The filter, as the DataTables SearchBuilder writes it: `{logic: "AND" | "OR", criteria: [{condition, data, origData, type, value}, ...]}`; `data` is the column title, `origData` its key; a criterion with its own `criteria` is a group.', {
            logic: string('How the criteria join: AND or OR.'),
            criteria: list('The conditions and groups.', object('One condition or group.', {}, { open: true }))
        }, { spellings: true, default: () => ({ criteria: [] }), defaultNote: 'no filter', plots: 'data', rule: 'table.filter', param: 'conditions', label: 'Filter' }),
        filterFolded: boolean('Whether the filter\'s conditions were folded to one line; not used: they open from the table\'s filter button.', { plots: 'none', why: 'the page no longer folds the filter; it changes nothing', label: 'Fold the filter' }),
        searchText: string('The search box\'s text.', { default: '', plots: 'data', rule: 'table.filter', param: 'search', label: 'Search text' }),
        searchRegex: boolean('The search box reads its text as a regular expression.', { default: false, plots: 'data', rule: 'table.filter', param: 'regex', label: 'Regex search' }),
        searchSmart: boolean('The search box matches words in any order.', { default: true, plots: 'data', rule: 'table.filter', param: 'smart', label: 'Smart search' }),
        searchCaseInsensitive: boolean('The search box ignores case.', { default: true, plots: 'data', rule: 'table.filter', param: 'case_insensitive', label: 'Ignore case' }),
        pageLength: number('Rows per page; the panel shows 25 when absent.', { integer: true, min: 1, plots: 'look', label: 'Rows per page' }),
        currentEntries: list('The rows passing the filter, read by the panel when saved; written by the app.', string('A row name.'), { default: [], transient: true, holds: 'names' }),
        closedSelection: object('The selection a closed table keeps; written by the app.', {}, { open: true, transient: true, holds: 'names' })
    };
}

/** `methods` of the Cell Table (a gene table keeps its parameters in `scoreOptions`): `cleanMethods` keeps these two. */
export const METHODS_SPEC = object('Methods ▾: the parameters of the statistics over the table\'s cells, present only when not at their default.', {
    detect_above: number('A gene counts as expressed in a cell above this value (above 0).', { min: 0, rule: ['stat.fraction_of_cells', 'stat.mean_expressing'], param: 'detect_above' }),
    clip: number('Clip z-scores at plus and minus this value (above 0); null: not clipped.', { min: 0, nullable: true, rule: 'stat.zscore_mean', param: 'clip' })
}, { transient: false, plots: 'data', label: 'Methods' });
