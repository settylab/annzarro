/**
 * Cells that share a name. A plot pairs points with cells by POSITION, but lookups by name (a table filter, the focused cell, an
 * axis written by name, the hover's row) take the FIRST position of a name, so with duplicate names every later duplicate silently
 * takes the first one's values. AnnData allows duplicate obs names (it only warns), so the data layer says so when it loads the
 * names, and says how many, once per dataset.
 */

/** How many names in `names` repeat an earlier one (0: all unique). Plain arrays of strings; anything else counts none. */
// export-unused-ok: the Node test (duplicate-names.test.mjs) drives it
export function duplicateCount(names) {
    if (!Array.isArray(names) || names.length < 2) return 0;
    const seen = new Set();
    let repeats = 0;
    for (const n of names) {
        if (seen.has(n)) repeats++; else seen.add(n);
    }
    return repeats;
}

const _told = new Set();

function _tell(datasetPath, repeats, total, notify) {
    if (!repeats || _told.has(datasetPath)) return repeats;
    _told.add(datasetPath);
    notify('Duplicate cell names',
        `${repeats.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} cell names repeat an earlier one. Lookups by name (table filters, the focused cell, names on hover) find the first cell of a name only, so values of the later ones can be shown for the wrong cell.`,
        'warning');
    return repeats;
}

/** Tell the user, once per dataset, that plain cell names repeat. `notify(title, text, severity)` is the app's notifier. */
// export-unused-ok: the Node test (duplicate-names.test.mjs) drives it
export function warnDuplicateNames(datasetPath, names, notify) {
    return _tell(datasetPath, duplicateCount(names), Array.isArray(names) ? names.length : 0, notify);
}

const _asked = new Set();

/**
 * Await `names` (a cell-name read) and hand them on unchanged, saying once per dataset if names repeat. Plain arrays are scanned
 * here (the cells shown). Names the page does not hold as an array (packed, or left on the server) are asked of the server ONCE PER
 * DATASET, whatever the answer and however many parts are stepped through (`probe`: a function that asks; the server counts the
 * whole obs index once and keeps it), in the background: the load does not wait for it. A dataset too large to check says so.
 */
export async function noteDuplicates(datasetPath, names, notify, probe = null) {
    const read = await names;
    if (Array.isArray(read)) warnDuplicateNames(datasetPath, read, notify);
    else if (probe && !_asked.has(datasetPath)) {
        _asked.add(datasetPath);
        Promise.resolve().then(probe).then((body) => {
            if (!body) return;
            if (body.known) _tell(datasetPath, body.repeats, body.n || 0, notify);
            else notify('Duplicate cell names: not checked', `Cell names are not checked for repeats above ${(body.limit || 0).toLocaleString('en-US')} cells (this dataset has ${(body.n || 0).toLocaleString('en-US')}). If names repeat, lookups by name find the first cell of a name only.`, 'info');
        }).catch(() => {});
    }
    return read;
}
