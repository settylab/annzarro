/**
 * The codes of a grouping's reply as the groups that are shown see them (group-states-082.md 2): the cells of a group that is
 * turned off are cells in no group (the codes' missing value), for what is DRAWN or LISTED per cell (a Cell Plot's colour, a
 * cell table's column, the export of cells). What is COUNTED reads the reply and the grouping's own codes, which are never
 * changed: a copy is made only when a group is off, once per codes and order.
 *
 * Pure, so Node tests cover it.
 */

/** codes -> {ord, codes}: the last copy made. */
const SHOWN = new WeakMap();

/** The reply indexes of the groups of `ord` that are off and have cells. */
export function offIndexes(ord) {
    return ord && Array.isArray(ord.all) ? ord.all.filter((g) => g.off && g.index >= 0 && !g.small).map((g) => g.index) : [];
}

/**
 * @param {ArrayBufferView} codes - a group's reply index per cell, `MISSING` for a cell in no group
 * @param {Object} ord - `orderOf`'s result (utils/grouping-order.js)
 * @param {number} MISSING - the missing code of this width
 * @returns {ArrayBufferView} `codes` itself when no group is off, else a copy with the off groups' cells made `MISSING`
 */
export function shownCodes(codes, ord, MISSING) {
    const off = offIndexes(ord);
    if (!off.length) return codes;
    const was = SHOWN.get(codes);
    if (was && was.ord === ord) return was.codes;
    const hidden = new Uint8Array(MISSING + 1);
    for (const index of off) if (index <= MISSING) hidden[index] = 1;
    const out = new codes.constructor(codes.length);
    for (let i = 0; i < codes.length; i++) out[i] = hidden[codes[i]] ? MISSING : codes[i];
    SHOWN.set(codes, { ord, codes: out });
    return out;
}
