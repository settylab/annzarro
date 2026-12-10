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
    unselected: 'not selected'
});
