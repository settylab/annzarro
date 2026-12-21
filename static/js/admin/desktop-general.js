/**
 * The General pane of the desktop Settings page (design A5). Its values live in the shell, not on the server, and
 * reach the page only through `window.appSettings` (the Settings window's preload). The page cannot name a path or
 * a file: it sends three booleans and calls five actions that take no argument.
 *
 * The bridge as this page reads it (the shell lane matches it):
 *   get() -> Promise<{keepRunning: boolean, autoCheck: boolean, panelSetsOffer: boolean,
 *                     dataDir: string, logFile: string, appVersion: string, serverVersion?: string,
 *                     platform: 'darwin'|'win32'|'linux',
 *                     readOnly: {dataDir: boolean|string, updates: boolean|string}}>
 *       a readOnly value is true or a sentence saying why (ANNZARRO_DESKTOP_DATA_DIR, ANNZARRO_DISABLE_UPDATES)
 *   set({keepRunning?, autoCheck?, panelSetsOffer?}) -> Promise<state>   (the new get() value, or nothing)
 *   chooseDataFolder() / showDataFolder() / showLogFile() / checkForUpdates() / resetMessages() -> Promise<*>
 *       checkForUpdates may resolve a sentence or {message}; the page shows it as a toast
 *   onChange(callback) -> optional unsubscribe; callback gets the new state, or a part of it
 *
 * Pure parts (`generalModel`, `settingsPatch`) run under `node --test`; `mountGeneral` builds the DOM.
 */

import { h, setChildren } from './dom.js';

// export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
export const ABSENT_LINE = 'Keep running, the data folder and updates are set in the AnnZarro app.';
// export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
export const MAC_LINE = 'On a Mac, AnnZarro stays in the Dock when its windows are closed. Choose Quit to stop it.';
// export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
export const PATCH_NAMES = ['keepRunning', 'autoCheck', 'panelSetsOffer'];

const FILE_MANAGER = { darwin: 'Finder', win32: 'Explorer', linux: 'Files' };

/** The reason a read-only flag gives: its sentence, or `fallback` when it is just true. */
function reason(flag, fallback) {
    return typeof flag === 'string' && flag ? flag : fallback;
}

/**
 * What the pane shows for the bridge's state.
 * @param {Object|null|undefined} state - `get()`'s value; falsy when there is no bridge
 * @returns {Object} `{available: false, line}` or the rows of the pane
 */
export function generalModel(state) {   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    if (!state || typeof state !== 'object') return { available: false, line: ABSENT_LINE };
    const platform = state.platform || 'linux';
    const ro = state.readOnly || {};
    const updatesOff = Boolean(ro.updates);
    const dataLocked = Boolean(ro.dataDir);
    return {
        available: true,
        platform,
        keepRunning: platform === 'darwin' ? { shown: false, line: MAC_LINE } : { shown: true, checked: Boolean(state.keepRunning) },
        dataDir: {
            path: state.dataDir || '',
            locked: dataLocked,
            reason: dataLocked ? reason(ro.dataDir, 'Set by the ANNZARRO_DESKTOP_DATA_DIR environment variable.') : '',
            manager: FILE_MANAGER[platform] || FILE_MANAGER.linux,
        },
        updates: {
            shown: !updatesOff,
            checked: Boolean(state.autoCheck),
            version: state.appVersion || '',
            reason: updatesOff ? reason(ro.updates, 'Update checks are turned off for this installation.') : '',
        },
        panelSetsOffer: Boolean(state.panelSetsOffer),
        logFile: state.logFile || '',
        appVersion: state.appVersion || '',
        serverVersion: state.serverVersion || '',
    };
}

/**
 * The argument of `set`: one of the three names and a boolean, nothing else.
 * @param {string} name
 * @param {*} value
 * @returns {Object} `{[name]: boolean}`
 */
export function settingsPatch(name, value) {   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    if (!PATCH_NAMES.includes(name)) throw new Error(`Not a setting the page may change: ${name}`);
    if (typeof value !== 'boolean') throw new Error(`${name} takes true or false`);
    return { [name]: value };
}

/** The sentence an action's reply carries, or ''. */
function replyText(reply) {
    if (typeof reply === 'string') return reply;
    return reply && typeof reply.message === 'string' ? reply.message : '';
}

let stopListening = null;

function checkbox(id, label, checked, onchange, disabled = false) {
    return h('div', { class: 'form-check' },
        h('input', { class: 'form-check-input', type: 'checkbox', id, checked, disabled, onchange }),
        h('label', { class: 'form-check-label', for: id, text: label }));
}

function row(title, ...children) {
    return h('section', { class: 'desktop-general-row' }, h('h2', { class: 'h6', text: title }), ...children);
}

/**
 * Draw the pane.
 * @param {HTMLElement} target
 * @param {Object|null|undefined} bridge - `window.appSettings`
 * @param {{toast: function}} [ctx]
 * @returns {Promise<{refresh: function}>}
 */
export async function mountGeneral(target, bridge, ctx = {}) {   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    const toast = ctx.toast || (() => {});
    if (!bridge) {
        setChildren(target, h('p', { class: 'text-muted', id: 'desktop-general-absent', text: ABSENT_LINE }));
        return { refresh: async () => {} };
    }
    let state = null;
    if (stopListening) stopListening();   // the tab was shown before: one listener at a time
    stopListening = null;

    const fail = (e) => toast((e && e.message) || 'That did not work.', 'danger');
    const action = (fn, done) => async () => {
        try {
            const text = replyText(await fn());
            if (text || done) toast(text || done, 'success');
        } catch (e) {
            fail(e);
        }
    };
    const change = (name) => async (event) => {
        const box = event.target;
        try {
            const next = await bridge.set(settingsPatch(name, box.checked));
            state = { ...state, ...(next && typeof next === 'object' ? next : { [name]: box.checked }) };
        } catch (e) {
            box.checked = !box.checked;
            fail(e);
        }
    };

    function draw() {
        const m = generalModel(state);
        const button = (id, text, fn, disabled = false) => h('button', {
            type: 'button', class: 'btn btn-sm btn-outline-secondary', id, text, disabled, onclick: action(fn),
        });
        setChildren(target,
            row('Closing windows',
                m.keepRunning.shown
                    ? checkbox('general-keep-running', 'Keep running when the window is closed', m.keepRunning.checked, change('keepRunning'))
                    : h('p', { class: 'small text-muted mb-0', id: 'general-mac-line', text: m.keepRunning.line })),
            row('Data folder',
                h('code', { class: 'd-block text-break mb-2', id: 'general-data-dir', text: m.dataDir.path }),
                h('div', { class: 'd-flex flex-wrap gap-2' },
                    button('general-choose-folder', 'Change…', () => bridge.chooseDataFolder(), m.dataDir.locked),
                    button('general-show-folder', `Show in ${m.dataDir.manager}`, () => bridge.showDataFolder())),
                m.dataDir.locked ? h('p', { class: 'small text-muted mt-2 mb-0', id: 'general-data-locked', text: m.dataDir.reason }) : null,
                m.dataDir.locked ? null : h('p', { class: 'small text-muted mt-2 mb-0', text: 'Changing it restarts AnnZarro\'s server and reloads every window.' })),
            row('Updates',
                m.updates.shown
                    ? [checkbox('general-auto-check', 'Check for updates automatically', m.updates.checked, change('autoCheck')),
                        h('div', { class: 'd-flex flex-wrap align-items-center gap-2 mt-2' },
                            button('general-check-now', 'Check now', () => bridge.checkForUpdates()),
                            m.updates.version ? h('span', { class: 'small text-muted', id: 'general-version', text: `AnnZarro ${m.updates.version}` }) : null)]
                    : h('p', { class: 'small text-muted mb-0', id: 'general-updates-off', text: m.updates.reason })),
            row('Panel sets',
                checkbox('general-panel-sets-offer', 'Offer to copy panel sets saved by older versions', m.panelSetsOffer, change('panelSetsOffer')),
                h('p', { class: 'small text-muted mt-1 mb-0', text: 'Takes effect the next time AnnZarro starts.' })),
            row('Messages',
                button('general-reset-messages', 'Show all messages again', () => bridge.resetMessages()),
                h('p', { class: 'small text-muted mt-1 mb-0', text: 'Brings back notices you chose to hide or skip.' })),
            row('Log',
                h('code', { class: 'd-block text-break mb-2', id: 'general-log-file', text: m.logFile }),
                button('general-show-log', 'Show log file', () => bridge.showLogFile())));
    }

    async function refresh() {
        state = await bridge.get();
        draw();
    }

    try {
        await refresh();
    } catch (e) {
        setChildren(target, h('div', { class: 'alert alert-danger', role: 'alert', text: (e && e.message) || 'Could not read the app settings.' }));
        return { refresh };
    }
    if (typeof bridge.onChange === 'function') {
        // a change made elsewhere (the File menu's checkbox): merge it in and redraw
        const off = bridge.onChange((next) => {
            if (next && typeof next === 'object') {
                state = { ...state, ...next };
                draw();
            }
        });
        stopListening = typeof off === 'function' ? off : null;
    }
    return { refresh };
}

export default {
    id: 'general',
    title: 'General',
    mount: (target, api, ctx = {}) => mountGeneral(target, globalThis.appSettings, ctx),
    refresh: async () => {},
};
