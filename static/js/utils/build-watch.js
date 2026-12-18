/**
 * Tell the user when the server was updated under an open page.
 *
 * The server names its build on every reply (`X-AnnZarro-Build`, static_versions.build_id) and the page names the
 * build that rendered it (`<meta name="annzarro-build">`). A reply from another build means the code in this tab and
 * the server are two releases: the page says so, once, and offers a reload. It never blocks anything, never reloads by
 * itself and has no dismiss control, because dismissing it would make the mix unnoticed again.
 *
 * Only a present, different header counts. A reply with no header (a proxy's error page) says nothing, and
 * a failed load shows the notice only when one confirming read of /api/v1/config then names another build.
 *
 * Pure apart from the wrapped fetch, the listeners and the bar, so the pieces run under `node --test`.
 */

import { hw } from './host-words.js';

const HEADER = 'X-AnnZarro-Build';
const DYNAMIC_IMPORT_FAILURE = /dynamically imported module|Importing a module script failed/i;

/**
 * The comparison, with its fetch and its callback injected.
 * @param {Object} options
 * @param {string} options.ownBuild - the build this page was rendered by
 * @param {function} options.fetchImpl - the unwrapped fetch, for `check`
 * @param {string} options.checkUrl - what `check` reads (any API route answers with the header)
 * @param {function(string): void} options.onMismatch - called once, with the server's build
 * @returns {{observe: function(Response): void, check: function(): Promise<void>, fired: function(): boolean}}
 */
// export-unused-ok: the Node test reads it
export function createBuildWatch({ ownBuild, fetchImpl, checkUrl, onMismatch }) {
    let fired = false;

    function observe(response) {
        if (fired || !ownBuild || !response || !response.headers) return;
        const theirs = response.headers.get(HEADER);
        if (!theirs || theirs === ownBuild) return;
        fired = true;
        try {
            onMismatch(theirs);
        } catch (e) {
            console.warn('The update notice failed:', e);
        }
    }

    async function check() {
        if (fired) return;
        try {
            observe(await fetchImpl(checkUrl, { cache: 'no-store' }));
        } catch {
            // a network blip or a blocked file is not evidence of a new build
        }
    }

    return { observe, check, fired: () => fired };
}

/** The bar: in the page flow under the header, announced politely, with one button. */
// export-unused-ok: the Node test reads it
export function showUpdateNotice(doc, onReload) {
    if (doc.getElementById('build-notice')) return;
    const bar = doc.createElement('div');
    bar.id = 'build-notice';
    bar.className = 'build-notice';
    bar.setAttribute('role', 'status');
    bar.setAttribute('aria-live', 'polite');
    const text = doc.createElement('span');
    text.textContent = hw.buildUpdated;
    const button = doc.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-sm btn-primary';
    button.textContent = 'Reload';
    button.addEventListener('click', onReload);
    bar.append(text, button);
    const header = doc.querySelector('header');
    if (header) header.insertAdjacentElement('afterend', bar);
    else doc.body.prepend(bar);
}

/** Whether a script or stylesheet element's URL is one of this server's static files. */
// export-unused-ok: the Node test reads it
export function isOwnStaticUrl(url, origin, root) {
    try {
        const parsed = new URL(url, origin);
        return parsed.origin === origin && parsed.pathname.startsWith(`${root}/static/`);
    } catch {
        return false;
    }
}

/** A reply with no URL (a synthetic one) counts as ours; another origin never does. */
function sameOrigin(url, origin) {
    if (!url) return true;
    try {
        return new URL(url, origin).origin === origin;
    } catch {
        return false;
    }
}

let installed = null;

/** A confirming check after a load failed, for code that has no event the page can hear (the clustering worker). */
export function checkBuild() {
    if (installed) installed.check();
}

/**
 * Watch every same-origin reply, and the loads that fail, for another build.
 * Reload reloads the address as it stands: on the app page the address follows the view (app/view-history.js), so the
 * reload comes back to the same dataset and view, as F5 does.
 * @param {Object} options
 * @param {Window|Object} [options.win]
 * @param {string} [options.root] - the mount point ("" or "/explore")
 * @param {function(): void} [options.reload] - defaults to location.reload
 * @returns {function(): void} uninstall (for tests)
 */
export function installBuildWatch({ win = globalThis, root = '', reload } = {}) {
    if (installed) return () => {};
    const doc = win.document;
    // the agents' stage frame (server/agent/stage.py) is hidden: the page that framed it watches and says so
    if (doc.querySelector('meta[name="annzarro-stage"]')) return () => {};
    const meta = doc.querySelector('meta[name="annzarro-build"]');
    const ownBuild = meta ? meta.getAttribute('content') : '';
    const originalFetch = win.fetch.bind(win);
    const origin = win.location.origin;

    const goReload = reload || (() => win.location.reload());
    const watch = createBuildWatch({
        ownBuild,
        fetchImpl: originalFetch,
        checkUrl: `${root}/api/v1/config`,
        onMismatch: () => showUpdateNotice(doc, goReload),
    });

    win.fetch = async function buildWatchFetch(input, init) {
        const response = await originalFetch(input, init);
        if (sameOrigin(response.url, origin)) watch.observe(response);
        return response;
    };
    const onError = (event) => {
        const el = event.target;
        if (!el || (el.tagName !== 'SCRIPT' && el.tagName !== 'LINK')) return;
        if (isOwnStaticUrl(el.src || el.href || '', origin, root)) watch.check();
    };
    const onRejection = (event) => {
        const reason = event.reason;
        if (reason && DYNAMIC_IMPORT_FAILURE.test(String(reason.message || reason))) watch.check();
    };
    win.addEventListener('error', onError, true);
    win.addEventListener('unhandledrejection', onRejection);
    installed = watch;

    return () => {
        win.fetch = originalFetch;
        win.removeEventListener('error', onError, true);
        win.removeEventListener('unhandledrejection', onRejection);
        installed = null;
    };
}
