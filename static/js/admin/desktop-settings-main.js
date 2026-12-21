/**
 * The desktop Settings page (design 0.9.7, Amendment 1, A4 and A5): six panes by URL fragment, General, Plots,
 * Privacy, Features, Advanced, Diagnostics. It reuses the admin page's router, API client, policy widgets and
 * health section; the server lane's `/desktop/settings` template loads this script.
 *
 * What this page expects of the template (the admin page's ids): `#admin-nav` (tab list), `#admin-main` (pane),
 * `#admin-toasts`, optional `#theme-toggle`; no CSRF meta, no user name, no sign-out.
 *
 * What it expects of the server (A3 leaves these open; the choices are made here, so the server lane matches them):
 * - `GET /api/v1/admin/policy` answers in the admin shape, `{keys, issues, unknown, store_problems}`, holding only
 *   the 73 shown keys. A key carries `area`, `name`, `type`, `value`, `default`, `scope`, `source`, `locked`,
 *   `restart`; `label` and `description` are desktop words for the 15 keys of Plots, Privacy and Features.
 * - `source` is `default`, `admin` or `overlay` (the owner's change), `config` or `env` (fixed), `forced`; the
 *   page words them "default", "changed" and "fixed".
 * - `dataset.refresh` and `dataset.panel_sets.write` are enums whose `choices` are `[{id: 'all', label: 'On'},
 *   {id: 'off', label: 'Off'}]`; a stored `admins` is not offered.
 * - The nine read-only memory budgets are keys of scope `config` in area `limits`; the page shows them fixed.
 * - Refusals are the admin API's, `{reason, error, errors}`; the page shows `error` when it is there.
 *   `not_on_desktop` is shown with the sentence below if the server sends no `error`.
 * - Owner requests carry the run's token in a header the app adds, so the page sends no CSRF header and no
 *   re-authentication (`createAdminApi({ownerMode: true})`).
 * - `GET /api/v1/admin/health` answers with one worker in `workers`; `active` may be absent.
 */

import { createAdminApi } from './admin-api.js';
import { createRouter, sectionFromHash, showToast } from './admin-router.js';
import { policySection } from './settings.js';
import health from './health.js';
import general from './desktop-general.js';
import { h, setChildren } from './dom.js';
import { mountThemeToggle } from '../utils/theme-toggle.js';
import { installBuildWatch } from '../utils/build-watch.js';
import { appRoot } from '../utils/app-url.js';
import '../utils/dialog-close.js';

/** Badge words, by the server's `source`. */
export const SOURCE_LABELS = {   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    default: 'default', admin: 'changed', overlay: 'changed', user: 'changed',
    config: 'fixed', env: 'fixed', forced: 'fixed', locked: 'fixed',
};

const FIXED = 'fixed for this version';

/** The words every registry pane shares (renderPolicy's `view`). */
const COMMON = {
    sourceLabels: SOURCE_LABELS,
    showKeyNames: false,
    notes: { 'read-only, from the config file': FIXED, 'locked by the config file': FIXED, 'change in the config file and restart': FIXED },
    fixedNote: FIXED,
};

/** The registry panes: id, title and the view each hands to renderPolicy. */
export const REGISTRY_PANES = [   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    {
        id: 'plots', title: 'Plots',
        view: { ...COMMON, areas: ['display'], titles: { display: 'New plots' },
            intro: 'Plots you create from now on use these, in open windows too. Plots already open keep their style.' },
    },
    {
        id: 'privacy', title: 'Privacy',
        view: { ...COMMON, areas: ['outbound'], titles: { outbound: 'What AnnZarro may contact' }, hostsLabel: 'AnnZarro may contact',
            intro: 'AnnZarro contacts outside services only for the features below. Turn them off to keep everything on this computer.',
            masterTitle: 'Keep everything on this computer',
            masterText: 'Stops AnnZarro from contacting any outside service for gene set analysis.' },
    },
    {
        id: 'features', title: 'Features',
        view: { ...COMMON, areas: ['features', 'data'], titles: { features: 'Features', data: 'Datasets' } },
    },
    {
        id: 'advanced', title: 'Advanced',
        view: { ...COMMON, areas: ['limits'], titles: { limits: 'Limits' },
            intro: 'These limits keep AnnZarro responsive on this computer. Raising one can make it slow or use all its memory. '
                + 'Reset returns to the defaults. The wording here is technical.' },
    },
];

/** Diagnostics: the app and server versions and the log file from the bridge, then the health section. */
export const diagnostics = {   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    id: 'diagnostics',
    title: 'Diagnostics',
    autoRefreshMs: health.autoRefreshMs,
    async mount(target, api, ctx = {}) {
        const about = h('div', { class: 'small mb-3', id: 'diagnostics-about' });
        const rest = h('div');
        setChildren(target, about, rest);
        const bridge = globalThis.appSettings;
        if (bridge) {
            try {
                const s = await bridge.get();
                setChildren(about,
                    h('div', { id: 'diagnostics-versions', text: `AnnZarro ${s.appVersion || 'unknown'}${s.serverVersion ? `, server ${s.serverVersion}` : ''}` }),
                    h('button', {
                        type: 'button', class: 'btn btn-sm btn-outline-secondary mt-2', id: 'diagnostics-show-log', text: 'Show log file',
                        onclick: async () => {
                            try {
                                await bridge.showLogFile();
                            } catch (e) {
                                if (ctx.toast) ctx.toast(e.message, 'danger');
                            }
                        },
                    }));
            } catch {
                // the pane works without the bridge's versions
            }
        }
        await health.mount(rest, api, { ...ctx, health: { noUsers: true, noWorkerTile: true, noWorkerTable: true, noVersionCheck: true } });
    },
    refresh: () => health.refresh(),
};

// export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
export const DESKTOP_SECTIONS = [
    general,
    ...REGISTRY_PANES.map(({ id, title, view }) => policySection({ id, title, view })),
    diagnostics,
];

/** Wire the page. */
export async function boot(doc = globalThis.document) {   // export-unused-ok: the Node test (desktop-settings.test.mjs) holds it
    const themeHost = doc.getElementById('theme-toggle');
    if (themeHost) mountThemeToggle(themeHost);
    const toasts = doc.getElementById('admin-toasts');
    const toast = (message, level, ms) => showToast(toasts, message, level, ms);
    const api = createAdminApi({
        ownerMode: true,
        onSlowDown: (wait) => toast(wait ? `Slow down. Try again in ${wait} s.` : 'Slow down.', 'warning'),
    });
    const router = createRouter({
        nav: doc.getElementById('admin-nav'), view: doc.getElementById('admin-main'), api, ctx: { toast },
        sections: DESKTOP_SECTIONS,
    });
    const go = () => router.show(sectionFromHash(globalThis.location.hash, DESKTOP_SECTIONS));
    globalThis.addEventListener('hashchange', go);
    await go();
    return router;
}

if (typeof document !== 'undefined' && document.getElementById('admin-main')) {
    installBuildWatch({ root: appRoot() });
    boot();
}
