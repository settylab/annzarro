/**
 * The formula editor, the Formula source of the Columns surface: a name, the formula, a line that says what is wrong or what it gives,
 * "Insert a column", and Add (or Save, for Edit formula…). A name resolves first to a column of the table, then to one of the dataset.
 */
import { DataManager } from '../../data-manager.js';
import { toSlots, fromSlots, fromLine, evaluate, parseFormula } from '../../utils/formula.js';
import { isDerived, isFormula } from '../../utils/line-select.js';
import { tableHalfOf } from '../../utils/table-source.js';
import { getColumnKey } from '../../utils/column-key.js';
import { isAbort, newController } from '../../utils/load-scope.js';
import { makeDom } from '../gene-set-utilities/dom.js';
import { loadColumnData, getColumnDisplayName } from './column-read.js';
import { readsItself, numbersOf, numbersOfEntry, whole } from './column-formula.js';
import { TableColumns } from './table-columns.js';
import { groupsOf } from './column-sources.js';

/** Milliseconds after the last key before the line is checked. */
const CHECK_MS = 150;

const bare = (column) => getColumnDisplayName(column).replace(/ \(not shown\)$/, '');
const shown = (v) => String(Number(v.toPrecision(4))).replace('-', '\u2212');
/** A column the table computes or a provider's is read where it is; one of the dataset is kept by its own address. */
const refOf = (column) => (isDerived(column) || isFormula(column) || tableHalfOf(column) ? { col: getColumnKey(column) }
    : { type: column.type, key: column.key, column: column.column, ...(column.layer ? { layer: column.layer } : {}) });

/** What a stored or drawn column reads and says, as the editor writes it: `{text, of}`. */
export function formulaOf(column, columns) {
    const expr = isFormula(column) ? column.formula : (() => {
        const line = fromLine(column.expr);
        return { f: line.f, of: line.of.map((ref) => (isDerived(ref) ? { col: getColumnKey(ref) } : ref)) };
    })();
    const nameOf = (ref) => {
        if (!ref.col) {                                    // a column of the dataset: under the name the table shows it by, if it has its own
            const own = columns.find((c) => c.name && !isDerived(c) && !isFormula(c) && getColumnKey(c) === getColumnKey(ref));
            return own ? own.name : bare(ref);
        }
        const held = columns.find((c) => getColumnKey(c) === ref.col);
        return held ? bare(held) : ref.col;
    };
    return { text: fromSlots(expr, nameOf), of: new Map(expr.of.map((ref) => [nameOf(ref), ref])) };
}

/**
 * The columns with every formula that reads a renamed column written under the new name: without a name of its own a formula column
 * is titled by what was written, which must name columns that exist. A formula that reads such a title follows in turn.
 * @param {Object[]} before - the columns under the old names
 * @param {Object[]} after - the same columns, in the same order, one of them renamed
 */
export function followNames(before, after) {
    let list = after;
    for (let round = 0; round < after.length; round++) {       // bounded: formulas that read each other have no last title
        let moved = false;
        list = list.map((column, i) => {
            if (!isFormula(column)) return column;
            const { text } = formulaOf(column, list);
            if (text === column.formula.text || text === formulaOf(before[i], before).text) return column;
            moved = true;
            return { ...column, formula: { ...column.formula, text } };
        });
        if (!moved) break;
    }
    return list;
}

/**
 * @param {Object} o
 * @param {string} o.id - the panel
 * @param {'cells'|'genes'} o.rows
 * @param {Object} o.view - table-view.js
 * @param {Object} o.structure - the dataset's
 * @param {{key: ?string, name: string, text: string}} o.draft - what is written, kept by the surface; `key`: the column edited
 * @param {function(): void} o.onSaved
 * @returns {{element: HTMLElement, focus: function(): void, destroy: function(): void}}
 */
export function formulaEditor({ id, rows, view, structure, draft, onSaved }) {
    const el = makeDom(document).el;
    const editing = () => (draft.key ? view.columns().find((c) => getColumnKey(c) === draft.key) || null : null);
    /** Names the editor wrote when it opened: they keep their operand. */
    const kept = editing() ? formulaOf(editing(), view.columns()).of : new Map();
    const loaded = new Map();           // an operand of the dataset -> its numbers
    let controller = null;
    let timer = null;
    let serial = 0;
    let destroyed = false;

    const dataset = () => new Map((rows === 'cells' ? ['obs', 'obsm'] : ['var', 'varm'])
        .flatMap((source) => groupsOf(source, { rows, structure, columns: view.columns() }))
        .flatMap((g) => g.items.map((it) => [it.text, it.ref])));
    function resolver() {
        const all = dataset();
        return (name) => {
            if (kept.has(name)) return kept.get(name);
            const held = view.columns().filter((c) => bare(c) === name);
            if (held.length > 1) throw new Error(`Two columns are named ${name}. Rename one of them.`);
            if (held.length) return refOf(held[0]);
            if (all.has(name)) return all.get(name);
            throw new Error(`There is no column named ${name}.`);
        };
    }

    const name = el('input', { type: 'text', class: 'form-control form-control-sm az-fx-name', value: draft.name,
        placeholder: 'Name (empty: the formula itself)', aria: { label: 'Name of the formula column' }, autocomplete: 'off' });
    const text = el('textarea', { class: 'form-control form-control-sm az-fx-text', rows: 2, spellcheck: 'false',
        placeholder: 'log10(n_counts) - 2 * [X_umap:0]', aria: { label: 'Formula' } });
    text.value = draft.text;
    const said = el('div', { class: 'az-fx-said', role: 'status' });
    const insert = el('select', { class: 'form-select form-select-sm az-fx-insert', aria: { label: 'Insert a column' } },
        el('option', { value: '' }, 'Insert a column\u2026'),
        ...[...new Set([...view.columns().filter((c) => getColumnKey(c) !== draft.key).map(bare), ...dataset().keys()])]
            .map((n) => el('option', { value: n }, n)));
    const save = el('button', { type: 'button', class: 'btn btn-sm btn-primary az-fx-save' }, draft.key ? 'Save' : 'Add column');
    const element = el('div', { class: 'az-fx' }, name, text, said, el('div', { class: 'az-fx-foot' }, insert, save));

    function say(message, wrong = false) {
        said.textContent = message;
        said.classList.toggle('is-wrong', wrong);
    }

    /** The numbers an operand holds, or null while a column of the table is still being read. */
    async function numbers(ref, signal) {
        if (ref.col) {
            const held = view.columns().find((c) => getColumnKey(c) === ref.col);
            const entry = held && TableColumns.entry(id, held);
            if (!held) throw new Error('A column it reads is not in the table.');
            return entry ? numbersOfEntry(entry, bare(held)) : null;
        }
        const key = JSON.stringify(ref);
        if (!loaded.has(key)) {
            const read = await loadColumnData(ref, rows, signal);
            whole(read.coverage, bare(ref));
            loaded.set(key, numbersOf(read.values, bare(ref)));
        }
        return loaded.get(key);
    }

    /** The stored form of what is written, or a thrown sentence. */
    function stored() {
        const slots = toSlots(text.value, resolver());
        const peer = (key) => view.columns().find((c) => getColumnKey(c) === key);
        if (draft.key && readsItself(draft.key, slots, peer)) throw new Error('A column cannot read itself.');
        const wanted = name.value.trim();
        if (wanted && view.columns().some((c) => getColumnKey(c) !== draft.key && bare(c) === wanted)) throw new Error(`There is a column named ${wanted} already.`);
        return slots;
    }

    /** Reads what the formula reads and says what it gives; false when it cannot be saved. */
    async function check() {
        const mine = ++serial;
        if (controller) controller.abort();
        const own = controller = newController();
        if (!text.value.trim()) { say(''); return false; }
        try {
            const slots = stored();
            const arrays = {};
            const waiting = [];
            for (let i = 0; i < slots.of.length; i++) {
                say('Reading\u2026');
                arrays[`$${i}`] = await numbers(slots.of[i], own.signal);
                if (mine !== serial) return false;
                if (!arrays[`$${i}`]) waiting.push(i);
            }
            if (waiting.length) { say('A column it reads is still being read.'); return true; }
            const n = Number((rows === 'cells' ? DataManager.getCells() : DataManager.getGenes())?.length) || 0;
            const out = evaluate(parseFormula(slots.f, true), arrays, n);
            let count = 0, low = Infinity, high = -Infinity;
            for (const v of out) if (v === v) { count++; if (v < low) low = v; if (v > high) high = v; }
            say(count ? `${count.toLocaleString('en-US')} of ${n.toLocaleString('en-US')} ${rows} get a value, from ${shown(low)} to ${shown(high)}.${count < n ? ` ${(n - count).toLocaleString('en-US')} stay empty.` : ''}`
                : `No ${rows === 'cells' ? 'cell' : 'gene'} gets a value.`);
            return true;
        } catch (error) {
            if (mine === serial && !isAbort(error)) say(error.message, true);
            return false;
        } finally {
            own.release();
        }
    }

    async function commit() {
        clearTimeout(timer);
        if (!await check() || destroyed) return;
        const slots = stored();
        const formula = { ...slots, text: text.value.trim() };
        const wanted = name.value.trim();
        const old = editing();
        if (old) {
            const was = formulaOf(old, view.columns()).text;
            if (formula.text === was) view.rename(draft.key, wanted);
            else {
                const next = { ...old, formula };
                delete next.expr;
                delete next.name;
                if (wanted) next.name = wanted;
                view.replace(old, next);
            }
        } else {
            const keys = new Set(view.columns().map(getColumnKey));
            const column = { type: 'derived', key: formula.text, column: '', formula, ...(wanted ? { name: wanted } : {}) };
            for (let n = 2; keys.has(getColumnKey(column)); n++) column.key = `${formula.text} (${n})`;
            view.add([column]);
        }
        Object.assign(draft, { key: null, name: '', text: '' });
        onSaved();
    }

    const changed = () => {
        draft.name = name.value;
        draft.text = text.value;
        clearTimeout(timer);
        timer = setTimeout(check, CHECK_MS);
    };
    name.addEventListener('input', changed);
    text.addEventListener('input', changed);
    for (const field of [name, text]) {
        field.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); commit(); } });
    }
    insert.addEventListener('change', () => {
        if (!insert.value) return;
        const written = /^[\p{L}_][\p{L}\p{Nd}_]*$/u.test(insert.value) ? insert.value : `[${insert.value.replaceAll(']', ']]')}]`;
        text.setRangeText(written, text.selectionStart, text.selectionEnd, 'end');
        insert.value = '';
        text.focus();
        changed();
    });
    save.addEventListener('click', commit);
    if (draft.text) timer = setTimeout(check, 0);

    return {
        element,
        focus: () => text.focus({ preventScroll: true }),
        destroy() { destroyed = true; clearTimeout(timer); serial++; if (controller) controller.abort(); }
    };
}
