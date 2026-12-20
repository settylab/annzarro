/**
 * The tick list: the filterable menu (ui/select-filter.js) with a tick per row and a list that stays open. A Filter field over every group,
 * a windowed listbox (only the rows in view are drawn, so 50,000 names cost what 50 do), a count, and a foot line. Focus stays in the field.
 * The caller owns the state: `isOn(id)` says what is ticked, `toggle(id)` changes it, `refresh()` reads it again after a change made elsewhere.
 * Model functions and the row drawing are select-filter's. Style: static/css/select-filter.css and static/css/table-columns.css.
 * Test hooks: `[data-popover=tick-list]`, `.az-sf-field`, `.az-sf-list`, `[role=option]`, `.az-tl-foot`.
 */
import { createPopover } from './popover.js';
import { filterRows, stepActive, windowOf, scrollToNearest, ROW_HEIGHT, VISIBLE_ROWS, drawRow } from './select-filter.js';

let serial = 0;
const num = (n) => n.toLocaleString('en-US');
const KEYS = new Set(['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp']);

/**
 * @param {object} o
 * @param {HTMLElement} o.anchor  the button it opens from, which gets the focus back
 * @param {Array<{heading: string, items: Array<{id: *, text: string, note?: string}>}>} o.groups
 * @param {function(*): boolean} o.isOn
 * @param {function(*): void} o.toggle  called on a choice; the row shows `isOn(id)` afterwards
 * @param {string} [o.label]  the list's name, for the title and for assistive technology
 * @param {string|function(): string} [o.foot]  the first words of the foot line, e.g. "6 in the table"; default "N ticked"
 * @returns {{close: function(): void, refresh: function(): void}}
 */
// export-unused-ok: the table's Column… entry (plan step 3 on) opens it; the browser test opens it directly
export function openTickList({ anchor, groups, isOn, toggle, label = 'Choose', foot = null }) {
    const entries = [];
    for (const g of groups) {
        if (!g.items.length) continue;
        entries.push({ type: 'group', label: g.heading });
        for (const it of g.items) {
            const text = String(it.text), alt = it.note || '';
            entries.push({ type: 'option', value: it.id, text, lower: text.toLowerCase(), alt, altLower: alt.toLowerCase(), inGroup: true, disabled: false, title: text, placeholder: false });
        }
    }
    const id = `az-tl-${++serial}`;
    const view = {};
    let model = filterRows(entries, ''), ord = [], active = -1, query = '';

    const viewHeight = () => Math.min(model.rows.length * ROW_HEIGHT, Math.round(VISIBLE_ROWS * ROW_HEIGHT));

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
            frag.appendChild(drawRow(r, i, { id: `${id}-${i}`, selected: r.type === 'option' && isOn(r.value), active: i === active, setsize: model.count, posinset: ord[i], alwaysAlt: true }));
        }
        spacer.replaceChildren(frag);
        if (active >= start && active < end) view.field.setAttribute('aria-activedescendant', `${id}-${active}`);
        else view.field.removeAttribute('aria-activedescendant');
        view.foot.textContent = footText();
    }

    function apply() {
        model = filterRows(entries, query);
        let n = 0;
        ord = model.rows.map((r) => (r.type === 'option' ? ++n : 0));
        const none = !model.rows.length;
        view.list.hidden = none;
        view.empty.hidden = !none;
        view.spacer.style.height = `${model.rows.length * ROW_HEIGHT}px`;
        view.list.style.height = `${viewHeight()}px`;
        view.count.textContent = query.trim() ? `${num(model.count)} of ${num(model.total)}` : num(model.total);
        view.list.scrollTop = 0;
        active = stepActive(model.rows, -1, 'ArrowDown');
        paint();
        pop.update();
    }

    function choose(i) {
        const r = model.rows[i];
        if (!r || r.type !== 'option') return;
        active = i;
        toggle(r.value);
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
        }
    }

    function render(body) {
        body.classList.add('az-sf-body');
        const head = Object.assign(document.createElement('div'), { className: 'az-sf-head' });
        const field = Object.assign(document.createElement('input'), { type: 'search', className: 'form-control form-control-sm az-sf-field', placeholder: 'Filter', autocomplete: 'off', spellcheck: false });
        for (const [k, v] of Object.entries({ role: 'combobox', 'aria-label': `Filter ${label}`, 'aria-autocomplete': 'list', 'aria-expanded': 'true', 'aria-controls': `${id}-list` })) field.setAttribute(k, v);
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
        return () => { for (const k of Object.keys(view)) delete view[k]; };
    }

    const pop = createPopover({
        anchor, name: 'tick-list', title: label, trigger: 'manual', within: () => anchor.closest('.modal'),
        render, onClose: () => pop.destroy()
    });
    pop.open();
    return { close: () => pop.close(), refresh: () => paint() };
}
