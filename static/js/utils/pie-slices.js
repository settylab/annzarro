/**
 * How many slices a pie shows (design-pie-rings.md 12d): the one function that says which levels go into the grey "other", the one
 * constant that says how many a pie keeps by default, and when a pie never collects at all. Bins of a number are never collected:
 * they are ordered and cover a range, so what you bin is what you see. Pure.
 */

/** Most slices a pie of categories shows before the rest are collected into "other", when the plot stores none. The one place it is written. */
export const DEFAULT_SLICES_MAX = 12;
/** The limits of the stored `slicesMax` (Plot Options, Pie, Most slices). */
export const SLICES_MAX = Object.freeze({ min: 2, max: 200 });
/** The bins a pie's number is cut into when none is stored (equal width): every one is a slice, so few. */
export const PIE_BINS = 10;

/** The plot's Most slices: its stored `slicesMax` within the limits, else the default. */
export function slicesMaxOf(config) {
    const v = config && config.slicesMax;
    return Number.isInteger(v) && v >= SLICES_MAX.min && v <= SLICES_MAX.max ? v : DEFAULT_SLICES_MAX;
}

/**
 * Which levels are collected into other: all but the `max` largest (ties by place), as the pie draws them.
 * @param {ArrayLike<number>} sizes - the cells of each level, in the levels' order
 * @param {number} max
 * @returns {Set<number>} the indices collected; empty when there are `max` levels or fewer
 */
export function collectedLevels(sizes, max) {
    const n = sizes.length;
    if (n <= max) return new Set();
    const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => sizes[b] - sizes[a] || a - b);
    return new Set(order.slice(max));
}

/** Whether a pie's input is cut into bins (never collected): a number by a method that makes bins, not one read by its values. */
export const slicesAreBins = (input, levels) => !!input && !(input.binning && input.binning.method === 'categories') && (levels || []).some((id) => id.startsWith('bin:') || id === '@zero');
