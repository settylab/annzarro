/**
 * The item chooser of a row on a layer (Cell Plot and Gene Plot axes, every Count Plot row, a set's condition): the native item
 * select stays the holder of the value (every listener, `__touched`, the aggregation button read it), and a search field joined
 * to it finds any gene (or cell, in a Gene Plot) of the dataset, beside the sets, with the header's server-side name search
 * (utils/name-picker.js). Installed by `populateLayerItems` (panels/plot-utilities/panel-ui-update.js), so every consumer has it.
 *
 * The select lists, in its Genes (Cells) section: the focused item, the item the row keeps, this row's last five picks (session
 * memory, never stored), and then the sets. Each entry carries `data-kind` so a handler knows what was chosen:
 *   focus  "Focused gene X"  follows the focus; picking it unlocks
 *   kept   "Locked gene Y"   the gene the row keeps
 *   recent                   one of the last picks; picking it locks
 *   picked                   a gene found by the search; picking it locks
 * Nothing new is stored: a pick writes `column` and `locked`, the two keys a row has always had.
 */
import { mountNamePicker } from '../utils/name-picker.js';
import { ITEM_CHOOSER_WORDS as W } from '../utils/vocabulary-item-chooser.js';
import { pushRecent, lockOfKind, localHits, mergeHits, markNamed, lockUsable } from './item-chooser-model.js';

export { chooserEntries, heldItem, lockUsable } from './item-chooser-model.js';

const _made = new WeakMap();        // select -> its search field and the listeners to take away with it
const _repopulate = new WeakMap();  // select -> how to list it again (the row's lock changed)
const _recents = new WeakMap();     // the row's memory (settings.history, else the select) -> its last picks

/** Enable or disable the lock button of a row by what it holds (see `lockUsable`), saying why when it cannot be used. */
export function showLockUsable(button, settings, focus, entity) {
    if (!button) return;
    const usable = lockUsable(settings, focus);
    button.disabled = !usable;
    button.title = !usable ? W.namedLock(entity) : settings.locked ? 'Unlock (follow focused element)' : 'Lock (keep current selection)';
}

const lockButtonOf = (select) => { const row = select.closest('.axis-selector'); return row && row.querySelector('.axis-lock-btn'); };

/** The first entry of a layer row's item list after the focus moved: a chooser's focused entry follows the focus by itself. */
export function relabelLayerItem(select, text) {
    if (!_made.has(select)) select.options[0].text = text;
}

/** Say how a row lists its select again. */
export function onRepopulate(select, fn) {
    _repopulate.set(select, fn);
}

/** List the select again, as the row would now; false when the select has no way to (it is not a chooser's). */
export function repopulate(select) {
    const again = _repopulate.get(select);
    if (again) again();
    return !!again;
}

const holderOf = (select) => (select.__row && select.__row.settings && select.__row.settings.history) || select;

/** This row's last picks, newest first. */
export function recentsOf(select) {
    return _recents.get(holderOf(select)) || [];
}

/** The kind of the entry the select shows: 'focus' | 'kept' | 'recent' | 'picked' | '' (a set, a note). */
function chosenKind(select) {
    const o = select.selectedOptions && select.selectedOptions[0];
    return (o && o.dataset.kind) || '';
}

/** Whether the choice locks the row (true), follows the focus (false), or is no item (undefined). */
export function lockForPick(select) {
    return lockOfKind(chosenKind(select));
}

/** The select's entries that are sets: every option outside the Genes (Cells) section, in the shape `localHits` reads. */
function setEntries(select) {
    const out = [];
    for (const o of select.options) {
        if (o.dataset.kind || o.value === '' || o.value.charCodeAt(0) === 1) continue;
        out.push({ value: o.value, text: o.textContent, alt: o.dataset.alt || '', disabled: o.disabled });
    }
    return out;
}

/** Put a gene found by the search in the select's first section and choose it. */
function takeFound(select, name) {
    // an entry the row already lists as kept or recent is that entry; the focused one is not: a search pick locks
    let option = [...select.options].find((o) => ['kept', 'recent', 'picked'].includes(o.dataset.kind) && o.value === name);
    if (!option) {
        option = new Option(name, name);
        option.dataset.kind = 'picked';
        const group = select.querySelector('optgroup');
        if (group) group.append(option); else select.append(option);
        select.__sections = null;     // the select no longer holds what was built: the next fill builds it again
    }
    option.selected = true;
}

/** A plot's axis row narrower than this has no room for the field (a grouping's row has 12 px to spare at 350): it is a magnifier button there. */
const NARROW_ROW = 400;

/** Whether the row is too narrow for the field: it shows as a button then, placed over the end of the select (the width the field would use). */
function compact(wrap, select, row) {
    if (!row) return;
    const narrow = row.clientWidth < NARROW_ROW;
    wrap.classList.toggle('item-chooser--compact', narrow);
    if (!narrow) { wrap.classList.remove('item-chooser--open'); return; }
    const w = wrap.getBoundingClientRect();
    const s = select.getBoundingClientRect();
    wrap.style.setProperty('--chooser-x', `${Math.round(s.right - w.left - 48)}px`);
    wrap.style.setProperty('--chooser-w', `${Math.round(s.width)}px`);
}

/** A panel's controls clip an absolute list (the panel is a box of its own): the list is placed against the window instead. */
function placeList(wrap, input) {
    const menu = wrap.querySelector('.name-picker-menu');
    // the set editor's pop-over holds its list in the flow (cell-count.css)
    if (!menu || menu.hidden || wrap.closest('.ccnt-set__pop')) return;
    const r = input.getBoundingClientRect();
    Object.assign(menu.style, { position: 'fixed', top: `${r.bottom + 2}px`, left: `${r.left}px`, width: `max(${Math.round(r.width)}px, 320px)` });
    menu.querySelector('.name-picker-list').style.maxHeight = `${Math.min(420, Math.max(120, window.innerHeight - r.bottom - 60))}px`;
}

/**
 * What a layer row's item select does with or without a search field: a choice writes the row's lock, a pick by name is
 * remembered, and the focused entry follows the focus. Returns how to take the listeners away.
 */
function joinFocus(select, entity) {
    // the lock follows the entry chosen, and a pick of an item is remembered, before any other listener of the change reads the row
    const onChange = () => {
        const kind = chosenKind(select);
        const lock = lockOfKind(kind);
        const row = select.__row;
        if (lock !== undefined && row && row.use.follow !== false) row.settings.locked = lock;
        if (kind === 'recent' || kind === 'picked' || kind === 'kept') _recents.set(holderOf(select), pushRecent(recentsOf(select), select.value));
        // a pick by name is just that item: its lock button is off until Focused is chosen again
        if (kind === 'recent' || kind === 'picked') markNamed(holderOf(select), select.value); else if (kind === 'focus') markNamed(holderOf(select), '');
    };
    select.addEventListener('change', onChange, true);
    // the focused entry follows the focus in every row, locked or not (the row's own plot skips a locked axis)
    const event = entity === 'cells' ? 'focusedCellChanged' : 'focusedGeneChanged';
    const onFocus = (e) => {
        if (!document.contains(select)) { removeChooser(select); return; }
        const name = e.detail && (entity === 'cells' ? e.detail.cell : e.detail.gene);
        const first = select.options[0];
        if (typeof name !== 'string' || !name || !first || first.dataset.kind !== 'focus') return;
        first.text = _made.get(select).focusLabel(name);
        first.value = name;
        if (select.__row) showLockUsable(lockButtonOf(select), select.__row.settings, name, entity);
    };
    document.addEventListener(event, onFocus);
    return () => {
        select.removeEventListener('change', onChange, true);
        document.removeEventListener(event, onFocus);
    };
}

/**
 * Join a search field to a layer row's item select; safe to call again after the select is refilled.
 * @param {HTMLSelectElement} select
 * @param {Object} o
 * @param {'genes'|'cells'} o.entity - what the field searches
 * @param {(name: string) => string} o.focusLabel - the text of the focused entry for a focus
 * @param {Function} o.search - (query, {regex, signal}) -> {matches, truncated}, the dataset's names (panels/plot-utilities/item-search.js)
 * @param {Function} o.indexState - whether the server is building the name index
 * @param {(name: string, match: Object) => void} o.rememberCell - told of a cell the search found
 * @param {boolean} [o.withSearch=true] - false: no field and no magnifier (the Cell Plot and the Gene Plot, where the focused item is
 *   the way to pick); the entries, the lock a choice writes and the focused entry that follows the focus all stay
 */
export function installChooser(select, { entity, focusLabel, search, indexState, rememberCell, withSearch = true }) {
    let made = _made.get(select);
    if (made && (made.entity !== entity || made.withSearch !== withSearch)) { removeChooser(select); made = null; }
    if (made) { made.focusLabel = focusLabel; return; }
    const stop = joinFocus(select, entity);
    if (!withSearch) {
        _made.set(select, { entity, withSearch, wrap: null, picker: null, focusLabel, stop });
        return;
    }
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'form-control form-control-sm item-chooser__input';
    input.autocomplete = 'off';
    input.placeholder = entity === 'cells' ? W.placeholderCells : W.placeholderGenes;
    input.setAttribute('aria-label', input.placeholder);
    input.dataset.axis = select.dataset.axis || '';
    input.dataset.field = 'item-search';
    const wrap = document.createElement('span');
    wrap.className = 'item-chooser';
    wrap.append(input);
    select.before(wrap);
    const picker = mountNamePicker({
        input, noun: entity === 'cells' ? 'cell' : 'gene', indexState,
        // no request before the first keystroke: an empty field lists the sets only
        search: async (query, o) => {
            const local = localHits(setEntries(select), query);
            return String(query).trim() ? mergeHits(local, await search(query, o)) : { matches: local, truncated: false };
        },
        onPick: (name, item) => {
            picker.setValue('');
            wrap.classList.remove('item-chooser--open');
            if (item && item.tag) select.value = item.value;
            else { rememberCell(name, item); takeFound(select, name); }
            select.__touched = 'gene';
            select.dispatchEvent(new Event('change', { bubbles: true }));
        }
    });
    for (const type of ['focus', 'click', 'input', 'keydown']) input.addEventListener(type, () => requestAnimationFrame(() => placeList(wrap, input)));
    // the Count Plot's rows and the set editor wrap, so they always have the room; a plot's rows do not
    const row = select.closest('.axis-selector');
    const size = typeof ResizeObserver !== 'undefined' && row && !row.closest('.ccnt-row, .ccnt-set__pop') ? new ResizeObserver(() => compact(wrap, select, row)) : null;
    if (size) size.observe(row);
    // in a narrow row the field is a magnifier button over the end of the select; it opens the field over the select
    const open = document.createElement('button');
    open.type = 'button';
    open.className = 'item-chooser__open';
    open.title = input.placeholder;
    open.setAttribute('aria-label', input.placeholder);
    open.innerHTML = '<i class="fas fa-search" aria-hidden="true"></i>';
    wrap.append(open);
    const close = () => wrap.classList.remove('item-chooser--open');
    open.addEventListener('click', () => { compact(wrap, select, row); wrap.classList.add('item-chooser--open'); input.focus(); });
    input.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== input) close(); }, 250));
    _made.set(select, { entity, withSearch, wrap, picker, focusLabel, stop: () => { stop(); if (size) size.disconnect(); } });
}

/** Take the search field away (the row left the layer source). */
export function removeChooser(select) {
    const made = _made.get(select);
    if (!made) return;
    if (made.picker) made.picker.close();
    made.stop();
    if (made.wrap) made.wrap.remove();
    _made.delete(select);
}
