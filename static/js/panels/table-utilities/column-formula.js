/**
 * A formula column as the table half of a source (column-half.js has the same shape): computed here from its operands, a column of the
 * dataset read by itself or a column the table has (`{col: key}`, followed as it changes). Its states are a column's: reading while an
 * operand is, ready, failed (with the sentence why). A missing value, a division by 0 or any result that is no number is an empty cell.
 */
import { DataManager } from '../../data-manager.js';
import { parseFormula, evaluate } from '../../utils/formula.js';
import { isFormula } from '../../utils/line-select.js';
import { newController, isAbort } from '../../utils/load-scope.js';
import { Coverage, GAP } from '../../utils/coverage.js';
import { seriesOf } from '../../utils/score-column.js';
import { getColumnKey } from '../../utils/column-key.js';
import { loadColumnData, getColumnDisplayName, seriesOfValues } from './column-read.js';
import { COLUMN_HALF } from './column-half.js';

const WORDS = Object.freeze({ the: 'the formula', none: 'no values', ready: 'the formula is computed', cell: '\u2013' });       // nothing was read: a dash, never "no value"

/** Whether reading the column `key` leads back to it, through the formulas of the table's columns (`peer(key)` gives one). */
export function readsItself(key, formula, peer, seen = new Set()) {
    for (const ref of formula.of) {
        if (!ref.col) continue;
        if (ref.col === key) return true;
        const next = peer(ref.col);
        if (next && isFormula(next) && !seen.has(ref.col)) {
            seen.add(ref.col);
            if (readsItself(key, next.formula, peer, seen)) return true;
        }
    }
    return false;
}

/** The numbers of an operand: a Float64Array, NaN for a missing one. Text and Yes/No are refused with a sentence. */
export function numbersOf(values, name) {
    const out = new Float64Array(values.length);
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        if (v === null || v === undefined) { out[i] = NaN; continue; }
        if (typeof v !== 'number') throw new Error(`${name} holds ${typeof v === 'boolean' ? 'yes and no' : 'text'}, not numbers.`);
        out[i] = v;
    }
    return out;
}

/** An operand that is missing data would leave empty cells that look like missing values: the formula fails instead, naming it. */
export function whole(coverage, name) {
    if (!coverage || coverage.isComplete) return;
    throw new Error(`${name} is incomplete: ${coverage.gaps.map((g) => g.detail).filter(Boolean).join('; ') || 'values are missing'}.`);
}

/** The numbers a column the table has shows: a float32 (a score) at the precision it is shown with. */
export function numbersOfEntry(entry, name) {
    const snap = entry.deferred ? entry.waiting : entry.snap;
    if (!snap) return null;
    const series = seriesOf(snap);
    if (series) whole(snap.coverage, name);
    if (!series) {
        if (snap.state === 'reading' || snap.state === 'computing' || snap.state === 'queued' || snap.state === 'estimating') return null;
        throw new Error(`${name} has no values.`);
    }
    if (series.kind !== 'numerical') throw new Error(`${name} holds text, not numbers.`);
    return Float64Array.from(series.held, (v) => (snap.exact || v !== v ? v : Number(v.toPrecision(7))));
}

export const FORMULA_HALF = {
    label: getColumnDisplayName,
    fullLabel: getColumnDisplayName,
    describe(snap) {
        if (snap?.state === 'stopped') return COLUMN_HALF.describe(snap);              // stopped as any column is
        if (!snap || snap.state !== 'failed') return null;
        const headline = `'${snap.title}' cannot be computed.`;
        return { state: 'failed', severity: 'error', tag: { text: 'Formula failed', title: headline }, headline, text: snap.message,
            actions: [...(snap.retry ? [['score-retry', 'Retry']] : []), ['score-remove', 'Remove column']], blocksAxis: true };
    },

    /**
     * @param {Object} column - `{type: 'derived', key, formula: {f, of}}`
     * @param {{rows: () => string, onChange: (snap: Object) => void, peer: (key: string) => ?Object, onPeers: (fn: function) => function}} o
     *   `peer`: the table's entry for a column key; `onPeers(fn)`: `fn(entry)` on every change of one of its columns
     */
    watch(column, { rows, onChange, peer, onPeers }) {
        let snap = { state: 'reading', words: WORDS };
        let controller = null;
        let serial = 0;
        let read = null;              // the dataset's operands as numbers, by slot
        let seen = '';                // what the last values were computed from
        let stopped = false;
        let asked = true;             // a read began and nothing was said since: the table waits for a word
        const say = (next) => { snap = next; asked = false; onChange(next); };
        // said once in a read: formulas that read each other hear of one another's failure, and saying it again would go round for ever
        // `retry`: it was a read of the dataset that failed, so reading again can help; a fault of the formula itself stays
        const fail = (message, retry = false) => {
            if (asked || snap.state !== 'failed' || snap.message !== message || snap.retry !== retry) {
                say({ state: 'failed', words: { ...WORDS, none: 'failed' }, message, retry });
            }
        };
        const wait = () => { if (snap.state !== 'reading') say({ state: 'reading', words: WORDS }); };
        const columnOf = (key) => { const e = peer(key); return e ? e.column : null; };

        /** Computes from what is there now; says reading while an operand is not. */
        function compute() {
            if (stopped || !read) return;
            try {
                if (readsItself(getColumnKey(column), column.formula, columnOf)) throw new Error('It reads itself.');
                const n = Number((rows() === 'cells' ? DataManager.getCells() : DataManager.getGenes())?.length) || 0;
                const arrays = {};
                const marks = [];
                for (let i = 0; i < column.formula.of.length; i++) {
                    const ref = column.formula.of[i];
                    let values = read[i];
                    if (ref.col) {
                        const entry = peer(ref.col);
                        if (!entry) throw new Error('A column it reads is not in the table.');
                        values = numbersOfEntry(entry, entry.title);
                        const now = entry.deferred ? entry.waiting : entry.snap;
                        marks.push(now && (now.values || now.codes));
                    }
                    if (!values || values.length !== n) { seen = ''; wait(); return; }
                    arrays[`$${i}`] = values;
                }
                const series = seriesOfValues(evaluate(parseFormula(column.formula.f, true), arrays, n));
                seen = marks;
                say({ state: 'ready', words: WORDS, coverage: Coverage.complete(n, rows()), exact: true, ...series });
            } catch (error) {
                seen = '';
                fail(error.message);
            }
        }

        async function load() {
            const mine = ++serial;
            if (controller) controller.abort();
            const own = controller = newController();
            read = null;
            stopped = false;
            asked = true;
            try {
                const out = [];
                for (const ref of column.formula.of) {
                    if (ref.col) { out.push(null); continue; }
                    const loaded = await loadColumnData(ref, rows(), own.signal).catch((error) => { error.retry = true; throw error; });
                    if (mine !== serial) return;
                    const name = getColumnDisplayName(ref);
                    try { whole(loaded.coverage, name); } catch (error) { error.retry = loaded.coverage.worstReason === GAP.FAILED; throw error; }
                    out.push(numbersOf(loaded.values, name));
                }
                read = out;
                compute();
            } catch (error) {
                if (mine !== serial) return;
                if (isAbort(error)) say({ state: 'stopped', words: { ...WORDS, none: 'stopped' } });
                else fail(error.message, !!error.retry);
            } finally {
                own.release();
            }
        }

        /** An operand of the table changed, came or went: computed again when its values are other ones. */
        function peersChanged() {
            const marks = column.formula.of.filter((ref) => ref.col).map((ref) => {
                const e = peer(ref.col);
                const now = e && (e.deferred ? e.waiting : e.snap);
                return now && (now.values || now.codes);
            });
            if (!marks.length || (seen && marks.length === seen.length && marks.every((m, i) => m && m === seen[i]))) return;
            compute();
        }
        const off = onPeers((entry) => { if (column.formula.of.some((ref) => ref.col === entry.key)) peersChanged(); });
        const stop = (kept) => {
            serial++;
            stopped = true;
            if (controller) controller.abort();
            if (kept) snap = kept; else say({ state: 'stopped', words: { ...WORDS, none: 'stopped' } });
        };
        // the first read starts once the entry is made and its operands' entries are too
        queueMicrotask(() => { if (!serial) load(); });
        return {
            read: () => snap,
            sharers: () => 1,
            compute: () => false,
            refresh: () => peersChanged(),
            retry: () => { if (snap.state !== 'failed' && snap.state !== 'stopped') return false; say({ state: 'reading', words: WORDS }); load(); return true; },
            cancel: () => { if (snap.state !== 'reading') return false; stop(); return true; },
            halt: (kept) => { stop(kept); },
            reread: () => { load(); },
            release: () => { serial++; if (controller) controller.abort(); off(); }
        };
    }
};
