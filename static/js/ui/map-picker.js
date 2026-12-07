/**
 * The color map menu: a listbox with one strip per map, in place of a native <select> (which cannot paint a gradient
 * in its options). The button shows the current map as drawn, Reverse included; the list shows every map the same way,
 * grouped Sequential, Diverging, Other.
 *
 * The listbox, the hidden <select> holder, the two modes (popover, inline), the keys and the events are the strip
 * picker's (strip-picker.js); this file supplies the maps as items, paints a gradient, and carries the Reverse state.
 * Words are in vocabulary.js (mapPicker, values).
 */
import { createStripPicker, typeAheadIndex } from './strip-picker.js';
import { scaleStops, scaleGradient, scaleDirection, SEQUENTIAL_LOW_END, DIVERGING_SCALES, scaleOptionLabel } from '../utils/color-scales.js';
import { VOCABULARY } from '../utils/vocabulary.js';
import { mapInfo, GUIDE } from '../utils/colour-info.js';
import { Config } from '../config.js';

const { mapPicker: WORDS, values: VALUES } = VOCABULARY;

// export-unused-ok: map-picker.test.mjs imports it from here, as it did before the extraction
export { typeAheadIndex };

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

/** The accessible and tooltip texts of a map, Reverse included. */
// export-unused-ok: the Node test (map-picker.test.mjs) holds it
export function mapTexts(name, reversed) {
    return { name: WORDS.buttonName(name, reversed), title: VALUES.stripLabel(name, reversed) };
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
    let flipped = !!reversed;
    // In the order given (the select keeps it); the list shows Sequential, Diverging, Other
    const groups = groupMaps(maps);
    const items = maps.map((m) => ({
        value: m, name: m, group: (groups.find((g) => g.maps.includes(m)) || {}).label, optionLabel: scaleOptionLabel(m), data: { map: m },
        info: mapInfo(m, { startsWith: Config.DEFAULTS.COLOR_SCALE })
    }));
    const picker = createStripPicker({
        el, items, value, mode, select, id, name, label: WORDS.label, footerLink: { text: VOCABULARY.palette.guide, href: GUIDE.colours }, groupOrder: groups.map((g) => g.label), onPreview, onCommit, onCancel, onResize,
        paint: (span, item) => paintStrip(span, item.value, flipped),
        meta: (item) => scaleDirection(item.value, flipped),
        describe: (item) => {
            const m = item ? item.value : value;
            const t = mapTexts(m, flipped);
            return { text: m, name: t.name, title: t.title, info: mapInfo(m, { reversed: flipped, startsWith: Config.DEFAULTS.COLOR_SCALE }) };
        }
    });
    return {
        root: picker.root, button: picker.button, select: picker.select,
        /** Show another map or direction (the panel's own state changed); the select follows. */
        set({ value: next, reversed: rev } = {}) {
            if (rev !== undefined) flipped = !!rev;
            picker.set({ value: next });
        },
        value: picker.value,
        describedBy: picker.describedBy,
        open: picker.open,
        close: picker.close,
        isOpen: picker.isOpen,
        destroy: picker.destroy
    };
}
