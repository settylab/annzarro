/** The labels of the kinds of gap that say more than their reason's (moved out of utils/coverage.js, which has no lines to spare). */
/** A label that says more than its reason's, for a gap of this kind. */
export const KIND_LABEL = Object.freeze({
    // a read or draw the browser had no memory for (isOutOfMemory)
    memory: 'the browser ran out of memory',
    mode: 'not available in large-plot mode',
    // the gene set panel's external services: ids a service does not know,
    // a request that failed, a request not made (species, limit, turned off)
    unmapped: 'not found by the service',
    request: 'request failed',
    unsupported: 'not covered by the service',
    'over-limit': "over the service's limit",
    disabled: 'external services are turned off',
    declined: 'not sent: declined for this service',
    // a derived source (a gene score, a grouping) whose value is not there: still on its way, or stopped (refused,
    // failed, cancelled, deleted, asks first); its notice says which. One the dataset truly lacks keeps UNAVAILABLE's.
    pending: 'not ready yet',
    stopped: 'not available',
    // a gene signature's banner: the dataset's genes that are not ticked ("5 of 3,000 genes selected")
    unselected: 'not selected',
    // points a plot leaves out beside the cells it shows: a line of its own
    points: (g) => g.detail,
    // a Count Plot's cells that are not counted, each with its own cause: the row says it in its detail, after the input's name
    ...Object.fromEntries(['no-group', 'no-value', 'not-positive', 'range', 'left-out', 'groups-off'].map((k) => [k, (g) => g.detail]))
});

/** What hides the points a table's filter leaves out: the filter, or that it is out of date (a closed table that does not know these cells). */
export const tableGap = (stats) => (stats.tableFilterStale
    ? ['table filter out of date', 'points the table did not have when it was closed, or that did not pass']
    : ['table filter', 'points not in the linked table']);

/** Short chip text per kind of hidden point (or a function of the gap); see `breakdown`. */
export const KIND_CHIP = Object.freeze({
    coords: 'no coordinates', table: (g) => g.source, nan: 'NaN hidden', outliers: 'outliers hidden', off: 'group off', unselected: 'not selected',
    unmapped: (g) => `not found in ${g.source || 'the service'}`,
    ...Object.fromEntries(['no-group', 'no-value', 'not-positive', 'range', 'left-out', 'groups-off'].map((k) => [k, (g) => g.detail]))
});

/** Order in which the breakdown lists reasons, as createFilterMask attributes them (a kind not listed takes the rank of none, 2). */
export const KIND_ORDER = Object.freeze({ outside: 0, coords: 1, '': 2, table: 3, nan: 4, outliers: 5, off: 6 });
