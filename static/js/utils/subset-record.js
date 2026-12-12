/**
 * What a drawing for an agent can say of the subset (design-0100-filter-intent, M2 "The stage frame"): the filter the set asked for, the
 * one the page applied, and the cell counts, read from the /data/subset reply in effect. A subset this dataset cannot apply (a column it
 * lacks) opens on the default (F3), so the two differ and the drawing says so. Nothing here reads or writes the user's kept filter.
 */

/**
 * @param {*} requested - the set's `view.subset`: an object, null (every cell) or undefined (no opinion)
 * @param {?{subset?: object, n?: number, n_total?: number}} reply - the /data/subset reply in effect, null when there is none
 * @returns {{requested: ?object, applied: ?object, n: ?number, n_total: ?number}}
 */
export function subsetRecord(requested, reply) {
    const applied = reply && reply.subset && typeof reply.subset === 'object' ? { ...reply.subset } : null;
    const cells = (key) => (reply && Number.isFinite(reply[key]) ? reply[key] : null);
    return { requested: requested === undefined ? null : requested, applied, n: cells('n'), n_total: cells('n_total') };
}
