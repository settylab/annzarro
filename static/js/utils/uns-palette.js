/**
 * The colours a dataset stores for a categorical column (`uns["<key>_colors"]`).
 *
 * Scanpy takes them only when there are at least as many as categories, and
 * generates a palette otherwise. Repeating a short list instead gives
 * different categories one colour, silently. This module is pure so that
 * every path (regular, update, large plot) applies the same rule.
 */

import { VOCABULARY } from './vocabulary.js';

const COLOUR = /^(#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})|(rgb|hsl)a?\([^)]*\)|[a-z]+)$/i;

/** True for a string Plotly can draw as a colour: hex, rgb()/hsl(), or a CSS name. */
export function isColourString(s) {
    return typeof s === 'string' && COLOUR.test(s.trim());
}

/**
 * The stored colours to draw `nCategories` categories with, or null when
 * they do not fit: not an array, fewer colours than categories, or an
 * invalid entry among the ones that would be used. Extra colours are fine.
 * @param {*} colours - the value of uns.<key>_colors
 * @param {number} nCategories
 * @returns {string[]|null}
 */
export function usableUnsPalette(colours, nCategories) {
    if (!Array.isArray(colours) || colours.length < nCategories || !(nCategories > 0)) return null;
    const used = colours.slice(0, nCategories);
    return used.every(isColourString) ? colours.slice() : null;
}

/**
 * Why the stored colours were not used, as `'few'` (fewer than categories), `'invalid'` (an entry that would be used is
 * not a colour), or null: nothing is stored, or they fit.
 * @param {*} colours
 * @param {number} nCategories
 * @returns {'few'|'invalid'|null}
 */
export function unsPaletteWhy(colours, nCategories) {
    if (!Array.isArray(colours) || !colours.length) return null;
    if (usableUnsPalette(colours, nCategories)) return null;
    return colours.length < nCategories ? 'few' : 'invalid';
}

/**
 * The line that says the stored colours were not used, or null when there are none stored or they fit.
 * @param {*} colours
 * @param {number} nCategories
 * @returns {string|null}
 */
export function unsPaletteNote(colours, nCategories) {
    const why = unsPaletteWhy(colours, nCategories);
    if (!why) return null;
    return why === 'few' ? VOCABULARY.palette.stored.few(colours.length, nCategories) : VOCABULARY.palette.stored.invalid;
}

/** The status tag for that line, or null. */
export function unsPaletteTag(colours, nCategories) {
    const text = unsPaletteNote(colours, nCategories);
    return text ? { text: VOCABULARY.palette.stored.tag, title: text, severity: 'info', pop: { text } } : null;
}

export const UNS_PALETTE_TAG = 'uns-palette';
