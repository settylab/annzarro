/**
 * A filter for long dropdown menus.
 *
 * Every <select> stays what it is: the visible closed control, the holder of the value and of the options. This leaf module installs
 * itself once per page (one document-level listener per gesture) and, for a select with more than FILTER_ABOVE options, replaces the
 * native menu by a pop-over with a Filter field and a windowed listbox built from the select's own options at the moment it opens.
 * A choice sets `select.value` and dispatches `input` and `change`, so every existing handler runs as it does for the native menu.
 * Nothing is stored on a select; at most one picker is open page-wide.
 *
 * The model (the pure functions below) is held by Node tests; the DOM part follows it.
 * Style: static/css/select-filter.css. Test hooks: `[data-popover=select-filter]`, `.az-sf-field`, `.az-sf-list`, `[role=option]`.
 */
import { createPopover } from './popover.js';
import { symbolSpan } from '../utils/aggregation-symbols.js';

/** A select with more options than this opens the picker (D1; the alphabetical sort of the key menus starts above the same number). */
// export-unused-ok: the threshold the Node tests and the browser tests hold; flip it here to change D1
export const FILTER_ABOVE = 10;
/** Height of a row in px; kept equal to `--az-sf-row` in select-filter.css (a Node test compares the two). */
// export-unused-ok: held by the Node test, which compares it with the CSS
export const ROW_HEIGHT = 28;
/** Rows the list shows at most: 11 and a half, so that the half row shows there is more. */
// export-unused-ok: held by the Node test
export const VISIBLE_ROWS = 11.5;
/** Rows drawn above and below the visible ones. */
// export-unused-ok: held by the Node tests of the window
export const OVERSCAN = 4;
/** Whether a touch device keeps the system menu (D2). */
const TOUCH_KEEPS_NATIVE = true;
/** Whether plain arrow keys on a closed select open the picker on Windows and Linux (D3); on macOS they always do. */
const ARROWS_OPEN_EVERYWHERE = false;
/** Option text longer than this makes the pop-over wide. */
const WIDE_ABOVE = 40;
const PAGE = 10;

/* ------------------------------------------------------------------ model (pure) */

/** The terms of a query: lower case, split at white space, empties dropped. A space means "and"; every other character is literal. */
// export-unused-ok: pure model, held by the Node tests
export function queryTerms(text) {
    return String(text ?? '').toLowerCase().split(/\s+/).filter(Boolean);
}

/**
 * Where `terms` occur in `text` (already lower case or not), as merged `[start, end)` ranges. `null` when some term is absent; `[]` for no terms.
 * @param {string} text
 * @param {string[]} terms
 * @returns {?Array<[number, number]>}
 */
// export-unused-ok: pure model, held by the Node tests
export function hitRanges(text, terms) {
    if (!terms.length) return [];
    const low = String(text).toLowerCase();
    const found = [];
    for (const term of terms) {
        let at = low.indexOf(term);
        if (at < 0) return null;
        while (at >= 0) { found.push([at, at + term.length]); at = low.indexOf(term, at + term.length); }
    }
    found.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const merged = [];
    for (const r of found) {
        const last = merged[merged.length - 1];
        if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
        else merged.push([r[0], r[1]]);
    }
    return merged;
}

/**
 * Applies a query to the entries read from a select: `{type: 'group', label}` and `{type: 'option', text, lower, alt, altLower, value,
 * disabled, placeholder, ...}`. One pass; order kept. A heading is kept only when an option under it is.
 * @returns {{rows: object[], count: number, total: number}} Rows carry `ranges` (of the text) and `viaAlt`; `count` is the options kept.
 */
// export-unused-ok: pure model, held by the Node tests
export function filterRows(entries, query) {
    const terms = queryTerms(query);
    const rows = [];
    let count = 0;
    let total = 0;
    let heading = null;
    for (const e of entries) {
        if (e.type === 'group') { heading = e; continue; }
        total++;
        let ranges = [];
        let viaAlt = false;
        if (terms.length) {
            if (e.placeholder) continue;
            ranges = hitRanges(e.lower, terms);
            if (ranges === null) {
                const alt = e.altLower ? hitRanges(e.altLower, terms) : null;
                if (alt === null) continue;
                ranges = [];
                viaAlt = true;
            }
        }
        if (!e.inGroup) heading = null;
        if (heading) { rows.push(heading); heading = null; }
        rows.push(terms.length ? { ...e, ranges, viaAlt } : e);
        count++;
    }
    return { rows, count, total };
}

const selectable = (r) => !!r && r.type === 'option' && !r.disabled;

/**
 * The row an arrow, page, Home or End key moves to: an index into `rows`, never a heading or a disabled row; no wrap. `active` is -1 for none.
 * Returns `active` unchanged when there is nowhere to go, and -1 when no row can be chosen at all.
 */
// export-unused-ok: pure model, held by the Node tests
export function stepActive(rows, active, key) {
    const ok = [];
    rows.forEach((r, i) => { if (selectable(r)) ok.push(i); });
    if (!ok.length) return -1;
    const at = ok.indexOf(active);
    const pos = (i) => ok[Math.max(0, Math.min(ok.length - 1, i))];
    if (key === 'Home') return ok[0];
    if (key === 'End') return ok[ok.length - 1];
    if (key === 'ArrowDown') return at < 0 ? ok[0] : pos(at + 1);
    if (key === 'ArrowUp') return at < 0 ? ok[ok.length - 1] : pos(at - 1);
    if (key === 'PageDown') return at < 0 ? ok[0] : pos(at + PAGE);
    if (key === 'PageUp') return at < 0 ? ok[ok.length - 1] : pos(at - PAGE);
    return active;
}

/** The rows `[start, end)` to draw for a list scrolled to `scrollTop`, with `overscan` extra rows each side. */
// export-unused-ok: pure model, held by the Node tests
export function windowOf(scrollTop, viewHeight, total, rowHeight = ROW_HEIGHT, overscan = OVERSCAN) {
    const start = Math.max(0, Math.floor(scrollTop / rowHeight) - overscan);
    const end = Math.min(total, Math.ceil((scrollTop + viewHeight) / rowHeight) + overscan);
    return { start, end: Math.max(start, end) };
}

/** The scroll position that puts row `index` in the middle of the view, kept inside the list. */
// export-unused-ok: pure model, held by the Node tests
export function scrollToCenter(index, viewHeight, total, rowHeight = ROW_HEIGHT) {
    const max = Math.max(0, total * rowHeight - viewHeight);
    return Math.max(0, Math.min(max, index * rowHeight + rowHeight / 2 - viewHeight / 2));
}

/** The scroll position that brings row `index` into view with the least movement. */
// export-unused-ok: pure model, held by the Node tests
export function scrollToNearest(index, scrollTop, viewHeight, rowHeight = ROW_HEIGHT) {
    const top = index * rowHeight;
    if (top < scrollTop) return top;
    if (top + rowHeight > scrollTop + viewHeight) return top + rowHeight - viewHeight;
    return scrollTop;
}

/**
 * What a key on a closed, eligible select does: `null` (left to the browser) or `{text}`, open the picker with `text` in the field.
 * @param {{key:string, ctrlKey?:boolean, metaKey?:boolean, altKey?:boolean, isComposing?:boolean}} e
 * @param {{mac?:boolean}} [opts]
 */
// export-unused-ok: pure model, held by the Node tests
export function opensOn(e, { mac = false } = {}) {
    if (e.isComposing || e.key === 'Process' || e.key === 'Dead') return null;
    if (e.key === 'F4' || e.key === 'Enter' || e.key === ' ') return e.ctrlKey || e.metaKey ? null : { text: '' };
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (e.ctrlKey || e.metaKey) return null;
        return e.altKey || mac || ARROWS_OPEN_EVERYWHERE ? { text: '' } : null;
    }
    if (typeof e.key === 'string' && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) return { text: e.key };
    return null;
}

/**
 * Whether the picker takes over a select, from facts read off it.
 * @param {{multiple:boolean, size:number, disabled:boolean, inert:boolean, optedOut:boolean, coarse:boolean, count:number}} f
 */
// export-unused-ok: pure model, held by the Node tests
export function eligible(f) {
    return !f.multiple && f.size <= 1 && !f.disabled && !f.inert && !f.optedOut && !(TOUCH_KEEPS_NATIVE && f.coarse) && f.count > FILTER_ABOVE;
}

/* ------------------------------------------------------------------ DOM */

let current = null;          // the one open picker: {pop, select, close}
let serial = 0;

function countShown(select, atMost) {
    let n = 0;
    for (const o of select.options) {
        if (!o.hidden && ++n > atMost) break;
    }
    return n;
}

function usable(select) {
    return !select.disabled && !select.matches(':disabled') && !select.closest('[inert]') && !select.closest('[data-az-filter="off"]');
}

function factsOf(select) {
    return {
        multiple: select.multiple, size: select.size || 0,
        disabled: select.disabled || select.matches(':disabled'),
        inert: !!select.closest('[inert]'),
        optedOut: !!select.closest('[data-az-filter="off"]'),
        coarse: typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches,
        count: countShown(select, FILTER_ABOVE)
    };
}

const isMac = () => /Mac|iPhone|iPad/.test((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '');

/** The select's accessible name: its aria-label, its label, the row's label with the role in the row, else "Choose". */
function nameOf(select) {
    const own = select.getAttribute('aria-label');
    if (own) return own.trim();
    const labelled = select.labels && select.labels[0] ? select.labels[0].textContent.trim() : '';
    if (labelled) return labelled;
    const row = select.closest('.ctl-row');
    const label = row && row.querySelector('.ctl-label');
    const text = label ? label.textContent.trim().replace(/:$/, '') : '';
    if (text) {
        const kind = ['key', 'column', 'member', 'type'].find((k) => select.className.includes(`-${k}-`) || select.className.endsWith(`-${k}`));
        return kind ? `${text}: ${kind}` : text;
    }
    return 'Choose';
}

/** The select's options, in DOM order, as the entries `filterRows` takes. */
function readEntries(select) {
    const out = [];
    let at = -1;                  // the option's index in select.options, counted here: `option.index` walks the list (quadratic over thousands)
    const add = (o, group) => {
        at++;
        if (o.hidden) return;
        const text = o.label || o.text || '';
        const alt = o.dataset.alt || '';
        out.push({ type: 'option', index: at, value: o.value, text, lower: text.toLowerCase(), alt, altLower: alt.toLowerCase(),
            inGroup: !!group, disabled: o.disabled || (group ? group.disabled : false), title: o.title || text, placeholder: o.value === '' });
    };
    for (const child of select.children) {
        if (child.tagName === 'OPTGROUP') {
            if (child.hidden) continue;
            out.push({ type: 'group', label: child.label });
            for (const o of child.children) if (o.tagName === 'OPTION') add(o, child);
        } else if (child.tagName === 'OPTION') {
            add(child, null);
        }
    }
    return out;
}

function markedText(text, ranges) {
    const frag = document.createDocumentFragment();
    let at = 0;
    for (const [s, e] of ranges) {
        if (s > at) frag.appendChild(document.createTextNode(text.slice(at, s)));
        const m = document.createElement('mark');
        m.textContent = text.slice(s, e);
        frag.appendChild(m);
        at = e;
    }
    if (at < text.length) frag.appendChild(document.createTextNode(text.slice(at)));
    return frag;
}

/**
 * One row of the windowed list, placed at `i * ROW_HEIGHT`: a heading, or an option with its check mark, its text with the hits marked and
 * the alternative text (shown when it was what matched, or always with `o.alwaysAlt`). Shared with the tick list (ui/tick-list.js).
 * @param {object} r  a row of `filterRows`
 * @param {number} i  its index in the rows
 * @param {{id: string, selected: boolean, active: boolean, setsize: number, posinset: number, alwaysAlt?: boolean, state?: string}} o
 */
export function drawRow(r, i, o) {
    const row = document.createElement('div');
    row.style.top = `${i * ROW_HEIGHT}px`;
    row.dataset.i = String(i);
    if (r.type === 'group') {
        row.className = 'az-sf-heading az-menu-title';
        row.setAttribute('role', 'presentation');
        row.textContent = r.label;
        return row;
    }
    row.id = o.id;
    row.className = 'az-sf-row';
    row.setAttribute('role', 'option');
    row.dataset.value = r.value;
    row.title = r.title;
    row.setAttribute('aria-setsize', String(o.setsize));
    row.setAttribute('aria-posinset', String(o.posinset));
    row.setAttribute('aria-selected', String(o.selected));
    if (o.selected) row.classList.add('az-sf-selected');
    if (r.disabled) row.setAttribute('aria-disabled', 'true');
    if (o.active) row.classList.add('az-sf-active');
    const check = document.createElement('span');
    check.className = 'az-menu-check';
    check.textContent = o.selected ? '✓' : '';
    const text = document.createElement('span');
    text.className = 'az-sf-text';
    text.appendChild(markedText(r.text, r.ranges || []));
    if (r.symbol) text.prepend(symbolSpan(r.symbol, 'az-score-sym'));
    row.append(check, text);
    if (r.alt && (r.viaAlt || o.alwaysAlt)) {
        const alt = document.createElement('span');
        alt.className = 'az-sf-alt';
        alt.textContent = r.alt;
        row.appendChild(alt);
    }
    if (o.state) {
        const state = document.createElement('span');
        state.className = 'az-sf-alt az-tl-state';
        state.textContent = o.state;
        row.appendChild(state);
    }
    return row;
}

function open(select, initial) {
    if (current && current.select === select) return;
    let entries = readEntries(select);
    let model = filterRows(entries, initial);
    let active = -1;
    let query = initial;
    let observer = null;
    const id = `az-sf-${++serial}`;
    const wide = entries.some((e) => e.type === 'option' && e.text.length > WIDE_ABOVE);
    const picker = { select, pop: null };
    const view = {};          // list, spacer, field, status, empty, ord (option ordinal per row)

    const viewHeight = () => Math.min(model.rows.length * ROW_HEIGHT, Math.round(VISIBLE_ROWS * ROW_HEIGHT));
    // `selectedIndex` walks the options on every read: read once per use, never inside a loop
    const selectedRow = () => { const at = select.selectedIndex; return model.rows.findIndex((r) => r.type === 'option' && r.index === at); };

    function ordinals() {
        let n = 0;
        view.ord = model.rows.map((r) => (r.type === 'option' ? ++n : 0));
    }

    function paint() {
        const { list, spacer } = view;
        if (!list) return;
        const total = model.rows.length;
        const { start, end } = windowOf(list.scrollTop, list.clientHeight || viewHeight(), total);
        const frag = document.createDocumentFragment();
        const sel = select.selectedIndex;
        for (let i = start; i < end; i++) {
            const r = model.rows[i];
            frag.appendChild(drawRow(r, i, { id: `${id}-${i}`, selected: r.index === sel, active: i === active, setsize: model.count, posinset: view.ord[i] }));
        }
        spacer.replaceChildren(frag);
        if (active >= start && active < end && active >= 0) view.field.setAttribute('aria-activedescendant', `${id}-${active}`);
        else view.field.removeAttribute('aria-activedescendant');
    }

    function setActive(i, { scroll = null } = {}) {
        active = i;
        const { list } = view;
        if (i >= 0 && scroll === 'center') list.scrollTop = scrollToCenter(i, list.clientHeight, model.rows.length);
        else if (i >= 0 && scroll === 'nearest') list.scrollTop = scrollToNearest(i, list.scrollTop, list.clientHeight);
        paint();
    }

    function apply({ keepActive = false } = {}) {
        const keep = keepActive && active >= 0 && model.rows[active] ? model.rows[active].value : null;
        model = filterRows(entries, query);
        ordinals();
        const { list, spacer, empty, status } = view;
        const none = model.rows.length === 0;
        list.hidden = none;
        empty.hidden = !none;
        spacer.style.height = `${model.rows.length * ROW_HEIGHT}px`;
        list.style.height = `${viewHeight()}px`;
        status.textContent = query.trim() ? `${model.count} of ${model.total}` : '';
        const kept = keep === null ? -1 : model.rows.findIndex((r) => r.type === 'option' && r.value === keep && !r.disabled);
        list.scrollTop = 0;
        if (kept >= 0) setActive(kept, { scroll: 'nearest' });
        else if (!query.trim() && selectedRow() >= 0) setActive(selectedRow(), { scroll: 'center' });
        else setActive(stepActive(model.rows, -1, 'ArrowDown'), { scroll: null });
        if (picker.pop) picker.pop.update();
    }

    function choose(value) {
        const ok = [...select.options].some((o) => o.value === value && !o.disabled);
        if (!ok || !usable(select)) { picker.pop.close(); return; }
        const changed = select.value !== value;
        picker.pop.close('select');             // closes first and gives focus back to the select: a handler may refill or remove it
        if (!changed) return;
        select.value = value;
        select.dispatchEvent(new Event('input', { bubbles: true }));
        select.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function onFieldKey(e) {
        const { key } = e;
        if (key === 'ArrowDown' || key === 'ArrowUp' || key === 'PageDown' || key === 'PageUp'
            || ((key === 'Home' || key === 'End') && (e.ctrlKey || e.metaKey || !view.field.value))) {
            e.preventDefault();
            const next = stepActive(model.rows, active, key);
            if (next >= 0) setActive(next, { scroll: 'nearest' });
        } else if (key === 'Enter') {
            e.preventDefault();
            if (active >= 0 && model.rows[active]) choose(model.rows[active].value);
        } else if (key === 'Tab') {
            e.stopPropagation();                // nothing is chosen: the picker goes, focus is on the select, and the browser tabs on from there
            picker.pop.close('select');
        }
    }

    function render(body) {
        body.classList.add('az-sf-body');
        const head = document.createElement('div');
        head.className = 'az-sf-head';
        const field = document.createElement('input');
        field.type = 'search';
        field.className = 'form-control form-control-sm az-sf-field';
        field.placeholder = 'Filter';
        field.autocomplete = 'off';
        field.spellcheck = false;
        field.value = query;
        field.setAttribute('role', 'combobox');
        field.setAttribute('aria-label', 'Filter');
        field.setAttribute('aria-autocomplete', 'list');
        field.setAttribute('aria-expanded', 'true');
        field.setAttribute('aria-controls', `${id}-list`);
        const status = document.createElement('span');
        status.className = 'az-sf-count';
        status.setAttribute('role', 'status');
        status.setAttribute('aria-live', 'polite');
        head.append(field, status);
        const list = document.createElement('div');
        list.className = 'az-sf-list';
        list.id = `${id}-list`;
        list.setAttribute('role', 'listbox');
        list.setAttribute('aria-label', nameOf(select));
        const spacer = document.createElement('div');
        spacer.className = 'az-sf-spacer';
        list.appendChild(spacer);
        const empty = document.createElement('div');
        empty.className = 'az-sf-empty';
        empty.textContent = 'No match';
        empty.hidden = true;
        body.append(head, list, empty);
        Object.assign(view, { list, spacer, field, status, empty });

        field.addEventListener('input', () => { query = field.value; apply(); });
        field.addEventListener('keydown', onFieldKey);
        list.addEventListener('scroll', paint);
        list.addEventListener('mousedown', (e) => e.preventDefault());       // the field keeps the focus
        list.addEventListener('mousemove', (e) => {
            if (!e.movementX && !e.movementY) return;                        // a list scrolled under a still pointer is no choice
            const row = e.target.closest && e.target.closest('[role=option]');
            const i = row ? Number(row.dataset.i) : -1;
            if (i < 0 || i === active || model.rows[i].disabled) return;
            active = i;
            for (const el of spacer.querySelectorAll('.az-sf-active')) el.classList.remove('az-sf-active');
            row.classList.add('az-sf-active');
            field.setAttribute('aria-activedescendant', row.id);
        });
        list.addEventListener('click', (e) => {
            const row = e.target.closest && e.target.closest('[role=option]');
            if (!row || row.getAttribute('aria-disabled') === 'true') return;
            choose(row.dataset.value);
        });
        apply();

        // a refill, or a select that becomes unusable, while the picker is open
        if (typeof MutationObserver === 'function') {
            observer = new MutationObserver(() => {
                if (!usable(select) || countShown(select, 0) === 0) { picker.pop.close(); return; }
                entries = readEntries(select);
                apply({ keepActive: true });
            });
            observer.observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'hidden', 'label'] });
        }
        return () => { if (observer) observer.disconnect(); observer = null; };
    }

    picker.pop = createPopover({
        anchor: select, name: 'select-filter', title: nameOf(select), trigger: 'manual', wide,
        parent: select, within: () => select.closest('.modal'),
        render,
        onClose: () => { picker.pop.destroy(); if (current === picker) current = null; }
    });
    current = picker;
    picker.pop.open();
}

function closeCurrent(reason = 'api') {
    if (current) current.pop.close(reason);
}

/** Installs the document-level listeners of `doc`. Called once, below. */
function installSelectFilter(doc) {
    const selectOf = (e) => {
        const t = e.target;
        const s = t && t.closest ? t.closest('select') : null;
        return s || null;
    };
    doc.addEventListener('mousedown', (e) => {
        if (e.button !== 0 || e.ctrlKey || e.metaKey) return;
        const select = selectOf(e);
        if (!select) return;
        if (current && current.select === select) { e.preventDefault(); closeCurrent('anchor'); return; }
        if (!eligible(factsOf(select))) return;
        e.preventDefault();                      // no native menu
        open(select, '');
    }, true);
    doc.addEventListener('keydown', (e) => {
        if (e.defaultPrevented) return;
        const select = e.target && e.target.tagName === 'SELECT' ? e.target : null;
        if (!select || (current && current.select === select)) return;
        const opens = opensOn(e, { mac: isMac() });
        if (!opens || !eligible(factsOf(select))) return;
        e.preventDefault();
        open(select, opens.text);
    }, true);
}

if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') installSelectFilter(document);
