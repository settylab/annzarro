/**
 * Choose levels on a plot whose Groups row is a grouping or an obs column (the Cell-Gene Plot, design-091-cgene-levels): which groups THIS plot
 * leaves out, on top of the groups its grouping turns off. Pure, so Node tests cover it.
 *
 * A plot remembers every manual choice (Amendment 3c): `cellAxis.unticked`, `cellAxis.ticked` and `fixed`. The mode only decides the levels
 * in neither set: ticked by default, unticked in a fixed list, so a group the grouping gains later follows the mode. The Count Plot's rules
 * (cell-count/levels.js `countLevelRows`, `countTick`, `untickEmpty`) work on a KEPT list; `keptOf` and `diffOf` convert, so a plot gets those
 * rules unchanged. Remembered ids the grouping does not have now (a group that is off, merged away or gone) stay through every change, so Undo
 * in the grouping, or turning the group back on, brings the choice back.
 *
 * A group's id is the level id of a single-factor group (`c:T cell`, `@na`, `@small`) and the key's canonical text for a group of several factors,
 * the same text for a grouping made from a column as for the column itself.
 */
import { keyText, isSmallKey } from './order-schema.js';
import { RESERVED, parseLevelId } from './level-id.js';
import { offIndexes } from './group-shown-codes.js';

/** The id of a group from its key (an array of level ids). */
export const groupId = (key) => (Array.isArray(key) && key.length === 1 && typeof key[0] === 'string' ? key[0] : keyText(key));

const isCategory = (id) => { const l = parseLevelId(id); return !!l && l.kind === 'category'; };

/**
 * A stored list as the plot reads it: a list of non-empty strings, duplicates dropped; an empty list is none.
 * @returns {{list: (string[]|undefined), problem: boolean}} `list` undefined when there is nothing to keep; `problem` when the value was not a list of ids
 */
function cleanIds(raw) {
    if (raw === undefined) return { list: undefined, problem: false };
    if (!Array.isArray(raw) || !raw.every((id) => typeof id === 'string' && id !== '')) return { list: undefined, problem: true };
    const list = [...new Set(raw)];
    return { list: list.length ? list : undefined, problem: false };
}

/**
 * The remembered choice of a cell axis (Amendment 3c): `unticked` and `ticked` (each level in at most one; the latest manual action wins) and
 * `fixed` (a level in neither is unticked instead of ticked). Each is written only when it says something. An older link's `levels` alone reads as
 * `ticked` + `fixed` and stays as it is until the choice changes (then it is replaced by the three keys).
 * @returns {{unticked: string[], ticked: string[], fixed: boolean}}
 */
export function levelState(axis) {
    const a = axis || {};
    const list = (v) => (Array.isArray(v) ? v.filter((id) => typeof id === 'string' && id !== '') : []);
    const legacy = a.ticked === undefined && a.levels !== undefined;
    const unticked = [...new Set(list(a.unticked))];
    const off = new Set(unticked);
    const ticked = [...new Set(list(legacy ? a.levels : a.ticked))].filter((id) => !off.has(id));
    return { unticked, ticked, fixed: a.fixed === true || legacy };
}

/** A cell axis as the normaliser keeps it: the three keys cleaned (an id in both sets stays unticked), a legacy `levels` kept as it is, with its problem lines. */
export function axisWithLevels(axis, problems) {
    const out = { ...axis };
    for (const key of ['unticked', 'ticked', 'levels']) {
        const { list, problem } = cleanIds(axis[key]);
        if (problem) problems.push(`cellAxis.${key}: not a list of level ids, left out`);
        if (list) out[key] = list; else delete out[key];
    }
    if (out.ticked) delete out.levels;
    if (out.unticked && out.ticked) { const off = new Set(out.unticked); out.ticked = out.ticked.filter((id) => !off.has(id)); if (!out.ticked.length) delete out.ticked; }
    if (out.fixed !== true) delete out.fixed;
    return out;
}

/** The axis's keys of the choice: what carries over to another axis over the same ids. */
export function levelFields(axis) {
    const out = {};
    for (const key of ['unticked', 'ticked', 'levels', 'fixed']) if (axis && axis[key] !== undefined) out[key] = axis[key];
    return out;
}

/** `axis` with its choice replaced by `state` (empty sets and a false `fixed` are not written; a legacy `levels` is gone). */
export function withLevelState(axis, state) {
    const out = { ...axis };
    for (const key of ['unticked', 'ticked', 'levels', 'fixed']) delete out[key];
    if (state.unticked && state.unticked.length) out.unticked = state.unticked;
    if (state.ticked && state.ticked.length) out.ticked = state.ticked;
    if (state.fixed) out.fixed = true;
    return out;
}

/**
 * The limit of an item (Amendment 3d): `count` levels in its source against the `cap` in force for it (`limit('groups')` for a factor and the Groups
 * row, the input's own cap in a Count Plot, whichever is lower). Over it, only `ticked` applies and the data never writes a set. Without a count the
 * source is taken as under the limit (the server's `too_many_levels` refusal, which carries both numbers, then tells the page).
 * @param {?number} count
 * @param {?number} cap
 * @returns {{over: boolean, count: ?number, cap: ?number}}
 */
export function limitOf(count, cap) {
    const over = Number.isFinite(count) && Number.isFinite(cap) && count > cap;
    return { over, count: Number.isFinite(count) ? count : null, cap: Number.isFinite(cap) ? cap : null };
}

const UNDER = Object.freeze({ over: false, count: null, cap: null });

/** Whether a level is ticked: its own set, else the mode (ticked by default, unticked in a fixed list). Over the limit: ticked only if in `ticked` (I1). */
function isTicked(state, id, lim = UNDER) {
    if (state.unticked.includes(id)) return false;
    if (state.ticked.includes(id)) return true;
    return lim.over ? false : !state.fixed;
}

/** Whether an input holds only an older link's `levels`: it draws what it drew, a ticked id the source lacks included. */
export const isLegacy = (axis) => !!axis && axis.ticked === undefined && axis.levels !== undefined;

/** The ids of `ids` an input keeps drawing, as a Set; null when the choice leaves every one in (nothing unticked, no fixed list). */
export function keptSet(axis, ids) {
    const s = levelState(axis);   // a missing axis (no input) reads as nothing stored
    return s.fixed || s.unticked.length ? new Set(keptOf(ids, s)) : null;
}

/**
 * What goes on the wire for the choice (H3, I1): in the default mode the unticked set (left out when empty), in a fixed list the ticked set (always,
 * an empty list included). Never both. Over the limit it is `levels` = the present ids of `ticked`, whatever the mode stored. Two choices that draw
 * the same give the same value, so an inert set never makes a request.
 * @param {?Object} axis - the item's stored keys
 * @param {{over: boolean}} [lim]
 * @param {string[]} [present] - the ids the source has now (needed over the limit, where the ticked set is cut to them)
 */
// export-unused-ok: the Node test pins the wire; the Cell-Gene Plot filters on the client today, a request that carries the list reads it
export function effectiveOf(axis, lim = UNDER, present = null) {
    const s = levelState(axis);
    if (lim.over) {
        const here = present ? new Set(present) : null;
        return { levels: here ? s.ticked.filter((id) => here.has(id)) : s.ticked };
    }
    return s.fixed ? { levels: s.ticked } : (s.unticked.length ? { unticked: s.unticked } : {});
}

/** The kept list the Count Plot's rules read: the tickable ids that are ticked, in the grouping's order. */
export function keptOf(tickable, state, lim = UNDER) {
    return tickable.filter((id) => isTicked(state, id, lim));
}

/**
 * What the limit makes of an item (I2): `over`; `ticked` the present ids that are ticked; `inactive` when over the limit and none is ticked, or more
 * are ticked than the cap allows (`tooMany`, which has its own sentence). Under the limit an item is never inactive.
 * @param {Object} state - levelState's result
 * @param {{over: boolean, cap: ?number}} lim
 * @param {string[]} present - the ids the source has now
 * @returns {{over: boolean, ticked: number, inactive: boolean, tooMany: boolean, reached: boolean}} `reached`: no more can be ticked
 */
export function checkOf(state, lim, present) {
    if (!lim.over) return { over: false, ticked: 0, inactive: false, tooMany: false, reached: false };
    const here = new Set(present);
    const ticked = state.ticked.filter((id) => here.has(id)).length;
    const tooMany = lim.cap !== null && ticked > lim.cap;
    return { over: true, ticked, inactive: ticked === 0 || tooMany, tooMany, reached: lim.cap !== null && ticked >= lim.cap };
}

const inOrder = (ids, tickable) => {
    const at = new Map(tickable.map((id, i) => [id, i]));
    const here = ids.filter((id) => at.has(id)).sort((a, b) => at.get(a) - at.get(b));
    return [...here, ...ids.filter((id) => !at.has(id))];
};

/**
 * The state after a manual change (H4): the ids in `on` go into `ticked` and out of `unticked`, the ids in `off` the other way. Ids not
 * tickable now are never touched unless named. Over the limit (I1) the data fills no list: an untick takes the id out of `ticked` and writes
 * nothing to `unticked`, so Tick none never writes thousands of ids, and a tick stops at the cap (the ids past it are not ticked).
 */
export function change(state, tickable, { on = [], off = [] }, lim = UNDER) {
    const goOff = new Set(off);
    let adding = on;
    if (lim.over && lim.cap !== null) {
        const here = new Set(tickable);
        const kept = state.ticked.filter((id) => here.has(id) && !goOff.has(id) && !on.includes(id)).length;
        adding = on.slice(0, Math.max(0, lim.cap - kept));
    }
    const goOn = new Set(adding);
    const ticked = [...state.ticked.filter((id) => !goOff.has(id) && !goOn.has(id)), ...adding];
    const unticked = [...state.unticked.filter((id) => !goOn.has(id) && !(goOff.has(id) && !lim.over)), ...(lim.over ? [] : off)];
    return { fixed: state.fixed, ticked: inOrder([...new Set(ticked)], tickable), unticked: inOrder([...new Set(unticked)], tickable) };
}

/** The ids a rule's new kept list ticked and unticked among the tickable, against the state now: the `on` and `off` of `change`. */
export function diffOf(state, tickable, kept, lim = UNDER) {
    const keep = new Set(kept);
    return { on: tickable.filter((id) => keep.has(id) && !isTicked(state, id, lim)), off: tickable.filter((id) => !keep.has(id) && isTicked(state, id, lim)) };
}

/**
 * The mode swapped, the picture kept (H5): the tickable levels in neither set are recorded with the state they show now (into `ticked` going to a
 * fixed list, into `unticked` going back), every level in a set stays where it is, absent ones too. The same mode is no change. Over the limit
 * there is no swap (I1): the state comes back as it was and nothing is recorded.
 */
export function swapTo(state, tickable, fixed, lim = UNDER) {
    if (state.fixed === fixed || lim.over) return state;
    const known = new Set([...state.ticked, ...state.unticked]);
    const fresh = tickable.filter((id) => !known.has(id));
    return fixed
        ? { fixed, unticked: state.unticked, ticked: inOrder([...state.ticked, ...fresh], tickable) }
        : { fixed, ticked: state.ticked, unticked: inOrder([...state.unticked, ...fresh], tickable) };
}

/** The remembered levels the grouping lacks now (merged away or gone; `off` are the ids of groups that are only off, not counted), each with its state. */
export function staleOf(state, tickable, off = []) {
    const known = new Set([...tickable, ...off]);
    return [...state.ticked.map((id) => ({ id, ticked: true })), ...state.unticked.map((id) => ({ id, ticked: false }))].filter((r) => !known.has(r.id));
}

/** The state without its stale ids (Forget them, or one with `only`): the level is one the app has never seen. */
export function forgetStale(state, tickable, off = [], only = null) {
    const gone = new Set(staleOf(state, tickable, off).map((r) => r.id).filter((id) => !only || only.includes(id)));
    return { fixed: state.fixed, ticked: state.ticked.filter((id) => !gone.has(id)), unticked: state.unticked.filter((id) => !gone.has(id)) };
}

/**
 * What the Choose levels list reads of a reply: the `info` of the Count Plot's rules. A grouping (`ord` given) lists its groups in the
 * grouping's order with the empty ones, and the groups that are off apart; a column lists its categories in the reply's order.
 * @param {Array<{key: string[], n: number}>} groups - the reply's groups
 * @param {?Object} ord - `orderOf`'s result, null for an obs column
 * @param {string} [offIn] - the grouping's title, for the heading of the groups it turned off
 */
export function levelInfo(groups, ord, offIn = '') {
    const ids = groups.map((g) => (isSmallKey(g.key) ? RESERVED.small : groupId(g.key)));
    const info = { levels: ids, counts: groups.map((g) => g.n) };
    if (!ord || !Array.isArray(ord.all)) return { ...info, categories: ids.filter(isCategory) };
    const idOf = (g) => (g.small ? RESERVED.small : groupId(g.key));
    return { ...info, order: ord.all.map(idOf), off: ord.all.filter((g) => g.off && !g.small).map(idOf), offIn };
}

const MEMO = new WeakMap();

/**
 * An `ord` in which this plot's unticked groups are off too, so everything downstream that already understands "off" (the narrowing of the
 * drawn groups, the boxes' `groups_off`, the swarm budget, the readability tags) follows. The grouping's own `status` counts are not touched:
 * the two causes are never merged. Made once per `ord` (or reply) and choice, so a consumer redraws only when it changes. With nothing
 * stored it is `ord` itself (null for a column stays null).
 * @param {?Object} ord - `orderOf`'s result
 * @param {Array<{key: string[], n: number}>} groups - the reply's groups
 * @param {?Object} axis - the cell axis (its stored choice)
 * @param {{over: boolean}} [lim] - over the limit only `ticked` draws
 */
export function plotOrd(ord, groups, axis, lim = UNDER) {
    const s = levelState(axis);
    if (!Array.isArray(groups) || (!lim.over && !s.fixed && !s.unticked.length)) return ord;
    const text = JSON.stringify(lim.over || s.fixed ? [1, s.ticked] : [0, s.unticked]);      // what is drawn is the effective list; an inert set is not in it
    const anchor = ord || groups;
    const was = MEMO.get(anchor);
    if (was && was.text === text) return was.out;
    const out = withOff(ord || plainOrd(groups), (id) => !isTicked(s, id, lim));
    MEMO.set(anchor, { text, out });
    return out;
}

/** An order for a column: the reply's groups as they come. */
function plainOrd(groups) {
    const all = groups.map((g, index) => ({ key: g.key, index, n: g.n, off: false, small: isSmallKey(g.key) }));
    const order = Int32Array.from(all.map((_, i) => i));
    return { groups: order, rank: Int32Array.from(order), all, drawn: all, off: new Set(), levels: [], status: { offGroups: 0, offCells: 0 } };
}

function withOff(ord, isOff) {
    const all = ord.all.map((g) => (!g.small && isOff(groupId(g.key)) && !g.off ? { ...g, off: true, offPlot: true } : g));
    const shown = all.filter((g) => !g.off);
    return { ...ord, all, drawn: shown, off: new Set(all.filter((g) => g.off).map((g) => keyText(g.key))) };
}

/**
 * The keys of the groups in the order a plot draws them (its clustering or size sort over the grouping's order), the collected small group left
 * out, and whether that differs from the grouping's own order. Groups that are off (in the grouping, or unticked in the plot) are in neither. Null
 * before a drawing.
 * @param {Object} reply - the reply's `groups`
 * @param {Object} ord - `plotOrd`'s result
 * @param {?{groups: ArrayLike<number>}} shown - the order of the figure drawn
 */
export function shownGroupOrder(reply, ord, shown) {
    if (!reply || !ord || !shown || !Array.isArray(reply.groups)) return null;
    const off = new Set(offIndexes(ord));
    const keep = (g) => !isSmallKey(reply.groups[g].key) && !off.has(g);
    const drawn = Array.from(shown.groups).filter((g) => !isSmallKey(reply.groups[g].key));
    const own = Array.from(ord.groups).filter(keep);
    return { keys: drawn.map((g) => reply.groups[g].key), differs: drawn.length > 0 && drawn.join() !== own.join() };
}

/**
 * What this plot's unticked groups come to: of the groups the grouping has on, how many are drawn and how many left out, with the cells of those.
 * Null when none is unticked. `none` is true when no group is left to draw.
 * @param {?Object} ord - `plotOrd`'s result
 * @returns {?{total: number, drawn: number, left: number, cells: number, none: boolean}}
 */
export function levelsNote(ord) {
    if (!ord || !Array.isArray(ord.all)) return null;
    const on = ord.all.filter((g) => g.index >= 0 && !g.small && !(g.off && !g.offPlot));
    const left = on.filter((g) => g.offPlot);
    if (!left.length) return null;
    return { total: on.length, drawn: on.length - left.length, left: left.length, cells: left.reduce((n, g) => n + (g.n || 0), 0), none: left.length === on.length };
}
