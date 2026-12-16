/**
 * The colours of the categories of a Cell or Gene Plot's colour column, decided in one place for the regular, the update
 * and the large-plot paths (design-next palette-unify-083 section 3.3): the dataset's stored colours when the palette is
 * 'uns' and they fit, else the palette the plot names, else the default palette. A color never depends on how many
 * categories are drawn: `n` is the column's full category count.
 *
 * Pure, so Node tests cover it.
 */
import { generateDiscreteColors, groupColours } from '../panels/plot-utilities/colors.js';
import { GROUP_COLOURS } from './categories.js';
import { usableUnsPalette, unsPaletteWhy } from './uns-palette.js';

const named = (palette) => (palette && palette !== 'uns' && palette !== 'default' ? palette : undefined);

/**
 * @param {Object} q
 * @param {string} [q.palette] - the plot's palette: 'uns' (the dataset's, else the default), 'default', a palette name
 * @param {number} q.n - the number of categories (the column's, whichever are drawn)
 * @param {*} [q.stored] - the stored colours (`uns.<key>_colors`), when the palette is 'uns'
 * @param {boolean} [q.many] - drawn in colour groups (more than GROUP_COLOURS categories, or ranked codes): `n` colours are 64
 * @param {{entries: {colour: string}[]}} [q.entries] - the column's colour entries (utils/colour-entries.js colourEntries) when `many`: the colours
 *   are theirs, one per entry, and the stored colours stay on offer (`available`)
 * @returns {{colours: string[], source: 'stored'|'palette'|'default', why: 'few'|'invalid'|'many'|'unknown'|null, available: string[]|null}}
 *   `why`: the reason stored colours were not used, or that the palette named is not known. `available`: the stored colours
 *   that fit this column, whichever palette is chosen (the menu offers Dataset colors while there are some)
 */
export function categoricalColours({ palette, n, stored, many, entries }) {
    if (many && entries) {
        const available = usableUnsPalette(stored, n);
        return { colours: entries.entries.map((e) => e.colour), source: palette === 'uns' && available ? 'stored' : named(palette) ? 'palette' : 'default', why: null, available };
    }
    const available = many ? null : usableUnsPalette(stored, n);
    return { ...resolveColours({ palette, n, stored, many }), available };
}

function resolveColours({ palette, n, stored, many }) {
    if (many) {
        // uns colours, one per category, would be a trace each again
        try {
            return { colours: groupColours(GROUP_COLOURS, named(palette)), source: named(palette) ? 'palette' : 'default', why: palette === 'uns' ? 'many' : null };
        } catch {
            return { colours: groupColours(GROUP_COLOURS), source: 'default', why: 'unknown' };
        }
    }
    let why = null;
    if (palette === 'uns') {
        const usable = usableUnsPalette(stored, n);
        if (usable) return { colours: usable, source: 'stored', why: null };
        why = unsPaletteWhy(stored, n);
    } else if (named(palette)) {
        try {
            return { colours: generateDiscreteColors(n, palette), source: 'palette', why: null };
        } catch {
            why = 'unknown';
        }
    }
    return { colours: generateDiscreteColors(n, 'default'), source: 'default', why };
}

/**
 * The distinct values of a colour column in sorted order (numbers by value, else by text), the order the server lists a
 * column's values in. A plot with no stored category list uses it, so a category's colour does not depend on which cells
 * are drawn or on which comes first among them.
 * @param {*[]} values
 * @returns {*[]} without null, undefined and NaN
 */
export function sortedDistinct(values) {
    const seen = new Set();
    for (const v of values) if (v !== null && v !== undefined && !(typeof v === 'number' && Number.isNaN(v))) seen.add(v);
    const out = Array.from(seen);
    return out.every((v) => typeof v === 'number')
        ? out.sort((a, b) => a - b)
        : out.sort((a, b) => { const x = String(a), y = String(b); return x < y ? -1 : x > y ? 1 : 0; });
}
