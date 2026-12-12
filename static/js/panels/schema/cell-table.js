import { list, string } from './vocabulary.js';
import { CELL_BUILT_IN_TYPES } from '../../utils/source-registry.js';
import { tableKeys, METHODS_SPEC } from './table-common.js';

const COLUMN_SLOTS = CELL_BUILT_IN_TYPES;

/** The Cell Table's descriptor; panels/cell-table.js builds its `_settings` defaults from it (`defaultsOf`). */
export const descriptor = Object.freeze({
    type: 'cell-table',
    label: 'Cell Table',
    summary: 'A table of cells with extra columns (obs, layer values, scores, groupings) and a filter; plots can show only its rows with `tableFilter`.',
    look: null,
    columnRole: 'column',
    keys: Object.freeze({
        ...tableKeys(COLUMN_SLOTS),
        filteredCells: list('The cells passing the filter, read when saved; written by the app.', string('A cell name.'), { default: null, nullable: true, transient: true }),
        methods: METHODS_SPEC
    })
});
