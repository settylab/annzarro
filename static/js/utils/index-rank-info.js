/**
 * The rank info of the obs (or var) index as a colour column (`_index`, the cell or gene names). It is no categorical column, so
 * the server has no ranking for it, yet colouring by it draws one category per cell, far more than 64 colours. Its sizes are
 * known without a request: every name occurs once (the index is unique), so the counts are 1 and the ranks follow the order of
 * the cells. The info has the shape of `loadRankInfo`'s answer (panels/plot-utilities/colour-entries-load.js), so the colour
 * entries (utils/colour-entries-table.js) treat it like any column: Other keeps the first 63 names, Repeat repeats the colours.
 * Pure, so Node tests cover it.
 */
import { MAX_ENTRIES, SIMILAR_MAX_USED } from './colour-entries.js';

/**
 * @param {number} used  the categories (distinct names)
 * @param {string[]} labels  the names of the first ranks (at least the ones the info keeps)
 * @param {(rank: number) => number} sizeOf  the cells of a rank
 * @returns {{used: number, nCategories: number, labels: string[], codes: Int32Array, counts: Float64Array|null}}
 */
function shaped(used, labels, sizeOf) {
    const wanted = used <= SIMILAR_MAX_USED ? used : MAX_ENTRIES - 1;
    const length = Math.min(used, SIMILAR_MAX_USED + 1);
    const codes = new Int32Array(length), counts = new Float64Array(length);
    for (let r = 0; r < wanted; r++) { codes[r] = r; counts[r] = sizeOf(r); }
    return { used, nCategories: used, labels: labels.slice(0, wanted).map(String), codes, counts: wanted === length ? counts : null };
}

/**
 * The ranks of a drawn index column by its values: a name's rank is by its cells (all 1 for a unique index), then by first place.
 * @param {Array<string|null>} values  one per cell, in cell order
 * @returns {{rankOf: Map<string, number>, info: Object}}
 */
export function indexColumnRanks(values) {
    const place = new Map(), cells = [];
    for (const v of values) {
        if (v === null || v === undefined) continue;
        const at = place.get(v);
        if (at === undefined) { place.set(v, cells.length); cells.push(1); } else cells[at]++;
    }
    const names = [...place.keys()];
    const order = names.map((_, i) => i).sort((a, b) => cells[b] - cells[a] || a - b);
    const rankOf = new Map(order.map((at, r) => [names[at], r]));
    return { rankOf, info: shaped(names.length, order.slice(0, SIMILAR_MAX_USED + 1).map((at) => names[at]), (r) => cells[order[r]]) };
}

/**
 * The ranks of a large plot's index column: one category per cell, rank = the cell's place (no pass over the names).
 * @param {number} n  the cells drawn
 * @param {(i: number) => string|undefined} nameAt  a cell's name
 * @returns {{codes: Uint32Array, info: Object}}  each cell's rank, and the rank info
 */
export function indexRanksOfCells(n, nameAt) {
    const codes = new Uint32Array(n);
    for (let i = 0; i < n; i++) codes[i] = i;
    const keep = Math.min(n, SIMILAR_MAX_USED + 1);
    return { codes, info: shaped(n, Array.from({ length: keep }, (_, i) => nameAt(i) ?? String(i)), () => 1) };
}
