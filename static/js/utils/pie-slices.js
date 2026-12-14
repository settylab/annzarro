/**
 * How many slices a pie shows (design-pie-rings.md 12d, 12d-A): the one function that says which levels are drawn together in
 * "other", the constants that say when, and the thin runs of bins that are drawn as one slice in place. A slice is collected
 * when it is thinner than a share of the pie (Smallest slice, 0.5% unless changed), and, when Most slices is set, the smallest
 * beyond that count too; bins are never collected by count, and their thin neighbours merge where they are. Pure.
 */

/** A slice under this share of the pie is drawn together with the other thin ones, when the plot stores none (Plot Options, Pie, Smallest slice). */
export const PIE_MIN_SHARE = 0.005;
/** The limits of the stored `sliceMin` (a percent of the pie) and `slicesMax` (a count; absent: no cap). */
export const SLICE_MIN = Object.freeze({ min: 0, max: 5 });
export const SLICES_MAX = Object.freeze({ min: 2, max: 200 });
/** The bins a pie's number is cut into when none is stored (equal width). */
export const PIE_BINS = 10;

/** The plot's Smallest slice as a share of the pie (0 collects nothing): its stored percent within the limits, else the default. */
export function sliceMinOf(config) {
    const v = config && config.sliceMin;
    return typeof v === 'number' && Number.isFinite(v) && v >= SLICE_MIN.min && v <= SLICE_MIN.max ? v / 100 : PIE_MIN_SHARE;
}

/** The plot's Most slices: its stored count within the limits, else null (no cap). */
// export-unused-ok: read by the Node tests; the figure and the lists read it through pieCollect
export function slicesMaxOf(config) {
    const v = config && config.slicesMax;
    return Number.isInteger(v) && v >= SLICES_MAX.min && v <= SLICES_MAX.max ? v : null;
}

/** What decides what a pie collects, from its config: `{minShare, max}`. */
export const pieCollect = (config) => ({ minShare: sliceMinOf(config), max: slicesMaxOf(config) });

/**
 * Which levels are collected into other: every level thinner than `minShare` of the pie, then, with a `max`, the smallest beyond it;
 * and none at all when that would collect one level, since a lone thin slice renamed "other" says less than the slice.
 * @param {ArrayLike<number>} sizes - the cells of each level, in the levels' order
 * @param {{minShare?: number, max?: ?number, total?: number}} [how] - `total`: the pie's whole (default: the sum of `sizes`; a ring's parent takes the whole pie's)
 * @returns {Set<number>} the indices collected
 */
export function collectedLevels(sizes, { minShare = PIE_MIN_SHARE, max = null, total } = {}) {
    const n = sizes.length;
    const whole = total === undefined ? Array.from(sizes).reduce((a, b) => a + b, 0) : total;
    const gone = new Set();
    for (let i = 0; i < n; i++) if (whole > 0 && sizes[i] > 0 && sizes[i] / whole < minShare) gone.add(i);       // a level with no cell is no slice
    if (max !== null && n - gone.size > max) {
        const left = Array.from({ length: n }, (_, i) => i).filter((i) => !gone.has(i)).sort((a, b) => sizes[b] - sizes[a] || a - b);
        for (const i of left.slice(max)) gone.add(i);
    }
    return gone.size === 1 ? new Set() : gone;
}

/**
 * The runs of two or more adjacent bins that are each thinner than `minShare` of the pie: drawn as one slice where they are.
 * A thin bin with no thin neighbour stays a slice of its own; a null size is no bin (the zero bin, a reserved level) and ends a run.
 * @param {Array<?number>} sizes - the cells of each level in value order, null for a level that is not a bin
 * @returns {[number, number][]} `[from, to]` index pairs, inclusive
 */
export function thinRuns(sizes, total, minShare) {
    const runs = [];
    let start = -1;
    const close = (end) => { if (start >= 0 && end - start >= 1) runs.push([start, end]); start = -1; };
    for (let i = 0; i < sizes.length; i++) {
        const thin = sizes[i] !== null && total > 0 && sizes[i] / total < minShare;
        if (thin) { if (start < 0) start = i; } else close(i - 1);
    }
    close(sizes.length - 1);
    return runs;
}

/**
 * Pie: the thin levels (`collectedLevels`: under the smallest share, and past Most slices) of a one-input table share one new level,
 * `@other`, last. Rewrites `map` (reply level -> table level, -1 for none) and `kept` (the table's level ids) in place.
 * @param {{counts: ArrayLike<number>}} grid
 * @param {Int32Array} map
 * @param {string[]} kept
 * @param {{minShare: number, max: ?number}} how
 */
export function collectSmallest(grid, map, kept, how) {
    const size = new Float64Array(kept.length);
    for (let i = 0; i < map.length; i++) if (map[i] >= 0) size[map[i]] += grid.counts[i];
    const gone = collectedLevels(size, how);
    if (!gone.size) return;
    const keep = new Set(Array.from(size.keys()).filter((i) => !gone.has(i)));
    const renumber = new Int32Array(kept.length).fill(-1);
    const levels = [];
    kept.forEach((id, i) => { if (keep.has(i)) { renumber[i] = levels.length; levels.push(id); } });
    const other = levels.length;
    levels.push('@other');
    for (let i = 0; i < map.length; i++) if (map[i] >= 0) map[i] = renumber[map[i]] >= 0 ? renumber[map[i]] : other;
    kept.length = 0;
    kept.push(...levels);
}

/** Whether a pie's input is cut into bins (never collected by count): a number by a method that makes bins, not one read by its values. */
export const slicesAreBins = (input, levels) => !!input && !(input.binning && input.binning.method === 'categories') && (levels || []).some((id) => id.startsWith('bin:') || id === '@zero');

/** The share of the pie as the interface says it: 0.005 reads "0.5". */
export const percentText = (share) => String(Number((share * 100).toFixed(2)));

/**
 * What a pie does with the levels a reply lists, from the reply alone: the lists beside the plot and the notes read this, and so
 * cannot say what the figure does not do (the figure reads `collectedLevels` and `thinRuns` too). Bins: the runs of thin bins drawn
 * together. Anything else: the levels collected into other.
 * @param {string[]} levels - the reply's level ids
 * @param {ArrayLike<number>} counts - the cells of each
 * @param {{minShare: number, max: ?number}} collect
 * @param {boolean} bins - the levels are bins of a number (`slicesAreBins`)
 * @returns {{total: number, runs: [number, number][], other: Set<number>}} indexes into `levels`; `@na` is no slice
 */
export function pieMarks(levels, counts, collect, bins) {
    const own = levels.map((id, i) => i).filter((i) => levels[i] !== '@na');
    const total = own.reduce((s, i) => s + (Number(counts[i]) || 0), 0);
    if (bins) {
        const sizes = levels.map((id, i) => (id.startsWith('bin:') ? Number(counts[i]) || 0 : null));
        return { total, runs: thinRuns(sizes, total, collect.minShare), other: new Set() };
    }
    const real = own.filter((i) => !levels[i].startsWith('@'));
    const gone = collectedLevels(real.map((i) => Number(counts[i]) || 0), { ...collect, total });
    return { total, runs: [], other: new Set([...gone].map((k) => real[k])) };
}
