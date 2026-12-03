/**
 * The colour of each set of a count plot's Venn and UpSet: the one place that decides, read by the set list's swatches
 * (panels/cell-count/sets.js), the SetPlot (utils/set-plot-model.js) and the figure (panels/cell-count/draw-sets.js).
 *
 * Pure and with no import beyond the palettes, so the drawing module stays free of the app's state: draw-sets.js is
 * drawn in a page with no server (tests/browser/test_draw_sets_export.py), and importing set-plot-model.js there brought
 * in the server configuration's loader.
 */
import { paletteColours } from './palettes.js';
import { isColourString } from './uns-palette.js';

/** How many sets are written in capitals (#0072B2), as they always were; the later ones in lower case, as the palette gives them. */
const CAPITAL_SETS = 8;

/**
 * The default colour of the set at `index`: the default palette's (utils/palettes.js, decision Q5): Okabe and Ito first, the
 * same seven colours in the same order as before 0.8.3, then navy and the rest of the palette (the eighth set was black).
 */
export function defaultSetColour(index) {
    const colour = paletteColours('default', index + 1)[index];
    return index < CAPITAL_SETS ? colour.toUpperCase() : colour;
}

/**
 * The colour of each set: the one the user picked (`set.color`, stored only then), else the default of its position.
 * @param {{color?: string}[]} sets
 * @returns {string[]}
 */
export function setColours(sets) {
    return sets.map((set, i) => (set && typeof set.color === 'string' && isColourString(set.color) ? set.color.trim() : defaultSetColour(i)));
}
