/**
 * The admin page: tab router and section registry (design 5).
 *
 * Each section module default-exports {id, title, mount(el, api, ctx),
 * refresh(), autoRefreshMs?}. The tab is the URL fragment (#users, #data,
 * #health, #panel-sets, #share-links, #settings, #site, #audit). A section that throws while it
 * loads shows the message and a Retry button instead of an empty page.
 * `autoRefreshMs` makes the router call refresh() on that period while the
 * section is shown and the document is visible.
 *
 * Pure helpers are exported for `node --test`; boot() runs only in the page.
 */

import { createAdminApi } from './admin-api.js';
import { createReauthModal } from './reauth-modal.js';
import { createRouter as buildRouter, sectionFromHash as hashSection, showToast } from './admin-router.js';
import { mountThemeToggle } from '../utils/theme-toggle.js';
import { installBuildWatch } from '../utils/build-watch.js';
import { appRoot } from '../utils/app-url.js';
import '../utils/dialog-close.js';
import users from './users.js';
import dataRoots from './data-roots.js';
import health from './health.js';
import panelSets from './panel-sets.js';
import shareLinks from './share-links.js';
import settings from './settings.js';
import site from './site-settings.js';
import audit from './audit.js';

export const SECTIONS = [users, dataRoots, health, panelSets, shareLinks, settings, site, audit];

export { showToast };

/** The admin page's section list is the default of both. */
export const sectionFromHash = (hash, sections = SECTIONS) => hashSection(hash, sections);
export const createRouter = (options) => buildRouter({ sections: SECTIONS, ...options });

/** Wire the page. */
export async function boot(doc = globalThis.document) {
    const themeHost = doc.getElementById('theme-toggle');
    if (themeHost) mountThemeToggle(themeHost);
    const toasts = doc.getElementById('admin-toasts');
    const toast = (message, level, ms) => showToast(toasts, message, level, ms);
    let modal = null;
    const api = createAdminApi({
        requestReauth: () => modal.request(),
        onSlowDown: (wait) => toast(wait ? `Slow down. Try again in ${wait} s.` : 'Slow down.', 'warning'),
    });
    modal = createReauthModal({ api });

    let me = null;
    try {
        me = await api.adminFetch('/api/v1/auth/me');
    } catch (e) {
        toast(e.message, 'danger', 0);
    }
    const who = doc.getElementById('admin-user');
    if (who && me && me.username) who.textContent = `${me.username}${me.is_admin ? ' (admin)' : ''}`;

    const router = createRouter({
        nav: doc.getElementById('admin-nav'), view: doc.getElementById('admin-main'), api, ctx: { me, toast },
    });
    const go = () => router.show(sectionFromHash(globalThis.location.hash));
    globalThis.addEventListener('hashchange', go);
    await go();
    return router;
}

if (typeof document !== 'undefined' && document.getElementById('admin-main')) {
    installBuildWatch({ root: appRoot() });   // the server updated under this page: say so (utils/build-watch.js)
    boot();
}
