/**
 * The tick list: the filterable menu (ui/select-filter.js) with a tick per row and a list that stays open. A Filter field over every group,
 * a windowed listbox (only the rows in view are drawn, so 50,000 names cost what 50 do), a count, and a foot line. Focus stays in the field.
 * The caller owns the state: `isOn(id)` says what is ticked, `toggle(id)` changes it, `refresh()` reads it again after a change made elsewhere.
 * `mountTickList(body, o)` puts the list into any element (the columns surface); `openTickList` is the pop-over round it.
 * A group with `all: true` gets a row under its heading, "All 50 dimensions", that ticks every row shown under the heading, or unticks them
 * when all are in (`toggleMany(ids, on)`, one change). A term `a-b` in the field keeps the rows whose number lies in a..b (`pca 0-9`);
 * the all row then reads "pca: dimensions 0 to 9 \u00b7 10 columns" and is the active row. `stateOf(id)` is a word after a ticked row.
 * Model functions and the row drawing are select-filter's. Style: static/css/select-filter.css and static/css/table-columns.css.
 * Test hooks: `[data-popover=tick-list]`, `.az-sf-field`, `.az-sf-list`, `[role=option]`, `.az-tl-foot`, `.az-tl-all`.
 */
import { createPopover } from './popover.js';
import { filterRows, stepActive, windowOf, scrollToNearest, ROW_HEIGHT, VISIBLE_ROWS, drawRow } from './select-filter.js';

let serial = 0;
const num = (n) => n.toLocaleString('en-US');
const KEYS = new Set(['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp']);
const RANGE = /^(\d+)-(\d+)$/;
const ALL = '\u0000all:';

/** The entries `filterRows` takes: a heading (with its flags) and an option per item. */
function entriesOf(groups) {
    const entries = [];
    for (const g of groups) {
        if (!g.items.length) continue;
        entries.push({ type: 'group', label: g.heading, all: !!g.all, short: g.short || g.heading, word: g.word || 'columns' });
        for (const it of g.items) {
            const text = String(it.text), alt = it.note || '', n = it.n ?? ((/(\d+)\s*$/.exec(text) || [])[1]);
            entries.push({ type: 'option', value: it.id, text, lower: text.toLowerCase(), alt, altLower: alt.toLowerCase(), inGroup: true, disabled: false, title: text, placeholder: false, symbol: it.symbol,
                n: n === undefined ? null : Number(n) });
        }
    }
    return entries;
}

/**
 * The rows for a query: the range term applied, the all rows put under their headings. `count` is the real options kept.
 * @returns {{rows: object[], count: number, total: number, range: ?[number, number]}}
 */
// export-unused-ok: pure model, held by the Node tests
export function tickModel(groups, query) {
    return modelOf(entriesOf(groups), query);
}

function modelOf(entries, query) {
    const terms = query.split(/\s+/).filter(Boolean);
    const rangeTerm = terms.filter((t) => RANGE.test(t)).pop();
    const range = rangeTerm ? RANGE.exec(rangeTerm).slice(1).map(Number) : null;
    const base = filterRows(entries, terms.filter((t) => !RANGE.test(t)).join(' '));
    const rows = [];
    let heading = null, count = 0, group = null;
    const close = () => {
        if (group && group.heading.all && group.ids.length) {
            const n = group.ids.length;
            const text = range ? `${group.heading.short}: ${group.heading.word} ${range[0]} to ${range[1]} \u00b7 ${num(n)} columns` : `All ${num(n)} ${group.heading.word}`;
            rows.splice(group.at, 0, { type: 'option', value: ALL + group.heading.label, text, lower: text.toLowerCase(), alt: '', altLower: '', inGroup: true, disabled: false,
                title: text, placeholder: false, ids: group.ids });
        }
        group = null;
    };
    for (const r of base.rows) {
        if (r.type === 'group') { close(); heading = r; continue; }
        if (range && !(r.n !== null && r.n >= range[0] && r.n <= range[1])) continue;
        if (heading) { rows.push(heading); group = { heading, ids: [], at: rows.length }; heading = null; }
        rows.push(r);
        if (group) group.ids.push(r.value);
        count++;
    }
    close();
    return { rows, count, total: base.total, range };
}

/**
 * Puts the list into `body`.
 * @param {HTMLElement} body
 * @param {object} o
 * @param {Array<{heading: string, items: Array<{id: *, text: string, note?: string, n?: number, symbol?: object}>, all?: boolean, short?: string, word?: string}>} o.groups
 * @param {function(*): boolean} o.isOn
 * @param {function(*): void} o.toggle  called on a choice; the row shows `isOn(id)` afterwards
 * @param {function(Array<*>, boolean): void} [o.toggleMany]  called by an all row with the ids shown and whether to turn them on; one change
 * @param {function(*): string} [o.stateOf]  a word after a ticked row ("reading…")
 * @param {string} [o.label]  the list's name, for the title and for assistive technology
 * @param {string|function(): string} [o.foot]  the first words of the foot line; default "N ticked"
 * @param {number} [o.rows]  rows the list shows at most (default 11.5)
 * @param {string} [o.placeholder]  the field's placeholder (default "Filter")
 * @param {function(): void} [o.onResize]  called when the list changes height
 * @returns {{field: HTMLInputElement, refresh: function(): void, setGroups: function(Array): void, destroy: function(): void}}
 */
// export-unused-ok: the columns surface (plan step 4) mounts the list in its own body
export function mountTickList(body, o) {
    const { isOn, toggle, label = 'Choose', foot = null } = o;
    let entries = entriesOf(o.groups);
    const id = `az-tl-${++serial}`;
    const view = {};
    let model = modelOf(entries, ''), ord = [], active = -1, query = '';
    const shown = o.rows || VISIBLE_ROWS;

    const viewHeight = () => Math.min(model.rows.length * ROW_HEIGHT, Math.round(shown * ROW_HEIGHT));
    const allOn = (r) => r.ids.length > 0 && r.ids.every((x) => isOn(x));
    const on = (r) => (r.ids ? allOn(r) : isOn(r.value));

    function footText() {
        const first = typeof foot === 'function' ? foot() : foot ?? `${entries.filter((e) => e.type === 'option' && isOn(e.value)).length} ticked`;
        return `${first} \u00b7 \u2191\u2193 move \u00b7 Enter ticks \u00b7 Esc closes`;
    }

    function paint() {
        const { list, spacer } = view;
        if (!list) return;
        const { start, end } = windowOf(list.scrollTop, list.clientHeight || viewHeight(), model.rows.length);
        const frag = document.createDocumentFragment();
        for (let i = start; i < end; i++) {
            const r = model.rows[i];
            const selected = r.type === 'option' && on(r);
            const row = drawRow(r, i, { id: `${id}-${i}`, selected, active: i === active, setsize: model.count, posinset: ord[i], alwaysAlt: true,
                state: selected && !r.ids && o.stateOf ? o.stateOf(r.value) : '' });
            if (r.ids) row.classList.add('az-tl-all');
            frag.appendChild(row);
        }
        spacer.replaceChildren(frag);
        if (active >= start && active < end) view.field.setAttribute('aria-activedescendant', `${id}-${active}`);
        else view.field.removeAttribute('aria-activedescendant');
        view.foot.textContent = footText();
    }

    function apply() {
        model = modelOf(entries, query);
        let n = 0;
        ord = model.rows.map((r) => (r.type === 'option' ? ++n : 0));
        const none = !model.rows.length;
        view.list.hidden = none;
        view.empty.hidden = !none || !query.trim();       // "No match" answers a search; nothing searched, nothing to say
        view.spacer.style.height = `${model.rows.length * ROW_HEIGHT}px`;
        view.list.style.height = `${viewHeight()}px`;
        view.count.textContent = query.trim() ? `${num(model.count)} of ${num(model.total)}` : model.total ? num(model.total) : '';
        view.list.scrollTop = 0;
        const all = model.range ? model.rows.findIndex((r) => r.ids) : -1;
        const first = model.rows.findIndex((r) => r.type === 'option' && !r.ids);      // a name typed is taken by Enter, not the all row above it
        active = all >= 0 ? all : first >= 0 ? first : stepActive(model.rows, -1, 'ArrowDown');
        paint();
        if (o.onResize) o.onResize();
    }

    function choose(i) {
        const r = model.rows[i];
        if (!r || r.type !== 'option') return;
        active = i;
        if (r.ids) {
            const turnOn = !allOn(r);
            if (o.toggleMany) o.toggleMany(r.ids, turnOn);
            else for (const x of r.ids) if (isOn(x) !== turnOn) toggle(x);
        } else toggle(r.value);
        paint();
    }

    function onKey(e) {
        const { key } = e;
        if (KEYS.has(key) || ((key === 'Home' || key === 'End') && (e.ctrlKey || e.metaKey || !view.field.value))) {
            e.preventDefault();
            const next = stepActive(model.rows, active, key);
            if (next < 0) return;
            active = next;
            view.list.scrollTop = scrollToNearest(next, view.list.scrollTop, view.list.clientHeight);
            paint();
        } else if (key === 'Enter') {
            e.preventDefault();
            choose(active);
            view.field.select();      // the next name typed replaces this one
        }
    }

    body.classList.add('az-sf-body');
    const head = Object.assign(document.createElement('div'), { className: 'az-sf-head' });
    const field = Object.assign(document.createElement('input'), { type: 'search', className: 'form-control form-control-sm az-sf-field', placeholder: o.placeholder || 'Filter', autocomplete: 'off', spellcheck: false });
    for (const [k, v] of Object.entries({ role: 'combobox', 'aria-label': o.fieldLabel || `Filter ${label}`, 'aria-autocomplete': 'list', 'aria-expanded': 'true', 'aria-controls': `${id}-list` })) field.setAttribute(k, v);
    const count = Object.assign(document.createElement('span'), { className: 'az-sf-count' });
    count.setAttribute('role', 'status');
    count.setAttribute('aria-live', 'polite');
    head.append(field, count);
    const list = Object.assign(document.createElement('div'), { className: 'az-sf-list', id: `${id}-list` });
    list.setAttribute('role', 'listbox');
    list.setAttribute('aria-multiselectable', 'true');
    list.setAttribute('aria-label', label);
    const spacer = Object.assign(document.createElement('div'), { className: 'az-sf-spacer' });
    list.appendChild(spacer);
    const empty = Object.assign(document.createElement('div'), { className: 'az-sf-empty', textContent: 'No match', hidden: true });
    const footEl = Object.assign(document.createElement('div'), { className: 'az-tl-foot' });
    body.append(head, list, empty, footEl);
    Object.assign(view, { list, spacer, field, count, empty, foot: footEl });
    field.addEventListener('input', () => { query = field.value; apply(); });
    field.addEventListener('keydown', onKey);
    list.addEventListener('scroll', paint);
    list.addEventListener('mousedown', (e) => e.preventDefault());       // the field keeps the focus
    list.addEventListener('click', (e) => {
        const row = e.target.closest && e.target.closest('[role=option]');
        if (row) choose(Number(row.dataset.i));
    });
    apply();
    return {
        field, refresh: () => paint(),
        setGroups: (groups) => { entries = entriesOf(groups); apply(); },
        destroy: () => { for (const k of Object.keys(view)) delete view[k]; }
    };
}

/**
 * The tick list as a pop-over from `anchor`, which gets the focus back. Takes the options of `mountTickList`.
 * @returns {{close: function(): void, refresh: function(): void}}
 */
// export-unused-ok: the browser test opens it directly; the columns surface mounts the list itself
export function openTickList({ anchor, ...o }) {
    let handle = null;
    const pop = createPopover({
        anchor, name: 'tick-list', title: o.label || 'Choose', trigger: 'manual', within: () => anchor.closest('.modal'),
        render: (body) => { handle = mountTickList(body, { ...o, onResize: () => pop.update() }); return handle.destroy; }, onClose: () => pop.destroy()
    });
    pop.open();
    return { close: () => pop.close(), refresh: () => handle && handle.refresh() };
}
