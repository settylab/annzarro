/** What the dataset browser shows for a click that is being checked, and what it drops when the check says the dataset is gone. */

/**
 * Mark the row of `S.checking` busy (and no other), the details pane's Open button, and the status line.
 * @param {Object} S - the dialog's state (`checking`, `selected`)
 * @param {Object} o
 * @param {HTMLElement} o.table - the table's wrapper
 * @param {HTMLElement|null} o.open - the details pane's Open button
 * @param {HTMLElement} o.status - the status line
 * @param {(path: string) => string} o.label
 * @param {() => void} o.restoreStatus - says what the status line says when nothing is being checked
 */
export function paintChecking(S, { table, open, status, label, restoreStatus }) {
    const path = S.checking;
    for (const tr of table.querySelectorAll('tbody tr')) {
        const busy = !!path && tr.dataset.path === path;
        tr.classList.toggle('dsb-row-busy', busy);
        if (busy) tr.setAttribute('aria-busy', 'true');
        else tr.removeAttribute('aria-busy');
    }
    if (open) open.setAttribute('aria-busy', String(!!path && path === S.selected));
    if (path) status.textContent = `Checking ${label(path)}…`;
    else restoreStatus();
}

/** The dataset at `path` is gone: out of the listing, the description hits and the selection, and the notice says so. */
export function dropUnavailable(S, path) {
    S.listing.entries = S.listing.entries.filter(e => e.path !== path);
    S.listing.offset = S.listing.entries.length;
    if (S.text.hits && S.text.hits.results) S.text.hits.results = S.text.hits.results.filter(e => (e.path || e.rel_path) !== path);
    if (S.selected === path) S.selected = null;
    S.notice = 'That dataset is no longer available.';
}

/**
 * A restricted user's page is told no folder above a grant, so a link's absolute path cannot be cut back to a name relative to
 * the data directory: it is named by its last folder, which is all the page can know. Anything not absolute is returned as it is.
 */
export function lastFolderOfAbsolute(path) {
    if (!/^(\/|[A-Za-z]:[\\/])/.test(path)) return path;
    return path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || path;
}
