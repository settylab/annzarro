/**
 * What a Cell Grouping of more than 64 groups, used as colour, hands the colour entries (utils/colour-entries-table.js) in place of a
 * column's rank info: the groups in group order are the ranks (a group's code is its rank; `repeat` is then the picture before, rank mod
 * 64, and `other` keeps the first 63 groups of the grouping's own order), and the cells of each counted from the codes.
 *
 * The grouping's colours are `own` only when they were chosen (utils/grouping-colours.js `chosen`: the dataset's stored colours, a group's
 * own colour, a palette of the grouping's or factor's). Colours that are only the default palette by position say nothing about the groups
 * (as a column's palette colours say nothing, design A2.2), so a grouping mostly of those has no `own`: it draws as `other`, by size, like
 * a column with no stored colours. A grouping where at least half the groups hold a chosen colour keeps them all.
 * Pure, so Node tests cover it.
 */

const MADE = new WeakMap();    // codes -> {names, coloured, info}

/**
 * @param {ArrayLike<number>} codes  each cell's group (its place in group order), `MISSING` for a cell in no group
 * @param {number} MISSING
 * @param {string[]} names  the group names in group order
 * @param {{groups: string[], chosen?: boolean[]}} coloured  `coloursOf`'s answer: the colour of each group and whether it was chosen
 * @returns {{used: number, nCategories: number, labels: string[], codes: Int32Array, counts: Float64Array, own: string[]|null,
 *   grouping: true}}
 */
export function groupingRankInfo(codes, MISSING, names, coloured) {
    const was = MADE.get(codes);
    if (was && was.names === names && was.coloured === coloured) return was.info;
    const n = names.length;
    const cells = new Float64Array(n);
    for (let i = 0; i < codes.length; i++) { const c = codes[i]; if (c !== MISSING && c < n) cells[c]++; }
    const chosen = coloured.chosen || [];
    const own = chosen.filter(Boolean).length * 2 >= n ? coloured.groups : null;
    const info = { used: n, nCategories: n, labels: names, codes: Int32Array.from({ length: n }, (_, r) => r), counts: cells, own, grouping: true };
    MADE.set(codes, { names, coloured, info });
    return info;
}
