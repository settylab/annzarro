/**
 * The rings of a pie (Cell Count Plot): a grouping's factors as nested levels. Ring 1 is the core; a node of ring k is one
 * combination of the levels of rings 1 to k, its cells the sum of the groups that have it, and ring k+1 splits every node by the
 * next factor, so every ring sums to the same total and a node's arc lies inside its parent's. The groups themselves can be one
 * more ring, outermost. Pure: the groups' counts in, the nodes and the radii out; no figure, no page state.
 */
import { isPath } from './grouping-factors.js';
import { stableStringify } from './url-history.js';
import { PIE_MIN_SHARE, collectedLevels, thinRuns } from './pie-slices.js';

/** Ring widths: each ring is this many times as wide as the ring inside it. */
const RATIO = { min: 0.25, max: 4, def: 1 };
/** The gap before the groups ring and the hole, as the stored percent of the radius. */
const GAP = { min: 0, max: 10, def: 3 };
const HOLE = { min: 10, max: 90, def: 50 };
const TAIL = 1e9;

const MOMENTS = 5;

function summed(leaves, picks) {
    if (!picks.some((i) => leaves[i].moments)) return null;
    const out = new Float64Array(MOMENTS);
    for (const i of picks) if (leaves[i].moments) for (let k = 0; k < MOMENTS; k++) out[k] += leaves[i].moments[k];
    return out;
}

/** The place of a level among its siblings: the factor's order, a level it lacks next, other then no value last. */
function rankFn(view) {
    const at = new Map(view.ordered.map((id, i) => [id, i]));
    return (id) => {
        if (id === '@na') return TAIL + 1;
        if (id === '@other') return TAIL;
        return at.has(id) ? at.get(id) : view.ordered.length;
    };
}

/**
 * The nested nodes of a grouping's groups.
 * @param {Object} spec
 * @param {{id: string, key: string[]|null, n: number, moments?: ArrayLike<number>}[]} spec.leaves - the groups drawn: their level
 *   ids, keys (null for one with none) and cells; a key that is no path (the small group, other, no value) is a whole-depth sector
 * @param {Object[]} spec.views - the grouping's factors (utils/grouping-factors.js `factorViews`)
 * @param {number[]} spec.path - the factors that are rings, in ring order
 * @param {{minShare: number, max: ?number}} [spec.collect] - what a parent collects into other (`collectedLevels`): its children under `minShare`
 *   of the whole pie, and past `max`; a ring whose factor is binned collects none, and draws its runs of thin bins as one node (`merged`)
 * @param {string} [spec.sort] - 'height' sorts the siblings by cells
 * @param {boolean} [spec.reverse]
 * @param {{order: string[]}|null} [spec.groups] - add the groups ring, its siblings in this order of the groups' ids
 * @returns {{total: number, rings: {view: Object|null, nodes: Object[]}[]}} a node is `{kind: 'level'|'group'|'collected'|'whole', id,
 *   key, path, parent, n, moments, leaves, from, to}`, with `levels` (how many it holds) on a collected one and `carried: true`
 *   on the copy of a whole-depth sector in a ring after the one it starts in
 */
export function factorHierarchy({ leaves, views, path, collect = { minShare: PIE_MIN_SHARE, max: null }, sort, reverse, groups = null }) {
    const bySize = sort === 'height' || sort === true;
    const live = leaves.map((l, i) => i).filter((i) => leaves[i].n > 0);
    const pathed = live.filter((i) => isPath(leaves[i].key, views));
    const whole = live.filter((i) => !isPath(leaves[i].key, views));
    const rings = path.map((i) => ({ view: views[i], nodes: [] }));
    if (groups) rings.push({ view: null, nodes: [] });
    const depth = rings.length;
    const total = live.reduce((s, i) => s + leaves[i].n, 0);
    const groupRank = groups ? new Map(groups.order.map((id, i) => [id, i])) : null;

    const count = (picks) => picks.reduce((s, i) => s + leaves[i].n, 0);
    const make = (kind, id, key, nodePath, parent, picks, extra = {}) => ({
        kind, id, key, path: nodePath, parent, n: count(picks), moments: summed(leaves, picks), leaves: picks, from: 0, to: 0, ...extra
    });

    /** The thin bins of a parent that sit next to each other (in the factor's order) become one entry, at the first one's place: the run's ids are `ids`. */
    function mergeThin(entries) {
        const runs = thinRuns(entries.map((e) => e.n), total, collect.minShare);
        const out = [];
        let at = 0;
        for (const [from, to] of runs) {
            out.push(...entries.slice(at, from));
            const run = entries.slice(from, to + 1);
            out.push({ id: run[0].id, ids: run.map((e) => e.id), got: run.flatMap((e) => e.got), n: run.reduce((s, e) => s + e.n, 0), rank: run[0].rank });
            at = to + 1;
        }
        return [...out, ...entries.slice(at)];
    }

    /** Put a node in ring `k` and, for a whole-depth one, its copies in the rings outside it. */
    function place(k, node) {
        rings[k].nodes.push(node);
        let at = rings[k].nodes.length - 1;
        if (node.kind === 'whole' || node.kind === 'collected') {
            for (let j = k + 1; j < depth; j++) {
                rings[j].nodes.push({ ...node, parent: at, carried: true });
                at = rings[j].nodes.length - 1;
            }
        }
    }

    /**
     * The children of a node (or of the turn) in ring `k`: the cap, the sort and the reverse of this ring. `sectors` are the
     * whole-depth sectors of the turn: they come after the others and are not sorted, a reverse moves them with the rest.
     */
    function expand(k, picks, parent, parentPath, sectors = []) {
        if (k >= depth) return;
        const bucket = new Map();
        const inGroups = !!groups && k === depth - 1;
        const rank = inGroups ? (id) => (groupRank.has(id) ? groupRank.get(id) : groupRank.size) : rankFn(rings[k].view);
        for (const i of picks) {
            const id = inGroups ? leaves[i].id : leaves[i].key[path[k]];
            if (!bucket.has(id)) bucket.set(id, []);
            bucket.get(id).push(i);
        }
        let entries = Array.from(bucket, ([id, got]) => ({ id, got, n: count(got), rank: rank(id) }));
        entries.sort((a, b) => a.rank - b.rank);
        const binned = !inGroups && rings[k].view.binned;
        if (binned) entries = mergeThin(entries);
        if (bySize) entries.sort((a, b) => b.n - a.n || a.rank - b.rank);
        const items = [];
        const gone = binned ? new Set() : collectedLevels(entries.map((e) => e.n), { ...collect, total });
        entries.forEach((e, at) => { if (!gone.has(at)) items.push({ kind: inGroups ? 'group' : 'level', e }); });
        if (gone.size) items.push({ kind: 'collected', got: entries.filter((_, at) => gone.has(at)).flatMap((e) => e.got), levels: gone.size });
        for (const i of sectors) items.push({ kind: 'whole', i });
        if (reverse) items.reverse();
        for (const item of items) {
            if (item.kind === 'whole') {
                place(k, make('whole', leaves[item.i].id, JSON.stringify(['whole', leaves[item.i].id]), [leaves[item.i].id], parent, [item.i]));
            } else if (item.kind === 'collected') {
                place(k, make('collected', '@other', JSON.stringify(['collected', ...parentPath]), [...parentPath, '@other'], parent, item.got, { levels: item.levels }));
            } else {
                const nodePath = [...parentPath, item.e.id];
                place(k, make(item.kind, item.e.id, JSON.stringify(nodePath), nodePath, parent, item.e.got, item.e.ids ? { merged: item.e.ids } : {}));
                expand(k + 1, item.e.got, rings[k].nodes.length - 1, nodePath);
            }
        }
    }

    expand(0, pathed, -1, [], whole);

    // from and to: each ring's running share of the turn
    for (const ring of rings) {
        let run = 0;
        for (const node of ring.nodes) {
            node.from = total ? run / total : 0;
            run += node.n;
            node.to = total ? run / total : 0;
        }
    }
    return { total, rings };
}

/**
 * The radii of the rings as fractions of the pie's radius: the hole (when there is one) off the middle, then the gap before the last
 * ring (a groups ring, 0 for none), and the rest shared among the rings in a geometric progression, each `ratio` times as wide as
 * the one inside it (1: equal widths).
 * @param {number} depth - how many rings
 * @param {{hole?: boolean, holeSize?: number, ratio?: number, gap?: number}} [how]
 * @returns {[number, number][]} `[inner, outer]` of each ring, the first the core
 */
export function ringRadii(depth, { hole = false, holeSize = HOLE.def / 100, ratio = RATIO.def, gap = 0 } = {}) {
    if (!(depth > 0)) return [];
    const start = hole ? holeSize : 0;
    const apart = depth > 1 ? gap : 0;
    const room = 1 - start - apart;
    const weights = Array.from({ length: depth }, (_, k) => ratio ** k);
    const whole = weights.reduce((a, b) => a + b, 0);
    const out = [];
    let at = start;
    for (let k = 0; k < depth; k++) {
        const inner = k === depth - 1 && apart ? at + apart : at;
        const outer = k === depth - 1 ? 1 : at + (room * weights[k]) / whole;
        out.push([inner, outer]);
        at = outer;
    }
    return out;
}

const clamped = (v, { min, max, def }) => (typeof v === 'number' && Number.isFinite(v) ? Math.min(max, Math.max(min, v)) : def);

/**
 * The stored fields of the pie's rings, cleaned to their defaults (`rings.by`, `rings.groups`, `rings.factors`, `rings.ratio`,
 * `rings.gap` and `rings.legend`, and the plot's `hole`): the gap and the hole size as fractions of the radius.
 * @param {Object} config - the count plot's config
 * @returns {{on: boolean, groups: boolean, factors: Object[]|null, ratio: number, gap: number, legend: boolean, holeSize: number}}
 */
export function ringsOf(config) {
    const c = config && typeof config === 'object' ? config : {};
    const r = c.rings && typeof c.rings === 'object' && !Array.isArray(c.rings) ? c.rings : {};
    const on = r.by === 'factors';
    return {
        on, groups: on && r.groups === true, factors: on && Array.isArray(r.factors) ? r.factors : null,
        ratio: clamped(r.ratio, RATIO), gap: clamped(r.gap, GAP) / 100, legend: r.legend !== false, holeSize: clamped(c.hole, HOLE) / 100
    };
}

/**
 * The factors that are rings, by index in the grouping, from the stored list of their sources: each is matched to the grouping's
 * factors by its source (a source is matched once). A stored factor the grouping no longer has is left out and counted; with none
 * matched, or none stored, every factor is a ring.
 * @param {Object[]|null} stored
 * @param {Object[]} views
 * @returns {{path: number[], missing: number}}
 */
export function pathOf(stored, views) {
    const every = views.map((_, i) => i);
    if (!Array.isArray(stored) || !stored.length) return { path: every, missing: 0 };
    const used = new Set();
    const path = [];
    let missing = 0;
    for (const source of stored) {
        const want = stableStringify(source);
        const at = views.findIndex((v, i) => !used.has(i) && stableStringify(v.source) === want);
        if (at < 0) missing++;
        else { used.add(at); path.push(at); }
    }
    return { path: path.length ? path : every, missing };
}

/**
 * Whether a plot draws rings: the config asks for them and the grouping on Slices (`axis`, the table's or the reply's) has two factors
 * or more. Without one the pie is the single pie, and its table collects the 12 largest levels.
 * @param {Object} config
 * @param {?{factors?: Object[]}} axis
 */
export function ringsApply(config, axis) {
    return ringsOf(config).on && !!axis && Array.isArray(axis.factors) && axis.factors.length >= 2;
}
