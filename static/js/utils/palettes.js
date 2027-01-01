/**
 * The categorical palettes: one default for every plot, and the few named ones the menus offer (design-next
 * palette-unify-083). Colours are written in lower case, as the drawing code hands them on (a plot's colours compare equal to
 * these). Pure (its only import is the vocabulary), so Node tests and the drawing modules can use it.
 *
 *  - 'default' (stored as nothing): the 7 Okabe and Ito colours and an indigo (black left out, it vanishes on the dark
 *    theme), then seven more shades of each of those eight hues: 64 colours. Its first 24 are colour-blind-checked.
 *  - 'classic': the default from before 0.8.3, bit for bit (a tab10 variant, light tints, golden-angle hues).
 *  - 'tol-bright', 'tol-vibrant', 'tol-muted': Paul Tol's colour-blind-safe sets.
 *
 * A palette never repeats a colour before 64: after its own colours it continues with generated ones (golden-angle hues
 * at three lightness levels), skipping any candidate closer than CONTINUATION_DELTA_E to one of the palette's own colours.
 * The continuation is prefix-stable: the first n colours are the same whatever the total, so a new category never
 * repaints old ones. 'classic' continues exactly as the pre-0.8.3 default did, without the skip.
 */

import { VOCABULARY } from './vocabulary.js';

// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const DEFAULT_PALETTE_ID = 'default';
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const CLASSIC_PALETTE_ID = 'classic';

/** Closest (OKLab distance times 100) a generated colour may sit to one of its palette's own colours. */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const CONTINUATION_DELTA_E = 8;

/** The bar for "colour-blind-checked": the smallest distance (OKLab times 100) between two colours, under protan and deutan. */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const CHECKED_MIN_DISTANCE = 5;

// color k: hue k mod 8, shade k div 8
const DEFAULT_COLOURS = Object.freeze([
    '#0072b2', '#e69f00', '#009e73', '#cc79a7', '#56b4e9', '#d55e00', '#f0e442', '#393b79',
    '#5389ee', '#f8c495', '#84bb8e', '#781a4e', '#67e6ec', '#945353', '#4f5017', '#6d39a7',
    '#a1c1f5', '#b07c55', '#8efabc', '#ab449b', '#1f5f75', '#a02533', '#c5c663', '#7765d8',
    '#607db6', '#896424', '#4bbf60', '#93356e', '#45a2ba', '#bd5650', '#aa9937', '#918eda',
    '#0e3896', '#cea462', '#63e59f', '#f176bd', '#4bcbdf', '#f59b98', '#8f842d', '#9f72dc',
    '#3061c8', '#6c4b31', '#64a671', '#e5a9d8', '#6ab0c3', '#df7a7c', '#e8d47a', '#5d4889',
    '#70a0f0', '#ddb982', '#2f5a46', '#c65f9f', '#86d4f0', '#752112', '#767742', '#b69edb',
    '#45628c', '#f4b146', '#44825f', '#6a3861', '#339196', '#f2774b', '#d2d94e', '#6153b2',
]);

// tab10 with teal and navy for its cyan, too near its blue, and its grey, too near the grey of points without a value,
// then light tints (the former default, kept as 'classic')
const CLASSIC_COLOURS = Object.freeze(['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#006d5b', '#e377c2', '#bcbd22', '#393b79', '#8c564b',
    '#aec7e8', '#ffbb78', '#98df8a', '#ff9896', '#c5b0d5', '#9edae5', '#f7b6d2', '#dbdb8d', '#6b6ecf', '#ce6dbd']);

/**
 * The registry. `checkedCount`: how many of the first colours meet the colour-blind bar (a unit test enforces it).
 * `safe`: listed under "Colorblind-safe" (every colour checked). `skip`: the generated continuation keeps its distance
 * from the palette's own colours.
 */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const PALETTES = Object.freeze({
    default: { id: 'default', colours: DEFAULT_COLOURS, checkedCount: 24, safe: false, skip: true },
    classic: { id: 'classic', colours: CLASSIC_COLOURS, checkedCount: 0, safe: false, skip: false },
    'tol-bright': { id: 'tol-bright', colours: Object.freeze(['#4477aa', '#ee6677', '#228833', '#ccbb44', '#66ccee', '#aa3377']), checkedCount: 6, safe: true, skip: true },
    'tol-vibrant': { id: 'tol-vibrant', colours: Object.freeze(['#ee7733', '#0077bb', '#33bbee', '#ee3377', '#cc3311', '#009988']), checkedCount: 6, safe: true, skip: true },
    'tol-muted': { id: 'tol-muted', colours: Object.freeze(['#cc6677', '#332288', '#ddcc77', '#117733', '#88ccee', '#882255', '#44aa99', '#999933', '#aa4499']), checkedCount: 9, safe: true, skip: true },
});

// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const DEFAULT_PALETTE = DEFAULT_COLOURS;

/**
 * The stock discrete palettes (panels/plot-utilities/colors.js) whose first colours meet the colour-blind bar, and how many: the menu
 * underlines them as it does the registry's `checkedCount`. A unit test holds it exactly (every palette that passes is here, none that fails).
 */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const STOCK_CHECKED = Object.freeze({ DutchField: 9 });

/** True for an id of a palette registered here ('default' included). */
export function isCategoricalPalette(id) {
    return typeof id === 'string' && Object.prototype.hasOwnProperty.call(PALETTES, id);
}

// ------------------------------------------------------------------------------------------------------- colour maths

function hexToRgb(hex) {
    const n = parseInt(hex.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

const linear = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };

/** OKLab of a linear-light RGB triple. */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export function oklabOfLinear([r, g, b]) {
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}

/** OKLab of a #rrggbb colour. */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const oklab = (hex) => oklabOfLinear(hexToRgb(hex).map(linear));

/** Distance between two OKLab points, times 100. */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const deltaE = (a, b) => 100 * Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** hsl() as #rrggbb: the per-point colour path (utils/gl-colors.js) reads hex and rgb() colours only. */
function hslHex(h, s, l) {
    const S = s / 100, L = l / 100, a = S * Math.min(L, 1 - L);
    const f = (n) => {
        const k = (n + h / 30) % 12;
        const v = L - a * Math.max(-1, Math.min(k - 3, 9 - k, 1));
        return Math.round(v * 255).toString(16).padStart(2, '0');
    };
    return `#${f(0)}${f(8)}${f(4)}`;
}

// ------------------------------------------------------------------------------------------------------ the sequences

const LIGHTNESS = [45, 65, 55];
const generated = new Map();      // id -> { colours, next }: the continuation, grown on demand

/** The k-th (0-based) golden-angle candidate. */
const candidate = (k) => hslHex((k * 137.508) % 360, 70, LIGHTNESS[k % 3]);

function continuation(palette, count) {
    let entry = generated.get(palette.id);
    if (!entry) {
        entry = { colours: [], next: 0, own: palette.skip ? palette.colours.map(oklab) : [] };
        generated.set(palette.id, entry);
    }
    while (entry.colours.length < count) {
        const hex = candidate(entry.next++);
        if (entry.own.length && entry.own.some((lab) => deltaE(lab, oklab(hex)) < CONTINUATION_DELTA_E)) continue;
        entry.colours.push(hex);
    }
    return entry.colours;
}

/**
 * The first `n` colours of a stock discrete palette (Set1, tab10, ...): its own, then the same generated continuation as
 * the registry's palettes, so a palette with fewer colours than levels never repeats one before 64.
 * @param {string} name - the palette's name, the key of the continuation
 * @param {string[]} own - its colours
 * @param {number} n
 * @returns {string[]}
 */
export function extendedColours(name, own, n) {
    const count = Math.max(0, Math.floor(n) || 0);
    if (count <= own.length) return own.slice(0, count);
    return own.concat(continuation({ id: 'named:' + name, colours: own, skip: true }, count - own.length).slice(0, count - own.length));
}

/**
 * The first `n` colours of a palette, continued past its own colours by the generated ones (never repeating).
 * An id this build does not know gives the default's colours.
 * @param {string} id
 * @param {number} n
 * @returns {string[]}
 */
export function paletteColours(id, n) {
    const palette = isCategoricalPalette(id) ? PALETTES[id] : PALETTES.default;
    const count = Math.max(0, Math.floor(n) || 0);
    if (count <= palette.colours.length) return palette.colours.slice(0, count);
    return palette.colours.concat(continuation(palette, count - palette.colours.length).slice(0, count - palette.colours.length));
}

// ------------------------------------------------------------------------------------------------------------- the menus

const PALETTE_WORDS = VOCABULARY.palette;

/**
 * Whether the Chroma.js palettes (`chroma:OrRd`, 72 of them, twins of ColorBrewer names the list has) are listed, in the group
 * "From a color map". The operator decides (design 11.7); off, they are unlisted and a link that stores one still draws it and shows it as the
 * current choice.
 */
// export-unused-ok: the Node test (palette-options.test.mjs) reads the switch
export const LIST_CHROMA_PALETTES = false;

/** The id of the explicit default in a menu (stored as 'default' where the menu stores a value for it). */
// export-unused-ok: the Node test (palettes.test.mjs) holds it
export const EXPLICIT_DEFAULT = 'default';

/**
 * What every palette menu lists, in order (design 4.3 and 5): the first option names what is drawn when nothing is chosen
 * (Dataset colors, Grouping colors, or Default colors); the explicit default, only beside the first two; Colorblind-safe
 * (the Tol sets); More palettes, Classic first, then the stock names. Pure: the menus differ only in the arguments.
 *
 * @param {Object} q
 * @param {'dataset'|'grouping'|'default'} q.first - what the first option stands for
 * @param {string} q.firstValue - its value in the menu ('uns' in a Cell or Gene Plot, '' in the others)
 * @param {boolean} [q.binned] - a binned factor: sequential maps only, the first option Default colors (Viridis)
 * @param {string[]} [q.discrete] - the stock discrete palette names
 * @param {string[]} [q.continuous] - the continuous maps (a Cell or Gene Plot lists them, and a binned factor offers them)
 * @param {string[]} [q.chroma] - the Chroma palettes (a Cell or Gene Plot)
 * @param {boolean} [q.hue] - list "Evenly spaced hues" (a Cell or Gene Plot)
 * @param {string} [q.current] - the palette in use: shown even when no list has it (a link from a newer version)
 * @param {number} [q.start] - a factor's stored start of the default palette (colors.start): the first option says the colour it starts at, its strip starts there, and the explicit Default is listed to take it back
 * @param {{key?: string, title?: string, colours?: string[]}} [q.of] - the column or grouping the first option's title names, and its colors (for its strip)
 * @returns {{value: string, text: string, title?: string, of?: object, binned?: boolean, group: string|null, kind: string}[]} `group` null: listed loose, before the groups.
 *   `of`: the column or grouping a Dataset or Grouping entry names (the flyout says it); `binned`: the first entry of a binned factor's menu; `title`: only the unknown id's reason.
 *   `kind`: 'registry' (a palette of this module; the first option when it is the default), 'dataset', 'grouping', 'stock' (a named discrete
 *   palette), 'sampled' (a map with no length), 'unknown'
 */
export function paletteOptions({ first, firstValue, binned = false, discrete = [], continuous = [], chroma = [], hue = false, current = '', of = {}, start = 0 }) {
    const out = [];
    const known = new Set();
    // `kind` says what the entry's strip shows (see paletteStrip)
    const add = (group, value, text, kind, extra = {}) => { known.add(value); out.push({ value, text, group, kind, ...extra }); };
    if (binned) {
        add(null, firstValue, PALETTE_WORDS.binned, 'sampled', { binned: true });
        for (const name of continuous) if (name !== 'viridis') add(null, name, name, 'sampled');
        return withCurrent(out, known, current, true);
    }
    if (first === 'dataset') add(null, firstValue, PALETTE_WORDS.datasetColours, 'dataset', { of });
    else if (first === 'grouping') add(null, firstValue, PALETTE_WORDS.groupingColours, 'grouping', { of });
    else if (start > 0) add(null, firstValue, `${PALETTE_WORDS.defaultColours}, from color ${start + 1}`, 'registry', { start });
    else add(null, firstValue, PALETTE_WORDS.defaultColours, 'registry');
    if (first !== 'default' || start > 0) add(null, EXPLICIT_DEFAULT, PALETTE_WORDS.defaultColours, 'registry');
    for (const id of Object.keys(PALETTES)) {
        if (PALETTES[id].safe) add(PALETTE_WORDS.safeHeading, id, PALETTE_WORDS.names[id], 'registry');
    }
    add(PALETTE_WORDS.moreHeading, CLASSIC_PALETTE_ID, PALETTE_WORDS.classic, 'registry');
    for (const name of discrete) add(PALETTE_WORDS.moreHeading, name, name, 'stock');
    // the color maps sampled into discrete colors: a last group, folded (a list of 150 gradients is not one to scroll)
    const maps = [...(hue ? ['hue'] : []), ...continuous, ...(LIST_CHROMA_PALETTES ? chroma : [])];
    for (const name of maps) add(PALETTE_WORDS.mapsHeading, name, name === 'hue' ? PALETTE_WORDS.hue : name, 'sampled', { collapsed: true });
    return withCurrent(out, known, current, first === 'default');
}

/**
 * Whether a stored palette means "the default colors": nothing stored, or the id 'default' (what a menu with an explicit
 * Default entry stores, and what a link may hold for a menu without one).
 */
export function isDefaultPalette(id) {
    return !id || id === EXPLICIT_DEFAULT;
}

/**
 * A stored palette that no list has is still shown, as the current choice. The default, however it is stored, is the top
 * entry of a menu whose first option is Default colors (`firstIsDefault`): no entry is added for it.
 */
function withCurrent(out, known, current, firstIsDefault = false) {
    if (firstIsDefault && isDefaultPalette(current)) return out;
    // a stored palette no list has: a Chroma.js palette (unlisted) is drawn by sampling it; any other name is unknown
    if (current && !known.has(current)) {
        const sampled = current.startsWith('chroma:');
        out.push({ value: current, text: current, ...(sampled ? {} : { title: PALETTE_WORDS.notes.unknown(current) }), group: null, kind: sampled ? 'sampled' : 'unknown' });
    }
    return out;
}

/**
 * The line under a palette menu about colors the palette does not have, or null: more than 64 levels (colors repeat),
 * a palette with fewer colors than levels (the rest are generated), or the default past its colorblind-checked colors.
 * @param {string} id - the palette in use ('' or 'default' for the default)
 * @param {number} n - the number of groups or levels
 * @param {'Groups'|'Levels'} things
 * @returns {string|null}
 */
export function paletteNote(id, n, things) {
    const lower = things.toLowerCase();
    if (n > 64) return PALETTE_WORDS.notes.past64(lower);
    const key = isCategoricalPalette(id) ? id : (!id ? 'default' : null);
    const palette = key ? PALETTES[key] : null;
    if (!palette) return null;
    if (key === 'default') return n > palette.checkedCount ? PALETTE_WORDS.notes.checked(things, n) : null;
    const k = palette.colours.length;
    return n > k ? PALETTE_WORDS.notes.generated(PALETTE_WORDS.names[key] || PALETTE_WORDS.classic, k, things, n, palette.safe) : null;
}

// ------------------------------------------------------------------------------------------------------------- the strips

/** A strip shows at most this many blocks; the rest is counted ("+N"). */
// export-unused-ok: the Node test (palette-options.test.mjs) holds it
export const STRIP_MAX_BLOCKS = 20;

/**
 * What a palette's strip shows (design 10.1, 10.2). Pure; the picker paints it.
 *
 * `blocks`: the colors, one block each, hard edges, at most STRIP_MAX_BLOCKS; `more`: how many were left off; `count`: the
 * palette's length; `checked`: how many of the first blocks are colorblind-checked (the underline); `tail`: generated colors
 * after the blocks, drawn at half height (the default only), with `plus` true; `sampled`: a map with no length, painted as a
 * gradient by its own painter, no blocks; `unknown`: no strip at all.
 *
 * @param {{value: string, kind: string}} entry - an entry of `paletteOptions`
 * @param {Object} [ctx]
 * @param {string[]} [ctx.colours] - the colors of a 'dataset' or 'grouping' entry (what the plot draws)
 * @param {(name: string) => string[]|null} [ctx.stock] - the colors of a stock discrete palette by name
 * @param {(name: string) => string[]|null} [ctx.sample] - the colors a sampled palette (a map, a Chroma.js palette, hue) is drawn from: what the plot
 *   draws it with, 17 of them. Given, a sampled entry has `stops`, or is `unknown` when it cannot be sampled (a name that throws); not given, it is
 *   `sampled` with no stops (this module cannot import the sampler: colors.js imports this one)
 * `checked`: how many of the shown blocks are underlined; `checkedCount`: how many of the palette's colors are
 * colorblind-checked in all (what the option's name cites), which can exceed the blocks shown.
 * @returns {{blocks: string[], stops: string[], tail: string[], count: number, more: number, checked: number, checkedCount: number, plus: boolean, sampled: boolean, unknown: boolean}}
 */
// export-unused-ok: the palette picker (P3) consumes it; the Node test (palette-options.test.mjs) holds it now
export function paletteStrip(entry, { colours = [], stock = null, sample = null } = {}) {
    const none = { blocks: [], stops: [], tail: [], count: 0, more: 0, checked: 0, checkedCount: 0, plus: false, sampled: false, unknown: false };
    const of = (list, checked = 0) => {
        const blocks = list.slice(0, STRIP_MAX_BLOCKS);
        return { ...none, blocks, count: list.length, more: Math.max(0, list.length - blocks.length), checked: Math.min(checked, blocks.length), checkedCount: checked };
    };
    if (entry.kind === 'registry') {
        const id = isCategoricalPalette(entry.value) ? entry.value : DEFAULT_PALETTE_ID;       // the first option's value is '' or 'uns'
        const palette = PALETTES[id];
        // a factor's stored start: the default entry previews the colours from there (the 64 of the list)
        const from = id === DEFAULT_PALETTE_ID && entry.start > 0 ? entry.start : 0;
        const strip = from ? of(paletteColours(id, 64).slice(from, from + STRIP_MAX_BLOCKS)) : of(palette.colours, palette.checkedCount);
        return strip;
    }
    if (entry.kind === 'dataset' || entry.kind === 'grouping') return of(colours);
    if (entry.kind === 'stock') {
        const own = stock && stock(entry.value);
        return own ? of(own, STOCK_CHECKED[entry.value] || 0) : { ...none, sampled: true };
    }
    if (entry.kind === 'sampled') {
        if (!sample) return { ...none, sampled: true };
        const stops = sample(entry.value);
        return stops && stops.length ? { ...none, sampled: true, stops } : { ...none, unknown: true };
    }
    return { ...none, unknown: true };
}
