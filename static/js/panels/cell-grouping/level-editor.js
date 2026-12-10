/**
 * The parts of a categorical factor's editor that belong to the one level-state model (design-091-cgene-levels.md, Amendments 3 to 3c): the pinned line of a
 * fixed list, the block "Not in this dataset (n)", the New levels control, the swap of the mode as one step, and the manual order that keeps the groups where
 * they are when a fixed list goes back to the default. The list of levels and the rename stay in panels/cell-grouping.js.
 */
import { levelPinnedLine, levelModeControl, levelAbsentBlock } from '../../ui/level-list.js';
import { levelState } from '../../utils/plot-levels.js';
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
