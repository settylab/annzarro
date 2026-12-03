/**
 * One row for a panel in the opener's "Current panels" (and the icon strip of a saved panel set).
 *
 * A row holds the type's icon, the title on two lines at most, one line that says what the panel is, and
 * buttons. A click on the row takes you to the panel (Go to for an open one, Reopen for a closed one); making
 * a new panel is always a button (Duplicate). Every string a person or a file chose (a title, a set's name) is
 * set with textContent or an attribute, never as markup.
 *
 * The first half is pure (no document) so `node --test` holds it; the second builds the elements.
 */
import panelTypes from '../panels/panel-types.json' with { type: 'json' };

/** Rows a group shows before "Show all". */
// export-unused-ok: pure helper held by panel-entry.test.mjs
export const GROUP_LIMIT = 12;
/** The filter field appears above this many panels in all. */
export const FILTER_FROM = 12;

const FALLBACK_ICON = 'fas fa-cube';
const TYPES = panelTypes.filter(entry => !entry.reserved && entry.released !== false);

function formatType(type) {
    return String(type || '').split('-').filter(Boolean).map(w => w[0].toUpperCase() + w.slice(1)).join(' ');
}

/**
 * @param {string} type a panel type ("cell-plot")
 * @returns {{label: string, icon: string}} the type's own label and icon; a cube for a type not known
 */
// export-unused-ok: pure; held by the Node tests
export function panelTypeInfo(type) {
    const known = TYPES.find(entry => entry.type === type);
    return known ? { label: known.label, icon: known.icon } : { label: formatType(type), icon: FALLBACK_ICON };
}

/**
 * The buttons of a row, in order. The first is the row's action (the same as a click on the row).
 * @param {{open: boolean, blocked?: string}} state `blocked` is the reason a new tile is refused (memory)
 * @returns {Array<{id: string, label: string, icon: string, primary?: boolean, iconOnly?: boolean,
 *   danger?: boolean, disabled?: boolean, reason?: string}>}
 */
// export-unused-ok: pure helper held by panel-entry.test.mjs
export function entryActions({ open, blocked = '' }) {
    const refuse = (action) => (blocked ? { ...action, disabled: true, reason: blocked } : action);
    const duplicate = refuse({ id: 'duplicate', label: 'Duplicate', icon: 'fas fa-clone', iconOnly: true });
    const details = { id: 'details', label: 'Details of', icon: 'fas fa-circle-info', iconOnly: true };
    if (open) {
        return [{ id: 'goto', label: 'Go to', icon: 'fas fa-arrow-right', primary: true }, duplicate, details];
    }
    return [
        refuse({ id: 'reopen', label: 'Reopen', icon: 'fas fa-window-restore', primary: true }),
        duplicate,
        details,
        { id: 'delete', label: 'Delete', icon: 'fas fa-trash-alt', iconOnly: true, danger: true },
    ];
}

/**
 * The row's second line.
 * @param {{short?: string, usedBy?: number, otherDataset?: boolean}} summary
 * @returns {string}
 */
// export-unused-ok: pure helper held by panel-entry.test.mjs
export function metaText({ short = '', usedBy = 0, otherDataset = false }) {
    const parts = [short];
    if (usedBy > 0) parts.push(`used by ${usedBy} ${usedBy === 1 ? 'panel' : 'panels'}`);
    if (otherDataset) parts.push('other dataset');
    return parts.filter(Boolean).join(' · ');
}

/**
 * Open panels in the order they stand on the page; closed panels by when they were closed, the latest first,
 * then those registered closed (from a panel set or a link) in the order they came.
 * @param {Array<{id: string, open: boolean, pageIndex?: number, closedSeq?: number}>} entries in registration order
 * @returns {{open: Array, closed: Array}}
 */
export function orderPanels(entries) {
    const stable = (list, rank) => list.map((e, i) => [e, i])
        .sort((a, b) => (rank(a[0]) === rank(b[0]) ? a[1] - b[1] : rank(a[0]) < rank(b[0]) ? -1 : 1))
        .map(pair => pair[0]);
    return {
        open: stable(entries.filter(e => e.open), e => (Number.isFinite(e.pageIndex) ? e.pageIndex : Infinity)),
        closed: stable(entries.filter(e => !e.open), e => (Number.isFinite(e.closedSeq) ? -e.closedSeq : Infinity)),
    };
}

/** The ids a group shows: its first twelve, or all of them once expanded. */
export function visibleIds(ids, expanded) {
    return expanded ? ids.slice() : ids.slice(0, GROUP_LIMIT);
}

/** Whether a panel matches the filter text: its title, its type's label or its short line. */
export function matchesFilter({ title = '', type = '', short = '' }, query) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return true;
    return [title, panelTypeInfo(type).label, short].some(text => String(text).toLowerCase().includes(q));
}

// ---------------------------------------------------------------- elements

function icon(classes) {
    const i = document.createElement('i');
    i.className = classes;
    i.setAttribute('aria-hidden', 'true');
    return i;
}

const BUTTON_CLASS = {
    goto: 'panel-goto-btn',
    reopen: 'panel-closed-btn',
    duplicate: 'panel-duplicate-btn',
    details: 'panel-details-btn',
    delete: 'delete-panel-btn',
};

function actionButton(action, summary) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `pe-btn ${BUTTON_CLASS[action.id] || ''}`
        + (action.primary ? ' pe-btn--primary' : '') + (action.iconOnly ? ' pe-btn--icon' : '')
        + (action.danger ? ' pe-btn--danger' : '');
    button.dataset.id = summary.id;
    if (action.id === 'reopen') button.dataset.type = summary.type;
    button.dataset.action = action.id;
    // the full name is in every accessible name
    button.setAttribute('aria-label', `${action.label} ${summary.title}`);
    button.title = action.id === 'details' ? 'Details' : action.label;
    button.dataset.label = button.title;
    button.append(icon(action.icon));
    if (!action.iconOnly) {
        const label = document.createElement('span');
        label.className = 'pe-btn__label';
        label.textContent = action.label;
        button.append(label);
    }
    if (action.disabled) {
        button.disabled = true;
        button.title = action.reason || action.label;
    }
    return button;
}

/**
 * @param {{id: string, type: string, title: string, short?: string, usedBy?: number, otherDataset?: boolean,
 *   open: boolean, blocked?: string}} summary
 * @param {{onAction: function(string, HTMLElement): void}} handlers called with the action's id
 * @returns {HTMLLIElement}
 */
export function panelEntry(summary, { onAction }) {
    const info = panelTypeInfo(summary.type);
    const actions = entryActions(summary);
    const row = document.createElement('li');
    row.className = 'panel-entry selection-panel-option source-panel-option'
        + (summary.open ? '' : ' panel-entry--closed closed-panel');
    row.dataset.id = summary.id;

    const glyph = document.createElement('div');
    glyph.className = 'panel-entry__icon';
    glyph.setAttribute('role', 'img');
    glyph.setAttribute('aria-label', info.label);
    glyph.title = info.label;
    glyph.append(icon(info.icon));

    const text = document.createElement('div');
    text.className = 'panel-entry__text';
    const title = document.createElement('div');
    title.className = 'panel-entry__title tile-type-label';
    title.textContent = summary.title;
    const meta = document.createElement('div');
    meta.className = 'panel-entry__meta';
    meta.textContent = metaText(summary) || info.label;
    text.append(title, meta);

    const bar = document.createElement('div');
    bar.className = 'panel-entry__actions';
    bar.append(...actions.map(a => actionButton(a, summary)));
    row.append(glyph, text, bar);

    // a click on the row is the first button's action; the buttons act for themselves
    row.addEventListener('click', (event) => {
        if (event.target.closest('button, .memory-note, .delete-panel-question')) return;
        const primary = actions[0];
        if (primary.disabled) return;
        onAction(primary.id, row);
    });
    bar.addEventListener('click', (event) => {
        const button = event.target.closest('button');
        if (!button || button.disabled) return;
        event.stopPropagation();
        onAction(button.dataset.action, row);
    });
    return row;
}

/**
 * The icons of a saved panel set: up to `max`, each named for assistive technology, then "+N".
 * @param {Array<{type?: string, title?: string}>} panels
 * @param {{max?: number}} [options]
 * @returns {DocumentFragment}
 */
export function panelIconStrip(panels, { max = 7 } = {}) {
    const strip = document.createDocumentFragment();
    const name = (p) => `${panelTypeInfo(p.type).label}: ${p.title || p.type || ''}`;
    panels.slice(0, max).forEach((p, index) => {
        const i = document.createElement('i');
        i.className = panelTypeInfo(p.type).icon;
        i.setAttribute('role', 'img');
        i.setAttribute('aria-label', name(p));
        i.title = p.title || p.type || '';
        i.dataset.panelIndex = String(index);
        strip.append(i);
    });
    if (panels.length > max) {
        const rest = panels.slice(max);
        const more = document.createElement('span');
        more.className = 'panel-preview-more';
        more.textContent = `+${rest.length}`;
        more.setAttribute('role', 'img');
        more.setAttribute('aria-label', `${rest.length} more: ${rest.map(name).join(', ')}`);
        more.title = rest.map(p => p.title || p.type || '').join('\n');
        strip.append(more);
    }
    return strip;
}

/** The last line of a saved set's panel list: the promise. */
export const SAVED_NOTE = 'As saved. Read from the saved settings; no data was loaded. On another dataset a source may be missing.';

/** @param {string} n @returns {string} "1 panel" or "9 panels" */
function countText(n) { return `${n} ${n === 1 ? 'panel' : 'panels'}`; }

/**
 * The words of a saved set's panel strip. `label` is the set as it is named in the title: `"House style"`, `the autosave`, or a last session's label.
 * @param {{label: string, count: number, dataset?: string}} set
 * @returns {{aria: string, hint: string, title: string, subtitle: string}}
 */
// export-unused-ok: pure; held by the Node tests
export function setPanelsText({ label, count, dataset = '' }) {
    return {
        aria: `Panels of ${label}: ${countText(count)}. Show what they are.`,
        hint: 'Show the panels of this set',
        title: `Panels of ${label}`,
        subtitle: dataset ? `${countText(count)}, as saved on ${dataset}` : `${countText(count)}, as saved`,
    };
}

let rowSerial = 0;

/**
 * The list of a saved set's panels: one row each (icon, title, second line), a click or Enter opens its details, one open at a time.
 * Every string is text.
 * @param {Array<Object>} summaries from utils/panel-summary.js `savedSummaries`
 * @param {{open?: number}} [options] the row to open and scroll into view
 * @returns {HTMLElement}
 */
export function savedSetPanels(summaries, { open = -1 } = {}) {
    const list = document.createElement('ul');
    list.className = 'pe-saved-list';
    const rows = summaries.map((summary, index) => {
        const info = panelTypeInfo(summary.type);
        const item = document.createElement('li');
        item.className = 'pe-saved-item';
        const id = `pe-saved-${++rowSerial}`;
        const row = document.createElement('button');
        row.type = 'button';
        row.className = 'pe-saved-row';
        row.dataset.panelIndex = String(index);
        row.setAttribute('aria-expanded', 'false');
        row.setAttribute('aria-controls', id);
        const second = metaText(summary) || info.label;
        row.setAttribute('aria-label', `${summary.title}, ${info.label}. ${second}`);
        const glyph = document.createElement('i');
        glyph.className = info.icon;
        glyph.setAttribute('aria-hidden', 'true');
        const text = document.createElement('span');
        text.className = 'pe-saved-row__text';
        const title = document.createElement('span');
        title.className = 'pe-saved-row__title';
        title.textContent = summary.title;
        title.title = summary.title;
        const meta = document.createElement('span');
        meta.className = 'pe-saved-row__meta';
        meta.textContent = second;
        text.append(title, meta);
        const chev = document.createElement('i');
        chev.className = 'fas fa-chevron-down pe-saved-row__chevron';
        chev.setAttribute('aria-hidden', 'true');
        row.append(glyph, text, chev);
        const region = document.createElement('div');
        region.id = id;
        region.className = 'pe-saved-details';
        region.setAttribute('role', 'region');
        region.setAttribute('aria-label', `Details of ${summary.title}`);
        region.hidden = true;
        item.append(row, region);
        list.append(item);
        return { row, region, summary, chev };
    });
    const show = (target, on) => {
        target.row.setAttribute('aria-expanded', String(on));
        target.region.hidden = !on;
        target.chev.className = `fas ${on ? 'fa-chevron-up' : 'fa-chevron-down'} pe-saved-row__chevron`;
        if (on && !target.region.firstChild) target.region.append(panelDetails(target.summary, { saved: true }));
    };
    rows.forEach((target) => {
        target.row.addEventListener('click', () => {
            const was = target.row.getAttribute('aria-expanded') === 'true';
            rows.forEach(other => show(other, false));
            if (!was) show(target, true);
        });
    });
    if (open >= 0 && rows[open]) {
        show(rows[open], true);
        rows[open].row.dataset.openFirst = '1';
    }
    return list;
}

/**
 * The body of a panel's Details pop-over: what the saved settings say. Every value is text; a section with nothing to
 * say is left out; the last line is always there, because it is the promise: no panel was made, nothing was fetched.
 * @param {{type: string, title: string, open: boolean, from?: ?{set: string, otherDataset?: ?string}, inputs: Array,
 *   settings: Array, size: Array, uses?: string[], usedBy?: string[], note?: string}} summary from utils/panel-summary.js
 * @returns {HTMLElement}
 */
export function panelDetails(summary, { saved = false } = {}) {
    const root = document.createElement('div');
    root.className = 'pe-info';
    const section = (heading, rows) => {
        if (!rows.length) return;
        if (heading) {
            const h = document.createElement('h5');
            h.textContent = heading;
            root.append(h);
        }
        const dl = document.createElement('dl');
        for (const row of rows) {
            const dt = document.createElement('dt');
            dt.textContent = row.label;
            const dd = document.createElement('dd');
            dd.textContent = row.value;
            if (row.missing) dd.className = 'pe-info__missing';
            dl.append(dt, dd);
        }
        root.append(dl);
    };
    const state = saved ? (summary.open ? 'Open in the set' : 'Closed in the set') : (summary.open ? 'Open' : 'Closed');
    const top = [{ label: 'Type', value: panelTypeInfo(summary.type).label }, { label: 'State', value: state }];
    if (summary.from && !saved) {
        top.push({ label: 'From', value: `the panel set "${summary.from.set}"` });
        top.push({ label: 'Dataset', value: summary.from.otherDataset ? `saved on ${summary.from.otherDataset}` : 'the dataset open now' });
    }
    section('', top);
    const uses = summary.uses && summary.uses.length ? [{ label: 'Uses', value: summary.uses.join(', ') }] : [];
    section('Inputs', [...summary.inputs, ...uses]);
    section('Settings changed', summary.settings);
    section('Size', summary.size);
    section('Used by', summary.usedBy && summary.usedBy.length ? [{ label: 'Panels', value: summary.usedBy.join(', ') }] : []);
    // a saved set's list ends with the promise once (SAVED_NOTE, under the rows); a row says only what its own summary adds
    const noteText = saved ? summary.note : [summary.note, 'Read from the saved settings. No data was loaded.'].filter(Boolean).join(' ');
    if (noteText) {
        const note = document.createElement('p');
        note.className = 'pe-info__note';
        note.textContent = noteText;
        root.append(note);
    }
    return root;
}
