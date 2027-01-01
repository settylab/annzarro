/**
 * The filter half of the Cell subset dialog: the condition rows (column, operator, value), the operators that fit each column
 * (utils/subset.js opsFor), the focus that stays where it was when a row is drawn again, and Enter in a value box.
 *
 * The editor owns the list of conditions (`{col, op, values|value}`, the same objects the spec holds); the dialog reads them with `get()`,
 * and hears of each change the user makes through `onChange`. Programmatic changes (`set`, `reset`) do not call it: the caller knows.
 */
import { fillCategories, levelsOf } from './subset-levels.js';
import { wordsOf } from './utils/truth-words.js';
import { makeDom } from './panels/gene-set-utilities/dom.js';
import { tickList, summaryText } from './ui/subset-level-ticks.js';
import { createViewKeeper } from './ui/keep-view.js';
import { VALUE_LIST_MAX } from './utils/categories.js';
import { placeDormant, standingDormant, valuesBlock, wholeBlock } from './ui/subset-dormant.js';
import { SUBSET_OPS, opsFor, MAX_NEEDLE, describeCondition, asNumber } from './utils/subset.js';
import { escapeHtml } from './utils/session-permissions.js';

const CELL_NAMES = '_index';      // the obs column of the cell names

/** The controls of a row the focus is kept on across a redraw, by class. */
const FOCUS_CLASSES = ['subset-col', 'subset-op', 'subset-summary', 'subset-value', 'subset-string', 'subset-num', 'subset-lo', 'subset-hi', 'subset-remove'];
/** The boxes a value is typed in: Enter there applies the dialog. */
const ENTER_BOXES = 'input.subset-value, input.subset-string, input.subset-num, input.subset-lo, input.subset-hi';

const D = makeDom(document);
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
 * @param {() => void} o.onForget - a remembered value or condition was forgotten (ui/subset-dormant.js)
 * @param {() => HTMLElement|null} o.addButton - where the focus goes when the row it was on is gone
 */
export function createConditionEditor({ box, columns, onChange, onEnter, addButton, onForget }) {
    let list = [];
    let opened = '[]';
    const open = new WeakSet();         // the conditions whose tick list is open
    const asText = new WeakSet();       // the conditions whose levels could not be read: a text box instead
    const searches = new WeakMap();     // the search text of each condition's tick list
    let levels = new Map();             // column -> its levels (null: not readable), for the columns of this dataset
    let words = new Map();              // column -> the words that name its levels, once they are read (`wordsOf`)
    let levelsFor = null;               // the columns array `levels` was read for
    const numeric = new Set();          // the category columns whose levels are all numbers (read with the levels; the server compares only categories stored as numbers, not numeric-looking text)
    let whole = [];         // the kept conditions on a column this dataset lacks (ui/subset-dormant.js)

    const wordsFor = (name) => (levelsFor === columns() ? words.get(name) : undefined);
    const isYesNo = (name) => !!wordsFor(name)?.yesNo;
    const typeOf = (name) => { const c = columns().find(x => x.name === name); return c ? c.type : ''; };

    /** The operator select's choices: the ones that fit the column, and the condition's own when it is another (carried, copied, from a link). */
    function opsOf(cond) {
        const fits = opsFor(typeOf(cond.col), numeric.has(cond.col) || cond.as === 'number', isYesNo(cond.col));
        const all = fits.some(o => o.op === cond.op) ? fits : [...fits, SUBSET_OPS.find(o => o.op === cond.op)].filter(Boolean);
        return all.map(o => ({ ...o, label: o.label + asNumber({ ...cond, op: o.op }) }));
    }

    /** Whether the condition's values are ticked in a list: "is one of" on a categorical column of at most VALUE_LIST_MAX levels. */
    function ticked(cond) {
        if (cond.op !== 'in' && cond.op !== 'not_in') return false;
        const column = columns().find(c => c.name === cond.col);
        return !!column && column.type === 'categorical' && typeof column.nCategories === 'number' && column.nCategories <= VALUE_LIST_MAX && !asText.has(cond);
    }

    /** The levels of a column, read once for the dataset. */
    function levelsOfColumn(col) {
        if (levelsFor !== columns()) { levels = new Map(); words = new Map(); levelsFor = columns(); }
        if (!levels.has(col)) {
            const read = words;
            levels.set(col, levelsOf(columns(), col));
            levels.get(col).then((all) => {
                if (all) read.set(col, wordsOf(all));
                if (isYesNo(col)) {
                    const begun = list.filter((c) => c.col === col && kindOf(c.op) === 'string' && !c.value);     // kept from another column
                    begun.forEach((c) => setOp(c, 'in', false));
                    if (begun.length) changed(); else refreshOps(col);
                }
                if (!all || !all.length || !all.every(v => typeof v === 'number' && Number.isFinite(v)) || numeric.has(col)) return;
                numeric.add(col);
                refreshOps(col);
            });
        }
        return levels.get(col);
    }

    /** The tick list of a condition and what stays under it ("Not in this dataset"): the list is drawn when it is open and the levels are known. */
    function levelsHost(cond) {
        const host = document.createElement('div');
        host.className = 'subset-ticks';
        const body = document.createElement('div');
        body.className = 'subset-ticks__body';
        host.appendChild(body);
        const view = createViewKeeper(body);
        const summary = () => {
            const button = box.querySelector(`[data-cond="${list.indexOf(cond)}"] .subset-summary`);
            if (button) button.textContent = summaryText(cond.values || [], known);
        };
        let known = null;
        const draw = (all) => {
            if (!box.contains(host)) return;
            known = all;
            body.hidden = !open.has(cond);
            view.redraw(() => body.replaceChildren(...tickList({
                el: D.el, cond, levels: all, search: searches.get(cond) || '',
                onSearch: (text) => {
                    searches.set(cond, text);
                    view.reset();
                    draw(all);
                    const field = body.querySelector('.sub-levels__search');
                    if (field) { field.focus(); field.setSelectionRange(field.value.length, field.value.length); }
                },
                redraw: () => draw(all), changed: () => { summary(); onChange(); }
            })));
            summary();
        };
        host.draw = () => levelsOfColumn(cond.col).then((all) => {
            if (all) draw(all);
            else if (box.contains(host)) { asText.add(cond); render(); }   // not readable: type the values
        });
        return host;
    }

    /** The operator selects of the rows on `col`, now that its levels are known to be numbers: the number operators join the list, the choice stays. */
    function refreshOps(col) {
        rowsOf().forEach((r, i) => {
            const cond = list[i];
            const select = r.querySelector('.subset-op');
            if (!cond || cond.col !== col || !select) return;
            select.innerHTML = opsOf(cond).map(o => `<option value="${o.op}"${o.op === cond.op ? ' selected' : ''}>${escapeHtml(o.label)}</option>`).join('');
        });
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
        return { row: rowsOf().indexOf(row), cls: FOCUS_CLASSES.find(c => a.classList.contains(c)) || null };
    }

    /** The condition rows (the "Not in this dataset" blocks between them are not rows). */
    const rowsOf = () => [...box.querySelectorAll(':scope > .subset-condition')];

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
        const forgot = () => { render(); onForget(); };
        list.forEach((cond, i) => {
            const r = row(cond, i);
            box.appendChild(r);
            const kept = valuesBlock(D.el, cond, forgot);
            if (!(cond.any || cond.all) && ticked(cond)) {
                // the list hosts the block of the values this dataset lacks
                const host = levelsHost(cond);
                box.appendChild(host);
                if (kept) host.appendChild(kept);
                host.draw();
                r.querySelector('.subset-summary').addEventListener('click', () => {
                    if (open.has(cond)) open.delete(cond); else open.add(cond);
                    const body = host.querySelector('.subset-ticks__body');
                    body.hidden = !open.has(cond);
                    r.querySelector('.subset-summary').setAttribute('aria-expanded', String(open.has(cond)));
                    const first = body.querySelector('input[type=search], input[type=checkbox]');
                    if (!body.hidden && first) first.focus();
                });
            } else if (kept) {
                box.appendChild(kept);
            }
        });
        const lacking = wholeBlock(D.el, whole, forgot);
        if (lacking) box.appendChild(lacking);
        restore(was, rowsOf());
    }

    function changed() { render(); onChange(); }

    function valueHtml(cond, kind, i) {
        if (kind === 'text' && ticked(cond)) {
            return `<button type="button" class="btn btn-sm btn-outline-secondary subset-summary flex-grow-1 text-start" aria-expanded="${open.has(cond)}"
                aria-label="Levels of ${escapeHtml(cond.col)}">${escapeHtml(summaryText(cond.values || [], null))}</button>`;
        }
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
        el.dataset.cond = String(i);
        if (cond.any || cond.all || cond.col === CELL_NAMES) {
            // a group (an OR, or a nested AND) copied from a table: shown in words, removed as a whole. So is a condition on the cell names
            // (`_index`): the dialog offers no such column, but the server applies one that a view carries
            const listed = cond.col === CELL_NAMES && cond.op === 'in' && Array.isArray(cond.values);       // `not_in` or a comparison says what it does, in words
            const words = listed ? `Cell names: ${cond.values.length.toLocaleString('en-US')} listed` : describeCondition(cond);
            el.innerHTML = `<span class="subset-group flex-grow-1 small">${escapeHtml(words)}</span>
                <button type="button" class="btn btn-sm btn-outline-danger subset-remove" title="Remove this condition" aria-label="Remove this condition">&times;</button>`;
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
        if (['categorical', ''].includes(typeOf(cond.col)) && !numeric.has(cond.col)) levelsOfColumn(cond.col);
        el.querySelector('.subset-col').addEventListener('change', (e) => {
            const col = e.target.value;
            if (col === cond.col) return;
            cond.col = col;
            delete cond.dormant;
            delete cond.as;             // how a table read the other column
            // the values of the other column mean nothing here; the operator stays when it fits
            const ops = opsFor(typeOf(col), false, isYesNo(col));
            setOp(cond, ops.some(o => o.op === cond.op) ? cond.op : (ops[0] || SUBSET_OPS[0]).op, false);
            changed();
        });
        el.querySelector('.subset-op').addEventListener('change', (e) => { delete cond.dormant; setOp(cond, e.target.value, true); changed(); });
        el.querySelector('.subset-remove').addEventListener('click', () => remove(i));
        const str = el.querySelector('.subset-string');
        if (str) str.addEventListener('input', () => { cond.value = str.value; onChange(); });
        const text = el.querySelector('.subset-value');
        if (text) {
            text.addEventListener('input', () => {
                cond.values = text.value.split(',').map(v => v.trim()).filter(Boolean);
                onChange();
            });
            fillCategories(levelsOfColumn(cond.col), el.querySelector('datalist'));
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

    box.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.isComposing && e.target.matches && e.target.matches(ENTER_BOXES)) onEnter(e);
    });

    return {
        /** The conditions, the objects the spec is made of. */
        get: () => list,
        /** Replace the conditions (a copy); the caller says what changed. */
        set(conditions) { list = conditions.map(c => ({ ...c })); render({ focus: null }); },
        /** Remember the conditions as they are: Reset goes back to them. */
        markOpened() { opened = JSON.stringify({ list, whole }); },
        isChanged: () => JSON.stringify({ list, whole }) !== opened,
        reset() { ({ list, whole } = JSON.parse(opened)); render({ focus: null }); onChange(); },
        /** Remove every row; the conditions listed whole under "Not in this dataset" stay (Forget is their way out). */
        clear() { list = []; render({ focus: null }); onChange(); },
        /** Put the dormant parts (`dormantOf`) in: values go under the row of their column and operator, the rest is listed whole. */
        setDormant(dormant) { whole = placeDormant(list, dormant); render({ focus: null }); },
        /** The dormant parts standing now, as conditions. */
        dormant: () => standingDormant(list, whole),
        /** A new row, the focus on its column. */
        add() {
            const cond = newCondition();
            list.push(cond);
            open.add(cond);         // a new row starts with its list open: the levels are what is to be chosen
            render({ focus: null });
            const rows = rowsOf();
            const col = rows[rows.length - 1].querySelector('.subset-col');
            if (col) col.focus();
            onChange();
        },
        /** The focus on the first control of row `i` (a row that cannot be applied yet). */
        focusRow(i) {
            const r = rowsOf()[i];
            const control = r && (r.querySelector(ENTER_BOXES) || r.querySelector('.subset-op') || r.querySelector('.subset-col'));
            if (control) control.focus();
        },
        render
    };
}
