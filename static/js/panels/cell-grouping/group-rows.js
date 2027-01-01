/**
 * What the group grid of a Cell Grouping shows (UX 2.5, GRP-6, GRP-18), as data: the rows (colour, name, cells, share,
 * the small mark), the search, the cross-table of two factors, the numbers as text, and the CSV, whose columns are the
 * grid's.
 *
 * Pure (no DOM, no page state): a reply of the group store and the recipe in, rows and text out, so Node tests hold
 * every case. panels/cell-grouping/group-grid.js draws it.
 *
 * A group is identified by its key (the typed ids of its levels), never by its position.
 */
import { csvField } from '../../utils/csv-format.js';
import { VOCABULARY } from '../../utils/vocabulary.js';

const RO = VOCABULARY.order;

const keyText = (key) => key.join('\u0001');

/**
 * The rows of the list: one per group of the reply, in its order.
 * @param {Object} opts
 * @param {Object} opts.reply - the store's reply: `groups` ({key, n}) and `n_shown`
 * @param {string[]} opts.names - the name of each group (utils/group-sources.js `namesOf`)
 * @param {string[]} opts.colors - the colour of each group
 * @param {{threshold: number, mode: string}} opts.small - the small-groups setting; a group is marked only when kept
 * @returns {{index: number, key: string[], keyText: string, name: string, color: string, n: number, share: number, small: boolean}[]}
 */
// export-unused-ok: orderedRows builds on it, and the Node test holds the rows of a reply as it gives them
export function groupRows({ reply, names, colors, small }) {
    const total = Number(reply.n_shown) || 0;
    const marks = small && small.mode === 'keep' ? small.threshold : 0;
    return (reply.groups || []).map((g, index) => ({
        index, key: g.key, keyText: keyText(g.key), name: names[index], color: colors[index], n: g.n,
        share: total > 0 ? g.n / total : 0, small: g.n < marks
    }));
}

/**
 * The rows of the list in the grouping's display order (0.8.2 UX 2.3, 2.4): every group of `ord.all`, the groups with 0 cells
 * included, each with its presence (`empty`), origin (`derived`, `custom`), what is saved for it, its place in the whole
 * list (`position`, from 0), and, for a group that has an anchor, where it was put (`place`).
 * @param {Object} opts
 * @param {Object} opts.reply
 * @param {string[]} opts.names - the name of each group of the reply
 * @param {string[]} opts.colors
 * @param {{threshold: number, mode: string}} opts.small
 * @param {string[]} opts.generated - the generated name of each group of the reply
 * @param {Object} opts.ord - `orderOf`'s result
 * @param {string} opts.grey - the colour of a group with none
 */
export function orderedRows({ reply, names, colors, small, generated, ord, grey }) {
    const byIndex = groupRows({ reply, names, colors, small });
    for (const r of byIndex) r.generated = generated[r.index];
    const anchors = new Map((ord.order && ord.order.anchors ? ord.order.anchors : []).map((a) => [keyText(a.key), a]));
    const nameOfKey = new Map(ord.all.map((g) => [keyText(g.key), g.name]));
    const rows = ord.all.map((g, position) => {
        const base = g.index >= 0 ? byIndex[g.index] : {
            index: -1, key: g.key, keyText: keyText(g.key), name: g.name, color: g.colour || grey, n: 0, share: null, small: false,
            generated: g.generated };
        const row = { ...base, empty: g.index < 0, collected: !!g.small, origin: g.origin, saved: g.saved, entry: g.entry, position, off: !!g.off, offOwn: !!g.offOwn, offBy: g.offBy || [] };
        const anchor = g.saved.includes('position') ? anchors.get(keyText(g.key)) : null;
        if (anchor) row.place = { ...placeOf(anchor, nameOfKey), ...(anchor.pin === true ? { pin: true } : {}) };
        return row;
    });
    // The share is over the cells of the groups that are on, as a plot's is (group-off-rev3-082.md Q3): a group that is off keeps its
    // count and has no share. With no group off it is the share of the cells shown, as ever.
    const shown = Number(reply.n_shown) || 0;
    const offCells = rows.reduce((sum, r) => sum + (r.off && !r.empty ? r.n : 0), 0);
    if (offCells > 0) {
        const total = shown - offCells;
        for (const r of rows) if (!r.empty) r.share = r.off ? null : (total > 0 ? r.n / total : 0);
    }
    return rows;
}

/** Where an anchor put its group, for the row's title: first, last, after a group, or after a group this data lacks. */
function placeOf(anchor, nameOfKey) {
    if (anchor.last === true) return { kind: 'last' };
    if (anchor.after === null || anchor.after === undefined) return { kind: 'first' };
    const t = keyText(anchor.after);
    const name = nameOfKey.get(t) || anchor.after.map((id) => id.replace(/^[a-z]+:/, '')).join(' | ');
    return { kind: nameOfKey.has(t) ? 'after' : 'missing', name };
}

/** The counts of the foot line: groups that are custom, groups that are off and groups with 0 cells (0.8.2 UX 2.4). */
// export-unused-ok: footItems builds on it, and the Node test holds the counts
export function footCounts(rows) {
    const out = { custom: 0, off: 0, empty: 0 };
    for (const r of rows) {
        if (r.collected) continue;
        if (r.origin === 'custom') out.custom++;
        if (r.off) out.off++;
        if (r.empty) out.empty++;
    }
    return out;
}

/**
 * Where a drag would put a row: the position of the row under the pointer (operator, 2026-11-30: "i still struggle moving the middle
 * group of Direction to the top position by drag and drop"). Every row but the dragged one is a full-height target with one outcome; the
 * space above the first row counts as the first, the space below the last as the last; only the dragged row's own height does nothing.
 * @param {{y: number, rowHeight: number, count: number, from: number}} o - `y`: px below the top of row 0; `count`: the movable rows
 *   (the collected small group left out); `from`: the index of the dragged row
 * @returns {?{to: number, line: number}} `to`: the 0-based index the row ends at; `line`: the gap the drop line is drawn in (0 above
 *   row 0, `count` below the last row), the edge of the target row the dragged row ends against; null when the drop does nothing
 */
export function dropSlot({ y, rowHeight, count, from }) {
    if (!(Number.isInteger(from) && from >= 0 && from < count)) return null;
    const row = Math.min(count - 1, Math.max(0, Math.floor(y / rowHeight)));
    if (row === from) return null;
    return { to: row, line: row < from ? row : row + 1 };
}

/**
 * Where a move puts a group (`moveInOrder`'s `beforeKey`) and the place it ends in.
 * @param {{key: string[], small: boolean}[]} all - `ord.all`
 * @param {string[]} key - the group to move
 * @param {'up'|'down'|'top'|'bottom'|number} how - a step, an end, or a 1-based position (snapped to the list)
 * @returns {?{before: ?string[], to: number, of: number}} null when the group stays where it is (or is not movable)
 */
export function moveTarget(all, key, how) {
    const list = all.filter((g) => !g.small);
    const at = list.findIndex((g) => keyText(g.key) === keyText(key));
    if (at < 0) return null;
    const n = list.length;
    let to;
    if (how === 'up') to = at - 1;
    else if (how === 'down') to = at + 1;
    else if (how === 'top') to = 0;
    else if (how === 'bottom') to = n - 1;
    else to = Math.min(n, Math.max(1, Math.trunc(Number(how)))) - 1;
    if (!(to >= 0 && to < n) || to === at) return null;
    const rest = list.filter((_, i) => i !== at);
    return { before: to < rest.length ? rest[to].key : null, to: to + 1, of: n };
}

/**
 * Everything a row says about itself, from the row object in one place: its class list (class name to on or off), the mark after
 * its name, the marks, and its title. A field the row does not know (a later release's) is ignored, so rows may grow. `dragging` and `moved`
 * are the keyText of the row being dragged or just moved, which the grid knows and the row does not.
 * @param {Object} r - a row of `orderedRows`
 * @param {{total: number, shown: (share: number) => string, dragging?: ?string, moved?: ?string}} ctx
 * @returns {{classes: Object<string, boolean>, mark: ?{kind: 'custom', saved: string}, title: string}}
 */
export function rowDecor(r, { total, shown, dragging = null, moved = null }) {
    // a custom group lists every saved part; its place is told too when it is pinned, so a partly custom row shows which part is missing
    const said = (k) => {
        if (k !== 'position' || !r.place) return RO.row.saved[k] || k;
        const p = RO.row.place;
        return `${RO.row.saved.position} (${r.place.kind === 'after' ? p.after(r.place.name) : r.place.kind === 'missing' ? p.missing(r.place.name) : p[r.place.kind]})`;
    };
    const saved = (r.saved || []).map(said).filter(Boolean).join(', ') || (r.saved || []).map((k) => RO.row.saved[k] || k).join(', ');
    const mark = r.origin === 'custom' ? { kind: 'custom', saved } : null;
    let title = r.off ? RO.off.rowTitle(r.name, r.n, r.position + 1, total)
        : (r.empty ? RO.row.titleEmpty(r.name, r.position + 1, total) : RO.row.titleCells(r.name, r.n, shown(r.share), r.position + 1, total));
    if (r.collected) title = `${RO.row.small}. ${title}`;
    if (mark) title += RO.row.custom(saved);
    if (r.off && (r.offBy || []).length) title += ` ${RO.off.offIn(r.offBy)}`;
    return { mark, title, classes: {
        'cgg-row--empty': !!r.empty, 'cgg-row--off': !!r.off,
        'cgg-row--dragging': !!dragging && dragging === r.keyText, 'cgg-row--moved': !!moved && moved === r.keyText } };
}

/**
 * The rows of "Not in these groups" (order-only-custom-082.md 4.2): one per saved record no row has, in stored order, with what is
 * saved for it in the words a custom row's title uses and the place it holds ("position (first)"). Pure.
 * @param {{missing?: Array}} ord - `groupingOrder`'s result
 * @param {{nameOfKey?: (key: string[]) => string}} [opts] - how a key is named (a place "after" a key says its name)
 * @param {{limit?: number}} [more] - cut the list at this many rows
 * @returns {Array<{id: string, key: ?string[], name: string, label: ?string, color: ?string, saved: string}>}
 */
export function missingRows(ord, { nameOfKey = (key) => key.map((id) => id.replace(/^[a-z]+:/, '')).join(' | ') } = {}, { limit = Infinity } = {}) {
    const P = RO.row.place;
    const placeOf = (a) => {
        if (a.last === true) return P.last;
        if (a.after === null || a.after === undefined) return P.first;
        return P.after(nameOfKey(a.after));
    };
    return (ord.missing || []).slice(0, limit).map((r) => {
        const words = r.saved.map((k) => (k === 'position' && r.anchor ? `${RO.row.saved.position} (${placeOf(r.anchor)})` : (RO.row.saved[k] || k)));
        return { id: r.id, key: r.key, name: r.name, label: r.entry && typeof r.entry.label === 'string' && r.entry.label !== '' ? r.entry.label : null,
            color: r.entry && r.entry.color ? r.entry.color : null, saved: words.join(', ') };
    });
}

/**
 * What a row's eye (the on/off button) is and does, from the row alone: the one mapping the eye, the menu item and the H key read
 * (group-eye-toggle-082.md 3). `next` is the `off` argument of `setGroupOff` when the eye is enabled; `by` names the groupings that
 * hold the group off. null for a row that is not a group (no key: the reason rows).
 * @param {Object} r - a row of `orderedRows`
 * @returns {?{kind: 'on'|'off'|'inherited'|'collected', icon: 'eye'|'eye-slash', pressed: boolean, enabled: boolean, always: boolean, next: ?boolean, by: string[]}}
 */
export function eyeState(r) {
    if (!r) return null;
    if (r.collected) return { kind: 'collected', icon: 'eye', pressed: true, enabled: false, always: false, next: null, by: [] };
    if (!r.key || !r.key.length) return null;
    const by = r.offBy || [];
    if (!r.off) return { kind: 'on', icon: 'eye', pressed: true, enabled: true, always: false, next: true, by: [] };
    const own = !!r.offOwn;
    if (own) return { kind: 'off', icon: 'eye-slash', pressed: false, enabled: true, always: true, next: false, by };
    return { kind: 'inherited', icon: 'eye-slash', pressed: false, enabled: false, always: true, next: null, by };
}

/**
 * The foot line as a list of items: `{id, count, text, mark}` for each kind of group with a count above 0 (a mark is the
 * origin mark that item is the legend of). A later kind adds an item; the line draws whatever is here.
 */
export function footItems(rows) {
    const n = footCounts(rows);
    const items = [
        { id: 'custom', count: n.custom, text: RO.row.footCustom(n.custom), mark: 'custom' },
        { id: 'off', count: n.off, text: RO.off.foot(n.off), mark: 'off' },
        { id: 'empty', count: n.empty, text: RO.row.footEmpty(n.empty), mark: null }];
    return items.filter((x) => x.count > 0);
}

/** A share of the cells shown as the grid writes it: "7.6%", "100%", "<0.1%", and never a 0 that is not one. */
export function shareText(share) {
    if (!(share > 0)) return '0%';
    if (share < 0.0005) return '<0.1%';
    return `${(share * 100).toFixed(1)}%`.replace('.0%', '%');
}

/** The groups whose name has the text, in any case; all of them for an empty search. */
export function filterRows(rows, text) {
    const needle = String(text || '').trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((r) => r.name.toLowerCase().includes(needle));
}

/** The reasons a cell is in no group, as the rows of the grid while "in no group" is open. */
export function reasonRows(reasons) {
    return reasons.map((name, index) => ({ index, key: [], keyText: '', name, color: null, n: null, share: null, small: false }));
}

// ================================================================================================ the cross-table

/** The width of a cross-table column that holds no long name, and the longest one is given: a name past it is cut (its title says it). */
const CROSS_COLUMN_MIN = 84;
const CROSS_COLUMN_MAX = 280;

/**
 * The width in px of every column of a cross-table: wide enough for the longest column name (a default bin name is long,
 * "kompot_da_Young_to_Old_lfc < -1"), so the columns can be told apart, but no wider than a screenful of a column
 * (CROSS_COLUMN_MAX) and no narrower than a number needs.
 * @param {{label: string}[]} cols
 */
export function crossColumnWidth(cols) {
    let longest = 0;
    for (const c of cols || []) longest = Math.max(longest, String(c.label || '').length);
    const px = Math.ceil(longest * 7) + 20;           // 0.8125rem text, 8 px of padding on each side
    return Math.min(CROSS_COLUMN_MAX, Math.max(CROSS_COLUMN_MIN, px));
}

/**
 * The cross-table of a grouping of exactly two factors (UX 2.5): the first factor's levels down, the second's
 * across, the cells of each combination. A combination with no cell is not a group (SHR-7): it reads 0, muted.
 * Made from the groups, so it costs the groups and not the product of the levels.
 * @param {Object} opts
 * @param {Object} opts.reply
 * @param {(factor: number, id: string) => string} opts.levelName - a level's label
 * @param {string[][]} [opts.levelOrder] - each factor's level ids in its order (the grouping's `orderOf(...).levels`); the reply's order without it
 * @returns {?{rows: {id: string, label: string, total: number}[], cols: {id: string, label: string}[],
 *   count: (r: number, c: number) => number, holds: number, combinations: number, text: string}} null unless there are two factors
 */
export function crossTable({ reply, levelName, levelOrder }) {
    const parts = reply.partitionings;
    if (!Array.isArray(parts) || parts.length !== 2) return null;
    const pairs = (reply.groups || []).filter((g) => g.key.length === 2);
    const used = [new Set(), new Set()];
    for (const g of pairs) { used[0].add(g.key[0]); used[1].add(g.key[1]); }
    const levels = parts.map((p, i) => (Array.isArray(levelOrder && levelOrder[i]) ? levelOrder[i] : (p.levels || [])).filter((id) => used[i].has(id)));
    const at = levels.map((list) => new Map(list.map((id, k) => [id, k])));
    const nc = levels[1].length;
    const counts = new Map();
    const totals = new Array(levels[0].length).fill(0);
    for (const g of pairs) {
        const r = at[0].get(g.key[0]);
        counts.set(r * nc + at[1].get(g.key[1]), g.n);
        totals[r] += g.n;
    }
    const holds = pairs.length;
    const combinations = levels[0].length * nc;
    return {
        rows: levels[0].map((id, r) => ({ id, label: levelName(0, id), total: totals[r] })),
        cols: levels[1].map((id) => ({ id, label: levelName(1, id) })),
        count: (r, c) => counts.get(r * nc + c) || 0,
        holds, combinations,
        text: `${holds.toLocaleString('en-US')} of ${combinations.toLocaleString('en-US')} combinations hold cells.`
    };
}

// ================================================================================================ columns and CSV

/** The columns of the list: the group's own. The colour has no column of its own. */
export function listColumns() {
    return [{ id: 'name', header: 'Name' }, { id: 'cells', header: 'Cells' }, { id: 'share', header: 'Share' }];
}

/**
 * The list as CSV (GRP-18): the key (the typed ids as JSON, which a name cannot give back), then exactly the grid's
 * columns, then Shown (yes, or no for a group that is turned off: it is in the list with its cells and share, and not shown as a
 * group elsewhere). Every group with cells, whatever the search shows. The share is a percent with its sign, over the cells
 * of the groups that are on; a group that is off has no share.
 * @param {{rows: Object[], columns: {id: string, header: string}[]}} opts
 * @returns {string}
 */
export function listCsv({ rows, columns }) {
    const lines = [['Key', ...columns.map((c) => c.header), RO.off.shownHeader].map((h) => csvField(h, { text: true })).join(',')];
    for (const r of rows) {
        lines.push([csvField(JSON.stringify(r.key), { text: true }), csvField(r.name), String(r.n),
            r.share === null || r.share === undefined ? '' : `${Number((r.share * 100).toFixed(2)) || Number((r.share * 100).toPrecision(2))}%`, r.off ? RO.off.shownNo : RO.off.shownYes].join(','));
    }
    return `${lines.join('\n')}\n`;
}

/** The cross-table as CSV: the first factor's name in the corner, its levels down, the second's across. */
export function crossCsv(cross, factorNames) {
    // the names the grid draws, as the grid draws them: a name that starts with = + - @ is not a formula here, and an apostrophe
    // would make the file say something else than the panel
    const head = [factorNames[0] || '', ...cross.cols.map((c) => c.label)];
    const lines = [head.map((h) => csvField(h)).join(',')];
    cross.rows.forEach((row, r) => {
        lines.push([csvField(row.label), ...cross.cols.map((_, c) => String(cross.count(r, c)))].join(','));
    });
    return `${lines.join('\n')}\n`;
}
