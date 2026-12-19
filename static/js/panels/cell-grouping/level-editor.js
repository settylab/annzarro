/**
 * The parts of a categorical factor's editor that belong to the one level-state model (design-091-cgene-levels.md, Amendments 3 to 3c): the pinned line of a
 * fixed list, the block "Not in this dataset (n)", the New levels control, the swap of the mode as one step, and the manual order that keeps the groups where
 * they are when a fixed list goes back to the default. The list of levels and the rename stay in panels/cell-grouping.js.
 */
import { levelList, levelPinnedLine, levelModeControl, levelAbsentBlock } from '../../ui/level-list.js';
import { VOCABULARY } from '../../utils/vocabulary.js';
import { createOverLevels } from '../../utils/over-levels.js';
import { LEVEL_LIMIT_WORDS as L, chooseLinkText } from '../../utils/level-limit-words.js';
import { countLevelRows, countTick, visibleLevelRows } from '../cell-count/levels.js';
import { factorLimit } from '../../utils/factor-limit.js';
import { levelState, withLevelState, keptOf, diffOf, change, checkOf, staleOf, forgetStale } from '../../utils/plot-levels.js';
import { orderFromPlot } from '../../utils/grouping-order.js';
import { absentRows, forgetLevels, levelRows, factorKind, swapFactorMode } from './factors.js';

/**
 * The nodes of factor `i`'s editor that come from the level model: `top` (the pinned line of a fixed list, above the list), `absent` (the levels the dataset
 * lacks, after the list) and `mode` (the New levels control, at the foot). Empty for a factor that has no ticks of its own (a grouping, a table, bins).
 * @param {{el: Function, i: number, p: Object, info: Object, defaults: Map<string, string>, commitFactor: Function, swapMode: (i: number, fixed: boolean) => void}} o
 */
export function levelParts({ el, i, p, info, defaults, commitFactor, swapMode }) {
    if (factorKind(p) !== 'categorical') return { top: [], absent: [], mode: [] };
    const state = levelState(p);
    const rows = absentRows(p, info, defaults);
    const mode = { fixed: state.fixed, unticked: levelRows(p, info, defaults).filter((r) => r.tickable && !r.ticked).length, onMode: (fixed) => swapMode(i, fixed),
        absent: rows.map((r) => ({ id: r.id, label: r.was ? `${r.label} (was ${r.was})` : r.label, ticked: r.ticked })),
        onForget: (id) => { const r = rows.find((x) => x.id === id); commitFactor(i, forgetLevels(p, [id]), `forget ${r ? r.label : id}`); },
        onForgetAll: () => commitFactor(i, forgetLevels(p, rows.map((r) => r.id)), `forget ${rows.length} levels not in this dataset`) };
    return {
        top: state.fixed ? [levelPinnedLine({ el, prefix: 'cgrp', mode })] : [],
        absent: rows.length ? [levelAbsentBlock({ el, prefix: 'cgrp', mode })] : [],
        mode: [levelModeControl({ el, prefix: 'cgrp', mode })]
    };
}

/**
 * The partitionings and the commit options for swapping factor `i`'s mode, or null when nothing changes. `keepOrder` asks the host to write the groups' present
 * order as the grouping's manual order in the same step (`groupsOrderPatch`).
 * @returns {?{list: Object[], label: string, opts: {keepOrder: boolean}}}
 */
export function swappedList(partitionings, info, i, fixed) {
    const p = partitionings[i];
    if (!p || !info) return null;
    const out = swapFactorMode(p, info, fixed);
    if (out.p === p) return null;
    const list = [...partitionings];
    list[i] = out.p;
    return { list, label: fixed ? 'new levels start unticked' : 'new levels start ticked', opts: { keepOrder: out.order } };
}

/**
 * The grouping's order fields that keep every group where it is now: anchors for the groups in their present order. The next recipe's default order is not
 * known until its reply, so every group is anchored (an empty base). `{}` when there is nothing to write.
 * @param {Object} recipe - the recipe now
 * @param {?Object} ord - the grouping's order model now
 */
export function groupsOrderPatch(recipe, ord) {
    if (!ord) return {};
    const keys = ord.all.filter((g) => g.index >= 0 && !g.small && !g.off).map((g) => g.key);
    const made = orderFromPlot(recipe, { ...ord, baseUnder: () => [] }, keys);
    return made && made.patch ? made.patch : {};
}


const OVER_WORDS = Object.freeze({ wait: 'Reading the level names…', failed: 'The level names could not be read.' });

/**
 * The editor of a factor over the level limit (Amendment 3d): the column's names (read alone, `utils/over-levels.js`), the first rows and a search that
 * takes the focus, a counter, Tick all off, no box past the cap, a fixed list that cannot be swapped. A tick writes `ticked` (never `fixed`); nothing is
 * written by the data. The grouping waits for levels until one is ticked.
 * @param {{el: Function, i: number, p: Object, lim: {cap: number, count: number}, listing: ?Object, name: string, search: string, onSearch: (text: string) => void,
 *   commitFactor: Function, said?: Function}} o
 * @returns {HTMLElement[]}
 */
function overFactorBody({ el, i, p, lim, listing, name, search, onSearch, commitFactor }) {
    const sentence = el('p', { class: 'cgrp-levels__over az-pop-help', text: L.tooMany(name, lim.count, lim.cap) });
    if (!listing || listing.state === 'loading') return [sentence, el('small', { class: 'cgrp-levels__wait az-pop-help', text: OVER_WORDS.wait })];
    if (listing.state === 'failed') return [sentence, el('small', { class: 'cgrp-levels__wait az-pop-help', text: OVER_WORDS.failed })];
    const state = levelState(p);
    const present = listing.ids;
    const kept = keptOf(present, state, lim);
    const check = checkOf(state, lim, present);
    const info = { levels: present, counts: present.map(() => null), categories: present };
    const defaults = new Map(present.map((id, k) => [id, listing.names[k]]));
    const rows = countLevelRows({ levels: kept }, info, defaults);
    const shown = visibleLevelRows(rows, search);
    const write = (next, label) => commitFactor(i, withLevelState(p, next), label);
    const O = VOCABULARY.order;
    return [sentence, ...levelList({ el, prefix: 'cgrp', label: VOCABULARY.plural.level, shown, rows, searchable: true, long: 50, search, empties: 0, onSearch,
        words: { searchPlaceholder: O.searchLevels, showing: O.showing, offHeading: () => '', openGrouping: '', untickEmpty: '', untickEmptyTitle: '' },
        onTick: (r, on) => write(change(state, present, diffOf(state, present, countTick({ levels: kept }, info, r.id, on).levels || [], lim), lim), `${on ? 'tick' : 'untick'} ${r.label}`),
        onOpenGrouping: () => {},
        actions: { tickAll: () => {}, tickNone: () => write(change(state, present, { off: present }, lim), 'tick no level'), untickEmpty: () => {} },
        mode: { fixed: true, unticked: 0, onMode: () => {}, over: { cap: lim.cap, ticked: check.ticked, reached: check.reached },
            absent: staleOf(state, present).map((r) => ({ id: r.id, ticked: r.ticked })),
            onForget: (id) => write(forgetStale(state, present, [], [id]), 'forget a level not in this dataset'),
            onForgetAll: () => write(forgetStale(state, present), 'forget the levels not in this dataset') } })];
}

/**
 * The over-limit editors of a panel: the names of the columns read alone (kept per dataset) and each factor's search text. `body(i, p, lim)` is the editor of factor
 * `i`; `redraw(i, fresh)` paints an open editor again (a read ended; a search was typed, `fresh`: the list starts at its top).
 * @param {{el: Function, DataManager: Object, redraw: (i: number, fresh?: boolean) => void, open: () => Iterable<number>, commitFactor: Function, nameOf: (p: Object) => string}} o
 */
export function createOverEditor({ el, DataManager, redraw, open, commitFactor, nameOf }) {
    const over = createOverLevels({ DataManager, onChange: () => { for (const k of open()) redraw(k); } });
    const searches = new Map();
    return {
        body: (i, p, lim) => overFactorBody({ el, i, p, lim, listing: over.of(p.source.key), name: nameOf(p), search: searches.get(i) || '', commitFactor,
            onSearch: (text) => { searches.set(i, text); redraw(i, true); const field = document.querySelector('.cgrp-levels__search'); if (field) { field.focus(); field.setSelectionRange(field.value.length, field.value.length); } } })
    };
}

/**
 * The visible mark of an over-limit factor, on its card: "⚠ Choose levels ▾" while it needs levels, "Choose levels (fixed list) ▾" once a subset is ticked
 * (the Cell-Gene row's words, utils/level-limit-words.js). It opens the factor's list. Null for a factor under the limit.
 * @param {{el: Function, p: Object, known: Function, open: () => void}} o
 * @returns {?HTMLElement}
 */
export function overLink({ el, p, known, open }) {
    const lim = factorKind(p) === 'categorical' ? factorLimit(p, known) : null;
    if (!lim || !lim.over) return null;
    const state = levelState(p);
    const check = checkOf(state, lim, state.ticked);
    return el('button', { type: 'button', class: `btn btn-sm btn-outline-${check.inactive ? 'warning' : 'secondary'} az-card__over`, title: check.inactive ? L.linkWarnTitle : L.required(lim.cap),
        on: { click: (e) => { e.stopPropagation(); open(); } } }, chooseLinkText(state, check));
}
