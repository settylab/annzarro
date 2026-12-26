/**
 * Deep-link view (de)serialization — the single source of truth for the
 * `?dataset_path=<path>#view=<payload>` grammar (and its legacy
 * `?dataset_path=<path>&view=<base64url(JSON)>` query form).
 *
 * Why the view rides in the fragment, compressed:
 *
 *   A full two-panel layout is several KB of JSON. In the query string it
 *   reaches gunicorn as part of the request line, which is capped at 4094 bytes
 *   ("Request Line is too large"), so the very links worth sharing were the
 *   ones that failed. The fragment never leaves the browser: no request-line
 *   limit, nothing in access logs, and the server only needs dataset_path
 *   anyway. Deflating the JSON first keeps links short enough to paste.
 *
 *   <payload> is either
 *     `z1.<base64url(deflate-raw(JSON))>`  — what share links carry, or
 *     `<base64url(JSON)>`                  — legacy/uncompressed (DoLiMap emits
 *                                            this; accepted indefinitely).
 *   `.` cannot occur in base64url, so the codec marker is unambiguous.
 *
 * Why this module exists, and why it is pure / isomorphic:
 *
 *   The deep-link `view` is the SAME serialization the layout manager already
 *   produces. `PanelManager.saveLayout()` emits a `{hierarchy, controlState,
 *   panelConfigs}` tree; `PanelManager.restoreLayout()` rebuilds the live DOM
 *   from exactly that tree. A deep link therefore carries that tree verbatim
 *   under a `layout` key, so "save current layout → shareable link" and "open
 *   link → reconstruct layout" are one round-trip, not two parallel code paths.
 *   Any layout the app can build is expressible as a link, and vice versa.
 *
 *   Everything here is pure (no DOM; only btoa/atob, Blob/Response and
 *   (De)CompressionStream, globals in browsers and Node alike; 'deflate-raw'
 *   needs Node ≥ 21.2, and older runtimes fall back to the legacy form). That lets the browser entrypoint (main.js) and
 *   the Node guard (tests/js/deeplink.test.mjs) import the identical encoder,
 *   decoder, and normalizer — author once, run in both. The co-located
 *   static/js/package.json (`"type":"module"`) is what lets Node load this bare
 *   `.js` as ESM; see that file.
 *
 * Schema (versioned so future evolutions don't break old links):
 *
 *   view = {
 *     v: 1,                                  // schema version (optional on input,
 *                                            //   always present after normalize)
 *     constants: {                           // global focus state (all optional)
 *       focusedGene, focusedCell, taxonomyId
 *     },
 *     store: { path, abs?, name, fp? },      // the store it was saved on and its
 *                                            //   fingerprint (utils/view-store.js)
 *     annzarro: '0.4.1',                     // the version that saved it
 *     description: '…',                      // optional: what the view shows; plain text, at most 2,000 characters
 *     subset: { n, seed, balance?, where? }  // the cells shown (utils/subset.js);
 *             | null                         //   null: every cell; absent: the
 *                                            //   server's default for the dataset
 *     sessionStyles: {                       // the session's default plot style, only the keys that
 *       'cell-plot': {…}, 'gene-plot': {…}   //   differ from built-in (utils/session-style.js); absent: none.
 *     },                                     //   Opening the link makes it the opener's default, so plots
 *                                            //   saved on Default (`styleDefault: true`) look as they did
 *     // ── preferred: a full layout tree ────────────────────────────────────
 *     layout: {                              // exactly what saveLayout() returns
 *       v: 1,
 *       hierarchy: [ <node>, … ],            // forest of split/tile/selector nodes
 *       controlState: { <tileId>: bool },    // per-panel controls visibility
 *       panelConfigs: { <tileId>: {…} }      // per-panel config (getConfig() shape)
 *     },
 *     // ── legacy / shorthand (still supported) ─────────────────────────────
 *     panels: [ { type, config, title }, … ] // flat list, no split/size control
 *   }
 *
 *   <node> :=
 *     { type: 'tile',     id: '<type>-<n>', controlsVisible?: bool, height?: px }
 *   | { type: 'selector' }
 *   | { type: 'split', direction: 'horizontal'|'vertical', height?: px,
 *       panes: [ {percentage, controlsVisible?}, … ],  // one per child; the shares sum to 100
 *       children: [ <node>, <node>, … ] }              // two or more (v: 2 when more than two)
 *
 *   `height` is read on top-level nodes only: the panel row's height; missing, the default. A split never nests in a split
 *   of its own direction and a stacked split is never a row: loading (normalizeView) puts older layouts in that form.
 *
 *   A tile's panel TYPE is encoded in its id prefix (`cell-plot-1718…` → type
 *   `cell-plot`), matching how restoreLayout derives it — see panelTypeFromTileId.
 *
 * A link may carry `layout` OR `panels` (or neither — a bare dataset open).
 * If both are present, `layout` wins; `panels` is the simple/legacy shorthand.
 */

import { normalizeViewSubset, unreadSubset } from './subset.js';
import { remapReferences } from './panel-references.js';
import { savedLayout } from './layout-tree.js';
import { cleanDescription } from './set-description.js';

/** Current deep-link `view` schema version (what this build reads; a view is written 2 only with a split of three or more). */
export const VIEW_SCHEMA_VERSION = 2;

/**
 * Encode a `view` object to legacy, uncompressed base64url JSON (the original
 * `?view=` form). Share links go through encodeViewPayload; this remains the
 * fallback for runtimes without 'deflate-raw' and the format DoLiMap emits.
 * Inverse of {@link decodeView}. UTF-8 safe (gene symbols may be non-ASCII).
 * @param {Object} view
 * @returns {string} base64url (RFC 4648 §5: '-'/'_' for '+'/'/', no padding)
 */
export function encodeView(view) {
    const json = JSON.stringify(view);
    // encodeURIComponent → %XX escapes for every non-ASCII byte; unescape turns
    // those into a binary (Latin-1) string btoa can digest. Mirror of decodeView.
    const b64 = btoa(unescape(encodeURIComponent(json)));
    return b64.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/**
 * Decode the base64url string from `?view=` back into a `view` object.
 * Inverse of {@link encodeView}.
 * @param {string} b64url
 * @returns {Object}
 */
export function decodeView(b64url) {
    let b64 = b64url.replace(/-/g, '+').replace(/_/g, '/');
    while (b64.length % 4) b64 += '=';
    return JSON.parse(decodeURIComponent(escape(atob(b64))));
}

/** Codec marker for a deflate-raw compressed payload. Bump on a format change. */
export const COMPRESSED_PREFIX = 'z1.';

function _bytesToBase64url(bytes) {
    // Chunked so a large payload cannot overflow fromCharCode's argument limit.
    let bin = '';
    for (let i = 0; i < bytes.length; i += 0x8000) {
        bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function _base64urlToBytes(b64url) {
    let b64 = b64url.replace(/-/g, '+').replace(/_/g, '/');
    while (b64.length % 4) b64 += '=';
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
}

/** The most an inflated view may be: a link is untrusted text, and a deflate bomb is cut off while it streams (not after it is allocated). */
export const MAX_VIEW_BYTES = 8 * 1024 * 1024;

/**
 * A payload that cannot be read, with a `code` the interface words: `too_large` (it inflates past the cap), `newer` (a codec or view format
 * this version does not know), `cut` (it does not decode: cut short by a mail program, say), `no_decompression` (this browser cannot inflate).
 */
export class ViewPayloadError extends Error {
    constructor(code, message) {
        super(message);
        this.name = 'ViewPayloadError';
        this.code = code;
    }
}

async function _pipe(bytes, transform, limit = Infinity) {
    const stream = new Blob([bytes]).stream().pipeThrough(transform);
    const reader = stream.getReader();
    const chunks = [];
    let total = 0;
    for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        total += value.length;
        if (total > limit) {
            await reader.cancel().catch(() => {});
            throw new ViewPayloadError('too_large', `The view is larger than ${Math.round(limit / 1048576)} MB once unpacked.`);
        }
        chunks.push(value);
    }
    const out = new Uint8Array(total);
    let at = 0;
    for (const chunk of chunks) { out.set(chunk, at); at += chunk.length; }
    return out;
}

/**
 * Can this runtime produce compressed payloads? Older browsers and Node < 21.2
 * lack 'deflate-raw'; encodeViewPayload then emits the legacy form, which every
 * build can read, rather than failing to share at all.
 * @returns {boolean}
 */
export function compressionSupported() {
    if (typeof CompressionStream !== 'function') return false;
    try {
        new CompressionStream('deflate-raw');
        return true;
    } catch {
        return false;
    }
}

/**
 * Encode a `view` to the payload carried in `#view=`: compressed when the
 * runtime can, legacy base64url JSON otherwise. Inverse of decodeViewPayload.
 * @param {Object} view
 * @returns {Promise<string>}
 */
export async function encodeViewPayload(view) {
    if (!compressionSupported()) return encodeView(view);
    const json = new TextEncoder().encode(JSON.stringify(view));
    const deflated = await _pipe(json, new CompressionStream('deflate-raw'));
    return COMPRESSED_PREFIX + _bytesToBase64url(deflated);
}

/** The wording of a view format this version cannot read (`v` a number, or a codec's name). */
export function newerFormatMessage(what) {
    return `This link needs a newer AnnZarro (it uses ${what}; this version reads view format ${VIEW_SCHEMA_VERSION}).`;
}

/**
 * Decode either payload form: compressed `z1.…` or legacy base64url JSON. A codec this version does not know (`z2.…`) is refused with
 * a ViewPayloadError of code `newer`; an inflated view over `maxBytes` with code `too_large`; one that does not decode with code `cut`.
 * @param {string} payload
 * @param {{maxBytes?: number}} [options]
 * @returns {Promise<Object>}
 */
export async function decodeViewPayload(payload, { maxBytes = MAX_VIEW_BYTES } = {}) {
    const text = String(payload);
    const codec = /^z(\d+)\./.exec(text);
    if (codec && `z${codec[1]}.` !== COMPRESSED_PREFIX) throw new ViewPayloadError('newer', newerFormatMessage(`link format z${codec[1]}`));
    if (!text.startsWith(COMPRESSED_PREFIX)) {
        if (text.length > maxBytes) throw new ViewPayloadError('too_large', 'The view is too large.');
        try { return decodeView(text); } catch { throw new ViewPayloadError('cut', 'The view cannot be read.'); }
    }
    if (typeof DecompressionStream !== 'function') {
        throw new ViewPayloadError('no_decompression', 'This browser cannot decompress shared views (no DecompressionStream).');
    }
    try {
        const bytes = _base64urlToBytes(text.slice(COMPRESSED_PREFIX.length));
        const inflated = await _pipe(bytes, new DecompressionStream('deflate-raw'), maxBytes);
        return JSON.parse(new TextDecoder().decode(inflated));
    } catch (error) {
        if (error instanceof ViewPayloadError) throw error;
        throw new ViewPayloadError('cut', 'The view cannot be read.');
    }
}

/**
 * The message when a view's own format is newer than this version's (`v` above VIEW_SCHEMA_VERSION), else null. normalizeView keeps `v`
 * as it is; the callers that open a view ask this first.
 * @param {Object|null} view
 * @returns {string|null}
 */
export function newerViewMessage(view) {
    return view && typeof view === 'object' && Number.isFinite(view.v) && view.v > VIEW_SCHEMA_VERSION ? newerFormatMessage(`view format ${view.v}`) : null;
}

/**
 * Pull the deep-link parts out of a location's `search` and `hash`. Pure, so
 * the boot path and the tests read URLs the same way. The fragment wins over
 * the legacy `?view=` query form if a URL somehow carries both.
 * @param {{search: string, hash: string}} loc - window.location or a URL
 * @returns {{datasetPath: string, payload: string|null}|null} null when there
 *          is no dataset_path (a normal, non-deep-link boot)
 */
export function parseDeepLinkLocation(loc) {
    const query = new URLSearchParams(loc.search || '');
    const datasetPath = query.get('dataset_path');
    if (!datasetPath) return null;
    const fragment = new URLSearchParams((loc.hash || '').replace(/^#/, ''));
    const payload = fragment.get('view') || query.get('view') || null;
    return { datasetPath, payload };
}

/**
 * Assemble a shareable URL: dataset_path in the query (the server needs it and
 * it is short), the view payload in the fragment (long, and browser-only).
 * @param {string} base - origin + pathname, e.g. 'https://host/annzarro/'
 * @param {string} datasetPath
 * @param {string|null} payload - from encodeViewPayload
 * @returns {string}
 */
export function buildDeepLinkUrl(base, datasetPath, payload) {
    const url = new URL(base);
    url.search = '';
    url.searchParams.set('dataset_path', datasetPath);
    url.hash = payload ? 'view=' + payload : '';
    return url.toString();
}

/**
 * The address-bar URL for the current view, keeping every other query
 * parameter (and any other fragment parameter) as the page was opened with.
 * `dataset_path` always names the open store, with or without panels, and
 * goes with no dataset open. The legacy `?view=` is dropped; with a payload
 * `#view=` carries it, without one (no panel open) the `view` is removed, so
 * the address is the clean link that opens the blank dashboard of that
 * dataset. Pure, so the browser and the tests agree.
 * @param {string} href - the current location.href
 * @param {string|null} datasetPath - the open store; empty with none open
 * @param {string|null} payload - from encodeViewPayload; null for a clean link
 * @returns {string|null} path + query + fragment to replace the URL with, or
 *          null when it already is that
 */
export function syncedLocation(href, datasetPath, payload) {
    const url = new URL(href);
    const before = url.pathname + url.search + url.hash;
    url.searchParams.delete('view');
    const fragment = new URLSearchParams(url.hash.replace(/^#/, ''));
    if (datasetPath) url.searchParams.set('dataset_path', datasetPath);
    else if (!payload) url.searchParams.delete('dataset_path');
    if (payload) fragment.set('view', payload);
    else fragment.delete('view');
    // base64url (A-Z a-z 0-9 - _ and the prefix's dot) is left alone by URLSearchParams
    url.hash = fragment.toString();
    const after = url.pathname + url.search + url.hash;
    return after === before ? null : after;
}

/**
 * Derive a panel TYPE from a tile id. The id is `<type>-<timestamp>`, so the
 * type is everything before the final dash. Single source of truth shared with
 * PanelManager.restoreLayout, so the encode side and the restore side can never
 * disagree on how an id maps to a registered panel type.
 * @param {string} tileId
 * @returns {string}
 */
export function panelTypeFromTileId(tileId) {
    const parts = String(tileId).split('-');
    return parts.slice(0, -1).join('-');
}

/**
 * Walk a hierarchy forest and collect every tile id in document order.
 * Shared with restoreLayout so "which panels does this tree open" has one
 * definition. Tolerant of malformed nodes (skips anything unrecognized).
 * @param {Array<Object>} hierarchy
 * @returns {string[]} tile ids
 */
export function collectTileIds(hierarchy) {
    const ids = [];
    const visit = (node) => {
        if (!node || typeof node !== 'object') return;
        if (node.type === 'tile' && node.id) {
            ids.push(node.id);
        } else if (node.type === 'split' && Array.isArray(node.children)) {
            node.children.forEach(visit);
        }
    };
    (Array.isArray(hierarchy) ? hierarchy : []).forEach(visit);
    return ids;
}

/**
 * Does this layout tree open at least one panel? A `layout` whose hierarchy is
 * all selectors/empty materializes nothing — the caller must fall back to the
 * Welcome tile rather than restore an empty shell.
 * @param {Object} layout
 * @returns {boolean}
 */
export function layoutHasPanels(layout) {
    return !!(layout && collectTileIds(layout.hierarchy).length > 0);
}

/**
 * Normalize a decoded `view` into the canonical, version-stamped shape the boot
 * path consumes. Idempotent. Never throws on a structurally-odd input — it
 * coerces to safe defaults so a slightly-off link degrades (e.g. to "just open
 * the dataset") instead of hanging the boot. Unknown future `v` values are
 * passed through untouched so a newer link opened by an older build fails soft.
 * @param {Object|null} view
 * @returns {Object|null} canonical view, or null if there is nothing to apply
 */
export function normalizeView(view) {
    if (!view || typeof view !== 'object') return null;

    const out = { v: typeof view.v === 'number' ? view.v : VIEW_SCHEMA_VERSION };

    if (view.constants && typeof view.constants === 'object') {
        out.constants = view.constants;
    }

    // Which store it was saved on and with which AnnZarro (utils/view-store.js)
    if (view.store && typeof view.store === 'object' && typeof view.store.path === 'string') {
        out.store = view.store;
    }
    if (typeof view.annzarro === 'string') out.annzarro = view.annzarro;
    if (cleanDescription(view.description)) out.description = cleanDescription(view.description);      // the set's words: text, cut

    // The session's default plot style (utils/session-style.js): kept as it is, cleaned where it is applied
    if (view.sessionStyles && typeof view.sessionStyles === 'object' && !Array.isArray(view.sessionStyles)) {
        out.sessionStyles = view.sessionStyles;
    }

    // Absent stays absent (the dataset's default); a malformed subset is
    // dropped rather than failing the whole link.
    const subset = normalizeViewSubset(view.subset);
    if (subset !== undefined) out.subset = subset;
    const unread = unreadSubset(view.subset) || view.filterUnread;      // what was dropped is said once the view is open
    if (unread === 'all' || unread === 'part') out.filterUnread = unread;

    // Prefer the layout tree (in normal form), if it opens a panel; an empty or chooser-only one falls through to the Welcome screen.
    if (view.layout && typeof view.layout === 'object' && layoutHasPanels(view.layout)) {
        out.layout = Array.isArray(view.layout.hierarchy) ? { ...view.layout, hierarchy: savedLayout(view.layout.hierarchy) } : view.layout;
    } else if (Array.isArray(view.panels)) {
        out.panels = view.panels;
    }

    return out;
}

/**
 * Panel sets carry the SAME view a share link does.
 *
 * A saved panel set used to hold only `panelConfigs`, and loading one merely
 * registered those panels as closed: no dataset, no focus, no split layout,
 * so "Load panel set" did not bring back the view that was saved. A panel set
 * now stores `view` (exactly the object a share link encodes: constants plus
 * PanelManager.saveLayout()) next to the fields older readers know, and
 * loading it goes through the deep-link path.
 *
 *   panelSet = {
 *     name, timestamp, dataset, datasetName,
 *     constants,                     // kept for older AnnZarro and previews
 *     panelConfigs: { <id>: {id, type, title, config, isSelectionTile} },
 *     view: { v, constants, layout } // what share links carry; preferred
 *   }
 *
 * Files without `view` (every set saved before this) still load: their open
 * panels are laid out in rows of two, and panels whose config says
 * `active: false` (closed when saved) come back closed.
 */

/**
 * A layout hierarchy for panels that have no saved arrangement: rows of
 * two side by side, rows stacked with equal heights.
 * @param {string[]} ids
 * @returns {Array} hierarchy (empty for no ids)
 */
export function defaultHierarchy(ids) {
    const tile = id => ({ type: 'tile', id });
    const rows = [];
    for (let i = 0; i < ids.length; i += 2) {
        rows.push(i + 1 < ids.length
            ? { type: 'split', direction: 'horizontal',
                panes: [{ percentage: 50 }, { percentage: 50 }],
                children: [tile(ids[i]), tile(ids[i + 1])] }
            : tile(ids[i]));
    }
    const stack = (list) => {
        if (list.length === 1) return list[0];
        const first = Math.round(100 / list.length);
        return { type: 'split', direction: 'vertical',
            panes: [{ percentage: first }, { percentage: 100 - first }],
            children: [list[0], stack(list.slice(1))] };
    };
    return rows.length ? [stack(rows)] : [];
}

/**
 * Turn a stored panel set (any version) into what the deep-link path applies.
 * @param {Object} panelSet
 * @returns {{datasetPath: string|null, view: Object,
 *            closedPanels: Array<{id: string, type: string, config: Object}>,
 *            legacy: boolean}|null}
 */
export function panelSetToView(panelSet) {
    if (!panelSet || typeof panelSet !== 'object') return null;
    const datasetPath = panelSet.dataset || null;
    const constants = panelSet.constants && typeof panelSet.constants === 'object'
        ? panelSet.constants : undefined;

    if (panelSet.view && typeof panelSet.view === 'object') {
        const view = normalizeView(panelSet.view) || { v: VIEW_SCHEMA_VERSION };
        if (!view.constants && constants) view.constants = constants;
        // Panels that existed but were closed when the set was saved are in
        // layout.panelConfigs without a tile; they come back closed.
        const all = (panelSet.view.layout && panelSet.view.layout.panelConfigs) || {};
        const open = new Set(view.layout ? collectTileIds(view.layout.hierarchy) : []);
        const closedPanels = Object.entries(all)
            .filter(([id]) => !open.has(id))
            .map(([id, config]) => ({ id, type: panelTypeFromTileId(id), config: { ...config, id } }));
        return { datasetPath, view, closedPanels, legacy: false };
    }

    // Legacy: panelConfigs only.
    const entries = Object.entries(panelSet.panelConfigs || {})
        .filter(([, p]) => p && !p.isSelectionTile && p.type)
        .map(([key, p]) => {
            const id = (p.config && p.config.id) || p.id || key;
            const config = { ...(p.config || {}), id };
            if (!config.title && p.title) config.title = p.title;
            return { id, type: p.type, config };
        });
    // A tile id must start with its type: restoreLayout derives the type from it.
    const opened = entries.filter(e => e.config.active !== false && e.id.startsWith(e.type + '-'));
    const closedPanels = entries.filter(e => !opened.includes(e));
    const view = { v: VIEW_SCHEMA_VERSION };
    if (constants) view.constants = constants;
    if (opened.length) {
        const panelConfigs = {};
        opened.forEach(e => { panelConfigs[e.id] = e.config; });
        view.layout = {
            v: VIEW_SCHEMA_VERSION,
            hierarchy: defaultHierarchy(opened.map(e => e.id)),
            controlState: {},
            panelConfigs
        };
    }
    return { datasetPath, view, closedPanels, legacy: true };
}

/**
 * The same plan with every panel closed: what loading a panel set the user
 * chose applies. Opening every panel of a large set at once could overload
 * the machine, so the set's dataset, subset and focus are restored and each
 * of its panels is listed closed with its full config, open ones first in
 * layout order; the user reopens the ones wanted. The set's own view is kept
 * as `savedView` (null when it opens no panel), so "Open saved layout" can
 * apply it later exactly as a share link would. A share link applies its
 * view as is and never comes here.
 * @param {{datasetPath: string|null, view: Object, closedPanels: Array, legacy: boolean}|null} plan
 * @returns {Object|null} a new plan, with `savedView` and `savedCount` (its
 *   panels); the input is not changed
 */
export function closePlanPanels(plan) {
    if (!plan) return plan;
    const view = { ...(plan.view || {}) };
    const opened = [];
    if (view.layout) {
        const configs = view.layout.panelConfigs || {};
        collectTileIds(view.layout.hierarchy).forEach(id =>
            opened.push({ id, type: panelTypeFromTileId(id), config: { ...(configs[id] || {}), id } }));
    }
    // the legacy flat list (a hand-written view): its panels may have no id
    (Array.isArray(view.panels) ? view.panels : []).forEach(panel => {
        const type = String(panel.type || '').replace(/_/g, '-');
        const config = { ...(panel.config || {}) };
        if (panel.title && !config.title) config.title = panel.title;
        opened.push({ id: config.id || null, type, config });
    });
    delete view.layout;
    delete view.panels;
    return { ...plan, view, closedPanels: [...opened, ...(plan.closedPanels || [])],
             savedView: opened.length ? plan.view : null, savedCount: opened.length };
}

/**
 * The panels of a plan, ready to add to the closed list beside the panels
 * already there ("Add to closed panels"): every panel of the set, open ones
 * first in layout order, each with its full config. An id that is taken (or
 * repeated) gets a fresh one from `freshId`, and references between the
 * set's own panels (a plot's tableFilter) follow the rename, so they stay
 * inside the set instead of landing on an open panel with the old id.
 * @param {Object|null} plan - from panelSetToView
 * @param {(id: string) => boolean} isTaken - is this id in use already?
 * @param {(type: string) => string} freshId - a new id for a panel of this type
 * @returns {Array<{type: string, config: Object}>} configs are copies
 */
export function panelsToAdd(plan, isTaken, freshId) {
    if (!plan) return [];
    const used = new Set();
    const idMap = new Map();
    const added = closePlanPanels(plan).closedPanels.map(p => {
        const config = JSON.parse(JSON.stringify(p.config || {}));
        let id = p.id || config.id;
        if (!id || isTaken(id) || used.has(id)) {
            let fresh;
            do { fresh = freshId(p.type); } while (isTaken(fresh) || used.has(fresh));
            if (id && !idMap.has(id)) idMap.set(id, fresh);
            id = fresh;
        }
        used.add(id);
        config.id = id;
        return { type: p.type, config };
    });
    remapPanelReferences(added.map(p => p.config), idMap);
    return added;
}

/**
 * Rewrite references between panels after ids changed: every reference a panel type declares
 * (utils/panel-references.js) follows its panel, so a plot's `tableFilter`, its axis, colour and hover
 * sources, a table's score columns with the filter conditions that name them, and the references of
 * every panel type added later stay inside the set they came with.
 * @param {Object[]} configs - panel configs, rewritten in place
 * @param {Map<string,string>|Object} idMap - old id -> new id
 * @returns {Object[]} the same configs
 */
export function remapPanelReferences(configs, idMap) {
    return remapReferences(configs, idMap);
}

/**
 * Config keys that describe what a panel currently SHOWS, not how it is set
 * up. A table's `currentEntries` is the row index of every row passing its
 * filter (a getter over the live DataTable): an unfiltered 8,090-row table
 * put 8,090 numbers into every share link (a 25,340-character URL) and
 * panel set. They are recomputed when the panel loads.
 */
export const DERIVED_CONFIG_KEYS = ['currentEntries', 'filteredCells', 'closedSelection'];

/**
 * A copy of a panel config without its derived state, for serialization.
 * @param {Object} config
 * @returns {Object}
 */
export function serializableConfig(config) {
    const out = {};
    // the keys first: a derived value (a table's row list) is not read only to be left out
    for (const key of Object.keys(config || {})) {
        if (!DERIVED_CONFIG_KEYS.includes(key)) out[key] = config[key];
    }
    return out;
}

/**
 * Whether two dataset paths name the same store. A panel set or link may name it relative to the server's data directory
 * ('bm_aging.zarr') while the open one is absolute ('/data/bm_aging.zarr'): paths are resolved through the /datasets listing
 * (path, rel_path, name), else compared after normalising slashes, a relative path matching the end of an absolute one.
 * @param {string} a
 * @param {string} b
 * @param {Array<{path: string, rel_path?: string, name?: string}>} [listing]
 * @returns {boolean}
 */
export function sameDatasetPath(a, b, listing = []) {
    if (!a || !b) return false;
    const norm = (p) => String(p).replace(/\\/g, '/').replace(/\/+/g, '/').replace(/^\.\//, '').replace(/\/+$/, '');
    const resolve = (p) => {
        const n = norm(p);
        const hit = (listing || []).find(d => d && (norm(d.path || '') === n || norm(d.rel_path || '') === n || (d.name && norm(d.name) === n)));
        return hit ? norm(hit.path) : n;
    };
    const ra = resolve(a), rb = resolve(b);
    if (ra === rb) return true;
    const isAbs = (p) => p.startsWith('/') || /^[A-Za-z]:\//.test(p) || p.includes('://');
    if (isAbs(ra) !== isAbs(rb)) {
        const [abs, rel] = isAbs(ra) ? [ra, rb] : [rb, ra];
        return !rel.includes('://') && abs.endsWith('/' + rel);
    }
    return false;
}
