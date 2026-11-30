/**
 * The groups a Cell-Gene Plot draws when some are turned off (group-off-rev3-082.md 3): the reply's groups narrowed once,
 * before the model, so the matrix, the order, every statistic across groups and the strips are those of a grouping that
 * never had the others. The reply, the request and the hash keep every group. Pure, so Node tests cover it.
 */
import { offIndexes } from './group-shown-codes.js';

/** Fields per group in a feature's moments (cell-gene-model.js MOMENT_STRIDE). */
const STRIDE = 5;

/** moments -> [{map, out}]: the last narrowing of each array. */
const NARROWED = new WeakMap();

/**
 * @param {Object|null} ord - `orderOf`'s result, null for an obs column
 * @param {Array} groups - the reply's groups
 * @returns {{count: number, index: Int32Array, at: Int32Array, base: Int32Array}|null} null when no group is off.
 *   `index[d]` is the reply index of drawn group `d` (ascending, so the collected group stays last), `at[g]` is `d` or -1
 *   for an off group, `base` is the display order of the grouping in drawn positions.
 */
export function drawnGroups(ord, groups) {
    if (!ord || !Array.isArray(groups)) return null;
    const off = new Set(offIndexes(ord));
    if (!off.size) return null;
    const at = new Int32Array(groups.length).fill(-1);
    const kept = [];
    for (let g = 0; g < groups.length; g++) if (!off.has(g)) { at[g] = kept.length; kept.push(g); }
    const base = Int32Array.from((ord.groups || []).filter((g) => at[g] >= 0).map((g) => at[g]));
    return { count: kept.length, index: Int32Array.from(kept), at, base };
}

/** The on groups' moments, a Float64Array(D * 5); `moments` itself with no map. Cached per array and map. */
export function narrowMoments(moments, map) {
    if (!map || !moments) return moments;
    const was = NARROWED.get(moments);
    if (was && was.map === map) return was.out;
    const out = new Float64Array(map.count * STRIDE);
    for (let d = 0; d < map.count; d++) {
        const from = map.index[d] * STRIDE;
        for (let k = 0; k < STRIDE; k++) out[d * STRIDE + k] = moments[from + k];
    }
    NARROWED.set(moments, { map, out });
    return out;
}

/** Any per-group array gathered through the map; `list` itself with no map. */
export function narrowGroups(list, map) {
    if (!map || !list) return list;
    return Array.from(map.index, (g) => list[g]);
}

/** The reply's index of drawn group `d`. */
// export-unused-ok: a handler that needs the reply's group (its key) converts with it; no click handler does today (they read the drawn label)
export function replyIndexOf(map, d) {
    return map ? map.index[d] : d;
}
