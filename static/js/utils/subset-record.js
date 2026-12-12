/**
 * What a drawing for an agent can say of the subset (design-0100-filter-intent, M2 "The stage frame"): the filter the set asked for, the
 * one the page applied, and the cell counts, read from the /data/subset reply in effect. A subset this dataset cannot apply (a column it
 * lacks) opens on the default (F3), so the two differ and the drawing says so. Nothing here reads or writes the user's kept filter.
 */

const same = (a, b) => JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b);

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

/**
 * Whether the drawing shows other cells than the set asked for: the set asked for a filter or a balance and the page applied other ones.
 * A set with no opinion, or with `null`, asked for nothing it can miss.
 */
export function subsetNotApplied(record) { // export-unused-ok: the Node test pins it; render_tools.py `subset_not_applied` is its port
    const asked = record && record.requested;
    if (!asked || typeof asked !== 'object') return false;
    if (!asked.where && !asked.balance) return false;
    const got = record.applied || {};
    return !same(asked.where, got.where) || !same(asked.balance, got.balance);
}
