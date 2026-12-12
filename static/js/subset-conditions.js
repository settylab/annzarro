/**
 * The filter half of the Cell subset dialog: the condition rows (column, operator, value), the operators that fit each column
 * (utils/subset.js opsFor), the focus that stays where it was when a row is drawn again, and Enter in a value box.
 *
 * The editor owns the list of conditions (`{col, op, values|value}`, the same objects the spec holds); the dialog reads them with `get()`,
 * and hears of each change the user makes through `onChange`. Programmatic changes (`set`, `reset`) do not call it: the caller knows.
 */
import { DataManager } from './data-manager.js';
import { SUBSET_OPS, opsFor, MAX_NEEDLE, describeCondition } from './utils/subset.js';
import { escapeHtml } from './utils/session-permissions.js';
import { VALUE_LIST_MAX } from './utils/categories.js';

/** The controls of a row the focus is kept on across a redraw, by class. */
const FOCUS_CLASSES = ['subset-col', 'subset-op', 'subset-value', 'subset-string', 'subset-num', 'subset-lo', 'subset-hi', 'subset-remove'];
/** The boxes a value is typed in: Enter there applies the dialog. */
const ENTER_BOXES = 'input.subset-value, input.subset-string, input.subset-num, input.subset-lo, input.subset-hi';

const kindOf = (op) => (SUBSET_OPS.find(o => o.op === op) || SUBSET_OPS[0]).kind;

/** The empty value a condition of this kind starts with. */
function blank(kind) {
    return kind === 'text' ? { values: [] }
        : kind === 'string' ? { value: '' }
        : kind === 'none' ? {}
        : kind === 'range' ? { value: ['', ''] }
        : { value: '' };
}

/** Put `op` on the condition: what both operators share (a list to a list, a text to a text, a number to a number) stays, the rest is emptied. */
function setOp(cond, op, keepValue) {
    const same = keepValue && kindOf(cond.op) === kindOf(op);
    const kept = same ? { values: cond.values, value: cond.value } : blank(kindOf(op));
    delete cond.values;
    delete cond.value;
    cond.op = op;
    if (kept.values !== undefined) cond.values = kept.values;
    if (kept.value !== undefined) cond.value = kept.value;
}

/**
 * @param {Object} o
 * @param {HTMLElement} o.box - the element the rows are drawn in
 * @param {() => Array<{name: string, type: string, nCategories: number|null}>} o.columns - the obs columns of the open dataset
 * @param {() => void} o.onChange - the user changed the filter (a row added, removed or edited)
 * @param {(event: KeyboardEvent) => void} o.onEnter - Enter in a value box
 * @param {() => HTMLElement|null} o.addButton - where the focus goes when the row it was on is gone
 */
export function createConditionEditor({ box, columns, onChange, onEnter, addButton }) {
    let list = [];
    let opened = '[]';

    const typeOf = (name) => { const c = columns().find(x => x.name === name); return c ? c.type : ''; };

    /** The operator select's choices: the ones that fit the column, and the condition's own when it is another (carried, copied, from a link). */
    function opsOf(cond) {
        const fits = opsFor(typeOf(cond.col));
        return fits.some(o => o.op === cond.op) ? fits : [...fits, SUBSET_OPS.find(o => o.op === cond.op)].filter(Boolean);
    }

    function newCondition() {
        const first = columns()[0];
        const cond = { col: first ? first.name : '', op: 'in' };
        setOp(cond, (opsFor(first ? first.type : '')[0] || SUBSET_OPS[0]).op, false);
        return cond;
    }

    /** The row and control the focus is on, to put it back after the rows are drawn again. */
    function focused() {
        const a = document.activeElement;
        const row = a && box.contains(a) ? a.closest('.subset-condition') : null;
        if (!row) return null;
        return { row: [...box.children].indexOf(row), cls: FOCUS_CLASSES.find(c => a.classList.contains(c)) || null };
    }

    function restore(was, rows) {
        if (!was || !was.cls) return;
        const row = rows[Math.min(was.row, rows.length - 1)];
        const target = row && (row.querySelector(`.${was.cls}`) || row.querySelector('.subset-op') || row.querySelector('.subset-col'));
        if (target) target.focus();
        else if (addButton()) addButton().focus();
    }

    function render({ focus } = {}) {
        const was = focus || focused();
        box.innerHTML = '';
        list.forEach((cond, i) => box.appendChild(row(cond, i)));
        restore(was, [...box.children]);
    }

    function changed() { render(); onChange(); }

    function valueHtml(cond, kind, i) {
        return kind === 'text'
            ? `<input type="text" class="form-control form-control-sm subset-value" placeholder="values, comma separated"
                 value="${escapeHtml((cond.values || []).join(', '))}" list="subset-values-${i}" aria-label="Values of ${escapeHtml(cond.col)}">
               <datalist id="subset-values-${i}"></datalist>`
            : kind === 'string'
              ? `<input type="text" class="form-control form-control-sm subset-string" placeholder="text (any case)"
                   maxlength="${MAX_NEEDLE}" value="${escapeHtml(String(cond.value ?? ''))}" aria-label="Text to look for in ${escapeHtml(cond.col)}">`
            : kind === 'none'
              ? ''
            : kind === 'range'
                ? `<input type="number" class="form-control form-control-sm subset-lo" placeholder="low" aria-label="Lowest ${escapeHtml(cond.col)}"
                     value="${escapeHtml(String((cond.value || [])[0] ?? ''))}">
                   <input type="number" class="form-control form-control-sm subset-hi" placeholder="high" aria-label="Highest ${escapeHtml(cond.col)}"
                     value="${escapeHtml(String((cond.value || [])[1] ?? ''))}">`
                : `<input type="number" class="form-control form-control-sm subset-num" aria-label="Number for ${escapeHtml(cond.col)}"
                     value="${escapeHtml(String(cond.value ?? ''))}">`;
    }

    function row(cond, i) {
        const el = document.createElement('div');
        el.className = 'subset-condition';
        if (cond.any || cond.all) {
            // a group (an OR, or a nested AND) copied from a table: shown in words, removed as a whole
            el.innerHTML = `<span class="subset-group flex-grow-1 small">${escapeHtml(describeCondition(cond))}</span>
                <button type="button" class="btn btn-sm btn-outline-danger subset-remove" title="Remove this group" aria-label="Remove this group">&times;</button>`;
            el.querySelector('.subset-remove').addEventListener('click', () => remove(i));
            return el;
        }
        const kind = kindOf(cond.op);
        el.innerHTML = `
            <select class="form-select form-select-sm w-auto subset-col" aria-label="Column">${columns().map(c =>
                `<option value="${escapeHtml(c.name)}"${c.name === cond.col ? ' selected' : ''}>${escapeHtml(c.name)}</option>`).join('')}</select>
            <select class="form-select form-select-sm w-auto subset-op" aria-label="Operator">${opsOf(cond).map(o =>
                `<option value="${o.op}"${o.op === cond.op ? ' selected' : ''}>${escapeHtml(o.label)}</option>`).join('')}</select>
            <span class="subset-value-wrap d-flex gap-1 flex-grow-1">${valueHtml(cond, kind, i)}</span>
            <button type="button" class="btn btn-sm btn-outline-danger subset-remove" title="Remove condition" aria-label="Remove condition">&times;</button>`;
        el.querySelector('.subset-col').addEventListener('change', (e) => {
            const col = e.target.value;
            if (col === cond.col) return;
            cond.col = col;
            // the values of the other column mean nothing here; the operator stays when it fits
            const ops = opsFor(typeOf(col));
            setOp(cond, ops.some(o => o.op === cond.op) ? cond.op : (ops[0] || SUBSET_OPS[0]).op, false);
            changed();
        });
        el.querySelector('.subset-op').addEventListener('change', (e) => { setOp(cond, e.target.value, true); changed(); });
        el.querySelector('.subset-remove').addEventListener('click', () => remove(i));
        const str = el.querySelector('.subset-string');
        if (str) str.addEventListener('input', () => { cond.value = str.value; onChange(); });
        const text = el.querySelector('.subset-value');
        if (text) {
            text.addEventListener('input', () => {
                cond.values = text.value.split(',').map(v => v.trim()).filter(Boolean);
                onChange();
            });
            fillCategories(cond.col, el.querySelector('datalist'));
        }
        const num = el.querySelector('.subset-num');
        if (num) num.addEventListener('input', () => { cond.value = num.value; onChange(); });
        const lo = el.querySelector('.subset-lo');
        const hi = el.querySelector('.subset-hi');
        if (lo) {
            const both = () => { cond.value = [lo.value, hi.value]; onChange(); };
            lo.addEventListener('input', both);
            hi.addEventListener('input', both);
        }
        return el;
    }

    function remove(i) {
        const was = focused();
        list.splice(i, 1);
        render({ focus: was && { row: Math.min(i, list.length - 1), cls: was.cls } });
        onChange();
    }

    /** Offer a categorical column's categories as suggestions. */
    async function fillCategories(col, datalist) {
        if (!datalist || !col) return;
        // The suggestions are the column's whole category list: not for a column with more than VALUE_LIST_MAX (a barcode column),
        // where that list is the size of the dataset.
        const column = columns().find(c => c.name === col);
        if (column && column.nCategories !== null && column.nCategories > VALUE_LIST_MAX) {
            datalist.innerHTML = '';
            return;
        }
        try {
            const reply = await DataManager.loadObs({ columns: [col], rows: [0], categories: 'all' });
            const categories = (reply && reply.categories && reply.categories[col]) || [];
            datalist.innerHTML = categories.slice(0, 500)
                .map(c => `<option value="${escapeHtml(String(c))}"></option>`).join('');
        } catch {
            // suggestions only; typing values still works
        }
    }

    box.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.isComposing && e.target.matches && e.target.matches(ENTER_BOXES)) onEnter(e);
    });

    return {
        /** The conditions, the objects the spec is made of. */
        get: () => list,
        /** Replace the conditions (a copy); the caller says what changed. */
        set(conditions) { list = conditions.map(c => ({ ...c })); render({ focus: null }); },
        /** Remember the conditions as they are: Reset goes back to them. */
        markOpened() { opened = JSON.stringify(list); },
        isChanged: () => JSON.stringify(list) !== opened,
        reset() { list = JSON.parse(opened); render({ focus: null }); onChange(); },
        clear() { list = []; render({ focus: null }); onChange(); },
        /** A new row, the focus on its column. */
        add() {
            list.push(newCondition());
            render({ focus: null });
            const rows = box.children;
            const col = rows[rows.length - 1].querySelector('.subset-col');
            if (col) col.focus();
            onChange();
        },
        /** The focus on the first control of row `i` (a row that cannot be applied yet). */
        focusRow(i) {
            const r = box.children[i];
            const control = r && (r.querySelector(ENTER_BOXES) || r.querySelector('.subset-op') || r.querySelector('.subset-col'));
            if (control) control.focus();
        },
        render
    };
}
