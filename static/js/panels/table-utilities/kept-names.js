/**
 * Names given on another dataset to a table's columns of one group (utils/names-of-columns.js): when such a column's numbers are there
 * for the open dataset, the notice says what is kept and offers it (utils/names-notice.js).
 */
import { DataManager } from '../../data-manager.js';
import { keptNames, putNames } from '../../utils/names-of-dataset.js';
import { sayKeptNames } from '../../utils/names-notice.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { getColumnDisplayName } from './column-read.js';
import { TableColumns } from './table-columns.js';

/** `{names: [{is, was}]}` as names-notice.js reads it, or null: the columns of `config` that `names` would call otherwise. Pure. */
// export-unused-ok: the Node tests read it
export function columnNamesThatHit(config, names, titleOf, failed = () => false) {
    const then = putNames(config, names).columns;
    const changed = config.columns.flatMap((column, i) => {
        const [is, was] = [titleOf(column), titleOf(then[i])];
        return is === was || failed(column) ? [] : [{ is, was }];
    });
    return changed.length ? { names: changed, more: false } : null;
}

/**
 * Asked when a column's numbers arrive, and again when the table is built: the numbers can be there before the names were put aside.
 * @param {{id: string, settings: () => Object, retitle: (label: string, columns: Object[]) => void, on: (fn: () => void) => () => void}} table
 * @returns {() => void} stops it
 */
export function watchColumnNames({ id, settings, retitle, on }) {
    const failed = (column) => { const entry = TableColumns.entry(id, column); return !!entry && !!entry.snap && entry.snap.state === 'failed'; };
    const use = (_, from) => {
        const found = keptNames(settings()).find((k) => k.from === from);
        if (found) retitle(VOCABULARY.keptNames.undo, putNames(settings(), found.names).columns);
    };
    const ask = (entry) => {
        const values = entry.snap && entry.snap.state === 'ready' ? entry.snap.values : null;
        if (!values || typeof values !== 'object') return;
        const panel = globalThis.PanelManager && globalThis.PanelManager.getPanel(id);
        sayKeptNames({ id, title: panel ? panel.getTitle() : id, recipe: settings(), reply: values, dataset: DataManager.getCurrentDataset(),
            hitOf: (names) => columnNamesThatHit(settings(), names, getColumnDisplayName, failed), use });
    };
    const stops = [TableColumns.on((tableId, entry) => { if (tableId === id) ask(entry); }), on(() => { for (const entry of TableColumns.entries(id)) ask(entry); })];
    return () => stops.forEach((stop) => stop());
}
