/**
 * Links across servers and apps (design-next/portable-links.md). Pure (no DOM, no fetch): the Node suite tests the very functions the
 * page runs.
 *
 * There is one link, the full share URL. Opened in a browser's address bar it opens on the server it names; pasted into "Open link…"
 * it opens on the server or app the user is in, and only its `dataset_path` and its view are read: scheme, host, port and path (a
 * proxy's base path, say) are the sender's and are dropped here, as text, with string operations. They never reach `fetch`, `location`
 * or an `href`.
 */
import { VIEW_SCHEMA_VERSION } from './deeplink.js';

/** The longest text taken for a link (characters). */
// export-unused-ok: the Open link dialog consumes it (slice B); the Node test holds it now
export const MAX_LINK_CHARS = 1000000;
/** The longest pasted panel set (characters of JSON text). */
// export-unused-ok: the Open link dialog consumes it (slice B); the Node test holds it now
export const MAX_PANEL_SET_CHARS = 8 * 1024 * 1024;

/** The words of a link that cannot be used (US spelling: they are interface strings). */
// export-unused-ok: the Open link dialog consumes it (slice B); the Node test holds it now
export const LINK_MESSAGES = Object.freeze({
    empty: 'Paste a link or a panel set.',
    unreadable: 'This is not a link or panel set AnnZarro can read.',
    cut: 'This link is cut short; its view cannot be read. Ask for it again, or for a panel set.',
    tooLong: (n) => `Too long to be a link (${Number(n).toLocaleString('en-US')} characters).`,
    noDataset: 'This link names no dataset, and none is open.'
});

const SCHEME = /^[a-z][a-z0-9+.-]*:\/\//i;
const PAYLOAD = /^(?:z\d+\.[A-Za-z0-9_-]+|eyJ[A-Za-z0-9_-]*)$/;

/** `text` without the quotes or angle brackets a chat or mail program puts round a link. */
function _unwrap(text) {
    let t = text.trim();
    for (;;) {
        const next = t.replace(/^[<"'`(“‘]+/, '').replace(/[>"'`)”’]+$/, '').trim();
        if (next === t) return t;
        t = next;
    }
}

/** The host of a URL's text, "" when it has none (a tail). String operations only. */
function _hostOf(url) {
    const m = /^[a-z][a-z0-9+.-]*:\/\/(?:[^/?#@]*@)?([^/?#]*)/i.exec(url);
    return m ? m[1] : '';
}

/**
 * What a pasted text is.
 *
 *   {kind: 'link', datasetPath: string|null, payload: string|null, host: string|null}
 *       a full share URL (any scheme, host, port or path prefix), a bare tail (`?dataset_path=…#view=…`, `dataset_path=…`, `#view=…`) or a
 *       bare payload (`z1.…`); other query and fragment parameters are not in the result
 *   {kind: 'panel-set', text}   JSON text that starts with `{`
 *   {kind: 'invalid', reason: 'empty'|'unreadable'|'too_long', message}
 *
 * Whitespace inside a link is removed: mail programs wrap long links.
 * @param {string} input
 * @returns {Object}
 */
// export-unused-ok: the Open link dialog and the share link consume it (slices B and E); the Node test holds it now
export function parseLinkText(input) {
    const raw = typeof input === 'string' ? input : '';
    if (!raw.trim()) return { kind: 'invalid', reason: 'empty', message: LINK_MESSAGES.empty };
    const head = raw.trim();
    if (head.startsWith('{')) {
        if (head.length > MAX_PANEL_SET_CHARS) return { kind: 'invalid', reason: 'too_long', message: LINK_MESSAGES.tooLong(head.length) };
        return { kind: 'panel-set', text: head };
    }
    if (raw.length > MAX_LINK_CHARS) return { kind: 'invalid', reason: 'too_long', message: LINK_MESSAGES.tooLong(raw.length) };
    const text = _unwrap(raw).replace(/\s+/g, '');
    if (!text || /[\u0000-\u001f]/.test(raw.replace(/[\t\r\n]/g, ''))) return { kind: 'invalid', reason: 'unreadable', message: LINK_MESSAGES.unreadable };
    let host = null;
    let query = '';
    let fragment = '';
    if (SCHEME.test(text)) {
        if (!/^https?:\/\//i.test(text)) return { kind: 'invalid', reason: 'unreadable', message: LINK_MESSAGES.unreadable };
        host = _hostOf(text) || null;
        const hash = text.indexOf('#');
        const before = hash < 0 ? text : text.slice(0, hash);
        fragment = hash < 0 ? '' : text.slice(hash + 1);
        const q = before.indexOf('?');
        query = q < 0 ? '' : before.slice(q + 1);
    } else if (PAYLOAD.test(text)) {
        return { kind: 'link', datasetPath: null, payload: text, host: null };
    } else if (/^[?#]/.test(text) || /^(?:dataset_path|view)=/.test(text)) {
        const hash = text.indexOf('#');
        const before = hash < 0 ? text : text.slice(0, hash);
        fragment = hash < 0 ? '' : text.slice(hash + 1);
        query = before.replace(/^\?/, '');
    } else {
        return { kind: 'invalid', reason: 'unreadable', message: LINK_MESSAGES.unreadable };
    }
    const q = new URLSearchParams(query);
    const f = new URLSearchParams(fragment);
    const datasetPath = q.get('dataset_path') || null;
    const payload = f.get('view') || q.get('view') || null;
    if (!datasetPath && !payload) return { kind: 'invalid', reason: 'unreadable', message: LINK_MESSAGES.unreadable };
    return { kind: 'link', datasetPath, payload, host };
}

const ABSOLUTE = /^(?:\/|[A-Za-z]:[\\/]|\\\\)/;
const REMOTE = /^[a-z][a-z0-9+.-]*:\/\//i;

/** The last path component of a local path (either separator), without a trailing slash. */
function _fileName(path) {
    const parts = String(path || '').replace(/\\/g, '/').replace(/\/+$/, '').split('/');
    return parts[parts.length - 1] || String(path || '');
}

/** Whether `path` is an absolute local path (not relative to a data directory, not a remote URL). */
// export-unused-ok: the Open link dialog and the share link consume it (slices B and E); the Node test holds it now
export function isAbsoluteLocalPath(path) {
    return typeof path === 'string' && !REMOTE.test(path) && ABSOLUTE.test(path);
}

/**
 * The link Share Link copies, without the sender's local paths: `view.store.abs` is dropped, and a store outside the data directory
 * (its path is absolute) is named by its file name in `dataset_path` and in `view.store.path`; a remote URL and a path relative to the
 * data directory are kept. The address bar keeps the full view (a refresh depends on it): only the copy is cleaned. Pure; the input is
 * not changed.
 * @param {Object} view - SessionManager.captureView()
 * @param {string} datasetPath
 * @returns {{view: Object, datasetPath: string}}
 */
// export-unused-ok: the Open link dialog and the share link consume it (slices B and E); the Node test holds it now
export function portableLink(view, datasetPath) {
    let path = datasetPath;
    if (isAbsoluteLocalPath(path)) path = _fileName(path);
    if (!view || typeof view !== 'object' || !view.store || typeof view.store !== 'object') return { view, datasetPath: path };
    const { abs, ...store } = view.store;       // eslint-disable-line no-unused-vars
    if (isAbsoluteLocalPath(store.path)) store.path = _fileName(store.path);
    return { view: { ...view, store }, datasetPath: path };
}

/**
 * The stores of the opener's own Recent list that a link's store may be: the ones with the saved file name.
 * @param {Array<{path: string, label?: string}>} recents
 * @param {string} name - the store's file name
 * @returns {string[]} their paths, newest first
 */
// export-unused-ok: the Open link dialog and the share link consume it (slices B and E); the Node test holds it now
export function recentsNamed(recents, name) {
    if (!name) return [];
    return (recents || []).filter(r => r && r.path && _fileName(r.path) === name).map(r => r.path);
}

/** A short summary of a view for the preview line: panel count (the layout's tiles) and the version it was saved with. */
// export-unused-ok: the Open link dialog and the share link consume it (slices B and E); the Node test holds it now
export function viewSummary(view, tileCount) {
    return {
        panels: Number.isFinite(tileCount) ? tileCount : 0,
        savedWith: view && typeof view.annzarro === 'string' ? view.annzarro : null,
        format: view && Number.isFinite(view.v) ? view.v : VIEW_SCHEMA_VERSION
    };
}
