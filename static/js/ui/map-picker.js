/**
 * The color map menu: a listbox with one strip per map, in place of a native <select> (which cannot paint a gradient
 * in its options). The button shows the current map as drawn, Reverse included; the list shows every map the same way,
 * grouped Sequential, Diverging, Other.
 *
 * A hidden <select> stays in the DOM as the value holder: not displayed, out of the tab order, aria-hidden. The picker
 * sets its value and dispatches `change` once per choice, so the panel's own listeners (which hear that select) are
 * unchanged. Pass the panel's existing select as `select`, or let the picker make one.
 *
 * Two modes, because one pop-over is open page-wide and a list opened as a second pop-over would close the Values
 * pop-over under it:
 *  - 'popover': the list is the body of a pop-over anchored on the button (the Cell Plot's and Gene Plot's control
 *    strip, which must not change the panel's flow). Commit on selection only.
 *  - 'inline': the list opens in the page under the button, at most 240 px high with its own scroll, and `onResize`
 *    runs so the host pop-over is placed again. Moving through the list calls `onPreview(name)`; Enter commits
 *    (`onCommit`), Escape (`onCancel`) closes the list and leaves the host pop-over open.
 *
 * Keys: Arrow Up and Down, Home, End move; type-ahead by name; Enter or Space commits; Escape closes without a
 * change; Tab commits nothing and leaves. Words are in vocabulary.js (mapPicker, values).
 */
import { createPopover, nextMenuIndex } from './popover.js';
import { scaleStops, scaleGradient, scaleDirection, SEQUENTIAL_LOW_END, DIVERGING_SCALES, scaleOptionLabel } from '../utils/color-scales.js';
import { VOCABULARY } from '../utils/vocabulary.js';

const { mapPicker: WORDS, values: VALUES } = VOCABULARY;

/** A type-ahead buffer older than this starts again. */
const TYPE_AHEAD_MS = 700;

/**
 * The maps in groups, in the order given inside each: Sequential (those with a known direction), Diverging, Other.
 * An empty group is left out.
 * @param {string[]} maps
 * @returns {Array<{id: 'sequential'|'diverging'|'other', label: string, maps: string[]}>}
 */
// export-unused-ok: the Node test (map-picker.test.mjs) holds it
export function groupMaps(maps) {
    const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
    const groups = [
        { id: 'sequential', label: WORDS.sequential, maps: maps.filter((m) => has(SEQUENTIAL_LOW_END, m)) },
        { id: 'diverging', label: WORDS.diverging, maps: maps.filter((m) => DIVERGING_SCALES.has(m)) },
        { id: 'other', label: WORDS.other, maps: maps.filter((m) => !has(SEQUENTIAL_LOW_END, m) && !DIVERGING_SCALES.has(m)) }
    ];
    return groups.filter((g) => g.maps.length);
}

/**
 * The index type-ahead moves to: the next name after `current` that starts with `typed` (case-insensitive), wrapping;
 * `current` itself when typed is one character repeated or the current name still matches; -1 when none match.
 * @param {string[]} names
 * @param {number} current
 * @param {string} typed
 */
// export-unused-ok: the Node test (map-picker.test.mjs) holds it
export function typeAheadIndex(names, current, typed) {
    const t = typed.toLowerCase();
    if (!t) return -1;
    const starts = (i) => names[i].toLowerCase().startsWith(t);
    if (current >= 0 && starts(current) && t.length > 1) return current;
    const cycle = t.length > 1 && [...t].every((c) => c === t[0]) ? t[0] : t;
    const from = current >= 0 ? current + 1 : 0;
    for (let k = 0; k < names.length; k++) {
        const i = (from + k) % names.length;
        if (names[i].toLowerCase().startsWith(cycle)) return i;
    }
    return -1;
}

/** The accessible and tooltip texts of a map, Reverse included. */
// export-unused-ok: the Node test (map-picker.test.mjs) holds it
export function mapTexts(name, reversed) {
    return { name: WORDS.buttonName(name, reversed), title: VALUES.stripLabel(name, reversed) };
}

function strip(className) {
    const s = document.createElement('span');
    s.className = className;
    s.setAttribute('aria-hidden', 'true');
    return s;
}

function paintStrip(span, name, reversed) {
    const stops = scaleStops(name);
    span.style.backgroundImage = stops ? scaleGradient(stops, reversed) : '';
}

/**
 * @param {Object} o
 * @param {HTMLElement} o.el - the element the picker is built in
 * @param {string[]} o.maps - map names, in the order the select has them
 * @param {string} o.value - the current map
 * @param {boolean} [o.reversed]
 * @param {'popover'|'inline'} [o.mode]
 * @param {HTMLSelectElement} [o.select] - an existing select to hold the value; options are added if it has none
 * @param {string} [o.id] - the button's id
 * @param {string} [o.name] - data-popover name in popover mode
 * @param {(name: string) => void} [o.onPreview] - inline mode: the highlight moved to this map
 * @param {(name: string) => void} [o.onCommit] - a map was chosen (after the select's change event)
 * @param {() => void} [o.onCancel] - the list closed with no choice after previews (inline mode)
 * @param {() => void} [o.onResize] - inline mode: the list opened or closed
 * @returns {{ root: HTMLElement, button: HTMLButtonElement, select: HTMLSelectElement, set: Function,
 *             open: Function, close: Function, isOpen: Function, value: Function, destroy: Function }}
 */
export function createMapPicker({ el, maps, value, reversed = false, mode = 'popover', select = null, id = '', name = 'map-picker',
    onPreview = null, onCommit = null, onCancel = null, onResize = null }) {
    let current = value;
    let flipped = !!reversed;
    let list = null;                 // the listbox element while open
    let previewed = false;
    let typed = '';
    let typedAt = 0;
    let pop = null;

    const root = document.createElement('div');
    root.className = 'az-map-picker';

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'az-map-picker__button form-select form-select-sm';
    if (id) button.id = id;
    button.setAttribute('aria-haspopup', 'listbox');
    button.setAttribute('aria-expanded', 'false');
    const buttonName = document.createElement('span');
    buttonName.className = 'az-map-picker__name';
    const buttonStrip = strip('az-map-picker__strip');
    button.append(buttonName, buttonStrip);

    const holder = select || document.createElement('select');
    holder.classList.add('az-map-picker__value');
    holder.tabIndex = -1;
    holder.setAttribute('aria-hidden', 'true');
    if (!holder.options.length) {
        for (const m of maps) {
            const o = document.createElement('option');
            o.value = m;
            o.textContent = scaleOptionLabel(m);
            holder.appendChild(o);
        }
    }
    holder.value = current;

    root.append(button);
    if (!select) root.append(holder);
    el.appendChild(root);

    function paintButton() {
        const t = mapTexts(current, flipped);
        buttonName.textContent = current;
        button.setAttribute('aria-label', t.name);
        button.title = t.title;
        paintStrip(buttonStrip, current, flipped);
    }

    function optionOf(map) {
        return list && Array.from(list.querySelectorAll('[role=option]')).find((o) => o.dataset.map === map) || null;
    }

    function paintList() {
        if (!list) return;
        for (const o of list.querySelectorAll('[role=option]')) {
            const map = o.dataset.map;
            paintStrip(o.querySelector('.az-map-picker__option-strip'), map, flipped);
            const dir = scaleDirection(map, flipped);
            o.querySelector('.az-map-picker__direction').textContent = dir || '';
            const selected = map === current;
            o.setAttribute('aria-selected', selected ? 'true' : 'false');
            o.tabIndex = selected ? 0 : -1;
        }
    }

    function buildList(parent) {
        typed = '';
        list = document.createElement('div');
        list.className = 'az-map-picker__list';
        list.setAttribute('role', 'listbox');
        list.setAttribute('aria-label', WORDS.label);
        list.setAttribute('data-az-own-escape', '');
        for (const g of groupMaps(maps)) {
            const group = document.createElement('div');
            group.setAttribute('role', 'group');
            group.setAttribute('aria-label', g.label);
            const head = document.createElement('div');
            head.className = 'az-map-picker__group';
            head.setAttribute('aria-hidden', 'true');
            head.textContent = g.label;
            group.append(head);
            for (const m of g.maps) {
                const o = document.createElement('div');
                o.className = 'az-map-picker__option';
                o.setAttribute('role', 'option');
                o.dataset.map = m;
                const label = document.createElement('span');
                label.className = 'az-map-picker__option-name';
                label.textContent = m;
                const direction = document.createElement('span');
                direction.className = 'az-map-picker__direction';
                o.append(strip('az-map-picker__option-strip'), label, direction);
                group.append(o);
            }
            list.append(group);
        }
        list.addEventListener('keydown', onListKey);
        list.addEventListener('click', onListClick);
        parent.append(list);
        paintList();
    }

    function options() {
        return list ? Array.from(list.querySelectorAll('[role=option]')) : [];
    }

    function focusOption(o, { preview = false } = {}) {
        if (!o) return;
        for (const x of options()) x.tabIndex = x === o ? 0 : -1;
        o.focus({ preventScroll: true });
        if (typeof o.scrollIntoView === 'function') o.scrollIntoView({ block: 'nearest' });
        if (preview && mode === 'inline' && onPreview) {
            previewed = true;
            onPreview(o.dataset.map);
        }
    }

    function moveTo(index) {
        const all = options();
        if (index >= 0 && index < all.length) focusOption(all[index], { preview: true });
    }

    function choose(map) {
        const changed = map !== current;
        previewed = false;
        if (changed) {
            current = map;
            holder.value = map;
            paintButton();
            paintList();
            holder.dispatchEvent(new Event('change', { bubbles: true }));
        }
        shut();
        button.focus({ preventScroll: true });
        if (changed && onCommit) onCommit(map);
    }

    function cancel() {
        if (previewed) { previewed = false; if (onCancel) onCancel(); }
        shut();
        button.focus({ preventScroll: true });
    }

    function onListClick(e) {
        const o = e.target.closest && e.target.closest('[role=option]');
        if (o) choose(o.dataset.map);
    }

    function onListKey(e) {
        const all = options();
        const at = all.indexOf(document.activeElement);
        if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
            e.preventDefault();
            e.stopPropagation();
            moveTo(nextMenuIndex(at, all.length, e.key));
        } else if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            e.stopPropagation();
            if (at >= 0) choose(all[at].dataset.map);
        } else if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            if (mode === 'inline') cancel();
            else if (pop) pop.close('escape');
        } else if (e.key === 'Tab') {
            // nothing is committed: the list goes, focus is on the button, and the browser tabs on from there
            e.stopPropagation();
            if (previewed) { previewed = false; if (onCancel) onCancel(); }
            shut();
            button.focus({ preventScroll: true });
        } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
            e.preventDefault();
            e.stopPropagation();
            const now = Date.now();
            typed = now - typedAt > TYPE_AHEAD_MS ? e.key : typed + e.key;
            typedAt = now;
            const i = typeAheadIndex(all.map((o) => o.dataset.map), at, typed);
            if (i >= 0) moveTo(i);
        }
    }

    function openInline() {
        if (list) return;
        buildList(root);
        button.setAttribute('aria-expanded', 'true');
        if (onResize) onResize();
        focusOption(optionOf(current) || options()[0]);
        if (onResize) onResize();
    }

    function shut() {
        if (mode === 'inline') {
            if (!list) return;
            list.remove();
            list = null;
            button.setAttribute('aria-expanded', 'false');
            if (onResize) onResize();
        } else if (pop && pop.isOpen()) {
            pop.close('select');
        }
    }

    if (mode === 'popover') {
        pop = createPopover({
            anchor: button,
            name,
            title: WORDS.label,
            render: (body) => {
                buildList(body);
                return () => { list = null; previewed = false; };
            }
        });
        button.setAttribute('aria-haspopup', 'listbox');
    } else {
        button.addEventListener('click', () => (list ? cancel() : openInline()));
        button.addEventListener('keydown', (e) => {
            if (!list && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); openInline(); }
        });
    }

    paintButton();

    return {
        root, button, select: holder,
        /** Show another map or direction (the panel's own state changed); the select follows. */
        set({ value: next, reversed: rev } = {}) {
            if (next !== undefined && next !== null) { current = next; holder.value = next; }
            if (rev !== undefined) flipped = !!rev;
            paintButton();
            paintList();
        },
        value: () => current,
        open: () => (mode === 'inline' ? openInline() : pop.open()),
        close: () => (mode === 'inline' ? cancel() : pop.close('api')),
        isOpen: () => (mode === 'inline' ? !!list : pop.isOpen()),
        destroy() {
            if (pop) pop.destroy();
            if (list) shut();
            root.remove();
        }
    };
}
