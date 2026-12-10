/**
 * Choose levels on a plot whose Groups row is a grouping or an obs column (the Cell-Gene Plot, design-091-cgene-levels): which groups THIS plot
 * leaves out, on top of the groups its grouping turns off. Pure, so Node tests cover it.
 *
 * A plot stores what it leaves out, `cellAxis.unticked` (a list of group ids), not what it keeps: a group the grouping gains later is not in
 * the list, so it is drawn. The Count Plot's rules (cell-count/levels.js `countLevelRows`, `countTick`, `untickEmpty`) work on a KEPT list; `keptOf`
 * and `untickedOf` convert between the two, so a plot gets those rules unchanged. Stored ids the grouping does not have now (a group that is off,
 * merged away or gone) stay in the list through every change, so Undo in the grouping, or turning the group back on, brings the choice back.
 *
 * A group's id is the level id of a single-factor group (`c:T cell`, `@na`, `@small`) and the key's canonical text for a group of several factors,
 * the same text for a grouping made from a column as for the column itself.
 */
import { keyText, isSmallKey } from './order-schema.js';
import { RESERVED, parseLevelId } from './level-id.js';
import { offIndexes } from './group-shown-codes.js';

/** The id of a group from its key (an array of level ids). */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export const groupId = (key) => (Array.isArray(key) && key.length === 1 && typeof key[0] === 'string' ? key[0] : keyText(key));

const isCategory = (id) => { const l = parseLevelId(id); return !!l && l.kind === 'category'; };

/**
 * A stored list as the plot reads it: a list of non-empty strings, duplicates dropped; an empty list is none.
 * @returns {{list: (string[]|undefined), problem: boolean}} `list` undefined when there is nothing to keep; `problem` when the value was not a list of ids
 */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export function cleanUnticked(raw) {
    if (raw === undefined) return { list: undefined, problem: false };
    if (!Array.isArray(raw) || !raw.every((id) => typeof id === 'string' && id !== '')) return { list: undefined, problem: true };
    const list = [...new Set(raw)];
    return { list: list.length ? list : undefined, problem: false };
}

/** A cell axis as the normaliser keeps it: `unticked` cleaned (with its problem line), a stored `levels` (the Count Plot's kept list) not read. */
export function axisWithUnticked(axis, problems) {
    const out = { ...axis };
    delete out.levels;
    const { list, problem } = cleanUnticked(axis.unticked);
    if (problem) problems.push('cellAxis.unticked: not a list of level ids, left out');
    if (list) out.unticked = list; else delete out.unticked;
    return out;
}

/** `axis` with its `unticked` list set (or removed when none). */
export function withUnticked(axis, list) {
    const out = { ...axis };
    if (list && list.length) out.unticked = list; else delete out.unticked;
    return out;
}

/** The tickable ids not in `unticked`, in the grouping's order: the kept list the Count Plot's rules read as `levels`. */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export function keptOf(tickable, unticked) {
    const off = new Set(unticked || []);
    return tickable.filter((id) => !off.has(id));
}

/**
 * The list to store after a rule gave `kept`: the tickable ids not kept, in the grouping's order, then every stored id that is not tickable now
 * (kept as it was, in its order). `undefined` when nothing is left out.
 */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export function untickedOf(tickable, kept, stored) {
    const keep = new Set(kept);
    const now = new Set(tickable);
    const out = [...tickable.filter((id) => !keep.has(id)), ...(stored || []).filter((id) => !now.has(id))];
    return out.length ? out : undefined;
}

/** The stored ids the grouping lacks now (a group merged away or gone; `off` are the ids of groups that are only off, which are not counted). */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export function staleIds(unticked, tickable, off = []) {
    const known = new Set([...tickable, ...off]);
    return (unticked || []).filter((id) => !known.has(id));
}

/** The stored list without its stale ids (Forget them). */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export function forget(unticked, tickable, off = []) {
    const stale = new Set(staleIds(unticked, tickable, off));
    const out = (unticked || []).filter((id) => !stale.has(id));
    return out.length ? out : undefined;
}

/**
 * What the Choose levels list reads of a reply: the `info` of the Count Plot's rules. A grouping (`ord` given) lists its groups in the
 * grouping's order with the empty ones, and the groups that are off apart; a column lists its categories in the reply's order.
 * @param {Array<{key: string[], n: number}>} groups - the reply's groups
 * @param {?Object} ord - `orderOf`'s result, null for an obs column
 * @param {string} [offIn] - the grouping's title, for the heading of the groups it turned off
 */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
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
 * the two causes are never merged. Made once per `ord` (or reply) and list, so a consumer redraws only when it changes. With nothing
 * unticked it is `ord` itself (null for a column stays null).
 * @param {?Object} ord - `orderOf`'s result
 * @param {Array<{key: string[], n: number}>} groups - the reply's groups
 * @param {?string[]} unticked
 */
// export-unused-ok: a later commit of the Choose levels step reads it (the panel, the pop-over); the Node test pins it now
export function plotOrd(ord, groups, unticked) {
    if (!Array.isArray(unticked) || !unticked.length || !Array.isArray(groups)) return ord;
    const text = JSON.stringify(unticked);
    const anchor = ord || groups;
    const was = MEMO.get(anchor);
    if (was && was.text === text) return was.out;
    const out = withOff(ord || plainOrd(groups), new Set(unticked));
    MEMO.set(anchor, { text, out });
    return out;
}

/** An order for a column: the reply's groups as they come. */
function plainOrd(groups) {
    const all = groups.map((g, index) => ({ key: g.key, index, n: g.n, off: false, small: isSmallKey(g.key) }));
    const order = Int32Array.from(all.map((_, i) => i));
    return { groups: order, rank: Int32Array.from(order), all, drawn: all, off: new Set(), levels: [], status: { offGroups: 0, offCells: 0 } };
}

function withOff(ord, ids) {
    const all = ord.all.map((g) => (!g.small && ids.has(groupId(g.key)) && !g.off ? { ...g, off: true, offPlot: true } : g));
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
