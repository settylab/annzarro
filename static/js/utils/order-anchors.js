/**
 * Group order by neighbour anchors (group-order-anchors-082.md 1.2, 4): the pure part. A moved or frozen group is stored as an
 * anchor, `{key, after: key|null}` (right after that group, or first) or `{key, last: true}`; every other group follows the rule.
 * `resolveAnchors` lays the anchors over the rule's order `B`; `anchorsOfOrder` is the other way, the fewest anchors that give a
 * wanted order. Both work on group keys (lists of level ids) and compare them by `keyText`.
 *
 * Pure, so Node tests cover it.
 */
import { keyText } from './order-schema.js';

/** A binary min-heap of records, by their `i` (the place of an anchor in the stored list). */
class Heap {
    constructor() { this.a = []; }
    get size() { return this.a.length; }
    push(rec) {
        const a = this.a;
        a.push(rec);
        let k = a.length - 1;
        while (k > 0) {
            const p = (k - 1) >> 1;
            if (a[p].i <= a[k].i) break;
            [a[p], a[k]] = [a[k], a[p]];
            k = p;
        }
    }
    pop() {
        const a = this.a;
        const top = a[0];
        const last = a.pop();
        if (a.length) {
            a[0] = last;
            let k = 0;
            for (;;) {
                const l = 2 * k + 1;
                const r = l + 1;
                let m = k;
                if (l < a.length && a[l].i < a[m].i) m = l;
                if (r < a.length && a[r].i < a[m].i) m = r;
                if (m === k) break;
                [a[m], a[k]] = [a[k], a[m]];
                k = m;
            }
        }
        return top;
    }
}

/** The target an anchor places its group by: `{first}`, `{last}`, `{after: keyText}` (a row of the base), or null for dormant. */
function effectiveTarget(rec, all, at) {
    const { a } = rec;
    if (a.last) return { last: true };
    if (a.after === null || a.after === undefined) return { first: true };
    let t = keyText(a.after);
    const visited = new Set([rec.t]);
    for (;;) {
        if (t === rec.t) return null;
        if (at.has(t)) return { after: t };
        const other = all.get(t);
        if (!other || visited.has(t)) return null;
        visited.add(t);
        if (other.a.last) return { last: true };
        if (other.a.after === null || other.a.after === undefined) return { first: true };
        t = keyText(other.a.after);
    }
}

/**
 * Lay `anchors` over `base` (1.2). The groups with an applying anchor are taken out of `base` and put back one by one,
 * immediately after their target (at the front, at the end); the rest keep the order of `base`.
 *
 * - An anchor whose key is no row of `base` is ignored (`absent`).
 * - A target that is no row of `base` is replaced by that target's own anchor, and so on (a visited set); when the chain
 *   ends at a group with no anchor, or closes on itself, the anchor is dormant: its group stays at its natural place.
 * - Pending anchors are placed in stored order among those whose target is placed; two groups with one neighbour end with
 *   the later one nearer to it. A cycle (a damaged link) makes its first anchor in stored order dormant.
 *
 * @param {string[][]} base - the rule's order, every row but the collected small group
 * @param {{key: string[], after?: ?string[], last?: true}[]} anchors - in stored order
 * @returns {{sequence: string[][], applying: Set<string>, dormant: Set<string>, absent: Set<string>, cyclic: number, target: Map<string, Object>}}
 *   `target`: the effective target of each applying anchor, by key text: `{first}`, `{last}` or `{after: keyText}`
 */
export function resolveAnchors(base, anchors) {
    const n = base.length;
    const texts = base.map(keyText);
    const at = new Map(texts.map((t, i) => [t, i]));
    const all = new Map();
    anchors.forEach((a, i) => all.set(keyText(a.key), { a, i, t: keyText(a.key) }));
    const absent = new Set();
    const dormant = new Set();
    const eff = new Map();
    for (const rec of all.values()) {
        if (!at.has(rec.t)) { absent.add(rec.t); continue; }
        const target = effectiveTarget(rec, all, at);
        if (target) eff.set(rec.t, { ...rec, target }); else dormant.add(rec.t);
    }
    const HEAD = n;
    const TAIL = n + 1;
    const next = new Int32Array(n + 2).fill(-1);
    const prev = new Int32Array(n + 2).fill(-1);
    next[HEAD] = TAIL;
    prev[TAIL] = HEAD;
    const insertAfter = (node, k) => {
        const nx = next[node];
        next[node] = k; prev[k] = node; next[k] = nx; prev[nx] = k;
    };
    let tail = HEAD;
    for (let k = 0; k < n; k++) if (!eff.has(texts[k])) { insertAfter(tail, k); tail = k; }
    const placed = new Set(texts.filter((t) => !eff.has(t)));
    const ready = new Heap();
    const waiting = new Map();
    const release = (t) => {
        const waits = waiting.get(t);
        if (waits) { waiting.delete(t); for (const w of waits) ready.push(w); }
    };
    for (const rec of eff.values()) {
        const t = rec.target;
        if (t.first || t.last || placed.has(t.after)) ready.push(rec);
        else if (waiting.has(t.after)) waiting.get(t.after).push(rec);
        else waiting.set(t.after, [rec]);
    }
    let left = eff.size;
    let cyclic = 0;
    while (left > 0) {
        if (ready.size) {
            const rec = ready.pop();
            if (placed.has(rec.t)) continue;       // a group made dormant by a cycle was queued under its target too: it is placed once
            const k = at.get(rec.t);
            const t = rec.target;
            if (t.first) insertAfter(HEAD, k);
            else if (t.last) insertAfter(prev[TAIL], k);
            else insertAfter(at.get(t.after), k);
            placed.add(rec.t);
            left--;
            release(rec.t);
            continue;
        }
        // a cycle: the first pending anchor in stored order goes to its natural place, before the first unanchored group of a higher rank
        let pick = null;
        for (const rec of eff.values()) if (!placed.has(rec.t) && (!pick || rec.i < pick.i)) pick = rec;
        cyclic++;
        dormant.add(pick.t);
        const mine = at.get(pick.t);
        let node = next[HEAD];
        while (node !== TAIL && !(node > mine && !(eff.has(texts[node]) && !dormant.has(texts[node])))) node = next[node];
        insertAfter(prev[node], mine);
        placed.add(pick.t);
        left--;
        release(pick.t);
    }
    const sequence = [];
    for (let node = next[HEAD]; node !== TAIL; node = next[node]) sequence.push(base[node]);
    const applying = new Set([...eff.keys()].filter((t) => !dormant.has(t)));
    return { sequence, applying, dormant, absent, cyclic, target: new Map([...eff].map(([t, rec]) => [t, rec.target])) };
}

/**
 * The fewest anchors that give `target` over `base` (4). The groups that stay unanchored are the longest run of `target` that
 * is increasing in the rank of `base`; ties prefer the run that leaves the most `anchored` groups moved, then the run whose
 * first group is earliest in `target`. Each moved group is `after` its predecessor in `target` (`after: null` for the first).
 * @param {string[][]} base
 * @param {string[][]} target - the same groups, in the wanted order
 * @param {{forced?: string[][], anchored?: string[][]}} [opts] - `forced` groups are moved whatever; `anchored` are the ones that have an anchor now
 * @returns {{key: string[], after: ?string[]}[]} in `target` order
 */
export function anchorsOfOrder(base, target, { forced = [], anchored = [] } = {}) {
    const rank = new Map(base.map((k, i) => [keyText(k), i]));
    const forcedSet = new Set(forced.map(keyText));
    const anchoredSet = new Set(anchored.map(keyText));
    const n = target.length;
    const r = target.map((k) => rank.get(keyText(k)));
    const free = [];
    for (let i = 0; i < n; i++) if (r[i] !== undefined && !forcedSet.has(keyText(target[i]))) free.push(i);
    const best = new Map();
    let top = null;
    const better = (a, b) => !b || a.len > b.len || (a.len === b.len && (a.anch < b.anch || (a.anch === b.anch && a.first < b.first)));
    for (const i of free) {
        const own = anchoredSet.has(keyText(target[i])) ? 1 : 0;
        let cur = { len: 1, anch: own, first: i, prev: -1, i };
        for (const j of free) {
            if (j >= i) break;
            if (r[j] >= r[i]) continue;
            const p = best.get(j);
            const cand = { len: p.len + 1, anch: p.anch + own, first: p.first, prev: j, i };
            if (better(cand, cur)) cur = cand;
        }
        best.set(i, cur);
        if (better(cur, top)) top = cur;
    }
    const keep = new Set();
    for (let cur = top; cur; cur = cur.prev >= 0 ? best.get(cur.prev) : null) keep.add(cur.i);
    const out = [];
    for (let i = 0; i < n; i++) if (!keep.has(i)) out.push({ key: target[i], after: i === 0 ? null : target[i - 1] });
    return out;
}

/**
 * The one rewrite every writer of anchors runs last (the operator's rule for first and last): over the list that is wanted, every
 * anchor that applies is written as the place it has in it. The group at the top is `after: null` (first), the group at the end is
 * `last` when it was last (or is in `last`: the mover to the bottom, the custom group that takes the end over), and every other group
 * is `after` the group right above it. So at most one group is first and one last (a group moved past them takes the status and the
 * old holder is `after` its neighbour), and no two anchors name the same `after` group. The list does not change: an anchor in this
 * form puts its group exactly where `list` has it. Anchors that do not apply, or name a group the list lacks, stay as they are.
 * @param {{key: string[], after?: ?string[], last?: true, pin?: true}[]} anchors - in stored order
 * @param {string[][]} list - the groups in the wanted order, the collected small group left out
 * @param {{applies?: (text: string) => boolean, last?: ?Set<string>}} [opts] - `applies`: whether an anchor (by key text) is rewritten;
 *   `last`: key texts that take `last` when they are at the end, besides the ones that are `last` already
 * @returns {{key: string[], after?: ?string[], last?: true, pin?: true}[]}
 */
export function settleAnchors(anchors, list, { applies = () => true, last = null } = {}) {
    const at = new Map(list.map((k, i) => [keyText(k), i]));
    const n = list.length;
    return anchors.map((a) => {
        const t = keyText(a.key);
        if (!at.has(t) || !applies(t)) return a;
        const i = at.get(t);
        const out = { key: a.key };
        if (i === 0) out.after = null;
        else if (i === n - 1 && (a.last === true || (last && last.has(t)))) out.last = true;
        else out.after = list[i - 1];
        if (a.pin === true) out.pin = true;
        return out;
    });
}
