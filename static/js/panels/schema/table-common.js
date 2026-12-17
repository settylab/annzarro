/**
 * The keys the Cell Table and the Gene Table share: the DataTable's own state as the panels save it (table-utilities/).
 * Their defaults are the `_settings` literals of the two panels.
 */
import { string, number, boolean, object, list, dataRef } from './vocabulary.js';

/** The keys both tables have; `columns` takes the slots of its table (`columnSlots` of each descriptor). */
export function tableKeys(columnSlots) {
    return {
        columns: list('The extra columns after the index, each a data reference (a provider column such as a score or a grouping also fits).',
            dataRef('One column.', columnSlots, { role: 'any' }), { default: [], plots: 'data', label: 'Extra columns' }),
        searchBuilderEnabled: boolean('Whether the filter builder is on; always on.', { default: true, plots: 'none', why: 'the filter builder is always on; the filter is `searchBuilderConfig`', label: 'Filter builder' }),
        responsive: boolean('Whether the table is responsive; off: it uses the panel\'s size.', { default: false, plots: 'none', why: 'the table is built with `responsive: false` whatever this says; it changes nothing', label: 'Responsive layout' }),
        fixedHeader: boolean('Whether the header stays while scrolling; not used: the table is built without a fixed header whatever this says.', { default: true, plots: 'none', why: 'the table is built with `fixedHeader: false` whatever this says; it changes nothing', label: 'Fixed header' }),
        searchBuilderConfig: object('The filter, as the DataTables SearchBuilder writes it: `{logic: "AND" | "OR", criteria: [{condition, data, origData, type, value}, ...]}`; `data` is the column title, `origData` its key; a criterion with its own `criteria` is a group.', {
            logic: string('How the criteria join: AND or OR.'),
            criteria: list('The conditions and groups.', object('One condition or group.', {}, { open: true }))
        }, { spellings: true, default: () => ({ criteria: [] }), defaultNote: 'no filter', plots: 'data', rule: 'table.filter', param: 'conditions', label: 'Filter' }),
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
