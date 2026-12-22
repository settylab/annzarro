/**
 * Settings section (design 10.6): generated from GET /admin/policy. The
 * widgets live in policy-widgets.js; this module loads the registry, sends
 * changes and shows what the server refused.
 */

import { h, setChildren } from './dom.js';
import { renderPolicy, renderUserPolicy } from './policy-widgets.js';

/** The press of the mouse or a finger that is going on, until the click it makes has been handled; null between presses. */
let press = null;
let release = null;
const listen = (type, fn) => globalThis.document?.addEventListener?.(type, fn, true);
const released = () => {
    if (press) setTimeout(() => { press = null; release(); });      // the click comes in the same task as pointerup
};
listen('pointerdown', (e) => { if (e.button === 0 && !press) press = new Promise((done) => { release = done; }); });
listen('pointerup', released);
listen('pointercancel', released);

/**
 * The reads and changes of a page of settings. Only the newest read is drawn, and none while a field of the page has the
 * focus, which would take its text away: the page is read again when the field is left. Nor is it
 * drawn during a press, which would take the pressed button away: it is read after the click. A row that holds something
 * not yet saved (`data-unsaved`) stays as it is, with its focus, and the others are drawn around it.
 * @param {{target: function(): HTMLElement, read: function, send: function(Object), draw: function(Object), warn: function(string)}} page
 */
function settingsPage({ target, read, send, draw, warn }) {
    let newest = null;
    let sending = null;
    let shown = {};
    const unsaved = () => [...target().querySelectorAll('.policy-row')].filter((row) => row.querySelector('[data-unsaved]'));
    const named = (rows, name) => rows.find((row) => row.getAttribute('data-key') === name);
    async function load() {
        const mine = {};
        newest = mine;
        await press;
        await sending;
        const policy = await read();
        if (newest !== mine) return;
        if (press) {
            await load();
            return;
        }
        const at = globalThis.document.activeElement;
        if (at && target().contains(at) && at.matches('input:not([type=checkbox]), textarea')) {
            target().addEventListener('focusout', load, { once: true });
            return;
        }
        const kept = unsaved();
        shown = policy;
        draw(policy);
        const drawn = [...target().querySelectorAll('.policy-row')];
        for (const row of kept) named(drawn, row.getAttribute('data-key'))?.replaceWith(row);
        if (kept.some((row) => row.contains(at))) at.focus();
        if (kept.length) target().addEventListener('focusout', load, { once: true });       // its text may be undone: then it is drawn too
    }
    /** Said in a message too: the row may be gone. */
    function refused(name, text) {
        const key = (shown.keys || []).find((k) => k.name === name) || {};
        warn(`${key.label || name} was not saved. ${text}`);
    }
    async function change(name, value) {
        named(unsaved(), name)?.querySelector('[data-unsaved]').removeAttribute('data-unsaved');     // it is being saved: drawn with the answer
        const answer = send({ [name]: value });
        sending = answer.catch(() => {});
        try {
            await answer;
        } catch (e) {
            refused(name, e.message);
            throw e;
        }
        await load();
    }
    return { load, change, refused };
}

/**
 * A Settings section over the admin policy. The admin page's own is `policySection()` with no view; the desktop
 * Settings page makes one per pane, each with its areas and words (renderPolicy's `view`).
 * @param {Object} [spec]
 * @param {string} [spec.id]
 * @param {string} [spec.title]
 * @param {Object} [spec.view] - renderPolicy's fourth argument
 * @returns {{id: string, title: string, mount: function, refresh: function}}
 */
export function policySection({ id = 'settings', title = 'Settings', view = {} } = {}) {
    let el = null;
    let apiRef = null;
    let ctxRef = {};

    const warn = (text) => { if (ctxRef.toast) ctxRef.toast(text, 'danger'); };
    const { load, change, refused } = settingsPage({ target: () => el, read: () => apiRef.policy.get(), send: (values) => apiRef.policy.set(values), draw, warn });

    function draw(policy) {
        renderPolicy(el, policy, {
            onChange: change,
            onRefused: refused,
            onRemoveUnknown: async (name) => {
                try {
                    await apiRef.policy.set({ [name]: null });
                    await load();
                } catch (e) {
                    warn(e.message);
                }
            },
            // one change for every limit the admin set: each returns to the config file's value or its default
            onResetAll: async (names) => {
                try {
                    await apiRef.policy.set(Object.fromEntries(names.map((n) => [n, null])));
                    await load();
                } catch (e) {
                    warn(e.message);
                }
            },
        }, view);
        if (!(policy.keys || []).length) setChildren(el, h('p', { class: 'text-muted', text: 'The server declares no settings.' }));
    }

    return {
        id,
        title,
        async mount(target, api, ctx = {}) {
            el = target;
            apiRef = api;
            ctxRef = ctx;
            await load();
        },
        refresh: () => load(),
    };
}

/**
 * A user's overrides, as a component for the Users and Access dialogs.
 * @param {HTMLElement} target - emptied and filled
 * @param {Object} api - the admin API client
 * @param {string} username
 * @param {Object} [ctx] - {toast}
 * @returns {Promise<{refresh: function}>}
 */
export async function mountUserPolicy(target, api, username, ctx = {}) {
    const { load: refresh, change, refused } = settingsPage({
        target: () => target, read: () => api.policy.getUser(username), send: (values) => api.policy.setUser(username, values), draw,
        warn: (text) => { if (ctx.toast) ctx.toast(text, 'danger'); },
    });
    function draw(policy) {
        renderUserPolicy(target, policy, {
            onChange: change,
            onRefused: refused,
            onRemoveUnknown: async (name) => {
                try {
                    await api.policy.setUser(username, { [name]: null });
                    await refresh();
                } catch (e) {
                    if (ctx.toast) ctx.toast(e.message, 'danger');
                }
            },
        });
    }
    await refresh();
    return { refresh };
}

export default policySection();
