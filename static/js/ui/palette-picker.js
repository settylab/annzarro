/**
 * The palette menu of every plot and card (design-next palette-unify-083, section 10): the strip picker with one strip
 * per palette, every color a block with hard edges, the strip as long as the palette (5 px a color), the count at the
 * right, the colorblind-checked colors underlined. The <select> of ui/palette-select.js stays in the DOM as the value
 * holder, hidden, with its id, classes and options, so the panels' listeners and tests that read it are unchanged;
 * setting its `value` or `disabled` from code shows in the button.
 *
 * What a strip shows comes from `paletteStrip` (utils/palettes.js); this file paints it and builds the items.
 */
import { createStripPicker } from './strip-picker.js';
import { paletteStrip, isDefaultPalette } from '../utils/palettes.js';
import { scaleStops, scaleGradient } from '../utils/color-scales.js';
import { discreteColours, generateDiscreteColors } from '../panels/plot-utilities/colors.js';
import { VOCABULARY } from '../utils/vocabulary.js';

const WORDS = VOCABULARY.palette;

/** The width of one color's block in a list, in px: a strip is as long as its palette. */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export const STRIP_BLOCK_PX = 5;
/** One width for every strip (px), instead of one that follows the number of colors: null = follow the count (the operator's open taste question, design 10.5). */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export const STRIP_FIXED_PX = null;
/** The column the strips sit in, left-aligned. */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export const STRIP_COLUMN_PX = 100;
/** The gap between a default's own colors and the generated ones after them. */
const TAIL_GAP_PX = 2;

/** `linear-gradient` with hard edges: one equal slice per color. */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export function blocksGradient(colours) {
    const n = colours.length;
    if (!n) return '';
    const stops = colours.map((c, i) => `${c} ${(i / n) * 100}%, ${c} ${((i + 1) / n) * 100}%`);
    return `linear-gradient(to right, ${stops.join(', ')})`;
}

/**
 * How wide a strip is in a list, px: its colors at STRIP_BLOCK_PX (and the tail after them), or STRIP_FIXED_PX when set.
 * @param {{count: number, blocks: string[], tail: string[]}} strip
 */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export function stripWidth(strip) {
    if (STRIP_FIXED_PX) return STRIP_FIXED_PX;
    const tail = strip.tail.length ? strip.tail.length * STRIP_BLOCK_PX + TAIL_GAP_PX : 0;
    return Math.min(STRIP_COLUMN_PX, strip.blocks.length * STRIP_BLOCK_PX + tail);
}

/** How many colours a sampled palette is drawn from: the strip is a gradient through them. */
const SAMPLES = 16;

/**
 * The colours of a palette that has no length of its own (a continuous map or Chroma.js palette sampled into discrete colours,
 * Evenly spaced hues), the ones the plot draws it with (`generateDiscreteColors`), so the strip is the palette. Null when the
 * name is not one the app can sample.
 * @param {string} name
 * @returns {string[]|null}
 */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export function sampledColours(name) {
    try {
        const colours = generateDiscreteColors(SAMPLES, name);
        return Array.isArray(colours) && colours.length ? colours : null;
    } catch {
        return null;                       // not a palette the plot can sample (Chroma.js not loaded, an unknown name)
    }
}

/** `linear-gradient` through `colours`, smooth. */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export function smoothGradient(colours) {
    return colours.length ? `linear-gradient(to right, ${colours.join(', ')})` : '';
}

function piece(className) {
    const e = document.createElement('i');
    e.className = className;
    return e;
}

/** Fill a strip element with an item's strip. `where`: 'button' (flexible width) or 'option' (the list's column). */
function paintItem(span, item, where) {
    const s = item.strip;
    span.replaceChildren();
    span.removeAttribute('data-colours');
    span.removeAttribute('data-stops');
    span.style.backgroundImage = '';
    span.classList.toggle('az-strip-col', where === 'option');
    span.classList.toggle('az-strip--blocks', !!s && s.blocks.length > 0);
    if (!s || s.unknown) return;
    if (s.sampled) {
        // the colours the plot draws it with; the map's own stops when it is a map the app has and cannot sample
        const sampled = sampledColours(item.value);
        const stops = sampled ? null : scaleStops(item.value);
        span.style.backgroundImage = sampled ? smoothGradient(sampled) : (stops ? scaleGradient(stops, false) : '');
        if (sampled) span.dataset.stops = sampled.join('|');     // not a comma: a color may be hsl(h, s%, l%)
        return;
    }
    span.dataset.colours = s.blocks.join(',');
    span.dataset.count = String(s.count);
    span.dataset.checked = String(s.checked);
    const total = s.blocks.length;
    const own = piece('az-strip__blocks');
    own.style.backgroundImage = blocksGradient(s.blocks);
    const wrap = piece('az-strip__run');
    wrap.append(own);
    if (s.checked) {
        const under = piece('az-strip__checked');
        under.style.width = `${(s.checked / total) * 100}%`;
        wrap.append(under);
    }
    if (where === 'option') wrap.style.width = `${total * STRIP_BLOCK_PX}px`; else wrap.style.flex = `${total} 1 0`;
    span.append(wrap);
    if (s.tail.length) {
        const tail = piece('az-strip__tail');
        tail.style.backgroundImage = blocksGradient(s.tail);
        tail.dataset.colours = s.tail.join(',');
        if (where === 'option') tail.style.width = `${s.tail.length * STRIP_BLOCK_PX}px`; else tail.style.flex = `${s.tail.length} 1 0`;
        span.append(tail);
    }
    if (s.more && where === 'option') {
        const more = document.createElement('span');
        more.className = 'az-strip__more';
        more.textContent = WORDS.moreText(s.more);
        span.append(more);
    }
}

/** The picker's items from the entries of `paletteOptions`. */
function itemsOf(entries, colours) {
    return entries.map((e) => {
        const strip = paletteStrip(e, { colours, stock: discreteColours });
        return {
            value: e.value, name: e.text, group: e.group || '', title: e.title, strip,
            meta: strip.unknown ? '' : WORDS.countText(strip),
            ariaName: WORDS.optionName(e.text, strip),
            data: { count: String(strip.count), checked: String(strip.checked) }
        };
    });
}

/**
 * Mount the palette picker on a palette <select> (filled by ui/palette-select.js `buildPaletteMenu` or `fillPaletteSelect`,
 * which keep the picker's items true from then on).
 * @param {HTMLSelectElement} select - the value holder; it keeps its element, id, classes, listeners and options
 * @param {Object} [o]
 * @param {'popover'|'inline'} [o.mode]
 * @param {string} [o.name] - data-popover name in popover mode
 * @param {HTMLElement} [o.host] - where the picker goes; by default a new span, returned as `element` beside the select
 * @param {(value: string) => void} [o.onPreview] - inline mode: the highlight moved to this palette
 * @param {() => void} [o.onCancel] - inline mode: the list closed with no choice after previews
 * @param {string} [o.buttonId] - the button's id (default: the select's id and -button)
 * @param {string} [o.label] - the button's accessible prefix (default: the select's aria-label, else "Palette")
 * @returns {{element: HTMLElement, picker: Object}} `element` holds the picker's button and the select: put it where the select was
 */
export function createPaletteMenu(select, { mode = 'inline', name = 'palette-picker', host = null, label = '', buttonId = '', onPreview = null, onCancel = null } = {}) {
    const element = host || document.createElement('span');
    if (!host) element.className = 'az-palette-menu';
    const prefix = label || select.getAttribute('aria-label') || WORDS.label;
    const colours = select._paletteColours || (select._paletteModel && select._paletteModel.of && select._paletteModel.of.colours) || [];
    const items = itemsOf(select._paletteEntries || [], colours);
    const picker = createStripPicker({
        el: element, items, value: select.value, mode, select, name, label: WORDS.label, footer: WORDS.legend,
        id: buttonId || (select.id ? `${select.id}-button` : ''),
        paint: paintItem, onPreview, onCancel,
        describe: (item) => (item ? { text: item.name, name: `${prefix}: ${item.ariaName}`, title: item.title || '' } : { text: '', name: prefix, title: '' })
    });
    picker.root.dataset.palettePicker = select.id || (select.classList[select.classList.length - 1] || '');
    if (!host) element.append(select);
    // Code sets the holder's value and disabled directly (a panel showing its state): the button follows
    const nativeValue = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
    const nativeDisabled = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'disabled');
    let busy = false;
    Object.defineProperty(select, 'value', {
        configurable: true,
        get() { return nativeValue.get.call(this); },
        set(v) {
            nativeValue.set.call(this, v);
            // the default stored as 'default' or '' in a menu whose top entry is Default colors: that entry is the choice
            if (this.selectedIndex < 0 && isDefaultPalette(v) && this.options.length) this.selectedIndex = 0;
            if (busy) return;
            busy = true;
            try { picker.set({ value: nativeValue.get.call(this) }); } finally { busy = false; }
        }
    });
    Object.defineProperty(select, 'disabled', {
        configurable: true,
        get() { return nativeDisabled.get.call(this); },
        set(v) { nativeDisabled.set.call(this, v); picker.button.disabled = !!v; }
    });
    picker.button.disabled = select.disabled;
    select._palettePicker = {
        picker,
        /** The select's options changed (ui/palette-select.js): list them again. `colours`: what Dataset or Grouping colors draw. */
        sync(entries, value, colours) {
            busy = true;
            try { picker.setItems(itemsOf(entries, colours || []), value); } finally { busy = false; }
        }
    };
    return { element, picker };
}
