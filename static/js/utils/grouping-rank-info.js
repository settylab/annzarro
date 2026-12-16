/**
 * What a Cell Grouping of more than 64 groups, used as colour, hands the colour entries (utils/colour-entries-table.js)
 * in place of a column's rank info: the groups in group order are the ranks (a group's code is its rank), the cells of
 * each group are counted from the codes, and the grouping's own colours are the stored ones (`own`). Past 64 groups on
 * the default palette those colours repeat every 64, so identical colours join at no cost; nothing special is built.
 * Pure, so Node tests cover it.
 */

const MADE = new WeakMap();    // codes -> {names, own, info}

/**
 * @param {ArrayLike<number>} codes  each cell's group (its place in group order), `MISSING` for a cell in no group
 * @param {number} MISSING
 * @param {string[]} names  the group names in group order
 * @param {string[]} own  the grouping's colour of each group, same order
 * @returns {{used: number, nCategories: number, labels: string[], codes: Int32Array, counts: Float64Array, own: string[]}}
 */
export function groupingRankInfo(codes, MISSING, names, own) {
    const was = MADE.get(codes);
    if (was && was.names === names && was.own === own) return was.info;
    const n = names.length;
    const counts = new Float64Array(n);
    for (let i = 0; i < codes.length; i++) { const c = codes[i]; if (c !== MISSING && c < n) counts[c]++; }
    const info = { used: n, nCategories: n, labels: names, codes: Int32Array.from({ length: n }, (_, r) => r), counts, own };
    MADE.set(codes, { names, own, info });
    return info;
}
