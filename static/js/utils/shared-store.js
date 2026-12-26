/**
 * What the `store` record of a view says once it leaves this computer: in an exported figure, a downloaded panel set
 * and a copied link. A list of what goes, so a field added to the record later stays here until it is put on it.
 * No absolute path and no field names; the fingerprint keeps its digests, which is what a store is recognised by
 * (utils/view-store.js). annzarro/core/dataset_panel_sets.py shared_set does the same for the server's download.
 */

const FP_KEYS = ['v', 'n_obs', 'n_var', 'cells', 'genes', 'data', 'meta', 'groups'];
const ABSOLUTE = /^(?:\/|~|[A-Za-z]:[\\/]|\\\\)/;
const REMOTE = /^[a-z][a-z0-9+.-]*:\/\//i;

function _fileName(path) {
    const parts = String(path || '').replace(/\\/g, '/').replace(/\/+$/, '').split('/');
    return parts[parts.length - 1] || String(path || '');
}

const _local = (path) => typeof path === 'string' && !REMOTE.test(path) && ABSOLUTE.test(path);

function _only(object, keys) {
    return Object.fromEntries(keys.filter((key) => object[key] !== undefined).map((key) => [key, object[key]]));
}

/**
 * @param {Object} store - view.store
 * @param {{folder?: boolean}} [opts] - false: the file's name alone (a figure). True keeps the folders below the data
 *   directory, by which a store is found again; a store outside it is named by its file name and marked `outside`.
 * @returns {Object} a new record
 */
export function sharedStore(store, { folder = true } = {}) {
    if (!store || typeof store !== 'object') return store;
    const out = {};
    const away = _local(store.path);
    if (typeof store.path === 'string') out.path = !folder || away ? _fileName(store.path) : store.path;
    if (store.name !== undefined) out.name = store.name;
    if (folder) {
        const outside = away ? true : store.abs || REMOTE.test(store.path) ? false : store.outside;
        if (outside !== undefined) out.outside = outside;       // a relative path without `abs`: not known
    }
    if (store.fp && typeof store.fp === 'object') out.fp = _only(store.fp, FP_KEYS);
    return out;
}

/**
 * A panel set document as a file to hand on: no `datasetAbs`, a dataset outside the data directory by its file name,
 * and the view's store as sharedStore. The set given is not changed.
 */
export function sharedSetFile(doc) {
    if (!doc || typeof doc !== 'object') return doc;
    const out = { ...doc };
    delete out.datasetAbs;
    if (_local(out.dataset)) out.dataset = _fileName(out.dataset);
    if (out.view && typeof out.view === 'object' && out.view.store) out.view = { ...out.view, store: sharedStore(out.view.store) };
    return out;
}
