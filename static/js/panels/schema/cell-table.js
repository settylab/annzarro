import { list, string } from './vocabulary.js';
import { CELL_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { tableKeys, METHODS_SPEC } from './table-common.js';

const COLUMN_SLOTS = CELL_BUILT_IN_TYPES;

/** The Cell Table's descriptor; the defaults are those of panels/cell-table.js `_settings`. */
export const descriptor = Object.freeze({
    type: 'cell-table',
    label: 'Cell Table',
    summary: 'A table of cells with extra columns (obs, layer values, scores, groupings) and a filter; plots can show only its rows with `tableFilter`.',
    look: null,
    // what the panel is, for the readers that ask the schema (design-0100-one-source.md section 4)
    entity: 'cells',
    // which rules make each part of a plot, in the order they apply (rules.js; design-0100-one-source.md 5.2)
    // empty lists are aspects that carry a reference or no rule (design-0100-plot-spec.md section 4)
    aspects: { filter: ['table.filter'], stat: [{ family: 'group' }], column: [], draw: ['table.view'] },
    defaultTitle: 'Cell Table',
    notCaptured: [{ what: 'the sort order', why: 'the page keeps it; a stored configuration does not' }],
    columnRole: 'column',
    keys: Object.freeze({
        ...tableKeys(COLUMN_SLOTS),
        filteredCells: list('The cells passing the filter, read when saved; written by the app.', string('A cell name.'), { default: null, nullable: true, transient: true, holds: 'names' }),
        methods: METHODS_SPEC
    })
});
