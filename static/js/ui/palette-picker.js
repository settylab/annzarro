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
import { discreteColours, generateDiscreteColors } from '../panels/plot-utilities/colors.js';
import { scaleStops } from '../utils/color-scales.js';
import { VOCABULARY } from '../utils/vocabulary.js';
import { paletteInfo, paletteGroupInfo, GUIDE } from '../utils/colour-info.js';

const WORDS = VOCABULARY.palette;

/** `linear-gradient` with hard edges: one equal slice per color. */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export function blocksGradient(colours) {
    const n = colours.length;
    if (!n) return '';
    const stops = colours.map((c, i) => `${c} ${(i / n) * 100}%, ${c} ${((i + 1) / n) * 100}%`);
    return `linear-gradient(to right, ${stops.join(', ')})`;
}

/** How many colours a sampled palette's strip is drawn through. */
const SAMPLES = 17;

/**
 * The colours of a palette that has no length of its own (a continuous map or Chroma.js palette sampled into discrete colours, Evenly
 * spaced hues): the ones the plot draws it with (`generateDiscreteColors`), so the strip is the palette. Null when the name cannot be
 * sampled (an unknown name, Chroma.js not loaded) and has no stops of its own either (`scaleStops`): the row then has no strip, never an empty
 * box.
 * @param {string} name
 * @returns {string[]|null}
 */
// export-unused-ok: the Node test (palette-picker.test.mjs) holds it
export function sampledColours(name) {
    try {
        const colours = generateDiscreteColors(SAMPLES, name);
        if (Array.isArray(colours) && colours.length) return colours;
    } catch {
        // not a palette the plot can sample: a map the app draws by its own stops still has its strip
    }
    const stops = scaleStops(name);
    return stops && stops.length ? stops.map(([, colour]) => colour) : null;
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

/**
 * Fill a strip element with an item's strip. Only colors and counts are set here, as custom properties (`--az-strip-n`, `--az-strip-tail`,
 * `--az-strip-checked`) that static/css/strip-picker.css turns into lengths: the wrapper sets no width, height or border (a static
 * test holds it to that), so both pickers' strips have one geometry. `where`: 'button' or 'option'.
 */
function paintItem(span, item) {
    const s = item.strip;
    span.replaceChildren();
    span.removeAttribute('data-colours');
    span.removeAttribute('data-stops');
    span.style.backgroundImage = '';
    for (const name of ['--az-strip-n', '--az-strip-tail', '--az-strip-checked']) span.style.removeProperty(name);
    if (!s || s.unknown) return;
    if (s.sampled) {
        span.style.backgroundImage = smoothGradient(s.stops);
        span.dataset.stops = s.stops.join('|');          // not a comma: a color may be hsl(h, s%, l%)
        return;
    }
    span.dataset.colours = s.blocks.join(',');
    span.dataset.count = String(s.count);
    span.dataset.checked = String(s.checked);
    const total = s.blocks.length;
    span.style.setProperty('--az-strip-n', String(total));
    const own = piece('az-strip__blocks');
    own.style.backgroundImage = blocksGradient(s.blocks);
    const wrap = piece('az-strip__run');
    wrap.append(own);
    if (s.checked) {
        span.style.setProperty('--az-strip-checked', String(s.checked));
        wrap.append(piece('az-strip__checked'));
    }
    span.append(wrap);
    if (s.tail.length) {
        span.style.setProperty('--az-strip-tail', String(s.tail.length));
        const tail = piece('az-strip__tail');
        tail.style.backgroundImage = blocksGradient(s.tail);
        tail.dataset.colours = s.tail.join(',');
        span.append(tail);
    }
    if (s.more) {
        const more = document.createElement('span');
        more.className = 'az-strip__more';
        more.textContent = WORDS.moreText(s.more);
        span.append(more);
    }
}

/** The picker's items from the entries of `paletteOptions`; `binned`: the menu of a binned factor (what a sampled map does there). */
function itemsOf(entries, colours, binned = false) {
    return entries.map((e) => {
        const strip = paletteStrip(e, { colours, stock: discreteColours, sample: sampledColours });
        return {
            value: e.value, name: e.text, group: e.group || '', strip, collapsed: !!e.collapsed,
            info: paletteInfo(e, { count: strip.count, binned, of: e.of || {} }),
            meta: strip.unknown ? '' : WORDS.countText(strip),
            ariaName: WORDS.optionName(e.text, strip),
            marked: strip.checked > 0,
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
 * @param {(value: string) => void} [o.onCommit] - a palette was chosen: called after the select's change event and once the list has shut
 * @param {() => void} [o.onCancel] - inline mode: the list closed with no choice after previews
 * @param {string} [o.buttonId] - the button's id (default: the select's id and -button)
 * @param {string} [o.label] - the button's accessible prefix (default: the select's aria-label, else "Palette")
 * @returns {{element: HTMLElement, picker: Object}} `element` holds the picker's button and the select: put it where the select was
 */
export function createPaletteMenu(select, { mode = 'inline', name = 'palette-picker', host = null, label = '', buttonId = '', onPreview = null, onCommit = null, onCancel = null } = {}) {
    const element = host || document.createElement('span');
    if (!host) element.className = 'az-palette-menu';
    const prefix = label || select.getAttribute('aria-label') || WORDS.label;
    const colours = select._paletteColours || (select._paletteModel && select._paletteModel.of && select._paletteModel.of.colours) || [];
    const binned = () => !!(select._paletteModel && select._paletteModel.binned);
    const items = itemsOf(select._paletteEntries || [], colours, binned());
    const picker = createStripPicker({
        el: element, items, value: select.value, mode, select, name, label: WORDS.label, footer: WORDS.legend, footerLink: { text: WORDS.guide, href: GUIDE.colours },
        groupInfo: { [WORDS.mapsHeading]: paletteGroupInfo(WORDS.mapsHeading) },
        id: buttonId || (select.id ? `${select.id}-button` : ''),
        paint: paintItem, onPreview, onCommit, onCancel,
        describe: (item) => (item ? { text: item.name, name: `${prefix}: ${item.ariaName}`, title: '', info: item.info } : { text: '', name: prefix, title: '', info: null })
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
            try { picker.setItems(itemsOf(entries, colours || [], binned()), value); } finally { busy = false; }
        }
    };
    return { element, picker };
}
