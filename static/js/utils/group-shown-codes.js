/**
 * What the cells of a group that is turned off are, for what reads the grouping's codes per cell (group-off-rev3-082.md 1):
 * a plot does not draw them (`hiddenCells`, a mask of the cells to leave out), and a table column or the export of cells keeps
 * the row with the cell in no group (`shownCodes`, the codes' missing value). The grouping's own codes are never changed: a
 * copy or a mask is made only when a group is off, once per codes and order.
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

/** codes -> {ord, hide}: the last mask made. */
const HIDDEN = new WeakMap();

/**
 * The cells a plot leaves out because their group is off: a mask, 1 for a cell of a group that is off, 0 for every other cell,
 * a cell in no group included (it keeps its gray "Not in any group" trace).
 * @param {ArrayBufferView} codes
 * @param {Object} ord - `orderOf`'s result
 * @param {number} MISSING
 * @returns {?Uint8Array} null when no group is off
 */
export function hiddenCells(codes, ord, MISSING) {
    const off = offIndexes(ord);
    if (!off.length) return null;
    const was = HIDDEN.get(codes);
    if (was && was.ord === ord) return was.hide;
    const hidden = new Uint8Array(MISSING + 1);
    for (const index of off) if (index <= MISSING) hidden[index] = 1;
    const hide = new Uint8Array(codes.length);
    for (let i = 0; i < codes.length; i++) hide[i] = hidden[codes[i]];
    HIDDEN.set(codes, { ord, hide });
    return hide;
}
