/**
 * The panel sets stored in the open dataset, as the Load dialog's "In this dataset" section and the welcome list's
 * compact cards draw them (design 4.1 and 4.3). One module for both, so the cards look and behave the same.
 *
 * Every name, key, label and sentence that came out of a dataset is set with `textContent`. A set is never held: the
 * section asks the server again each time it is drawn, and after each delete.
 */
import { Config } from './config.js';
import { DataManager } from './data-manager.js';
import { csrfFetch } from './utils/csrf.js';
import { createLoadActions, setTip } from './panelset-load-ui.js';
import { dialogNote, askInCard } from './ui/card-dialog.js';
import { convenienceStorage } from './utils/convenience-storage.js';
import { canModify, lockReason } from './utils/session-permissions.js';
import { savedSetNamed } from './utils/panel-set-name.js';
import { tellLate, notKnown, neverKnown } from './utils/late-answer.js';
import { panelIconStrip } from './ui/panel-entry.js';
import { armSetPanels, disarmSetPanels } from './ui/set-panels.js';
import { descriptionBlock } from './ui/change-card.js';
import { changesOnScreen } from './app/kept-filter.js';
import { storeName } from './utils/view-store.js';
import { saveTextFile } from './utils/download-file.js';
import { currentPlaceTexts, currentCardTexts } from './utils/place-facts.js';
import { DEFAULT_BADGE, problemText, deleteQuestion, copiedNotice, createDatasetSetsClient, createOfferTicks, loadDatasetSet, copyDatasetSet } from './utils/dataset-sets.js';

const currentPath = () => DataManager.getCurrentDataset() || '';
let _applier = null;
let _keptWhere = null;

/** The page's applier of a plan (main.js `_applyPanelSet`): what a card's Load ends in, and the reader of the user's kept filter (the `where` of the
 * intent) that every list's "What will change" says the opened view replaces. Registered once at start. */
export function setDatasetSetApplier(fn, keptWhere = null) { _applier = fn; _keptWhere = keptWhere; }
const _listeners = new Set();

/** Be told when a set of the open dataset was deleted or saved, so another list redraws. Returns the unsubscribe function. */
function onDatasetSetsChanged(fn) {
    _listeners.add(fn);
    return () => _listeners.delete(fn);
}

/** Say that the sets of the open dataset changed (after a save or a delete). @private */
export function announceDatasetSetsChanged() {
    for (const fn of [..._listeners]) { try { fn(); } catch (error) { console.error(error); } }
}

/**
 * What the cards need of the page, from the session manager and the notice function.
 * @private
 */
function hooksOf({ sessionManager, notify, done, changed, copied, apply = null, keptWhere = null }) {
    return {
        load: (set, options) => loadDatasetSet(set, { ...options, datasetPath: currentPath(), apply: apply || _applier }),
        copy: (set, name) => copyDatasetSet(set, name, { datasetPath: currentPath(), sessionManager, post: csrfFetch, url: Config.API.SESSIONS_SAVE }),
        existing: async (name) => {
            const found = savedSetNamed(await sessionManager.listSessions(false), name);
            return found ? { canReplace: canModify(found), reason: canModify(found) ? '' : lockReason(found) } : null;
        },
        getCurrent: () => sessionManager.getCurrentDatasetInfo(),
        // the words of a set and "What will change" for opening it here: what the strip's pop-over shows above the panels
        extras: (set, datasetPath, panels) => {
            const out = descriptionBlock(set && set.description);
            const view = set && set.view;
            out.append(changesOnScreen(datasetPath, view, panels, (keptWhere || _keptWhere || (() => undefined))(), sessionManager));
            return out;
        },
        pageReady: () => (sessionManager.isReady() ? null : sessionManager.whenReady()),
        ask: askInCard, note: dialogNote, notify, done, copied,
        changed: () => { if (changed) changed(); announceDatasetSetsChanged(); }
    };
}

/**
 * Draw the section into `host` (emptied first, hidden when the dataset has no sets); resolves to what was drawn.
 * @param {HTMLElement} host
 * @param {{datasetPath?: string, compact?: boolean, sessionManager: Object, notify: function,
 *          done?: function, changed?: function, copied?: function, client?: Object, ticks?: Object}} env
 *   compact: the welcome list (items, no delete); done: after a load that opens panels (the dialog closes);
 *   changed: after a delete (the other lists redraw); copied: after a copy (the saved sets list redraws)
 * @returns {Promise<{shown: number, canWrite: boolean}>}
 */
async function drawDatasetSets(host, options) {
    const client = options.client || createDatasetSetsClient();
    const ticks = options.ticks || createOfferTicks(() => convenienceStorage(Config.SERVER_CONFIG, window));
    const datasetPath = options.datasetPath || currentPath();
    const { compact = false } = options;
    const env = { client, ticks, datasetPath, compact, hooks: hooksOf(options) };
    host.replaceChildren();
    host.hidden = true;
    host.dataset.canWrite = 'false';          // the Load dialog's empty line says whether Save can store a set here
    if (!datasetPath) return { shown: 0, canWrite: false };
    const reply = await client.list(datasetPath);
    if (!document.contains(host)) return { shown: 0, canWrite: false };
    if (!reply.ok || !reply.body) return { shown: 0, canWrite: false };
    const { sets = [], default: defaultKey = null, can_write: canWrite = false } = reply.body;
    host.dataset.canWrite = String(!!canWrite);
    env.canWrite = canWrite && !compact;      // the welcome list has no delete
    const suppressed = ticks.suppressed(datasetPath);
    if (!sets.length && !suppressed) return { shown: 0, canWrite };
    host.hidden = false;
    host.dataset.datasetPath = datasetPath;
    const label = storeName(datasetPath) || datasetPath;

    if (compact) {
        // the welcome list draws its own heading; the Load dialog's section has one (load-places.js)
        const heading = document.createElement('h6');
        heading.className = 'dataset-sets-heading';
        heading.title = currentPlaceTexts().dataset.tooltip;
        heading.append(currentPlaceTexts().dataset.heading);
        const of = document.createElement('span');
        of.className = 'dataset-sets-of text-muted';
        of.textContent = ` ${label}`;
        heading.appendChild(of);
        host.appendChild(heading);
    }

    const list = document.createElement('div');
    list.className = compact ? 'sessions-list dataset-sets-list' : 'session-grid dataset-sets-list';
    host.appendChild(list);
    const ordered = [...sets].sort((a, b) => (b.key === defaultKey) - (a.key === defaultKey));
    const cards = ordered.map(item => drawCard(item, { ...env, label, isDefault: item.key === defaultKey }));
    list.append(...cards);

    if (suppressed) {
        const row = document.createElement('label');
        row.className = 'dataset-sets-offer form-check small mt-2';
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.className = 'form-check-input';
        box.checked = false;
        box.addEventListener('change', () => {
            if (box.checked) { ticks.clear(datasetPath); row.remove(); }
        });
        const text = document.createElement('span');
        text.className = 'form-check-label';
        text.textContent = 'Offer the default panel set when this dataset opens';
        row.append(box, text);
        host.appendChild(row);
    }
    return { shown: cards.length, canWrite };
}

function drawCard(item, env) {
    const { client, datasetPath, compact, hooks, label, canWrite, isDefault } = env;
    const card = document.createElement('div');
    card.className = compact ? 'session-item dataset-set-card' : 'session-card dataset-set-card';
    card.dataset.sessionName = item.name || item.key;       // the dialog's search reads it
    card.dataset.setKey = item.key;
    if (isDefault) card.classList.add('is-default');

    const header = document.createElement('div');
    header.className = 'session-card-header';
    const title = document.createElement('h5');
    title.className = 'session-card-title';
    title.textContent = item.name || item.key;
    header.appendChild(title);
    if (isDefault) {
        const badge = document.createElement('span');
        badge.className = 'dataset-set-default-badge';
        badge.textContent = DEFAULT_BADGE.text;
        setTip(badge, DEFAULT_BADGE.title);
        title.appendChild(document.createTextNode(' '));
        title.appendChild(badge);
    }
    const dataset = document.createElement('div');
    dataset.className = 'session-card-dataset';
    const subtitle = document.createElement('span');
    subtitle.className = 'session-card-subtitle';
    subtitle.textContent = label;
    dataset.appendChild(subtitle);
    header.appendChild(dataset);
    card.appendChild(header);

    const footer = document.createElement('div');
    footer.className = 'session-card-footer';

    if (item.problem) {
        card.classList.add('dataset-set-unusable');
        const why = document.createElement('div');
        why.className = 'dataset-set-problem small text-warning-emphasis';
        why.textContent = problemText(item);
        card.appendChild(why);
        if (canWrite) footer.appendChild(deleteButton(card, item, env));      // an unreadable set can still be removed
    } else {
        const strip = document.createElement('button');
        strip.type = 'button';
        strip.className = 'session-card-preview';
        strip.dataset.setKey = item.key;
        strip.disabled = true;
        strip.innerHTML = '<div class="panel-preview-loading" aria-busy="true">Loading…</div>';
        card.appendChild(strip);
        const meta = document.createElement('div');
        meta.className = 'session-card-date small text-muted';
        const closed = Math.max(0, (item.total || 0) - (item.open || 0));
        meta.textContent = [`${item.open || 0} open, ${closed} closed`,
            item.annzarro ? `saved with AnnZarro ${item.annzarro}` : null, `stored in ${label}`].filter(Boolean).join(' · ');
        card.appendChild(meta);
        let held = null;                                            // fetched on first use, for the card's life only
        const fetchSet = async () => {
            if (held) return held;
            const got = await client.load(datasetPath, item.key);
            if (!got.ok) throw new Error(got.message || 'This panel set cannot be read.');
            held = got.body.set;
            return held;
        };
        fetchSet().then(set => {
            if (!document.contains(card)) return;
            const panels = openedPanels(set);
            if (panels.length) {
                strip.replaceChildren(panelIconStrip(panels, { max: 7 }));
                strip.disabled = false;
                armSetPanels(strip, { panels, label: `"${item.name || item.key}"`, dataset: label, extras: () => hooks.extras(set, datasetPath, panels) });
            } else {
                strip.innerHTML = `<div class="panel-preview-empty">${item.styleOnly ? 'A style, no panels' : 'No panels'}</div>`;
                disarmSetPanels(strip);
            }
        }).catch(() => { strip.innerHTML = '<div class="panel-preview-empty">Preview unavailable</div>'; });

        const actions = createLoadActions({
            compact,
            kind: 'dataset',
            remove: canWrite ? deleteButton(card, item, env) : null,      // slot 5: absent where writing is off or refused
            // slot 4: the set as a file, the same document a saved set's Download writes
            download: async () => {
                hooks.note(card, '');
                try {
                    const set = await fetchSet();
                    saveTextFile(JSON.stringify(set, null, 2), `${item.name || item.key}.json`);
                } catch (error) {
                    hooks.note(card, error.message);
                }
            },
            getCurrent: hooks.getCurrent,
            pageReady: hooks.pageReady,
            onLoad: async (mode) => {
                actions.setBusy(true);
                hooks.note(card, '');
                try {
                    const set = await fetchSet();
                    if (mode === 'copy') { await copy(card, item, set, env); return; }
                    const result = await hooks.load(set, { mode: mode === 'add' ? 'add' : 'current', name: item.name || item.key });
                    if (result.status === 'success' || result.status === 'no-data') { if (mode !== 'add' && hooks.done) hooks.done(); }
                    else if (result.status !== 'cancelled') hooks.note(card, result.message || 'This panel set could not be loaded.');
                } catch (error) {
                    hooks.note(card, error.message);
                } finally {
                    if (document.contains(card)) actions.setBusy(false);
                }
            }
        });
        footer.appendChild(actions.el);
        actions.update({ inDataset: true, open: item.open ?? null, total: item.total ?? null });
    }
    card.appendChild(footer);
    return card;
}

/** The panels a set opens, as the previews read them: its layout's open tiles, else its open panel configs. */
function openedPanels(set) {
    const view = set && set.view;
    const layout = view && view.layout;
    const configs = (layout && layout.panelConfigs) || (set && set.panelConfigs) || {};
    const open = new Set();
    const walk = (node) => {
        if (!node || typeof node !== 'object') return;
        if (node.type === 'tile' && node.id) open.add(node.id);
        if (Array.isArray(node.children)) node.children.forEach(walk);
    };
    if (layout && Array.isArray(layout.hierarchy)) layout.hierarchy.forEach(walk);
    const entries = Object.entries(configs).filter(([id, c]) => c && !c.isSelectionTile && (!layout || open.has(id)));
    return entries.map(([id, c]) => (c.config ? { ...c, id } : { id, type: String(id).replace(/-\d+$/, ''), config: c }));
}

async function copy(card, item, set, env) {
    const { hooks } = env;
    const name = String(item.name || item.key).trim().slice(0, 100) || item.key;
    const taken = await hooks.existing(name);
    if (taken && !taken.canReplace) { hooks.note(card, `"${name}": ${taken.reason || 'another user owns a panel set of that name.'}`); return; }
    if (taken && !(await hooks.ask(card, `A panel set named "${name}" already exists. Overwrite replaces it.`, 'Overwrite'))) return;
    const result = await tellLate(hooks.copy(set, name), () => hooks.note(card, notKnown(`"${name}" is copied`)));
    hooks.note(card, '');
    if (result.status === 'success') { hooks.notify('Panel set copied', copiedNotice(name), 'success'); if (hooks.copied) hooks.copied(name); }
    else hooks.note(card, result.unanswered ? neverKnown(`"${name}" is copied`) : result.message || 'The panel set could not be copied.');
}

function deleteButton(card, item, env) {
    const { client, datasetPath, hooks } = env;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-sm btn-outline-secondary load-icon-btn session-delete dataset-set-delete';
    button.innerHTML = '<i class="fas fa-trash-alt" aria-hidden="true"></i>';
    setTip(button, currentCardTexts().deleteDataset);
    button.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (!(await hooks.ask(card, deleteQuestion(item.name || item.key), 'Delete'))) return;
        let result = await client.remove(datasetPath, item.key);
        if (!result.ok && result.reason === 'confirm_needed' && result.confirm) {
            if (!(await hooks.ask(card, result.confirm.message, 'Delete anyway'))) return;
            result = await client.remove(datasetPath, item.key, { confirmUnlocked: true });
        }
        if (result.ok) { card.remove(); if (hooks.changed) hooks.changed(); }
        else hooks.note(card, result.message);
    });
    return button;
}


const _shown = new WeakMap();      // host -> the options of its latest draw

/**
 * Draw the section into `host` now, and again when a set of the dataset is deleted or saved. With `follow` also when a dataset opens
 * or closes (the welcome list); the Load dialog draws it each time it opens. Returns what was drawn.
 * @param {HTMLElement} host
 * @param {Object} options - see `drawDatasetSets`
 * @param {{follow?: boolean}} [mode]
 */
export function showDatasetSets(host, options, { follow = false } = {}) {
    const first = !_shown.has(host);
    _shown.set(host, options);
    const again = () => {
        if (!document.contains(host)) return;
        if (host.hidden && !follow) return;
        drawDatasetSets(host, _shown.get(host));
    };
    if (first) {
        onDatasetSetsChanged(again);
        if (follow) {
            document.addEventListener('datasetChanged', again);
            document.addEventListener('datasetCleared', again);
        }
    }
    return drawDatasetSets(host, options);
}
