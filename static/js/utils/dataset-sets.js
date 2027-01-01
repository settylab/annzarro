/**
 * Panel sets stored in a dataset (server: /api/v1/dataset/panel-sets, core/dataset_panel_sets.py): the calls, and the pure
 * rules the Load dialog, the Save dialog, the welcome list and the open-time offer draw, so the Node suite tests what
 * the page runs.
 *
 * A set from a dataset is a stranger's: the server strips the dataset and store paths from it, and `planOfDatasetSet`
 * applies it to the dataset being opened and to no other, whatever the document says. Nothing here opens a set by
 * itself: `offerDecision` only says whether to ASK, and the answer "Don't offer this again" (`createOfferTicks`) can
 * only stop the question, never answer it.
 *
 * Nothing is cached: every call asks the server, and a save, delete or default change is followed by a new listing
 * (the callers do that), so a set that was overwritten is never served from a held copy.
 */
import { hw } from './host-words.js';
import { appUrl } from './app-url.js';
import { csrfFetch } from './csrf.js';
import { panelSetToView } from './deeplink.js';
import { storeName } from './view-store.js';
import { isAbort, newController, readJson } from './load-scope.js';
import { placeTexts, savedNoticeFor } from './set-places.js';

const BASE = '/api/v1/dataset/panel-sets';
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export const URLS = {
    list: () => appUrl(BASE),
    load: () => appUrl(`${BASE}/load`),
    writeCheck: () => appUrl(`${BASE}/write-check`),
    save: () => appUrl(`${BASE}/save`),
    remove: () => appUrl(`${BASE}/delete`),
    setDefault: () => appUrl(`${BASE}/default`)
};

/** The wait for the listing that decides the offer; past it the dataset opens as usual (design 4.4). */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export const OFFER_BUDGET_MS = 2000;

const withPath = (url, path, extra = {}) => {
    const q = new URLSearchParams({ dataset_path: path });
    for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== null) q.set(k, String(v));
    return `${url}?${q}`;
};

async function answer(response) {
    const body = await readJson(response, { fallback: null });
    if (response.ok) return { ok: true, status: response.status, body };
    return {
        ok: false, status: response.status, body,
        reason: (body && body.reason) || 'error',
        message: (body && (body.error || body.message)) || `${hw.Actor} answered ${response.status}.`,
        confirm: (body && body.confirm) || null
    };
}

/**
 * The calls. Each returns `{ok: true, status, body}` or `{ok: false, status, reason, message, confirm, body}` and never throws
 * (a network failure is `reason: 'network'`; an aborted call, `reason: 'aborted'`).
 * @param {{fetchImpl?: function, writeFetch?: function}} [env]
 */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function createDatasetSetsClient({ fetchImpl = (...a) => globalThis.fetch(...a), writeFetch = csrfFetch } = {}) {
    const read = async (url, signal) => {
        try { return await answer(await fetchImpl(url, { signal })); } catch (error) { return failure(error); }
    };
    const write = async (url, body) => {
        try {
            return await answer(await writeFetch(url, {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
            }, { fetchImpl }));
        } catch (error) { return failure(error); }
    };
    return {
        list: (path, { withDefault = false, signal } = {}) =>
            read(withPath(URLS.list(), path, withDefault ? { with_default: 1 } : {}), signal),
        load: (path, key, { signal } = {}) => read(withPath(URLS.load(), path, { key }), signal),
        writeCheck: (path, { signal } = {}) => read(withPath(URLS.writeCheck(), path), signal),
        save: (path, { name, set, overwrite = false, makeDefault = null, confirmUnlocked = false }) =>
            write(withPath(URLS.save(), path), {
                name, set, overwrite: overwrite || false, default: makeDefault,      // true, or the version of the set to replace
                ...(confirmUnlocked ? { confirm_unlocked: true } : {})
            }),
        remove: (path, key, { confirmUnlocked = false, version = null } = {}) =>
            write(withPath(URLS.remove(), path), { key, ...(version ? { version } : {}), ...(confirmUnlocked ? { confirm_unlocked: true } : {}) }),
        setDefault: (path, key, { confirmUnlocked = false } = {}) =>
            write(withPath(URLS.setDefault(), path), { key, ...(confirmUnlocked ? { confirm_unlocked: true } : {}) })
    };
}

function failure(error) {
    if (isAbort(error)) return { ok: false, status: 0, reason: 'aborted', message: '', confirm: null, body: null };
    return { ok: false, status: 0, reason: 'network', message: hw.unreachable, confirm: null, body: null };
}

/**
 * The listing with the default's document, within `ms`; null when it did not come in time or failed (the dataset then opens
 * as usual and the welcome list shows the sets when they arrive).
 */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export async function listWithBudget(client, path, ms = OFFER_BUDGET_MS, timers = globalThis) {
    const controller = newController();
    const timer = timers.setTimeout(() => controller.abort(), ms);
    try {
        const reply = await client.list(path, { withDefault: true, signal: controller.signal });
        return reply.ok ? reply.body : null;
    } finally {
        timers.clearTimeout(timer);
        controller.release();
    }
}

// ---- the plan of a set from a dataset ----------------------------------------------------------------------

/**
 * The set as the loader reads a stored panel set (`panelSetToView` takes it): the document of a set read from the dataset
 * `datasetPath`, applied to that dataset only. Whatever the document names (`dataset`, `datasetAbs`, `datasetName`,
 * `view.store.path/abs/name`) is dropped; the data tier of its fingerprint stays, recorded against the dataset being opened, so
 * the comparison "saved on other cells or genes" still runs (utils/view-store.js). Null for something that is not a set.
 */
// export-unused-ok: consumed by SessionManager.loadDatasetSet and copyDatasetSet
export function sessionOfDatasetSet(set, datasetPath) {
    if (!set || typeof set !== 'object') return null;
    const rest = { ...set };
    for (const name of ['dataset', 'datasetAbs', 'datasetName']) delete rest[name];
    let view = rest.view;
    if (view && typeof view === 'object') {
        const { store, ...others } = view;
        const fp = store && typeof store === 'object' && store.fp && typeof store.fp === 'object' ? store.fp : null;
        view = fp ? { ...others, store: { path: datasetPath, name: storeName(datasetPath), fp } } : others;
        rest.view = view;
    }
    return { ...rest, dataset: datasetPath };
}

/** The plan (`panelSetToView`) of a set from a dataset, applied to that dataset and no other. Null for junk. */
// export-unused-ok: the Node suite and the offer (C9) use it
export function planOfDatasetSet(set, datasetPath) {
    const doc = sessionOfDatasetSet(set, datasetPath);
    const plan = doc ? panelSetToView(doc) : null;
    if (!plan) return null;
    plan.datasetPath = datasetPath;
    return plan;
}

/**
 * Apply a panel set read from the open dataset on that dataset and no other: `mode` is `current` (its panels in the saved layout)
 * or `add` (listed closed). `apply` is the page's applier of a plan (main.js `_applyPanelSet`), the one a Load button's
 * mode ends in.
 * @returns {Promise<{status: string, message?: string}>}
 */
// export-unused-ok: used by the section through hooksOf
export async function loadDatasetSet(set, { mode = 'current', name = '', datasetPath, apply }) {
    if (!datasetPath) return { status: 'error', message: 'Open the dataset first.' };
    const doc = sessionOfDatasetSet(set, datasetPath);
    const plan = doc ? panelSetToView(doc) : null;
    if (!plan) return { status: 'error', message: 'This is not a panel set.' };
    try {
        const applied = await apply(plan, doc, { add: mode === 'add', onDataset: datasetPath, keepDataset: true });
        if (applied && applied.status && applied.status !== 'success') return applied;
        return { status: 'success', message: `Loaded "${name || set.name || ''}"` };
    } catch (error) {
        return { status: 'error', message: error.message };
    }
}

/**
 * Save a copy of a set of the dataset at `datasetPath` among the user's own panel sets (the server's sessions/save, so that store's
 * permissions, quotas and name rule apply unchanged): the set's view, recorded against that dataset, whatever is open by then.
 * `overwrite`: the version of the set the user said yes to replacing; without it a name that is taken comes back as `taken`.
 * @returns {Promise<{status: string, message?: string, taken?: Object}>}
 */
// export-unused-ok: used by the section through hooksOf
export async function copyDatasetSet(set, name, { datasetPath, sessionManager, post, url, overwrite }) {
    if (!datasetPath || !name) return { status: 'error', message: 'Open the dataset first.' };
    try {
        const { store } = await sessionManager.settleStoreOfView(3000, datasetPath);
        const doc = sessionOfDatasetSet(set, datasetPath);
        if (!doc) return { status: 'error', message: 'This is not a panel set.' };
        const body = { ...doc, name, timestamp: new Date().toISOString(), dataset: store ? store.path : datasetPath, datasetName: '', overwrite };
        if (store && store.abs) body.datasetAbs = store.abs;
        const fp = doc.view && doc.view.store && doc.view.store.fp;
        if (body.view && store) body.view = { ...body.view, store: { ...store, ...(fp ? { fp } : {}) } };
        const response = await post(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        sessionManager.invalidatePanelSets();
        if (response.ok) return { status: 'success', message: `Copied "${name}"` };
        const said = await readJson(response, { fallback: null });
        return { status: 'error', message: (said && said.error) || `${hw.Actor} answered ${response.status}.`, ...(said && said.taken ? { taken: said.taken } : {}) };
    } catch (error) {
        return { status: 'error', message: error.message };
    }
}

// ---- the Save dialog -----------------------------------------------------------------------------------------

/** Longest key the server writes (core/dataset_panel_sets.py MAX_KEY_WRITE). */
const KEY_CHARS = 80;
const RESERVED = /^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i;

/**
 * The key the server stores a set under for `name`: letters, digits, space, `_` and `-`, trimmed, at most 80 characters (the
 * server's `key_for`, so the dialog can tell an overwrite before it asks). '' for a name that names nothing.
 */
// export-unused-ok: used by describeSave
export function datasetKeyOf(name) {
    const key = String(name ?? '').replace(/[/\\]/g, '_').replace(/\.\./g, '_').replace(/[^\p{L}\p{N} _-]/gu, '').trim().slice(0, KEY_CHARS).trim();
    return !key || key.startsWith('.') || RESERVED.test(key) || !/[\p{L}\p{N}]/u.test(key) ? '' : key;
}

/**
 * What pressing "Save in dataset" asks (design 4.2), as data. Two keys that differ only in case are one set.
 * @param {{name: string, label: string, sets: Array<{key: string, name?: string}>, defaultKey: string|null,
 *          offerTicked?: boolean|null, confirm?: string|null}} input  `offerTicked` null: the box's first state
 * @returns {{key: string, exists: boolean, replaces: boolean|string, existingName: string, lines: string[], offerTicked: boolean,
 *            defaultFlag: boolean|null, replacedDefault: string, confirm: string, button: string}}
 */
// export-unused-ok: used by the Save dialog (save-in-dataset.js)
export function describeSave({ name, label, sets, defaultKey, offerTicked = null, confirm = null }) {
    const wanted = datasetKeyOf(name);
    const found = (sets || []).find(s => s.key.toLowerCase() === wanted.toLowerCase()) || null;
    const key = found ? found.key : wanted;
    const exists = !!found;
    const tick = offerTicked === null ? exists && key === defaultKey : !!offerTicked;
    const other = defaultKey && defaultKey !== key ? (sets || []).find(s => s.key === defaultKey) : null;
    const lines = [`Save "${name}" in ${label}? This writes into the dataset (uns/annzarro).`];
    if (exists) lines.push(`It replaces the panel set "${found.name || found.key}" stored there.`);
    const replacedDefault = tick && other ? (other.name || other.key) : '';
    return {
        // the very set the question is about; true where the server told no version
        key, exists, replaces: found ? found.version || true : false, existingName: found ? (found.name || found.key) : '', lines, offerTicked: tick,
        // ticked: this set becomes the default; unticked while it is the default: it no longer is; otherwise the default is left as it is
        defaultFlag: tick ? true : (exists && key === defaultKey ? false : null),
        replacedDefault, confirm: confirm || '', button: confirm ? 'Save anyway' : 'Save in dataset'
    };
}

/** What the Save dialog says after a save in the dataset. */
// export-unused-ok: used by the Save dialog (save-in-dataset.js)
export function savedNotice(name, label, offered) {
    return `${savedNoticeFor('dataset', name, placeTexts(), label)}${offered ? ' It is offered when the dataset opens.' : ''}`;
}

// ---- when to ask ---------------------------------------------------------------------------------------------

/** How a dataset is opened (`source`), as main.js names it. */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export const OPEN_SOURCES = ['external', 'user', 'default', 'link', 'autosave', 'view', 'refresh'];

/**
 * Whether opening a dataset asks about its default panel set (design 4.4). Pure.
 * @param {{source: string, panelsOpen?: number, linkHasView?: boolean, navigationType?: string,
 *          hasUsableDefault?: boolean, offerEnabled?: boolean, suppressed?: boolean}} input
 * @returns {{offer: boolean, reason: string}}
 */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function offerDecision(input) {
    const { source, panelsOpen = 0, linkHasView = false, navigationType = 'navigate',
            hasUsableDefault = false, offerEnabled = true, suppressed = false } = input || {};
    if (!hasUsableDefault) return { offer: false, reason: 'no_default' };
    if (!offerEnabled) return { offer: false, reason: 'site_off' };
    if (suppressed) return { offer: false, reason: 'suppressed' };
    if (navigationType === 'reload' || navigationType === 'back_forward') return { offer: false, reason: 'history' };
    switch (source) {
        case 'external': return { offer: true, reason: 'external' };           // the desktop's own opens: any panels
        case 'user':
        case 'default':
            return panelsOpen > 0 ? { offer: false, reason: 'panels_open' } : { offer: true, reason: source };
        case 'link':
            if (linkHasView) return { offer: false, reason: 'link_view' };
            return panelsOpen > 0 ? { offer: false, reason: 'panels_open' } : { offer: true, reason: 'link' };
        default: return { offer: false, reason: 'source' };                    // autosave, view, refresh, anything else
    }
}

// ---- "Don't offer this again for this dataset" -----------------------------------------------------------

export const OFFER_TICK_KEY = 'annzarro.defaultSetOffer';
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export const OFFER_TICK_LIMIT = 200;

/**
 * The per-dataset answers "do not offer", in the browser's convenience storage (utils/convenience-storage.js): a JSON object
 * `{<dataset path as the server names it>: 'off'}`, at most 200, the oldest dropped. Per browser and per path, not in the
 * dataset. It can only stop the question; nothing in an address or a dataset can set or clear it.
 * @param {Storage|null} storage
 */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function createOfferTicks(storageOrGetter) {
    // a getter is asked at each use, for a storage setting that is known only after start
    const storage = () => (typeof storageOrGetter === 'function' ? storageOrGetter() : storageOrGetter);
    let held = {};            // used when the storage is missing or blocked: the tab remembers for its own life
    const read = () => {
        const area = storage();
        if (!area) return held;
        try {
            const parsed = JSON.parse(area.getItem(OFFER_TICK_KEY) || '{}');
            if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
            return Object.fromEntries(Object.entries(parsed).filter(([k, v]) => typeof k === 'string' && v === 'off'));
        } catch { return held; }
    };
    const write = (entries) => {
        held = entries;
        const area = storage();
        if (!area) return;
        try { area.setItem(OFFER_TICK_KEY, JSON.stringify(entries)); } catch { /* storage full or blocked */ }
    };
    return {
        suppressed: (path) => Object.prototype.hasOwnProperty.call(read(), path),
        suppress(path) {
            if (typeof path !== 'string' || !path) return;
            const entries = read();
            delete entries[path];                       // re-added last: the newest
            entries[path] = 'off';
            const keys = Object.keys(entries);
            for (const key of keys.slice(0, Math.max(0, keys.length - OFFER_TICK_LIMIT))) delete entries[key];
            write(entries);
        },
        clear(path) {
            const entries = read();
            if (!(path in entries)) return;
            delete entries[path];
            write(entries);
        },
        all: () => Object.keys(read())
    };
}

// ---- the cards and lines -------------------------------------------------------------------------------------

// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export const DEFAULT_BADGE = { text: 'Default', title: 'Offered when this dataset opens.' };

/** The sentence under a set the server could not use, or ''. */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function problemText(item) {
    return item && item.problem ? (item.message || 'Cannot be read.') : '';
}

/** What the delete button of a card asks. */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function deleteQuestion(name) {
    return `Delete "${name}" from the dataset? This changes the dataset file.`;
}

/** The notification after "Copy to my panel sets". */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function copiedNotice(name) {
    return `Copied "${name}" to your panel sets.`;
}

/**
 * The line under the name field of the Save dialog about the file's lock, from a `write-check` reply.
 * @returns {{kind: 'in_use'|'stale'|'undetectable'|'ok', text: string, holders: string, confirm: string, canSave: boolean}}
 */
// export-unused-ok: consumed by the Load and Save dialogs, the welcome list and the offer (C7 to C9)
export function lockLine(check) {
    const none = { kind: 'ok', text: '', holders: '', confirm: '', canSave: true };
    if (!check || check.lock === undefined || check.lock === 'not_applicable') return none;
    const holders = Array.isArray(check.holders) && check.holders.length
        ? `Open in: ${check.holders.map(h => `${h.name} (${h.pid})`).join(', ')}` : '';
    if (check.lock === 'in_use') {
        return { kind: 'in_use', text: 'This file is open in another program or another AnnZarro; close it there to save here.', holders, confirm: '', canSave: false };
    }
    if (check.stale_write_flag) {
        return { kind: 'stale', text: 'This file is marked as open for writing, but no program has it open.', holders, confirm: '', canSave: false };
    }
    if (check.lock === 'undetectable' && check.confirm) {
        return { kind: 'undetectable', text: '', holders: '', confirm: check.confirm.message || '', canSave: true };
    }
    return none;
}
