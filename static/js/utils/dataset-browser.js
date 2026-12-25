/**
 * The dataset browser: the one dialog every way of choosing a dataset goes
 * through (#dataset-browser in templates/index.html). The logic that needs no
 * DOM is in dataset-browser-model.js and dataset-picker.js; main.js decides
 * what choosing a dataset does (`onChoose`) and supplies what the dialog reads
 * from the application (`services`).
 *
 * Layout: places (Recent, Pinned, the data directory and the admin roots, or a
 * restricted user's grants, Remote) | breadcrumb that turns into a path/URL
 * field | a native, sortable table | the details pane.
 *
 * Keyboard: the table is one tab stop with roving focus on the name buttons
 * (Up, Down, Home, End, PageUp, PageDown move; Enter opens, a folder is
 * entered; Left or Backspace goes to the parent folder, Right enters a
 * folder; printable keys do type-ahead on the names; `/` returns to the
 * search field; Alt+D toggles the search of descriptions; Ctrl or Cmd+L edits the path). Clicking a name opens it,
 * clicking elsewhere in a row selects it and fills the details pane. In the mode `several` (dataset-browser-several.js) the name ticks
 * instead: Space, Enter or a click; nothing is opened, and paths, URLs, remote stores and the desktop's own dialog are not offered.
 *
 * services (everything the dialog reads from the application):
 *   urls            {folder, search, details, lookup, textSearch}
 *   textSearchAllowed() Promise of whether the policy lets this user search the descriptions (false hides the toggle)
 *   infoLoader      the loader of utils/dataset-info.js (attribution, README, structure of a dataset), or null
 *   me()            Promise of auth/me (null when it cannot be read)
 *   stored()        {recents, pins}: [{path, label, openedAt|pinnedAt}], newest first (the user is known)
 *   listings        the cache of utils/dataset-listing-cache.js (listings read before, shown at once while fresh ones are read), or null
 *   lookup(paths, {signal}) Promise of the server's answer for those paths (POST /datasets/lookup)
 *   togglePin(item) true when the item is now pinned
 *   probe(path)     Promise of probeStore(path)
 *   candidates(saved, {signal}) Promise of the data directory's stores with `match` against the saved store (asked only for a view being given a dataset)
 *   currentPath()   the dataset open now, or null
 *   usedKeys()      the keys the open panels use ([{key, kind}]); reads no network, none while a dataset is opening
 *   label(path)     how the interface names a dataset (relative to the data directory)
 *   nativeOpen      the desktop app's `openDatasetDialog(which)` (a function), or null
 *   nativeKinds     [undefined] where one dialog takes a file or a folder, ['h5ad', 'zarr'] where two buttons are needed
 *   isDesktop       whether this is the desktop app
 *   localMode       whether this server belongs to the one user at it
 *   copy(text)      Promise of copying text to the clipboard
 *   shortcut        {open, path} the platform's names of the chords ("Ctrl+O")
 */
import {
    pathFieldWording, splitByRanges, basename
} from './dataset-picker.js';
import { recentEntries, userKey } from './dataset-recents.js';
import { listingId } from './dataset-listing-cache.js';
import { isAbort } from './load-scope.js';
import { createRequestScope, getJson, timedOut } from './dataset-browser-requests.js';
import { createChooser } from './dataset-browser-choose.js';
import { configureNative } from './dataset-browser-native.js';
import { dropUnavailable, lastFolderOfAbsolute, paintChecking as paintBusy } from './dataset-browser-busy.js';
import { COUNTS_CAP_MS, carryUnreadable, countCellText, countCellTitle, fillPending, forCache } from './dataset-browser-counts.js';
import { notAvailableWords } from './no-dataset-screen.js';
import { drawAbout, drawReadme, drawStructure, showError, showLoading, endLoading, showPart } from './dataset-info.js';
import {
    COLUMNS, SERVER_SORTS, FORMAT_CHIPS, CELL_BANDS, MODIFIED_BANDS,
    applyFilters, emptyFilters, filtersActive, searchRows, sortRows, ariaSort, nextSort, typeAheadIndex,
    buildPlaces, breadcrumbs, matchBadge, matchesView, rowDescription, countLabel, dateLabel, dateTimeLabel,
    openedLabel, formatLabel, countSummary, isRemote, missingKeys,
    TEXT_SECTION, snippetParts, textSection, MATCH_CHIP, queryTerms, termRanges, indexLine, moreLabel,
    FIELD_KINDS, TEXT_TOGGLE, fieldLines, showFieldTarget, showFieldLabel, openDatasetHit, withOpenHit, withFieldHits,
    searchPlaceholder, noHitText
} from './dataset-browser-model.js';
import { showStructureSearch } from './dataset-info-dialog.js';
import { createBar, createTicks, sharedNames } from './dataset-browser-several.js';

const PAGE = 200;
const DETAILS_DELAY_MS = 400;
const SEARCH_DELAY_MS = 300;
const TYPE_AHEAD_MS = 700;

const FILTER_SELECTS = {
    format: { label: 'Format', options: FORMAT_CHIPS.map(c => [c.key, c.label]) },
    cells: { label: 'Cells', options: CELL_BANDS.map(b => [b.key, b.label]) },
    modified: { label: 'Modified', options: MODIFIED_BANDS.map(b => [b.key, b.label]) }
};

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null && text !== '') node.textContent = text;
    return node;
}

/** Append `text` to `parent`, in <mark> where `ranges` say, with a <wbr> after each / _ . - so long names wrap there first. */
function appendWrapped(parent, text, ranges = []) {
    for (const part of splitByRanges(text, ranges)) {
        const holder = part.hit ? document.createElement('mark') : parent;
        for (const piece of part.text.split(/(?<=[/_.-])/)) {
            holder.appendChild(document.createTextNode(piece));
            holder.appendChild(document.createElement('wbr'));
        }
        if (part.hit) parent.appendChild(holder);
    }
}

/** Append `text` to `parent`, in <mark> where the snippet's highlights say (text nodes only, never markup). */
function appendSnippet(parent, snippet) {
    for (const part of snippetParts(snippet)) {
        if (part.hit) parent.appendChild(el('mark', null, part.text));
        else parent.appendChild(document.createTextNode(part.text));
    }
}

/** Mark every place the terms occur in the text of `container` and bring the first into view. */
function markTerms(container, terms) {
    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node);
    let first = null;
    let marks = 0;
    for (const node of nodes) {
        if (marks >= 200) break;
        const text = node.nodeValue;
        const ranges = termRanges(text, terms);
        if (!ranges.length) continue;
        const pieces = document.createDocumentFragment();
        let at = 0;
        for (const [from, to] of ranges) {
            if (from > at) pieces.appendChild(document.createTextNode(text.slice(at, from)));
            const mark = el('mark', 'dsi-mark', text.slice(from, to));
            pieces.appendChild(mark);
            first = first || mark;
            marks++;
            at = to;
        }
        if (at < text.length) pieces.appendChild(document.createTextNode(text.slice(at)));
        node.parentNode.replaceChild(pieces, node);
    }
    if (first) first.scrollIntoView({ block: 'center' });
}

/** Where a text hit matched, in a word or two. */
function fieldLabel(field) {
    return field === 'readme' ? 'README' : String(field || '').replace(/_/g, ' ');
}

function formatBytes(n) {
    if (!Number.isFinite(n)) return '';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    let v = n;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${v >= 10 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
}

/** Whether typed text names a place on disk or a URL (offered as "Open <path>"), not a search for a name. */
export function looksLikePath(text) {
    const t = String(text || '').trim();
    return isRemote(t) || /^(\/|~\/|\.\.?\/|[A-Za-z]:[\\/])/.test(t);
}

/**
 * @param {Object} services - see the file's header
 * @returns {{open: Function, close: Function, isOpen: () => boolean}}
 */
export function createDatasetBrowser(services) {
    const root = document.getElementById('dataset-browser');
    const $ = id => document.getElementById(id);
    const dom = {
        title: $('dataset-browser-title'), banner: $('dataset-browser-banner'), search: $('dsb-search'), regex: $('dsb-regex'),
        searchError: $('dsb-search-error'), chips: $('dsb-chips'), places: $('dsb-places'), placesSelect: $('dsb-places-select'),
        crumbs: $('dsb-crumbs'), pathForm: $('dsb-pathform'), path: $('dsb-path'), pathOpen: $('dsb-path-open'),
        pathLabel: $('dsb-path-label'), refresh: $('dsb-refresh'), refreshText: $('dsb-refresh-text'), refreshNote: $('dsb-refresh-note'), pathError: $('dsb-path-error'), tableWrap: $('dsb-table-wrap'), details: $('dsb-details'),
        status: $('dsb-status'), native: $('dsb-open-native'), text: $('dsb-text'),
        textState: $('dsb-text-state'), pathbar: $('dsb-pathbar'), hintPath: $('dsb-hint-path')
    };
    if (!root) return { open: async () => null, close() {}, isOpen: () => false };
    const modal = bootstrap.Modal.getOrCreateInstance(root);

    let S = null;                 // the state of the dialog while it is open
    let closing = false;
    let hiddenPromise = null;      // while the dialog is closing: settles when it has closed
    let returnFocus = null;
    let detailsTimer = null;
    let searchTimer = null;
    let textTimer = null;
    let typeBuffer = '';
    let typeTimer = null;
    let statusTimer = null;
    const detailsCache = new Map();   // `${path}|${check}` -> body

    // ---- state ---------------------------------------------------------------------------

    function freshState(options) {
        return {
            mode: options.mode || 'change',
            pending: options.pending || null,
            onChoose: options.onChoose,
            ticks: options.several ? createTicks(options.several) : null,
            bar: null,                     // the bar below the table, with `ticks`
            me: null,
            places: [],
            placeId: 'root',
            folderRoot: '',                // the folder the place starts at
            folder: '',                    // the folder shown ('' = the place's root listing)
            listing: { entries: [], total: 0, more: false, offset: 0, loading: false, error: null, parent: null, rel: '', folder: '', stale: false },
            rootEntries: [],
            recents: [], pinsList: [],
            matchOf: new Map(),            // path -> entry with `match` (the stores like the view's)
            query: options.query || '',
            regex: false,
            textAllowed: false,            // the policy lets this user search the descriptions
            textOn: true,                  // the toggle
            text: { hits: null, index: null },     // hits: {key, results, more, partial, error, loadingMore}; index: the server's `index`
            textSearching: null,
            structureAsked: new Set(),     // the open datasets whose structure was asked for, for the field names (SCH-14)
            openHit: null,                 // {path, query, structure, hit}: the open dataset's entry for this query, kept until one changes
            filters: emptyFilters(),
            sort: null,                    // null: the default of the place
            limit: PAGE,
            remote: null,                  // the server's search: {key, entries, truncated, error}
            selected: null,
            focus: null,
            used: [],
            loadToken: 0,
            confirmed: new Set(),          // paths the server has confirmed since the dialog opened: a click on one checks nothing
            checking: null,                // the path of the click being checked
            scope: createRequestScope(),   // the dialog's requests: closing the dialog aborts them all
            refreshing: 0,                 // reads running in the background (the refresh button is busy)
            notice: '',                    // said in the status line until the user goes elsewhere
            refreshError: false,           // the last background read failed: what is shown may be old
            pathOpen: false,
            ready: false,
            searching: null
        };
    }

    const place = () => S.places.find(p => p.id === S.placeId) || S.places[0];
    const inFolderPlace = () => place().kind === 'folder';
    const searching = () => !!S.query;

    /** The sort in force: the user's, else the place's default. `server` says the server sorts it. */
    function effectiveSort() {
        if (S.sort) return { ...S.sort, server: inFolderPlace() && !searching() && SERVER_SORTS.includes(S.sort.key) };
        if (searching()) return { key: null, dir: 'asc', server: false };
        if (inFolderPlace()) return { key: 'name', dir: 'asc', server: true };
        if (place().kind === 'pinned') return { key: null, dir: 'asc', server: false };
        return { key: 'opened', dir: 'desc', server: false };
    }

    // ---- loading -------------------------------------------------------------------------

    function annotate(entry) {
        const hit = S.matchOf.get(entry.path);
        return hit && !entry.match ? { ...entry, match: hit.match, cmp: hit.cmp } : entry;
    }

    const cacheUser = () => userKey(S.me);

    /** Put a cached or fetched first page into the listing shown. */
    function applyListing(L, page) {
        L.entries = page.entries.slice();
        L.offset = L.entries.length;
        L.total = page.total;
        L.more = !!page.more;
        L.parent = page.parent || null;
        L.rel = page.rel || '';
        L.folder = page.folder || S.folder;
    }

    /** Rebuild the places from the data directory's entries, staying where the user is. */
    function syncPlaces(entries) {
        S.rootEntries = entries.slice();
        S.places = buildPlaces({ me: S.me, rootEntries: S.rootEntries, remote: !S.ticks });
        if (!S.places.some(p => p.id === S.placeId)) S.placeId = 'root';
    }

    /** Count a read in the background: the refresh button is busy while any runs. */
    async function whileRefreshing(job) {
        const mine = S;
        mine.refreshing++;
        render();
        try { return await job(); } finally {
            if (S === mine) { mine.refreshing--; render(); }
        }
    }

    /**
     * Read the folder shown. A navigation shows the listing kept from an earlier read at once (`L.stale`) and
     * reads a fresh one behind it; `refresh` reads again keeping what is shown (pages already loaded included)
     * until the fresh listing replaces it in one step. A failed background read keeps the list and says so.
     */
    async function loadFolder({ reset = true, refresh = false } = {}) {
        const token = ++S.loadToken;
        // a read that was on its way is no longer wanted (its answer would be dropped below): the request is given up
        const signal = S.scope.signal('folder');
        S.scope.abort('counts');
        S.filling = null;
        const stale = () => !S || S !== owner || token !== S.loadToken;
        const L = S.listing;
        const sort = effectiveSort();
        const id = listingId(S.folder, sort.server ? sort : null);
        const reach = refresh ? L.offset : 0;
        let background = false;
        if (reset && !refresh) {
            Object.assign(L, { entries: [], offset: 0, total: 0, more: false, error: null, stale: false });
            const kept = services.listings ? services.listings.get(cacheUser(), id) : null;
            if (kept) { applyListing(L, kept); L.stale = true; background = true; }
        } else if (refresh) background = L.entries.length > 0;
        if (!background && reset) L.error = null;
        S.refreshError = false;
        const owner = S;
        let released = false;
        const release = () => {
            if (released) return;
            released = true;
            owner.scope.end('folder', signal);
            if (background) owner.refreshing--;
        };
        if (background) S.refreshing++; else L.loading = true;
        render();
        const make = offset => {
            const params = new URLSearchParams({ folder: S.folder, offset: String(offset), counts: 'cached' });      // names first; the counts follow (fillCounts)
            if (sort.server) { params.set('sort', sort.key); params.set('order', sort.dir); }
            return getJson(`${services.urls.folder}?${params}`, signal);
        };
        try {
            const pages = [];
            let first = null;
            let last = null;
            let offset = reset ? 0 : L.offset;
            for (;;) {
                const { ok, status, body } = await make(offset);
                if (stale()) return release();
                if (!ok) {
                    const e = new Error(body.error || 'The folder could not be listed');
                    e.refused = status >= 400 && status < 500;       // the server answered: what was kept is out of date
                    throw e;
                }
                first = first || body;
                last = body;
                pages.push(...carryUnreadable(L.entries, body.entries));      // a row still being counted keeps its place among the unreadable
                offset += body.entries.length;
                if (!(refresh && body.more && body.entries.length && offset < reach)) break;
            }
            if (reset) L.entries = [];
            for (const e of pages) owner.confirmed.add(e.path);
            L.entries.push(...pages);
            L.offset = L.entries.length;
            L.total = last.total;
            L.more = !!last.more;
            L.parent = first.parent || null;
            L.rel = first.rel_path || '';
            L.folder = first.folder || S.folder;
            L.stale = false;
            if (reset && services.listings) {
                // what is kept is what is known: a page still being counted is kept without counts, and again once it is counted
                L.keep = () => services.listings.put(cacheUser(), id, { entries: forCache(L.entries.slice(0, first.entries.length)), total: first.total, parent: L.parent, rel: L.rel, folder: L.folder });
                L.keep();
            }
            if (!S.folder) {
                if (S.ready && refresh) syncPlaces(pages);
                else if (!S.rootEntries.length) S.rootEntries = pages.slice();
            }
        } catch (e) {
            if (stale() || isAbort(e)) return release();
            const refused = e && e.refused;
            if (background && !refused) S.refreshError = true;     // keep what is shown, say it is not fresh
            else {
                if (refused && services.listings) services.listings.drop(cacheUser(), id);
                Object.assign(L, { entries: [], offset: 0, total: 0, more: false, stale: false });
                L.error = (e && e.message) || 'The folder could not be listed';
            }
        }
        release();
        if (!background) L.loading = false;
        render();
        startCounts();
    }

    /** Ask for the counts the folder's reply left pending (utils/dataset-browser-counts.js): one fill at a time, ended by a navigation or by closing. */
    const startCounts = () => fillPending({
        state: () => S,
        render,
        lookup: (paths, options) => services.lookup(paths, options),
        capped: () => S.scope.capped('counts', COUNTS_CAP_MS),
        timedOut
    });

    /** Read the data directory's listing for the places, when the folder shown is not it. */
    async function refreshRoot() {
        const id = listingId('', { key: 'name', dir: 'asc' });
        try {
            const { ok, body } = await getJson(`${services.urls.folder}?${new URLSearchParams({ folder: '', offset: '0', sort: 'name', order: 'asc', counts: 'cached' })}`, S.scope.signal('root'));
            if (!ok) throw new Error(body.error || 'The folder could not be listed');
            if (!S) return;
            if (services.listings) services.listings.put(cacheUser(), id, { entries: forCache(body.entries), total: body.total, parent: body.parent, rel: body.rel_path, folder: body.folder });
            syncPlaces(forCache(body.entries));
        } catch (e) {
            if (S && !isAbort(e)) S.refreshError = true;
        }
    }

    /** Read everything the browser shows again (the button): the folder, the places, Recent and Pinned. */
    async function refresh() {
        if (!S || !S.ready || S.refreshing || S.listing.loading) return;
        const mine = S;
        const hadFocus = document.activeElement === dom.refresh;
        detailsCache.clear();
        S.confirmed.clear();
        S.refreshError = false;
        const atRoot = inFolderPlace() && !S.folder;
        await whileRefreshing(() => Promise.all([
            loadQuick({ keep: true }),
            inFolderPlace() ? loadFolder({ refresh: true }) : null,
            atRoot ? null : refreshRoot()
        ]));
        if (S === mine) {
            render();
            if (hadFocus) dom.refresh.focus();      // a disabled button drops the focus
        }
    }

    async function loadQuick({ keep = false } = {}) {
        const { recents, pins } = services.stored();
        const names = [...new Set([...recents.map(r => r.path), ...pins.map(p => p.path)])];
        let results = [];
        try { results = await services.lookup(names, { signal: S.scope.signal('quick') }); } catch (e) {
            if (!S || isAbort(e)) return;
            if (keep) { S.refreshError = true; return; }     // a refresh keeps what the last read said
        }
        if (!S) return;
        const byPath = new Map(names.map((p, i) => [p, results[i]]));
        for (const [name, found] of byPath) {
            if (!found || found.status === 'unavailable') continue;
            S.confirmed.add(name);
            if (found.path) S.confirmed.add(found.path);
        }
        const mk = (items, key) => {
            const entries = recentEntries(items, items.map(i => byPath.get(i.path)));
            return entries.map((entry, i) => ({ ...entry, kind: 'store', [key]: items[i][key === 'openedAt' ? 'openedAt' : 'pinnedAt'] }));
        };
        S.recents = mk(recents, 'openedAt');
        S.pinsList = mk(pins, 'pinnedAt');
    }

    function goPlace(id, { keepQuery = true } = {}) {
        const p = S.places.find(x => x.id === id);
        if (!p) return;
        S.notice = '';
        S.placeId = p.id;
        S.limit = PAGE;
        S.selected = null;
        S.focus = null;
        if (!keepQuery) { S.query = ''; dom.search.value = ''; }
        S.sort = null;
        closePathField();
        if (p.kind === 'folder') {
            S.folderRoot = p.folder;
            S.folder = p.folder;
            loadFolder();
        } else {
            S.folder = '';
            S.listing.error = null;
        }
        scheduleSearch();
        render();
        // Remote has nothing to browse: it is for typing a URL, so the path field is open and has the focus
        if (p.kind === 'remote' && !baseRows().length) openPathField();
    }

    function goFolder(path) {
        S.notice = '';
        S.folder = path;
        S.limit = PAGE;
        S.selected = null;
        S.focus = null;
        S.sort = S.sort && SERVER_SORTS.includes(S.sort.key) ? S.sort : null;
        closePathField();
        loadFolder();
        scheduleSearch();
    }

    // ---- search --------------------------------------------------------------------------

    // null once the dialog is closed (S is gone): a search still on its way then belongs to nobody
    const searchKey = () => (S ? `${S.regex ? 'regex' : 'substring'}:${S.folder}:${S.query}` : null);

    /** Ask the server for stores below the folder shown, once the typing pauses. */
    function scheduleSearch() {
        scheduleText();
        clearTimeout(searchTimer);
        S.scope.abort('search');
        S.remote = null;
        S.searching = null;
        if (!S.query || looksLikePath(S.query)) return;
        const key = searchKey();
        let done;
        S.searching = new Promise(resolve => { done = resolve; });
        searchTimer = setTimeout(async () => {
            if (!S) return done();
            const signal = S.scope.signal('search');
            const params = new URLSearchParams({ q: S.query, mode: S.regex ? 'regex' : 'substring' });
            // the search stays inside the folder shown (the root listing searches everywhere)
            if (inFolderPlace() && S.folder) params.set('folder', S.folder);
            try {
                const { ok, body } = await getJson(`${services.urls.search}?${params}`, signal);
                if (key !== searchKey()) return done();
                if (!ok) throw new Error(body.error || 'The search failed');
                S.remote = { key, entries: body.results || [], truncated: !!body.truncated };
                for (const e of S.remote.entries) S.confirmed.add(e.path);
            } catch (e) {
                if (isAbort(e) || key !== searchKey()) return done();
                S.remote = { key, error: (e && e.message) || 'The search failed' };
            }
            done();
            render();
        }, SEARCH_DELAY_MS);
    }

    // ---- the search of descriptions --------------------------------------------------------

    /** Whether the descriptions are searched now: allowed, switched on, and not in regular expression mode. */
    const textActive = () => !!S && S.textAllowed && S.textOn && !S.regex;
    const textKey = () => `${S.folder}|${S.query}`;
    const wantsText = () => textActive() && !!S.query.trim() && !looksLikePath(S.query);

    /** The server's answer to the query, once the typing pauses; the answer for another query is dropped. */
    function scheduleText(immediate = false) {
        if (!S) return;
        clearTimeout(textTimer);
        S.scope.abort('text');
        S.textSearching = null;
        if (!wantsText()) return;
        const key = textKey();
        let done;
        S.textSearching = new Promise(resolve => { done = resolve; });
        textTimer = setTimeout(async () => {
            if (!S) return done();
            const signal = S.scope.signal('text');
            try {
                const { ok, status, body } = await getJson(`${services.urls.textSearch}?${textParams()}`, signal);
                if (!S || key !== textKey()) return done();
                if (!ok) {
                    if (status === 404 || (status === 403 && body.reason === 'disabled_by_policy')) {
                        S.textAllowed = false;          // the policy changed under the open dialog
                        S.text = { hits: null, index: null };
                    } else S.text.hits = { key, error: body.error || 'The description search failed' };
                } else {
                    S.text.hits = { key, results: body.results || [], more: body.more || 0, partial: !!body.partial };
                    S.text.index = body.index || null;
                }
            } catch (e) {
                if (isAbort(e) || !S || key !== textKey()) return done();
                S.text.hits = { key, error: (e && e.message) || 'The description search failed' };
            }
            done();
            render();
        }, immediate ? 0 : SEARCH_DELAY_MS);
    }

    /** The query string of a description search: the words, the folder shown, the open dataset (ranked first) and the page. */
    function textParams(offset = 0) {
        const params = new URLSearchParams({ q: S.query });
        if (inFolderPlace() && S.folder) params.set('folder', S.folder);
        const open = services.currentPath();
        if (open) params.set('current', open);
        if (offset) params.set('offset', String(offset));
        return params;
    }

    /** The next page of description hits (the "N more" button), added after those shown. */
    async function loadMoreText() {
        const hits = S && S.text.hits;
        if (!hits || !hits.results || hits.loadingMore) return;
        const key = textKey();
        if (hits.key !== key) return;
        hits.loadingMore = true;
        render();
        try {
            const { ok, body } = await getJson(`${services.urls.textSearch}?${textParams(hits.results.length)}`, S.scope.signal('textMore'));
            if (!S || S.text.hits !== hits || key !== textKey()) return;
            if (!ok) throw new Error(body.error || 'The description search failed');
            hits.results = hits.results.concat(body.results || []);
            hits.more = body.more || 0;
            hits.partial = !!body.partial;
            S.text.index = body.index || S.text.index;
        } catch (e) {
            if (S && S.text.hits === hits) hits.error = (e && e.message) || 'The description search failed';
        }
        hits.loadingMore = false;
        if (S) render();
    }

    /** The toggle: pressed while the descriptions are searched, hidden when the policy forbids it. */
    function renderTextToggle() {
        dom.text.hidden = !S.textAllowed;
        const on = textActive();
        dom.text.setAttribute('aria-pressed', String(on));
        dom.text.classList.toggle('active', on);
        dom.text.title = TEXT_TOGGLE.title;
        dom.text.setAttribute('aria-label', TEXT_TOGGLE.label);
        dom.search.placeholder = searchPlaceholder({ textOn: on, narrow: narrowWindow() });
    }

    /** Below the md breakpoint the dialog is full screen and the placeholder is the short one. */
    function narrowWindow() {
        return typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 767.98px)').matches;
    }

    /**
     * The open dataset's entry for the query, built from the structure the page holds (SCH-14): the names are
     * searched whether or not the crawl has reached the dataset, and also when it is remote. A structure not held
     * yet is asked for once, and the table drawn again when it arrives. Kept until the query or the structure changes.
     */
    function openDatasetEntry() {
        const path = services.currentPath();
        const loader = services.infoLoader;
        if (!path || !loader) return null;
        const structure = loader.peek(path, 'structure');
        if (!structure) {
            if (!S.structureAsked.has(path)) {
                S.structureAsked.add(path);
                const mine = S;
                Promise.resolve(loader.load(path, 'structure')).then(() => { if (S === mine) render(); }, () => {});
            }
            return null;
        }
        const kept = S.openHit;
        if (kept && kept.path === path && kept.query === S.query && kept.structure === structure) return kept.hit;
        const hit = openDatasetHit({ path, label: services.label(path) || path, structure, query: S.query });
        S.openHit = { path, query: S.query, structure, hit };
        return hit;
    }

    /** One line under the field while datasets are not searched yet; nothing when they all are. */
    function renderTextState() {
        const line = textActive() && S.query.trim() ? indexLine(S.text.index) : null;
        dom.textState.hidden = !line;
        dom.textState.textContent = line || '';
    }

    function toggleText() {
        if (!S || !S.textAllowed) return;
        const wasRegex = S.regex;
        if (S.regex) {
            S.regex = false;               // the description search has no regular expressions: turning it on ends regex mode
            dom.regex.classList.remove('active');
            dom.regex.setAttribute('aria-pressed', 'false');
            S.textOn = true;
        } else S.textOn = !S.textOn;
        S.limit = PAGE;
        if (wasRegex) scheduleSearch(); else scheduleText();
        render();
    }

    // ---- the rows ------------------------------------------------------------------------

    /** The rows of the place before the search, the chips and the sort. */
    function baseRows() {
        const rows = rowsOfPlace();
        return S.ticks ? rows.filter(r => !isRemote(r.path)) : rows;
    }

    function rowsOfPlace() {
        const p = place();
        if (p.kind === 'recent') return S.recents.slice();
        if (p.kind === 'pinned') return S.pinsList.slice();
        if (p.kind === 'remote') return S.recents.filter(r => isRemote(r.path));
        return S.listing.entries.map(e => annotate(e));
    }

    function currentRows() {
        let rows = baseRows();
        const found = searchRows(rows, S.query, { regex: S.regex });
        rows = found.rows;
        if (searching() && S.remote && S.remote.key === searchKey() && S.remote.entries) {
            // the server's matches below the folder, after what is listed here
            const have = new Set(rows.map(r => r.path));
            rows = rows.concat(S.remote.entries.filter(e => !have.has(e.path)).map(e => ({ ...annotate(e), kind: 'store' })));
        }
        const matches = rows;
        rows = applyFilters(rows, S.filters);
        const sort = effectiveSort();
        if (!sort.server) rows = sortRows(rows, sort.key, sort.dir);
        else rows = sortRows(rows, null);     // the server's order, folders kept first
        // the stores whose title, attribution, README or field names hold the words follow, best first (the server's order),
        // the open dataset first (its field names are matched here, from the structure the page holds)
        const hits = S.text.hits;
        if (wantsText() && hits && hits.key === textKey() && hits.results) {
            const results = withOpenHit(hits.results, openDatasetEntry());
            rows = withFieldHits(rows, results).concat(textSection(matches, results, S.filters, annotate));
        }
        return { rows, compiled: found.compiled };
    }

    // ---- rendering -----------------------------------------------------------------------

    /** The refresh button: busy and not clickable while anything is being read; the note says a background read failed. */
    function renderRefresh() {
        if (!dom.refresh) return;
        const busy = S.refreshing > 0 || S.listing.loading;
        dom.refresh.disabled = busy || !S.ready;
        dom.refresh.setAttribute('aria-busy', String(busy));
        dom.refreshText.textContent = busy ? 'Refreshing\u2026' : 'Refresh';
        dom.refreshNote.hidden = busy || !S.refreshError;
    }

    function render() {
        if (!S) return;
        renderRefresh();
        renderTextToggle();
        renderTextState();
        renderPlaces();
        renderChips();
        renderPathbar();
        renderTable();
        renderDetails(false);
        if (S.bar) S.bar.paint();
        announceSoon();
    }

    function renderPlaces() {
        const p = place();
        dom.places.textContent = '';
        let group = null;
        const heading = { quick: 'Quick', roots: S.me && S.me.restricted ? 'Shared with you' : 'Places', remote: 'Remote' };
        const counts = { recent: S.recents.length, pinned: S.pinsList.length };
        let last = '';
        for (const item of S.places) {
            if (item.group !== last) {
                group = el('div', 'dsb-places-group');
                group.appendChild(el('h6', null, heading[item.group]));
                dom.places.appendChild(group);
                last = item.group;
            }
            const b = el('button', 'dsb-place');
            b.type = 'button';
            b.dataset.place = item.id;
            if (item.title) b.title = item.title;
            if (item.id === p.id) b.setAttribute('aria-current', 'true');
            const icon = el('i', `fas ${item.kind === 'recent' ? 'fa-clock' : item.kind === 'pinned' ? 'fa-star' : item.kind === 'remote' ? 'fa-globe' : 'fa-folder'}`);
            icon.setAttribute('aria-hidden', 'true');
            b.append(icon, el('span', 'dsb-place-label', item.label));
            if (counts[item.id]) b.appendChild(el('span', 'dsb-place-count', String(counts[item.id])));
            b.addEventListener('click', () => goPlace(item.id));
            group.appendChild(b);
        }
        dom.placesSelect.textContent = '';
        for (const item of S.places) {
            const o = new Option(item.label, item.id, false, item.id === p.id);
            dom.placesSelect.appendChild(o);
        }
        dom.placesSelect.value = p.id;
    }

    function renderChips() {
        dom.chips.textContent = '';
        const make = (key, value) => {
            const spec = FILTER_SELECTS[key];
            const select = el('select', 'form-select form-select-sm dsb-chip dsb-select');
            select.id = `dsb-filter-${key}`;
            select.setAttribute('aria-label', `${spec.label} filter`);
            select.appendChild(new Option(`${spec.label}: any`, ''));
            for (const [v, label] of spec.options) select.appendChild(new Option(label, v));
            select.value = value;
            select.classList.toggle('active', !!value);
            select.addEventListener('change', () => {
                if (key === 'format') { S.filters.formats.clear(); if (select.value) S.filters.formats.add(select.value); }
                else if (key === 'cells') { S.filters.cells.clear(); if (select.value) S.filters.cells.add(select.value); }
                else S.filters.modified = select.value;
                S.limit = PAGE;
                render();
            });
            dom.chips.appendChild(select);
        };
        make('format', [...S.filters.formats][0] || '');
        make('cells', [...S.filters.cells][0] || '');
        make('modified', S.filters.modified);
        if (S.viewMatches) {
            const b = el('button', 'btn btn-sm btn-outline-secondary dsb-chip dsb-toggle', MATCH_CHIP.label);
            b.type = 'button';
            b.title = MATCH_CHIP.title;
            b.id = 'dsb-filter-matches';
            b.setAttribute('aria-pressed', String(S.filters.matches));
            b.classList.toggle('active', S.filters.matches);
            b.addEventListener('click', () => { S.filters.matches = !S.filters.matches; S.limit = PAGE; render(); });
            dom.chips.appendChild(b);
        }
        const unreadable = baseRows().filter(r => r.error).length;
        if (unreadable) {
            const b = el('button', 'btn btn-sm btn-outline-secondary dsb-chip dsb-toggle', `Show unreadable (${unreadable})`);
            b.type = 'button';
            b.id = 'dsb-filter-unreadable';
            b.setAttribute('aria-pressed', String(S.filters.unreadable));
            b.classList.toggle('active', S.filters.unreadable);
            b.addEventListener('click', () => { S.filters.unreadable = !S.filters.unreadable; render(); });
            dom.chips.appendChild(b);
        }
    }

    function renderPathbar() {
        dom.crumbs.textContent = '';
        const p = place();
        const ol = el('ol', 'dsb-crumb-list');
        const add = (label, handler, current) => {
            const li = document.createElement('li');
            const b = el('button', 'dsb-crumb');
            b.type = 'button';
            b.textContent = label;
            if (current) b.setAttribute('aria-current', 'location');
            if (handler) b.addEventListener('click', handler);
            li.appendChild(b);
            ol.appendChild(li);
        };
        if (p.kind === 'folder') {
            const crumbs = breadcrumbs({ rootLabel: p.label, rootPath: p.folder, folder: S.listing.folder && S.folder ? S.listing.folder : S.folder, rel: S.listing.rel });
            crumbs.forEach((c, i) => add(c.label, i < crumbs.length - 1 ? () => (c.path === p.folder ? goPlace(p.id) : goFolder(c.path)) : null, i === crumbs.length - 1));
        } else {
            add(p.label, null, true);
        }
        dom.crumbs.appendChild(ol);
        const edit = el('button', 'dsb-crumb-edit');
        edit.type = 'button';
        edit.title = `Type a path or URL (${services.shortcut.path})`;
        edit.setAttribute('aria-label', 'Type a path or URL');
        edit.append(el('span', 'dsb-crumb-hint', `Type a path or URL: ${services.shortcut.path}`));
        edit.addEventListener('click', openPathField);
        if (!S.ticks) dom.crumbs.appendChild(edit);
        dom.crumbs.hidden = S.pathOpen;
        dom.pathForm.hidden = !S.pathOpen;
    }

    /** Show the path field, empty or (from the `/` and `~` keys) holding the character that opened it. */
    function openPathField(prefill = '') {
        if (S.ticks) return;
        if (typeof prefill !== 'string') prefill = '';   // a click handler passes its event
        S.pathOpen = true;
        const words = pathFieldWording(S.me);
        dom.pathLabel.textContent = words.label;
        dom.path.placeholder = words.placeholder;
        dom.path.setAttribute('aria-label', words.label);
        dom.crumbs.hidden = true;
        dom.pathForm.hidden = false;
        dom.pathError.hidden = true;
        dom.path.value = prefill;
        dom.path.focus();
        dom.path.setSelectionRange(prefill.length, prefill.length);
    }

    function closePathField() {
        if (!S) return;
        // the field is about to be hidden: keep the focus inside the dialog (a key chord needs it there)
        if (document.activeElement === dom.path) dom.search.focus();
        S.pathOpen = false;
        dom.pathForm.hidden = true;
        dom.crumbs.hidden = false;
        dom.pathError.hidden = true;
    }

    async function submitPath(text = null) {
        const typed = (text === null ? dom.path.value : text).trim();
        if (!typed) return;
        dom.pathError.hidden = true;
        // a store opens, a folder is entered
        const probe = await services.probe(typed);
        if (probe.ok) return choose(probe.path || typed);
        if (!isRemote(typed)) {
            const { ok, body } = await getJson(`${services.urls.folder}?folder=${encodeURIComponent(typed)}`);
            if (ok) {
                const pl = S.places.find(x => x.kind === 'folder' && (body.folder === x.folder || (x.folder && body.folder.startsWith(x.folder.replace(/\/+$/, '') + '/')))) || S.places.find(x => x.id === 'root');
                S.placeId = pl.id;
                S.folderRoot = pl.folder;
                S.query = ''; dom.search.value = '';
                closePathField();
                goFolder(body.folder);
                return;
            }
        }
        dom.pathError.textContent = probe.error || `${typed} could not be opened`;
        dom.pathError.hidden = false;
    }

    // ---- the table -----------------------------------------------------------------------

    function sortHeader(column, sort) {
        const th = document.createElement('th');
        th.scope = 'col';
        th.setAttribute('aria-sort', ariaSort(sort, column.key));
        th.className = `dsb-col-${column.key}` + (column.numeric ? ' dsb-num' : '');
        const b = el('button', 'dsb-sort');
        b.type = 'button';
        b.dataset.sort = column.key;
        b.append(el('span', null, column.label));
        const mark = el('span', 'dsb-sort-mark', sort && sort.key === column.key ? (sort.dir === 'desc' ? '▼' : '▲') : '');
        mark.setAttribute('aria-hidden', 'true');
        b.appendChild(mark);
        b.addEventListener('click', () => {
            S.sort = nextSort(sort && sort.key === column.key ? sort : null, column.key);
            S.limit = PAGE;
            // a column the server sorts is sorted before paging, so the folder is read again
            if (inFolderPlace() && !searching() && SERVER_SORTS.includes(S.sort.key)) loadFolder();
            else render();
        });
        th.appendChild(b);
        return th;
    }

    function emptyText() {
        const p = place();
        const restricted = !!(S.me && S.me.restricted);
        if (p.kind === 'recent') return 'Nothing opened yet. Datasets you open show up here.';
        if (p.kind === 'pinned') return 'Nothing pinned. Choose a dataset and press Pin to keep it here.';
        if (p.kind === 'remote') {
            const hosts = (S.me && S.me.remote_allowlist) || [];
            return 'No remote stores opened yet. Type the URL of an s3://, gs:// or https:// zarr store in the field above'
                + (hosts.length ? `; this server opens only ${hosts.join(', ')}.` : '.');
        }
        if (restricted) return 'No datasets have been shared with you.';
        if (services.isDesktop) return `No datasets in ${p.label} yet. Use Open file or folder… to choose a .zarr folder or .h5ad file.`;
        if (services.localMode) return `No datasets in the ${p.label.toLowerCase()} yet. Put a .zarr folder or .h5ad file there, then press Refresh.`;
        return 'No datasets here. Ask your administrator to add some.';
    }

    function renderTable() {
        const wrap = dom.tableWrap;
        const hadFocus = wrap.contains(document.activeElement) ? (document.activeElement.closest('tr') || {}).dataset?.path : null;
        const sort = effectiveSort();
        const { rows: all, compiled } = currentRows();
        dom.searchError.hidden = !compiled.error;
        dom.searchError.textContent = compiled.error || '';
        const rows = all.slice(0, S.limit);
        wrap.textContent = '';
        const p = place();
        const L = S.listing;

        // a typed path or URL is offered as the first row
        const pathRow = !S.ticks && searching() && looksLikePath(S.query);

        if (inFolderPlace() && L.error) {
            const box = el('div', 'dsb-state dsb-error');
            box.setAttribute('role', 'alert');
            box.append(el('span', null, L.error + ' '));
            const retry = el('button', 'btn btn-sm btn-outline-secondary', 'Retry');
            retry.type = 'button';
            retry.addEventListener('click', () => loadFolder());
            box.appendChild(retry);
            wrap.appendChild(box);
            return;
        }

        const table = el('table', 'table table-sm dsb-table');
        table.id = 'dsb-table';
        const caption = el('caption', 'visually-hidden');
        const where = p.kind === 'folder' ? (L.rel && L.rel !== '.' ? L.rel : p.label) : p.label;
        const by = sort.key ? `, sorted by ${COLUMNS.find(c => c.key === sort.key).label.toLowerCase()} ${sort.dir === 'desc' ? 'descending' : 'ascending'}` : '';
        caption.textContent = searching() ? `Datasets in ${where} matching ${S.query}${by}` : `Datasets in ${where}${by}`;
        table.appendChild(caption);
        const thead = document.createElement('thead');
        const hr = document.createElement('tr');
        for (const c of COLUMNS) hr.appendChild(sortHeader(c, sort));
        thead.appendChild(hr);
        table.appendChild(thead);
        const tbody = document.createElement('tbody');

        if (pathRow) {
            const tr = el('tr', 'dsb-row dsb-row-path');
            tr.dataset.kind = 'path';
            tr.dataset.path = S.query.trim();
            const th = el('th', 'dsb-namecell');
            th.scope = 'row';
            th.colSpan = COLUMNS.length;
            const b = el('button', 'dsb-name');
            b.type = 'button';
            b.append(el('i', 'fas fa-arrow-right me-1'), document.createTextNode(`Open ${S.query.trim()}`));
            b.addEventListener('click', () => submitPath(S.query));
            th.appendChild(b);
            tr.appendChild(th);
            tbody.appendChild(tr);
        }

        const shared = S.ticks ? sharedNames(rows, nameOf) : null;
        const focusPath = rows.some(r => r.path === S.focus) ? S.focus : (rows[0] && rows[0].path);
        let sectioned = false;
        rows.forEach((row, i) => {
            if (row.textHit && !sectioned) {
                sectioned = true;
                const tr = el('tr', 'dsb-section-row');
                const th = el('th', null, TEXT_SECTION);
                th.scope = 'colgroup';
                th.colSpan = COLUMNS.length;
                tr.appendChild(th);
                tbody.appendChild(tr);
            }
            tbody.appendChild(rowNode(row, compiled, row.path === focusPath, i, shared));
        });
        table.appendChild(tbody);

        if (!rows.length && !pathRow && !L.loading) {
            const none = el('div', 'dsb-state');
            const filtered = filtersActive(S.filters) || searching();
            none.textContent = filtered ? 'No dataset matches the search and filters.' : emptyText();
            const answered = S.text.hits;
            if (wantsText() && answered && answered.key === textKey() && !answered.error && !filtersActive(S.filters)) none.textContent = noHitText(S.query.trim(), S.text.index);
            if (searching() && ((S.remote === null && S.searching) || (S.textSearching && !S.text.hits))) none.textContent = 'Searching…';
            wrap.appendChild(none);
            if (!filtered) { wrap.appendChild(table); table.classList.add('visually-hidden'); }
            else wrap.appendChild(table);
        } else {
            wrap.appendChild(table);
        }

        if (inFolderPlace() && L.loading) wrap.appendChild(el('div', 'dsb-state', 'Loading…'));
        const clientMore = all.length > S.limit;
        const serverMore = inFolderPlace() && !searching() && L.more;
        if (clientMore || serverMore) {
            const left = clientMore ? all.length - S.limit : L.total - L.offset;
            const more = el('button', 'btn btn-sm btn-link dsb-more', `Show more (${left} not shown)`);
            more.type = 'button';
            more.addEventListener('click', async () => {
                if (clientMore) S.limit += PAGE;
                else await loadFolder({ reset: false });
                render();
                const rowsNow = tbodyButtons();
                if (rowsNow.length) rowsNow[Math.min(rowsNow.length - 1, S.limit - PAGE)].focus();
            });
            wrap.appendChild(more);
        }
        if (S.remote && S.remote.error && searching()) wrap.appendChild(el('div', 'dsb-state text-danger', S.remote.error));
        const found = S.text.hits;
        if (wantsText() && found && found.key === textKey()) {
            if (found.error) wrap.appendChild(el('div', 'dsb-state text-danger', found.error));
            else if (found.partial) wrap.appendChild(el('div', 'dsb-state', 'The description search stopped at its limit; narrow it to see more.'));
            if (!found.error && found.more > 0) {
                const next = el('button', 'btn btn-sm btn-link dsb-more dsb-text-more', found.loadingMore ? 'Loading…' : moreLabel(found.more));
                next.type = 'button';
                next.disabled = !!found.loadingMore;
                next.addEventListener('click', loadMoreText);
                wrap.appendChild(next);
            }
        }
        if (S.remote && S.remote.truncated && searching()) wrap.appendChild(el('div', 'dsb-state', 'The search stopped at its limit; narrow it to see more.'));
        if (inFolderPlace() && !searching() && sort.key && !sort.server && L.more) {
            wrap.appendChild(el('div', 'dsb-state', `Sorted among ${L.offset} loaded.`));
        }
        if (hadFocus) {
            const again = tbodyButtons().find(b => b.closest('tr').dataset.path === hadFocus);
            if (again) again.focus();
        }
    }

    function tbodyButtons() {
        return [...dom.tableWrap.querySelectorAll('tbody .dsb-name')];
    }

    const nameOf = row => row.name || basename(row.path);

    function rowNode(row, compiled, tabbable, index, shared = null) {
        const tr = el('tr', 'dsb-row');
        tr.dataset.path = row.path;
        tr.dataset.kind = row.kind;
        if (row.error) tr.classList.add('dsb-unreadable');
        if (row.textHit) tr.classList.add('dsb-text-hit');
        if (S.selected === row.path) tr.classList.add('selected');
        if (S.checking === row.path) {
            tr.classList.add('dsb-row-busy');
            tr.setAttribute('aria-busy', 'true');
        }
        const th = el('th', 'dsb-namecell');
        th.scope = 'row';
        const nameLine = el('div', 'dsb-nameline');
        const name = el('button', 'dsb-name dataset-name');
        name.type = 'button';
        name.tabIndex = tabbable ? 0 : -1;
        const icon = el('i', row.kind === 'folder' ? 'fas fa-folder dsb-icon' : row.remote || isRemote(row.path) ? 'fas fa-globe dsb-icon' : 'fas fa-database dsb-icon');
        icon.setAttribute('aria-hidden', 'true');
        const ticks = row.kind === 'folder' ? null : S.ticks;
        if (ticks) {
            const on = ticks.has(row);
            icon.className = `${on ? 'fas fa-square-check' : 'far fa-square'} dsb-icon`;
            name.setAttribute('role', 'checkbox');
            name.setAttribute('aria-checked', String(on));
            if (!ticks.may(row)) name.setAttribute('aria-disabled', 'true');
        }
        name.appendChild(icon);
        const label = nameOf(row);
        const text = el('span', 'dsb-name-text');
        const ranges = compiled.empty || compiled.error ? [] : compiled.ranges(label);
        appendWrapped(text, label, ranges);
        name.appendChild(text);
        if (row.error) name.setAttribute('aria-disabled', 'true');
        const describedBy = `dsb-desc-${index}`;
        name.setAttribute('aria-describedby', describedBy);
        if (S.selected === row.path) name.setAttribute('aria-current', 'true');
        name.addEventListener('click', (e) => { e.stopPropagation(); activate(row); });
        name.addEventListener('focus', () => { S.focus = row.path; });
        nameLine.appendChild(name);
        // below 1100 px the details pane is a sheet this button opens
        if (row.kind !== 'folder') {
            const info = el('button', 'dsb-info');
            info.type = 'button';
            info.setAttribute('aria-label', `Details of ${label}`);
            info.tabIndex = -1;
            const i = el('i', 'fas fa-circle-info');
            i.setAttribute('aria-hidden', 'true');
            info.appendChild(i);
            info.addEventListener('click', (e) => { e.stopPropagation(); select(row); root.classList.add('dsb-sheet'); });
            nameLine.appendChild(info);
        }
        if (row.is_link) nameLine.appendChild(el('span', 'dsb-badge dsb-badge-quiet', 'link'));
        if (row.path === services.currentPath()) nameLine.appendChild(el('span', 'dsb-badge dsb-badge-open', 'open'));
        if (ticks && ticks.fixed(row)) nameLine.appendChild(el('span', 'dsb-badge dsb-badge-quiet', S.givenWords));
        if (ticks && ticks.refused(row)) nameLine.appendChild(el('span', 'dsb-badge dsb-badge-refused', 'cannot be opened'));
        const badge = matchBadge(row);
        if (badge) nameLine.appendChild(el('span', 'dsb-badge dsb-badge-match', badge));
        if (S.pinned && S.pinned.has(row.path)) {
            const star = el('i', 'fas fa-star dsb-pinned');
            star.title = 'Pinned';
            star.setAttribute('role', 'img');
            star.setAttribute('aria-label', 'Pinned');
            nameLine.appendChild(star);
        }
        th.appendChild(nameLine);
        // the folder a store lies in (search results, Recent), to tell stores of one name apart
        const rel = row.rel_path || '';
        const folder = rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/') + 1) : '';
        if (shared && shared.has(label)) {
            const relLine = el('div', 'dsb-rel dataset-name', row.path);
            th.appendChild(relLine);
        } else if (folder && (searching() || place().kind !== 'folder')) {
            const relLine = el('div', 'dsb-rel dataset-name');
            relLine.title = row.path;
            appendWrapped(relLine, folder, compiled.empty || compiled.error ? [] : compiled.ranges(rel).filter(([a]) => a < folder.length).map(([a, b]) => [a, Math.min(b, folder.length)]));
            th.appendChild(relLine);
        } else if (!folder && isRemote(row.path)) {
            const relLine = el('div', 'dsb-rel dataset-name', row.path);
            relLine.title = row.path;
            th.appendChild(relLine);
        }
        if (row.textHit) {
            const snippet = row.snippet || {};
            const titled = snippet.field === 'title';
            if (row.title) {
                const title = el('div', 'dsb-title');
                if (titled) appendSnippet(title, snippet); else title.textContent = row.title;
                th.appendChild(title);
            }
        }
        appendFieldLines(th, row);
        if (row.textHit) {
            const snippet = row.snippet || {};
            const titled = snippet.field === 'title';
            // a snippet labelled by a field kind would repeat the field lines
            if (!titled && !FIELD_KINDS.includes(snippet.field) && snippetParts(snippet).length) {
                const line = el('div', 'dsb-snippet');
                if (snippet.field) line.appendChild(el('span', 'dsb-snippet-field', fieldLabel(snippet.field)));
                appendSnippet(line, snippet);
                th.appendChild(line);
            }
        }
        if (row.error) th.appendChild(el('div', 'dsb-reason', row.error));
        const desc = el('span', 'visually-hidden', rowDescription(row));
        desc.id = describedBy;
        th.appendChild(desc);
        tr.appendChild(th);
        const cell = (cls, text, title) => { const td = el('td', cls, text); if (title) td.title = title; tr.appendChild(td); };
        const folderRow = row.kind === 'folder';
        cell('dsb-num', folderRow ? '' : countCellText(row, row.cells), countCellTitle(row));
        cell('dsb-num', folderRow ? '' : countCellText(row, row.genes), countCellTitle(row));
        cell('', folderRow ? '' : formatLabel(row.format));
        cell('', dateLabel(row.modified), row.modified ? dateTimeLabel(row.modified) : '');
        cell('', openedLabel(row.openedAt), row.openedAt ? dateTimeLabel(row.openedAt / 1000) : '');
        tr.addEventListener('click', () => select(row));
        if (!S.ticks) tr.addEventListener('dblclick', () => activate(row));      // two clicks on a tick are two ticks
        return tr;
    }

    /** One line per kind of field name that matched, and "Show field" at the end of the first (SCH-4, SCH-8). */
    function appendFieldLines(parent, row) {
        const lines = fieldLines(row, S.query);
        lines.forEach((entry, i) => {
            const line = el('div', 'dsb-snippet dsb-fields');
            line.dataset.kind = entry.kind;
            line.appendChild(el('span', 'dsb-snippet-field', entry.label));
            entry.names.forEach((name, n) => {
                if (n) line.appendChild(document.createTextNode(' \u00b7 '));
                const holder = el('span', 'dsb-field-name');
                for (const part of name.parts) {
                    if (part.hit) holder.appendChild(el('mark', null, part.text));
                    else holder.appendChild(document.createTextNode(part.text));
                }
                line.appendChild(holder);
            });
            if (entry.moreText) line.appendChild(document.createTextNode(` \u00b7 ${entry.moreText}`));
            if (entry.cutText) line.appendChild(document.createTextNode(` ${entry.cutText}`));
            if (i === 0) {
                const target = showFieldTarget(row, S.query);
                const button = el('button', 'btn btn-sm btn-link dsb-show-field', 'Show field');
                button.type = 'button';
                button.setAttribute('aria-label', showFieldLabel(target.name, row.name || basename(row.path)));
                button.addEventListener('click', (e) => { e.stopPropagation(); showField(row, target.term); });
                line.appendChild(document.createTextNode(' '));
                line.appendChild(button);
            }
            parent.appendChild(line);
        });
    }

    /**
     * "Show field": the information dialog on Structure with the term in its filter. It belongs to the open dataset,
     * so another dataset is opened first, as choosing it from the hit would.
     */
    async function showField(row, term) {
        if (!S) return;
        if (row.path === services.currentPath()) hide();
        else if (!await choose(row.path, { check: true })) return;
        if (hiddenPromise) await hiddenPromise;
        await showStructureSearch(term);
    }

    // ---- choosing ------------------------------------------------------------------------

    function select(row) {
        if (!row) return;
        S.selected = row.path;
        S.focus = row.path;
        for (const tr of dom.tableWrap.querySelectorAll('tbody tr')) {
            const on = tr.dataset.path === row.path;
            tr.classList.toggle('selected', on);
            const b = tr.querySelector('.dsb-name');
            if (b) { if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); }
        }
        renderDetails(true);
    }

    /** Open a store, or enter a folder; an unreadable store only gets its reason shown. */
    function activate(row) {
        if (row.kind === 'folder') { goFolder(row.path); return; }
        if (row.error) { select(row); return; }
        if (S.ticks) { tick(row); return; }
        choose(row.path, { check: !!row.textHit });
    }

    /** Tick a dataset or clear its tick; one the agent has, and one too many, stay as they are. */
    function tick(row) {
        if (S.bar.busy() || !S.ticks.toggle(row)) return;
        S.selected = S.focus = row.path;
        S.detailsFor = undefined;
        render();
    }

    /** A click on a dataset: a path the server has not confirmed since the dialog opened is asked after first (capped), see dataset-browser-choose.js. */
    function choose(path, { check = false } = {}) {
        if (!path || !S || S.ticks) return null;
        return chooser.choose(path, { needsCheck: !isRemote(path) && (check || !S.confirmed.has(path)) });
    }

    /** The click was received: the row, the status line and the details pane's button say so at once (also when the check ends). */
    function paintChecking() {
        if (S) paintBusy(S, { table: dom.tableWrap, open: $('dsb-details-open'), status: dom.status, label: services.label, restoreStatus: announceSoon });
    }

    const chooser = createChooser({
        lookup: (paths, options) => services.lookup(paths, options),
        capped: ms => S.scope.capped('choose', ms), timedOut,
        onBusy: path => {
            S.checking = path;
            paintChecking();
        },
        onIdle: () => {
            if (!S) return;
            S.checking = null;
            paintChecking();
        },
        onUnavailable: path => {
            dropUnavailable(S, path);
            render();
        },
        proceed: async path => {
            const onChoose = S && S.onChoose;
            hide();
            if (onChoose) await onChoose(path);
            return path;
        }
    });

    // ---- the details pane ----------------------------------------------------------------

    function selectedRow() {
        if (!S || !S.selected) return null;
        return currentRows().rows.find(r => r.path === S.selected) || null;
    }

    /** What the listing already says of a row, in the shape of `/datasets/details`, for the first paint of the pane. */
    function listingMeta(row) {
        return {
            readable: !row.error, remote: isRemote(row.path), error: row.error || null, path: row.path, rel_path: row.rel_path || null,
            cells: row.cells, genes: row.genes, format: row.format, modified: row.modified, is_link: !!row.is_link, store_check: null
        };
    }

    /**
     * The details pane for the selected row. `force` draws it again (the selection or a pin changed); without it a pane
     * that already shows the selected row is left alone.
     */
    function renderDetails(force) {
        if (!S) return;
        const row = selectedRow();
        const key = row ? row.path : null;
        if (!force && S.detailsFor === key && (row || dom.details.firstChild)) return;
        S.detailsFor = key;
        clearTimeout(detailsTimer);
        S.scope.abort('details');
        const pane = dom.details;
        pane.textContent = '';
        if (!row) {
            pane.appendChild(el('p', 'dsb-details-empty', 'Choose a dataset to see what it holds.'));
            return;
        }
        const closeSheet = el('button', 'btn btn-sm btn-outline-secondary dsb-sheet-close', 'Close details');
        closeSheet.type = 'button';
        closeSheet.addEventListener('click', () => root.classList.remove('dsb-sheet'));
        pane.appendChild(closeSheet);
        pane.appendChild(el('h2', 'dsb-details-name', row.name || basename(row.path)));
        // The actions sit right under the name from the first paint and never move while the details arrive;
        // one that does not apply (Open for a store that cannot be opened) is disabled, not removed.
        const known = detailsCache.get(`${row.path}|0`) || null;
        const actions = el('div', 'dsb-actions');
        pane.appendChild(actions);
        const folder = row.kind === 'folder';
        const open = el('button', 'btn btn-sm btn-primary', folder ? 'Open folder' : !S.ticks ? 'Open' : S.ticks.has(row) ? 'Clear the tick' : 'Tick');
        open.type = 'button';
        open.id = 'dsb-details-open';
        open.disabled = !folder && (S.ticks ? !S.ticks.may(row) : !!row.error);
        open.addEventListener('click', () => (folder ? goFolder(row.path) : S.ticks ? tick(row) : choose(row.path, { check: !!row.textHit })));
        actions.appendChild(open);
        const pinned = !folder && S.pinned.has(row.path);
        const pin = el('button', 'btn btn-sm btn-outline-secondary', pinned ? 'Unpin' : 'Pin');
        pin.type = 'button';
        pin.id = 'dsb-details-pin';
        pin.disabled = folder;
        pin.setAttribute('aria-pressed', String(pinned));
        pin.addEventListener('click', async () => {
            const now = services.togglePin({ path: row.path, label: services.label(row.path) });
            if (now) S.pinned.add(row.path); else S.pinned.delete(row.path);
            await loadQuick();
            S.detailsFor = undefined;
            render();
        });
        actions.appendChild(pin);
        const copy = el('button', 'btn btn-sm btn-outline-secondary', 'Copy path');
        copy.type = 'button';
        copy.id = 'dsb-details-copy';
        copy.addEventListener('click', async () => {
            const text = (known && known.path) || row.path;
            try { await services.copy(text); copy.textContent = 'Copied'; } catch { copy.textContent = 'Copy failed'; }
            setTimeout(() => { copy.textContent = 'Copy path'; }, 1500);
        });
        actions.appendChild(copy);
        if (folder) {
            pane.appendChild(el('p', 'dsb-details-path', row.path));
            return;
        }
        pane.appendChild(el('dl', 'dsb-fields'));
        const info = el('div', 'dsb-about');
        pane.appendChild(info);
        pane.appendChild(el('div', 'dsb-details-body'));
        repaintDetails(row, known || listingMeta(row));
        if (!row.error) detailsTimer = setTimeout(() => { loadDetails(row); loadAbout(row, info); }, known ? 0 : DETAILS_DELAY_MS);
    }

    /**
     * What the dataset says about itself, under the facts of the store: the attribution when it has any, and
     * the README and the structure as disclosures that read their part when opened. A dataset that says
     * nothing adds nothing here.
     */
    async function loadAbout(row, holder) {
        const loader = services.infoLoader;
        if (!loader || !holder) return;
        const current = () => !!S && S.selected === row.path && holder.isConnected;
        if (!current()) return;
        const terms = row.textHit ? queryTerms(S.query) : [];
        holder.dataset.state = 'loading';
        showLoading(holder, 'Loading the attribution…');
        try {
            const about = await loader.load(row.path, 'about');
            if (!current()) return;
            endLoading(holder);
            if (!about.present && !about.has_readme) { holder.dataset.state = 'empty'; return; }
            holder.dataset.state = 'ready';
            if (about.present) drawAbout(holder, about, { compact: true, copy: services.copy });
            for (const [part, title, draw, show] of [['readme', 'README', drawReadme, about.has_readme], ['structure', 'Structure', drawStructure, true]]) {
                if (!show) continue;
                const more = el('details', 'dsb-about-more');
                more.dataset.part = part;
                more.appendChild(el('summary', null, title));
                const body = el('div', 'dsi-body');
                more.appendChild(body);
                let asked = false;
                more.addEventListener('toggle', () => {
                    if (!more.open || asked) return;
                    asked = true;
                    showPart(body, { loader, path: row.path, part, draw, current, compact: true }).then((ok) => {
                        if (!ok) asked = false;
                        else if (part === 'readme' && terms.length && row.matched.includes('readme')) markTerms(body, terms);
                    });
                });
                holder.appendChild(more);
                // a README that holds the words opens on the first of them
                if (part === 'readme' && terms.length && row.matched.includes('readme')) more.open = true;
            }
        } catch (e) {
            if (!current()) return;
            holder.dataset.state = 'error';
            showError(holder, `The attribution could not be read: ${(e && e.message) || 'unknown error'}`, () => loadAbout(row, holder));
        }
    }

    async function loadDetails(row) {
        if (!S || S.selected !== row.path) return;
        const signal = S.scope.signal('details');
        const url = (check) => `${services.urls.details}?path=${encodeURIComponent(row.path)}&check=${check}`;
        let meta = detailsCache.get(`${row.path}|0`);
        try {
            if (!meta) {
                const { ok, body } = await getJson(url(0), signal);
                if (S.selected !== row.path || signal.aborted) return;
                if (!ok) { showDetailsError(row, body.error || 'Not available'); return; }
                meta = body;
                detailsCache.set(`${row.path}|0`, meta);
            }
            repaintDetails(row, meta);
            // a local store is checked on its own (within the server's budget); a remote one on request
            if (!meta.remote && meta.readable && !detailsCache.has(`${row.path}|1`)) {
                const { ok, body } = await getJson(url(1), signal);
                if (!S || S.selected !== row.path || signal.aborted) return;
                if (ok) detailsCache.set(`${row.path}|1`, body);
            }
            if (S && S.selected === row.path && !signal.aborted) repaintDetails(row, meta);
        } catch (e) {
            if (isAbort(e)) return;
            if (S && S.selected === row.path) showDetailsError(row, (e && e.message) || 'The details could not be read');
        }
    }

    function showDetailsError(row, message) {
        const body = dom.details.querySelector('.dsb-details-body');
        if (!body) return;
        body.textContent = '';
        const p = el('p', 'dsb-reason', message);
        p.setAttribute('role', 'alert');
        body.appendChild(p);
    }

    function repaintDetails(row, meta) {
        const body = dom.details.querySelector('.dsb-details-body');
        const fields = dom.details.querySelector('.dsb-fields');
        if (!body || !fields) return;
        fields.textContent = '';
        body.textContent = '';
        const add = (term, value, cls) => {
            if (value === '' || value === null || value === undefined) return;
            fields.appendChild(el('dt', null, term));
            fields.appendChild(el('dd', cls || null, String(value)));
        };
        add('Path', meta.path === null || meta.path === undefined ? meta.rel_path : meta.path, 'dsb-details-path');
        add('Cells', countLabel(meta.cells));
        add('Genes', countLabel(meta.genes));
        add('Format', meta.format);
        add('Modified', meta.modified ? dateTimeLabel(meta.modified) : '');
        if (meta.size_bytes) add('File size', formatBytes(meta.size_bytes));
        if (meta.is_link && meta.link_target) add('Link to', meta.link_target, 'dsb-details-path');
        const badge = matchBadge(row);
        if (badge) add('This view', badge);
        if (!meta.readable) {
            const p = el('p', 'dsb-reason', meta.error || 'This store cannot be opened.');
            body.appendChild(p);
        }
        const chips = (title, items, total) => {
            if (!items || !items.length) return;
            const wrap = el('div', 'dsb-keys');
            wrap.appendChild(el('h3', null, `${title} (${total ?? items.length})`));
            const list = el('div', 'dsb-chiplist');
            for (const item of items.slice(0, 24)) list.appendChild(el('span', 'dsb-key', typeof item === 'string' ? item : item.name));
            if (items.length > 24 || (total && total > 24)) list.appendChild(el('span', 'dsb-key dsb-key-more', `+${(total || items.length) - 24}`));
            wrap.appendChild(list);
            body.appendChild(wrap);
        };
        chips('Obs', meta.obs_columns, meta.obs_columns_total);
        chips('Obsm', meta.obsm_keys, meta.obsm_total);
        chips('Layers', meta.layers_keys, meta.layers_total);
        // what the open panels use that this dataset lacks
        const missing = S.used && S.used.length && meta.readable && row.path !== services.currentPath() ? missingKeys(S.used, meta) : [];
        if (missing.length) {
            const warn = el('div', 'dsb-note dsb-note-warn');
            warn.id = 'dsb-missing-keys';
            warn.textContent = `The open panels use keys this dataset lacks: ${missing.map(m => `${m.key}: missing`).join(', ')}.`;
            body.appendChild(warn);
        }
        paintCheck(row, meta, body);
    }

    function paintCheck(row, meta, body) {
        const checked = detailsCache.get(`${row.path}|1`);
        const check = checked ? checked.store_check : meta.store_check;
        const box = el('div', 'dsb-check');
        box.id = 'dsb-check';
        if (!meta.readable) return;
        const sc = check || {};
        if (!sc.ran) {
            if (sc.reason === 'h5ad') box.textContent = sc.note || 'An .h5ad file is read whole: no chunk check applies.';
            else if (sc.reason === 'disabled') return;
            else if (sc.reason === 'unavailable') box.textContent = `The store check is not available${sc.error ? `: ${sc.error}` : ''}.`;
            else if (meta.remote) {
                const b = el('button', 'btn btn-sm btn-outline-secondary', 'Check chunking');
                b.type = 'button';
                b.id = 'dsb-check-run';
                b.addEventListener('click', async () => {
                    b.disabled = true;
                    b.textContent = 'Checking…';
                    try {
                        const { ok, body: result } = await getJson(`${services.urls.details}?path=${encodeURIComponent(row.path)}&check=1`);
                        if (ok) detailsCache.set(`${row.path}|1`, result);
                    } catch { /* shown below as not checked */ }
                    if (S && S.selected === row.path) repaintDetails(row, meta);
                });
                box.appendChild(b);
            } else {
                box.textContent = 'Checking the chunking…';
                box.dataset.state = 'checking';
            }
            body.appendChild(box);
            return;
        }
        const worst = sc.worst;
        const findings = sc.findings || [];
        box.classList.add(worst === 'warning' || worst === 'slow' ? 'dsb-note-warn' : 'dsb-note-ok', 'dsb-note');
        if (!findings.length) {
            box.textContent = sc.budget_reached ? `Checked part of the store in ${sc.budget_s} s: nothing found so far.` : 'Store check: no chunking problems found.';
        } else {
            const top = findings.slice().sort((a, b) => ['slow', 'warning', 'info'].indexOf(a.severity) - ['slow', 'warning', 'info'].indexOf(b.severity))[0];
            box.append(document.createTextNode(`Store check: ${top.summary}${findings.length > 1 ? ` (${findings.length} findings)` : ''} `));
            if (sc.docs) {
                const a = el('a', null, 'How to fix');
                a.href = sc.docs;
                a.target = '_blank';
                a.rel = 'noopener';
                box.appendChild(a);
            }
        }
        body.appendChild(box);
    }

    // ---- the banner and the footer -------------------------------------------------------

    function setBanner() {
        const banner = dom.banner;
        const lines = [];
        const pending = S.pending;
        const me = S.me || {};
        if (S.mode !== 'change' && pending) {
            const saved = pending.saved;
            const fp = saved && saved.fp;
            const counts = fp && Number.isFinite(fp.n_obs) ? ` (${fp.n_obs.toLocaleString('en-US')} cells x ${fp.n_var.toLocaleString('en-US')} genes)` : '';
            const was = saved ? services.label(saved.path) : (pending.missing || 'an unknown store');
            if (me.restricted) {
                lines.push(`This view was saved on ${lastFolderOfAbsolute(was)}, which ${notAvailableWords(saved ? saved.path : pending.missing)}. Its panels are kept. Choose a dataset to open them on.`);
                if (me.admin_contact) lines.push(`Ask ${me.admin_contact} for access.`);
            } else {
                lines.push(`This view was saved on ${was}${counts}` + (fp ? '.' : '; it records no fingerprint, so stores are matched by name only.'));
            }
        } else if (S.mode === 'change' && S.unavailableName) {
            lines.push(`${S.unavailableName} ${notAvailableWords(S.unavailableName)}.`);
            if (me.admin_contact) lines.push(`Ask ${me.admin_contact} for access.`);
        }
        if (S.note) lines.push(S.note);
        banner.textContent = '';
        banner.hidden = !lines.length;
        banner.classList.toggle('dsb-banner-warn', !!lines.length && !S.note);
        lines.forEach(l => banner.appendChild(el('div', null, l)));
        banner.dataset.mode = S.mode;
    }

    function announceSoon() {
        clearTimeout(statusTimer);
        statusTimer = setTimeout(() => {
            if (!S) return;
            const { rows } = currentRows();
            const stores = rows.filter(r => r.kind === 'store').length;
            const folders = rows.filter(r => r.kind === 'folder').length;
            const sort = effectiveSort();
            const among = inFolderPlace() && !searching() && sort.key && !sort.server && S.listing.more ? S.listing.offset : null;
            if (S.checking) {
                dom.status.textContent = `Checking ${services.label(S.checking)}…`;
                return;
            }
            let text = S.listing.loading && inFolderPlace() ? 'Loading…' : countSummary({ stores, folders, query: S.query, truncated: !!(S.remote && S.remote.truncated), sortedAmong: among });
            const described = rows.filter(r => r.textHit).length;
            if (described && !(S.listing.loading && inFolderPlace())) {
                const names = rows.filter(r => r.kind === 'store' && !r.textHit).length;
                text = `${names} name match${names === 1 ? '' : 'es'}, ${described} in descriptions`;
            }
            const counting = rows.filter(r => r.pending).length;
            if (counting) text += `, counting ${counting} dataset${counting === 1 ? '' : 's'}…`;
            if (S.mode !== 'change' && S.me && S.me.restricted) text += '. Only datasets shared with you are listed.';
            if (S.notice) text = `${S.notice} ${text}`;
            dom.status.textContent = text;
        }, 200);
    }

    // ---- keyboard ------------------------------------------------------------------------

    function moveFocus(buttons, index) {
        const i = Math.max(0, Math.min(buttons.length - 1, index));
        const b = buttons[i];
        if (!b) return;
        buttons.forEach(x => { x.tabIndex = x === b ? 0 : -1; });
        b.focus();
        const row = currentRows().rows.find(r => r.path === b.closest('tr').dataset.path);
        if (row) select(row);
    }

    function onTableKey(e) {
        const button = e.target.closest && e.target.closest('.dsb-name');
        if (!button || e.ctrlKey || e.metaKey || e.altKey) return;
        const buttons = tbodyButtons();
        const index = buttons.indexOf(button);
        const path = button.closest('tr').dataset.path;
        const row = currentRows().rows.find(r => r.path === path);
        if (e.key === ' ' && S.ticks) return;          // the button's own key: it ticks
        const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[e.key];
        if (step) { e.preventDefault(); moveFocus(buttons, index + step); return; }
        if (e.key === 'Home') { e.preventDefault(); moveFocus(buttons, 0); return; }
        if (e.key === 'End') { e.preventDefault(); moveFocus(buttons, buttons.length - 1); return; }
        if (e.key === 'ArrowLeft' || e.key === 'Backspace') {
            if (inFolderPlace() && S.listing.parent && S.folder !== S.folderRoot) { e.preventDefault(); goFolder(S.listing.parent === undefined ? '' : S.listing.parent); }
            return;
        }
        if (e.key === 'ArrowRight') {
            if (row && row.kind === 'folder') { e.preventDefault(); goFolder(row.path); }
            return;
        }
        if (e.key.length === 1 && !e.shiftKey || (e.key.length === 1 && e.shiftKey)) {
            clearTimeout(typeTimer);
            const rows = currentRows().rows;
            typeBuffer += e.key.toLowerCase();
            typeTimer = setTimeout(() => { typeBuffer = ''; }, TYPE_AHEAD_MS);
            const at = typeAheadIndex(rows, typeBuffer, index);
            if (at >= 0) { e.preventDefault(); moveFocus(buttons, at); }
        }
    }

    async function onSearchKey(e) {
        if (e.key === 'ArrowDown') {
            const buttons = tbodyButtons();
            if (buttons.length) { e.preventDefault(); moveFocus(buttons, Math.max(0, buttons.findIndex(b => b.tabIndex === 0))); }
        } else if (e.key === 'Enter') {
            e.preventDefault();
            if (!S.query) return;
            if (S.ticks) { moveFocus(tbodyButtons(), 0); return; }          // Enter in the search field ticks nothing unseen
            if (looksLikePath(S.query)) { await submitPath(S.query); return; }
            if (S.searching) await S.searching;
            if (S && S.textSearching) await S.textSearching;
            if (!S) return;
            const rows = currentRows().rows.filter(r => !r.error);
            const first = rows.find(r => r.kind === 'store') || rows[0];
            if (first) activate(first);
        }
    }

    // ---- wiring --------------------------------------------------------------------------

    dom.search.addEventListener('input', () => {
        if (!S) return;
        S.query = dom.search.value;
        S.limit = PAGE;
        scheduleSearch();
        render();
    });
    dom.search.addEventListener('keydown', onSearchKey);
    if (dom.refresh) dom.refresh.addEventListener('click', () => refresh());
    dom.regex.addEventListener('click', () => {
        if (!S) return;
        S.regex = !S.regex;       // regular expressions search names only: the descriptions are left out while it is on
        dom.regex.classList.toggle('active', S.regex);
        dom.regex.setAttribute('aria-pressed', String(S.regex));
        scheduleSearch();
        render();
        dom.search.focus();
    });
    dom.text.addEventListener('click', () => { toggleText(); dom.search.focus(); });
    dom.placesSelect.addEventListener('change', () => goPlace(dom.placesSelect.value));
    dom.tableWrap.addEventListener('keydown', onTableKey);
    dom.pathOpen.addEventListener('click', () => submitPath());
    dom.path.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); submitPath(); }
    });
    const nativeButtons = [dom.native];
    async function nativeClick(which) {
        if (!services.nativeOpen) return;
        let picked;
        try { picked = await services.nativeOpen(which); } catch { picked = null; }
        const path = typeof picked === 'string' ? picked : picked && picked.path;
        if (path) await choose(path);
    }
    dom.native.addEventListener('click', () => nativeClick(dom.native.dataset.which || undefined));

    // Escape closes the path field first, then the dialog
    root.addEventListener('keydown', (e) => {
        if (!S) return;
        if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code === 'KeyD' && S.textAllowed) { e.preventDefault(); toggleText(); return; }
        if (e.key === 'Escape' && S.pathOpen) { e.preventDefault(); e.stopImmediatePropagation(); closePathField(); (tbodyButtons()[0] || dom.search).focus(); return; }
        // Ctrl/Cmd+L also works where the browser delivers it (Safari keeps it for its address bar)
        if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'l') { e.preventDefault(); openPathField(); return; }
        // `/` and `~` start a path, as in the macOS and GTK file dialogs; a text field that already holds text keeps them
        if ((e.key === '/' || e.key === '~') && !e.ctrlKey && !e.metaKey && !e.altKey && !S.pathOpen) {
            const t = e.target;
            const typing = t && (t.isContentEditable || t.tagName === 'TEXTAREA' ||
                (t.tagName === 'INPUT' && !/^(button|checkbox|radio|submit|reset|range|color|file|image)$/.test(t.type)));
            if (typing && (t.isContentEditable ? t.textContent : t.value)) return;
            e.preventDefault();
            openPathField(e.key);
        }
    }, true);
    root.addEventListener('shown.bs.modal', () => {
        dom.search.focus();
        dom.search.select();
    });
    root.addEventListener('hidden.bs.modal', () => {
        root.classList.remove('dsb-sheet');
        clearTimeout(searchTimer);
        clearTimeout(textTimer);
        clearTimeout(detailsTimer);
        chooser.cancel();
        if (S) S.scope.abortAll('Dataset browser closed');
        const target = returnFocus && document.contains(returnFocus) ? returnFocus : document.getElementById('dataset-button');
        const resolve = S && S.resolve;
        if (S && S.bar) S.bar.remove();
        S = null;
        if (target && target.focus) target.focus();
        if (resolve) resolve(null);
    });

    // The dialog is closing from the moment it starts to hide (Escape, the close button, a choice) until its `hidden`
    // event, which ends the state: a dialog opened in between must wait for that event, not be ended by it.
    root.addEventListener('hide.bs.modal', () => {
        closing = true;
        hiddenPromise = new Promise(resolve => root.addEventListener('hidden.bs.modal', () => { hiddenPromise = null; resolve(); }, { once: true }));
    });

    function hide() {
        modal.hide();       // also before the dialog is seen (dialog-close.js keeps the request); nothing happens where it is not open
    }

    // ---- opening -------------------------------------------------------------------------

    /**
     * Show the browser.
     * @param {Object} [options]
     * @param {'change'|'view'|'set'|'several'} [options.mode] - change the dataset; choose one for a view that has none; choose one for a panel set;
     *     tick several (`options.several`)
     * @param {import('./dataset-browser-several.js').Several} [options.several]
     * @param {{view?: Object, saved?: Object|null, missing?: string|null}} [options.pending] - the view being given a dataset
     * @param {(path: string) => Promise|void} [options.onChoose] - not in the mode `several`, whose choice goes to `several.accept`
     * @param {string} [options.query] - search text to start with
     * @param {string} [options.unavailableName] - a dataset the user may not read (a revoked grant), named in the banner
     * @returns {Promise<null>} resolves when the dialog has closed
     */
    async function open(options = {}) {
        // one that is still closing has to finish first (its `hidden` event ends its state, not the new one's)
        if (S) hide();
        if (hiddenPromise) await hiddenPromise;
        closing = false;
        S = freshState(options);
        S.unavailableName = options.unavailableName || null;
        S.pinned = new Set();
        S.viewMatches = false;
        returnFocus = document.activeElement && document.activeElement !== document.body ? document.activeElement : document.getElementById('dataset-button');
        const closed = new Promise(resolve => { S.resolve = resolve; });
        const { several } = options;
        S.note = (several && several.note) || '';
        S.givenWords = (several && several.givenWords) || 'chosen already';
        if (S.ticks) S.bar = createBar(root.querySelector('.modal-footer'), { several, ticks: S.ticks, close: hide, repaint: () => { S.detailsFor = undefined; render(); } });
        root.classList.toggle('dsb-ticking', !!S.ticks);
        dom.title.textContent = several ? several.title : S.mode === 'change' ? 'Open a dataset' : S.mode === 'set' ? 'Choose a dataset for this panel set' : 'Choose a dataset for this view';
        dom.search.value = S.query;
        dom.regex.classList.remove('active');
        dom.regex.setAttribute('aria-pressed', 'false');
        dom.text.hidden = true;
        dom.textState.hidden = true;
        configureNative({ button: dom.native, buttons: nativeButtons, services: S.ticks ? { ...services, nativeOpen: null } : services, click: nativeClick });
        dom.hintPath.textContent = services.shortcut.path;
        dom.tableWrap.textContent = '';
        dom.tableWrap.appendChild(el('div', 'dsb-state', 'Loading…'));
        dom.details.textContent = '';
        dom.pathError.hidden = true;
        closePathField();
        S.places = buildPlaces({ me: null, rootEntries: [], remote: !S.ticks });
        renderRefresh();
        modal.show();
        const mine = S;
        // nothing below waits for the network but `me`, which the caller has read already (cached): every read starts at
        // once, and each repaints when it lands
        const me = await services.me().catch(() => null);
        if (S !== mine) return closed;
        S.me = me;
        const landed = job => job.then(value => {
            if (S === mine) render();
            return value;
        });
        (services.textSearchAllowed ? services.textSearchAllowed().catch(() => true) : Promise.resolve(false)).then(allowed => {
            if (S !== mine) return;
            S.textAllowed = !!allowed;
            renderTextToggle();
            if (!S.ready || !wantsText()) return;
            scheduleText(true);
            render();
        });
        const stored = services.stored();
        S.pinned = new Set(stored.pins.map(p => p.path));
        setBanner();
        const saved = (S.pending && S.pending.saved) || null;
        // a root listing read before is shown at once, and read again behind it
        const kept = services.listings ? services.listings.get(cacheUser(), listingId('', { key: 'name', dir: 'asc' })) : null;
        S.folder = '';
        S.placeId = 'root';
        S.viewMatches = !!saved;
        if (kept) {
            applyListing(S.listing, kept);
            S.listing.stale = true;
            syncPlaces(kept.entries);
        } else syncPlaces([]);
        // Recent and Pinned are named by their stored labels until the lookup answers
        S.recents = recentEntries(stored.recents, []).map((entry, i) => ({ ...entry, kind: 'store', openedAt: stored.recents[i].openedAt }));
        S.pinsList = recentEntries(stored.pins, []).map((entry, i) => ({ ...entry, kind: 'store', pinnedAt: stored.pins[i].pinnedAt }));
        S.ready = true;
        scheduleSearch();
        if (options.startFolder) {
            // a folder the desktop app was handed: the place that holds it, then the folder itself
            const holder = S.places.find(p => p.kind === 'folder' && p.folder && options.startFolder.startsWith(p.folder.replace(/\/+$/, '') + '/'));
            if (holder) { S.placeId = holder.id; S.folderRoot = holder.folder; }
            goFolder(options.startFolder);
        } else if (!S.query && S.mode === 'change' && S.recents.length > 0) goPlace('recent');
        else render();
        const atRoot = inFolderPlace() && !S.folder;
        // the folder read is not behind the lookup, the matches or the open panels: it is its own
        landed(atRoot ? loadFolder({ refresh: !!kept }) : whileRefreshing(refreshRoot)).then(() => {
            if (S !== mine || kept || !S.ready) return;
            syncPlaces(S.rootEntries);
            render();
        });
        landed(loadQuick());
        S.used = S.mode === 'change' ? services.usedKeys() : [];
        // the stores that match the view (only a view that is being given a dataset has any), the filter on unless the user has started on something else
        if (saved) landed(services.candidates(saved, { signal: S.scope.signal('candidates') }).catch(() => [])).then(candidates => {
            if (S !== mine) return;
            for (const c of candidates || []) if (c.match && c.match !== 'other') S.matchOf.set(c.path, c);
            if (S.mode !== 'change' && !S.query && !filtersActive(S.filters) && [...S.matchOf.values()].some(c => matchesView(c))) S.filters.matches = true;
            render();
        });
        return closed;
    }

    return { open, close: hide, isOpen: () => !!S && !closing };
}
