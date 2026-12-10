/**
 * Choose levels of a Count Plot input (category-order UX 4.2; model 2.5.3, 3.2), pure.
 *
 * Two kinds of input, one rule: no order exists outside a grouping.
 * - A GROUPING input lists its groups in the grouping's order (`info.order`, the empty groups included, each with its cells and
 *   0 for an empty one), ticked by default. The kept list the plot stores is rebuilt in that order on every tick, so unticking and
 *   ticking again never moves a row or a bar, whatever order a stored list was in.
 * - A COLUMN lists its levels as before (utils: panels/cell-grouping/factors.js `levelRows`); a level ticked again returns to its
 *   place in the column's order, not to the end of the kept list (a hidden manual order).
 */
import { levelRows } from '../cell-grouping/factors.js';
import { parseLevelId, RESERVED } from '../../utils/level-id.js';

/** The rows drawn at most before a search is needed (UX 4.2). */
const LEVEL_ROWS_MAX = 200;

const isCategory = (id) => { const l = parseLevelId(id); return !!l && l.kind === 'category'; };

/** Whether an input's axis (the reply's) is a grouping's: it carries the grouping's display order. */
export const isGroupingAxis = (info) => !!info && Array.isArray(info.order);

/** The ids of the groups of a grouping's axis that are turned off in it: no choice here, listed apart (group-off-rev3-082.md 4). */
const offIdsOf = (info) => new Set(Array.isArray(info.off) ? info.off : []);

/** The ids that can be ticked on a grouping's axis: its groups in the grouping's order, but not the reserved levels and not the groups that are off. */
const groupIds = (info) => {
    const off = offIdsOf(info);
    return info.order.filter((id) => id !== RESERVED.other && id !== RESERVED.na && id !== RESERVED.small && !off.has(id));
};

/** The ids of an input's axis that Choose levels can tick: a grouping's groups in its order (not the reserved levels, not the groups turned off), a column's categories. */
export const tickableOf = (info) => (isGroupingAxis(info) ? groupIds(info)
    : (Array.isArray(info.categories) ? info.categories : (info.levels || []).filter(isCategory)));

/** The ids of the groups of a grouping axis that are turned off in it (listed apart; a remembered tick of one stays stored). */
export const offOf = (info) => (isGroupingAxis(info) ? [...offIdsOf(info)] : []);

const withLevels = (p, levels) => {
    const out = { ...p };
    if (levels === undefined) delete out.levels; else out.levels = levels;
    return out;
};

const tickedSetOf = (p, info) => new Set(Array.isArray(p.levels) ? p.levels : groupIds(info));

/**
 * The rows of Choose levels.
 * @param {Object} p - the input
 * @param {{levels: string[], counts: Array<?number>, order?: string[], categories?: string[]}} info - the input's axis of the reply
 * @param {Map<string, string>} defaults - level id -> its default label
 * @returns {Array<{id: string, label: string, was: (string|null), ticked: (boolean|null), n: (number|null), tickable: boolean, empty?: boolean}>}
 */
export function countLevelRows(p, info, defaults) {
    if (!isGroupingAxis(info)) return levelRows(p, info, defaults);
    const counts = new Map((info.levels || []).map((id, i) => [id, info.counts ? info.counts[i] : null]));
    const ticked = tickedSetOf(p, info);
    const listed = new Set(groupIds(info));
    const rows = [];
    const row = (id, on, tickable) => {
        const renamed = p.labels && p.labels[id];
        const def = defaults.get(id) || id;
        const known = counts.has(id) && typeof counts.get(id) === 'number';
        const n = known ? counts.get(id) : (tickable ? 0 : null);
        rows.push({ id, label: renamed || (id === RESERVED.na ? 'no value' : def), was: renamed ? def : null,
            ticked: tickable ? on : null, n, tickable, empty: tickable && n === 0 });
    };
    for (const id of groupIds(info)) row(id, ticked.has(id), true);
    const off = offIdsOf(info);
    for (const id of info.levels || []) if (!listed.has(id) && !off.has(id)) row(id, null, false);
    // the groups that are off, apart and under their own heading: not tickable, with the cells they have (which are not counted)
    for (const id of info.order.filter((x) => off.has(x))) {
        row(id, null, false);
        rows[rows.length - 1].off = true;
        rows[rows.length - 1].offIn = typeof info.offIn === 'string' ? info.offIn : '';
    }
    return rows;
}

/** Tick or untick one level. A grouping's kept list stays in the grouping's order; a column's level returns to its place. */
export function countTick(p, info, id, on) {
    if (isGroupingAxis(info)) {
        const ticked = tickedSetOf(p, info);
        if (on) ticked.add(id); else ticked.delete(id);
        const all = groupIds(info);
        const kept = all.filter((x) => ticked.has(x));
        // a stored list that holds a group that is off keeps it (it applies again when the group is turned on); ticking never writes one
        const stored = Array.isArray(p.levels) ? p.levels.filter((x) => offIdsOf(info).has(x)) : [];
        if (!stored.length && kept.length === all.length) return withLevels(p, undefined);
        const order = new Map(info.order.map((x, i) => [x, i]));
        return withLevels(p, [...kept, ...stored].sort((a, b) => order.get(a) - order.get(b)));
    }
    const cats = Array.isArray(info.categories) ? info.categories : (info.levels || []).filter(isCategory);
    const now = Array.isArray(p.levels) ? p.levels : cats;
    if (!on) return withLevels(p, now.filter((x) => x !== id));
    if (now.includes(id)) return p;
    const at = cats.indexOf(id);
    const next = [...now];
    // before the first level already kept that comes after it in the column's order, else last
    const after = at < 0 ? -1 : next.findIndex((x) => cats.indexOf(x) > at);
    if (after < 0) next.push(id); else next.splice(after, 0, id);
    return withLevels(p, next);
}

/** How many ticked groups have 0 cells: Untick empty groups is offered when this is above 0. */
export function emptyTicked(rows) {
    return rows.filter((r) => r.tickable && r.ticked && r.empty).length;
}

/** The kept list without the groups that have 0 cells (one undo step, UX 4.2). */
export function untickEmpty(p, info) {
    const rows = countLevelRows(p, info, new Map());
    const kept = rows.filter((r) => r.tickable && r.ticked && !r.empty).map((r) => r.id);
    return withLevels(p, kept);
}

/**
 * The rows drawn: at most LEVEL_ROWS_MAX, or the ones whose label or id holds the search text.
 * @returns {{rows: Array<Object>, total: number, limited: boolean}}
 */
export function visibleLevelRows(rows, search = '') {
    const q = String(search || '').trim().toLowerCase();
    const found = q ? rows.filter((r) => r.label.toLowerCase().includes(q) || r.id.toLowerCase().includes(q)) : rows;
    return { rows: found.slice(0, LEVEL_ROWS_MAX), total: found.length, limited: found.length > LEVEL_ROWS_MAX };
}

/**
 * What "This plot" says of one input's order (UX 4.3), and the sentence that says it wins: the plot's own sort acts on X, its
 * Reverse on X and on a heatmap's Y; any other input follows the grouping's order.
 * @param {Object} config
 * @param {string} field - 'x', 'y', 'split', ...
 * @param {string} title - the grouping's title
 * @param {{plotValue: Object, follows: Function, plotWins: string}} W - VOCABULARY.order
 * @returns {{text: string, wins: ?string}}
 */
export function plotLine(config, field, title, W) {
    const sorts = field === 'x' && config.sort === 'height';
    const reverses = !!config.reverse && (field === 'x' || (field === 'y' && (config.mode === 'heatmap')));
    if (sorts) return { text: reverses ? W.plotValue.heightReversed : W.plotValue.height, wins: W.plotWins };
    if (reverses) return { text: W.plotValue.reversed, wins: W.plotWins };
    return { text: W.follows(title), wins: null };
}

/**
 * The strip tag of a plot whose ordered input is a grouping (UX 4.3): "Order: by height", "Order: Cell types, reversed"...; null
 * when that input is a column. X is the ordered input, Y when X is not a grouping.
 * @param {Object} config
 * @param {Object} table - from countTable
 * @param {(source: Object) => (string|undefined)} titleOf
 * @param {Object} W - VOCABULARY.order
 * @returns {?{text: string, title: string}}
 */
export function orderTag(config, table, titleOf, W) {
    const axis = ['x', 'y'].map((f) => table.axes.find((a) => a.input === f)).find((a) => a && isGroupingAxis(a.info));
    if (!axis) return null;
    const p = config[axis.input];
    const title = (p && titleOf(p.source)) || (p && p.source.key) || '';
    const line = plotLine(config, axis.input, title, W);
    const reversed = line.text === W.plotValue.reversed || line.text === W.plotValue.heightReversed;
    const sorted = config.sort === 'height' && axis.input === 'x';
    const text = sorted ? (reversed ? W.tag.heightReversed : W.tag.height) : (reversed ? W.tag.groupingReversed(title) : W.tag.grouping(title));
    return { text, title: line.wins || W.follows(title) };
}
