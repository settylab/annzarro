/**
 * The keys the Cell Table and the Gene Table share: the DataTable's own state as the panels save it (table-utilities/).
 * Their defaults are the `_settings` literals the two panels build from their descriptors (`defaultsOf`).
 */
import { string, number, boolean, object, list, dataRef } from './vocabulary.js';
import { cleanMethods } from '../../utils/group-statistics.js';

/** The keys both tables have; `columns` takes the slots of its table (`columnSlots` of each descriptor). */
export function tableKeys(columnSlots) {
    return {
        columns: list('The extra columns after the index, each a data reference (a provider column such as a score or a grouping also fits).',
            dataRef('One column.', columnSlots, { role: 'any' }), { default: [] }),
        searchBuilderEnabled: boolean('Whether the filter builder is on; always on.', { default: true }),
        responsive: boolean('Whether the table is responsive; off: it uses the panel\'s size.', { default: false }),
        fixedHeader: boolean('Whether the header stays while scrolling; always on.', { default: true }),
        searchBuilderConfig: object('The filter, as the DataTables SearchBuilder writes it: `{logic: "AND" | "OR", criteria: [{condition, data, origData, type, value}, ...]}`; `data` is the column title, `origData` its key; a criterion with its own `criteria` is a group.', {
            logic: string('How the criteria join: AND or OR.'),
            criteria: list('The conditions and groups.', object('One condition or group.', {}, { open: true }))
        }, { default: () => ({ criteria: [] }), defaultNote: 'no filter' }),
        searchText: string('The search box\'s text.', { default: '' }),
        searchRegex: boolean('The search box reads its text as a regular expression.', { default: false }),
        searchSmart: boolean('The search box matches words in any order.', { default: true }),
        searchCaseInsensitive: boolean('The search box ignores case.', { default: true }),
        pageLength: number('Rows per page; the panel shows 25 when absent.', { integer: true, min: 1 }),
        currentEntries: list('The rows passing the filter, read by the panel when saved; written by the app.', string('A row name.'), { default: [], transient: true }),
        closedSelection: object('The selection a closed table keeps; written by the app.', {}, { open: true, transient: true })
    };
}

/** `methods` of the Cell Table (a gene table keeps its parameters in `scoreOptions`): `cleanMethods` keeps these two. */
export const METHODS_SPEC = object('Methods ▾: the parameters of the statistics over the table\'s cells, present only when not at their default.', {
    detect_above: number('A gene counts as expressed in a cell above this value (above 0).', { min: 0 }),
    clip: number('Clip z-scores at plus and minus this value (above 0); null: not clipped.', { min: 0, nullable: true })
}, { transient: false });

export { cleanMethods };
