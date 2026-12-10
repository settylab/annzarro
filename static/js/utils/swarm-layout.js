/**
 * The sideways offsets of a swarm: a beeswarm where it fits, density-shaped jitter where it does not (design 0.9.1
 * "Swarm", section 1.3). Pure: no DOM, no Plotly, no random number (the same values, sizes and order give the same
 * offsets), typed arrays in and out, so it can move into a worker later (the `utils/hclust.js` pattern).
 *
 * A swarm is a beeswarm if and only if its point count is at most `BEESWARM_MAX_POINTS` AND it fits its slot;
 * otherwise it is jitter, and the answer says which reason (`count` or `fit`) so the panel can tell the user.
 *
 * Units. A point is a disc of one diameter. `dValue` is that diameter in value units (the axis the values run along),
 * `dSlot` the same diameter in the units of the slot's axis, and `halfWidth` the slot's half width in those units. The
 * distance of two points is `hypot(dv / dValue, ds / dSlot)` diameters; a beeswarm keeps every pair at one or more.
 */

/**
 * Most points one swarm may hold and still be laid out as a beeswarm. Set from `scripts/bench_swarm_layout.mjs`:
 * the largest size at which one swarm lays out in at most 2 ms on the reference machine, rounded down to a round
 * number. Measured 2026-12-09 (scripts/bench_swarm_layout.mjs under run-timed): 8,000 points, the largest size tried, lay out or are
 * turned away in under 2 ms for uniform, normal and zero-heavy values, and a 20,000 point plot of swarms takes 5.4 ms. Timing is never asserted in a test.
 */
// export-unused-ok: the swarm figure (design commit 6) consumes it; the Node test and the timing script already do
export const BEESWARM_MAX_POINTS = 8000;

const EPS = 1e-9;
/** A strip this many diameters high holds points at least `STRIP_SEPARATION` diameters apart sideways. */
const STRIP_HEIGHT = 0.5;
const STRIP_SEPARATION = Math.sqrt(1 - STRIP_HEIGHT * STRIP_HEIGHT);
/** The golden-ratio sequence the box points' jitter uses: fixed, so a link draws the same picture. */
const jitterOf = (i) => ((i * 0.6180339887498949) % 1) - 0.5;

/** Indexes of the finite values, ascending by value (ties by index, so the order is deterministic). */
function sortedFinite(values) {
    const idx = [];
    for (let i = 0; i < values.length; i++) if (Number.isFinite(values[i])) idx.push(i);
    idx.sort((a, b) => values[a] - values[b] || a - b);
    return Uint32Array.from(idx);
}

/**
 * How many points the slot can hold side by side at most, from its width in diameters: centres run over
 * `2 * halfWidth - dSlot` and neighbours in a strip of half a diameter are at least 0.866 diameters apart.
 * @returns {number} 0 when not even one point fits
 */
function rowCapacity(dSlot, halfWidth) {
    const span = 2 * halfWidth - dSlot;
    if (span < -EPS) return 0;
    return Math.floor((span + EPS) / (STRIP_SEPARATION * dSlot)) + 1;
}

/**
 * The O(n) check before any layout: the most points in any strip half a diameter high must not pass what the slot
 * can hold. Many cells at exactly 0 (the normal case in expression data) fail here without a layout run.
 * @param {Float64Array|number[]} sorted - the finite values, ascending
 * @returns {boolean} false: it cannot fit
 */
function passesRowCheck(sorted, dValue, dSlot, halfWidth) {
    const n = sorted.length;
    if (!n) return true;
    const capacity = rowCapacity(dSlot, halfWidth);
    if (capacity < 1) return false;
    if (n <= capacity) return true;
    const strip = STRIP_HEIGHT * dValue;
    let lo = 0;
    for (let hi = 0; hi < n; hi++) {
        while (sorted[hi] - sorted[lo] >= strip) lo++;
        if (hi - lo + 1 > capacity) return false;
    }
    return true;
}

/**
 * The beeswarm of the values (the "swarm" of beeswarm and seaborn): by value ascending, each point takes the offset
 * nearest the centre that keeps one diameter from every placed point within one diameter in value; ties go
 * alternately to each side so the swarm is symmetric. O(n * k), k the points within one diameter in value.
 * @returns {{offsets: Float64Array, fits: boolean}} `fits` false when a point passed the slot's edge
 */
function layBeeswarm(values, order, dValue, dSlot, halfWidth) {
    const n = order.length;
    const offsets = new Float64Array(values.length);
    const placedV = new Float64Array(n);
    const placedO = new Float64Array(n);
    const limit = halfWidth - dSlot / 2 + EPS;
    let lo = 0;
    let flip = 1;
    const candidates = [];
    for (let i = 0; i < n; i++) {
        const v = values[order[i]];
        while (lo < i && v - placedV[lo] >= dValue) lo++;
        candidates.length = 0;
        candidates.push(0);
        for (let j = lo; j < i; j++) {
            const dy = (v - placedV[j]) / dValue;
            const reach = dSlot * Math.sqrt(Math.max(0, 1 - dy * dy));
            candidates.push(placedO[j] - reach, placedO[j] + reach);
        }
        let best = 0;
        let bestAbs = Infinity;
        for (const c of candidates) {
            const a = Math.abs(c);
            if (a > bestAbs + EPS) continue;
            // on a tie the side `flip` points to wins, so the swarm comes out symmetric
            if (a > bestAbs - EPS && Math.sign(c) !== flip) continue;
            let free = true;
            for (let j = lo; j < i; j++) {
                const dx = (c - placedO[j]) / dSlot;
                const dy = (v - placedV[j]) / dValue;
                if (dx * dx + dy * dy < 1 - EPS) { free = false; break; }
            }
            if (free) { best = c; bestAbs = a; }
        }
        flip = best === 0 ? -flip : -Math.sign(best);
        placedV[i] = v;
        placedO[i] = best;
        offsets[order[i]] = best;
        // one point past the slot's edge settles it: stop here, the swarm is jitter (a crowded swarm costs no more than it takes to find that out)
        if (Math.abs(best) > limit) return { offsets, fits: false };
    }
    return { offsets, fits: true };
}

/**
 * Density-shaped jitter: the offset of point `i` is the fixed golden-ratio sequence, scaled by the density at its
 * value (peak 1) and the slot's half width, so the swarm reads as a point violin. O(n), no overlap test.
 * @param {ArrayLike<number>} values
 * @param {number} halfWidth
 * @param {{x: ArrayLike<number>, y: ArrayLike<number>}|null} [density] - the curve of `densityOf` (x ascending); null: uniform
 * @returns {Float64Array}
 */
// export-unused-ok: the swarm figure (design commit 6) consumes it; the Node test and the timing script already do
export function jitterOffsets(values, halfWidth, density = null) {
    const n = values.length;
    const out = new Float64Array(n);
    let peak = 0;
    if (density) for (let k = 0; k < density.y.length; k++) peak = Math.max(peak, density.y[k]);
    const shaped = density && peak > 0 && density.x.length > 1;
    let k = 0;
    for (let i = 0; i < n; i++) {
        let share = 1;
        if (shaped) {
            const x = density.x;
            const v = values[i];
            if (!Number.isFinite(v)) { out[i] = 0; continue; }
            if (v <= x[0]) share = density.y[0] / peak;
            else if (v >= x[x.length - 1]) share = density.y[x.length - 1] / peak;
            else {
                while (k > 0 && x[k] > v) k--;
                while (k < x.length - 2 && x[k + 1] < v) k++;
                const t = (v - x[k]) / (x[k + 1] - x[k] || 1);
                share = (density.y[k] + t * (density.y[k + 1] - density.y[k])) / peak;
            }
        }
        out[i] = 2 * jitterOf(i) * share * halfWidth;
    }
    return out;
}

/**
 * The offsets of one swarm.
 * @param {ArrayLike<number>} values - in the order received
 * @param {{dValue: number, dSlot: number, halfWidth: number, layout?: 'auto'|'jitter',
 *   density?: {x: ArrayLike<number>, y: ArrayLike<number>}|null, maxPoints?: number}} options
 * @returns {{beeswarm: boolean, reason: 'count'|'fit'|null, offsets: Float64Array}} `reason` is why a swarm that
 *   was asked to be a beeswarm is jitter; null for a beeswarm, and for jitter that was asked for (`layout: 'jitter'`)
 */
// export-unused-ok: the swarm figure (design commit 6) consumes it; the Node test and the timing script already do
export function swarmOffsets(values, options) {
    const { dValue, dSlot, halfWidth, layout = 'auto', density = null, maxPoints = BEESWARM_MAX_POINTS } = options;
    const jitter = (reason) => ({ beeswarm: false, reason, offsets: jitterOffsets(values, halfWidth, density) });
    if (layout === 'jitter') return jitter(null);
    if (values.length > maxPoints) return jitter('count');
    if (!(dValue > 0) || !(dSlot > 0)) return jitter('fit');
    const order = sortedFinite(values);
    const sorted = new Float64Array(order.length);
    for (let i = 0; i < order.length; i++) sorted[i] = values[order[i]];
    if (!passesRowCheck(sorted, dValue, dSlot, halfWidth)) return jitter('fit');
    const laid = layBeeswarm(values, order, dValue, dSlot, halfWidth);
    return laid.fits ? { beeswarm: true, reason: null, offsets: laid.offsets } : jitter('fit');
}
