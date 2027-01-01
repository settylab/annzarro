/**
 * A column of the dataset (obs, obsm, obsp, layer, var, varm, varp) or a derived one (the line tool), as the table half of a source
 * (utils/table-source.js): the table reads it by itself, one request a column and four at a time, and the entry (table-columns.js) fills
 * the column in when its values are there. Its states: reading, ready, failed (the read failed), absent (the dataset does not have
 * it), stopped (the user stopped it). A provider's column has its own half; this is the one the table has for the rest.
 */
import { newController, isAbort, abortError } from '../../utils/load-scope.js';
import { Coverage, GAP, ROLE } from '../../utils/coverage.js';
import { DataManager } from '../../data-manager.js';
import { isNumberType } from '../../utils/subset.js';
import { loadColumnData, getColumnDisplayName, seriesOfValues } from './column-read.js';

/** Requests a table makes at once for its columns; the rest wait their turn. */
const AT_ONCE = 4;
let running = 0;
const queue = [];

/** A place among the requests running; resolves when there is one, rejects as an abort when `signal` ends first. */
function turn(signal) {
    if (running < AT_ONCE) { running++; return Promise.resolve(); }
    return new Promise((resolve, reject) => {
        const entry = { resolve, reject, signal, onAbort: null };
        entry.onAbort = () => { queue.splice(queue.indexOf(entry), 1); reject(abortError()); };
        signal.addEventListener('abort', entry.onAbort, { once: true });
        queue.push(entry);
    });
}

function done() {
    const next = queue.shift();
    if (!next) { running--; return; }
    next.signal.removeEventListener('abort', next.onAbort);
    next.resolve();       // the place passes on
}

const WORDS = Object.freeze({ the: 'the column', none: 'no values', ready: 'the column is read', cell: '\u2013' });       // nothing was read: a dash, never "no value"
const words = (none) => ({ ...WORDS, none });

/**
 * Whether a column is one of names where no value says it: none of the cells shown has one. Then the dataset's type does: a column that is not
 * stored as numbers has names. (`columns_info` does not tell a category of numbers from one of names; its values do, once one is seen.)
 */
async function namesUnseen(column, values, signal) {
    if ((column.type !== 'obs' && column.type !== 'var') || !Array.isArray(values) || !values.length || values.some((v) => v !== null && v !== undefined)) return false;
    const structure = await DataManager.getDatasetStructure(undefined, signal).catch(() => null);         // the column is read all the same
    return !isNumberType(structure?.[column.type]?.columns_info?.[column.key]?.type);
}

/**
 * What a read left: the series, or the reason there is none.
 * @param {{values: *, coverage: Coverage}} loaded - from loadColumnData
 * @param {number} expected - the rows the table has
 * @param {string} source - the column's name
 * @param {boolean} names - see `namesUnseen`
 */
function snapshotOf(loaded, expected, source, names) {
    const { values, coverage } = loaded;
    const fits = (Array.isArray(values) || ArrayBuffer.isView(values)) && values.length === expected;
    const reason = coverage.worstReason;
    if (reason === GAP.FAILED && !coverage.isComplete) return { state: 'failed', words: words('failed'), coverage, message: coverage.lines().join('; ') };
    if (reason === GAP.UNAVAILABLE) return { state: 'absent', words: words('not in this dataset'), coverage };
    if (!fits) {
        const said = Coverage.missing(GAP.FAILED, `returned ${values ? values.length : 0} values for ${expected} rows`, { source, unit: 'rows', total: expected, role: ROLE.DESCRIBES });
        return { state: 'failed', words: words('failed'), coverage: coverage.isComplete ? said : coverage, message: 'the read gave the wrong number of values' };
    }
    return { state: 'ready', words: WORDS, coverage, exact: true, ...seriesOfValues(values, names) };
}

/** The notice of a column that failed or was stopped: its words and its ways (utils/source-actions.js names them). */
function describe(snap) {
    if (!snap || (snap.state !== 'failed' && snap.state !== 'stopped')) return null;
    const t = snap.title ? `'${snap.title}'` : 'The column';
    const actions = [['score-retry', 'Retry'], ['score-remove', 'Remove column']];
    const failed = snap.state === 'failed';
    const headline = failed ? `${t} could not be read.` : `${t} was stopped.`;
    return { state: snap.state, severity: failed ? 'error' : 'notice', tag: { text: failed ? 'Column failed' : 'Column stopped', title: headline },
        headline, text: failed && snap.message ? snap.message : '', actions, blocksAxis: true };
}

export const COLUMN_HALF = {
    label: getColumnDisplayName,
    fullLabel: getColumnDisplayName,
    describe,
    /**
     * A handle on one column: `read()` is its snapshot now, `retry()` reads again after a failure or a stop, `cancel()` stops a read,
     * `reread()` asks again for other cells (the old values stay in the snapshot until the new ones are there), `release()` lets it go.
     * @param {Object} column
     * @param {{rows: () => string, onChange: (snap: Object) => void}} o - `rows`: 'cells' or 'genes', what the table is of
     */
    watch(column, { rows, onChange }) {
        let snap = { state: 'reading', words: WORDS };
        let controller = null;
        let serial = 0;
        const say = (next) => { snap = next; onChange(next); };

        async function read() {
            const mine = ++serial;
            if (controller) controller.abort();
            const own = controller = newController();
            const entity = rows();
            const all = entity === 'cells' ? DataManager.getCells() : DataManager.getGenes();
            const expected = all ? Number(all.length) || 0 : 0;
            try {
                await turn(own.signal);
                let loaded;
                try { loaded = await loadColumnData(column, entity, own.signal); } finally { done(); }
                const names = mine === serial && await namesUnseen(column, loaded.values, own.signal);
                if (mine !== serial) return;
                say(snapshotOf(loaded, expected, getColumnDisplayName(column), names));
            } catch (error) {
                if (mine !== serial) return;
                if (isAbort(error)) say({ state: 'stopped', words: words('stopped') });
                else say({ state: 'failed', words: words('failed'), message: error && error.message ? error.message : 'the read failed' });
            } finally {
                own.release();
            }
        }

        const stop = (kept) => {
            serial++;
            if (controller) controller.abort();
            if (kept) snap = kept; else say({ state: 'stopped', words: words('stopped') });
        };
        // the read starts when the entry is made (after its first look at the handle)
        queueMicrotask(() => { if (!serial) read(); });
        return {
            read: () => snap,
            sharers: () => 1,
            compute: () => false,
            retry: () => { if (snap.state !== 'failed' && snap.state !== 'stopped') return false; snap = { state: 'reading', words: WORDS }; onChange(snap); read(); return true; },
            cancel: () => { if (snap.state !== 'reading') return false; stop(); return true; },
            halt: (kept) => { stop(kept); },
            reread: () => { read(); },
            release: () => { serial++; if (controller) controller.abort(); }
        };
    }
};
