/**
 * What the panel-set dialog may offer, and what to say when the server refuses.
 *
 * The server decides who may delete, rename or overwrite a shared panel set
 * (annzarro/server/permissions.py): its owner or an admin, and only an admin
 * for a set saved before owners were recorded. `sessions/list` reports
 * `owner` and `can_modify` per set so the dialog can stop offering an action
 * that would be refused, and a refusal is a 403 whose JSON carries `error`
 * (a sentence for the user), `reason` and `owner`.
 *
 * Pure functions, no DOM, so they run under `node --test`.
 */
import { hw } from './host-words.js';
import { appUrl } from './app-url.js';
import { csrfFetch } from './csrf.js';
import { readText, uiController } from './load-scope.js';
import { VOCABULARY } from './vocabulary.js';

// Moved to utils/escape-html.js; re-exported so the existing imports keep working.
export { escapeHtml } from './escape-html.js';

/**
 * Whether the current user may delete/rename/overwrite this listed set.
 * A server that predates ownership sends no `can_modify`; treat that as
 * allowed so an older server keeps its old behaviour.
 * @param {Object} session - An entry from `sessions/list`.
 * @returns {boolean}
 */
export function canModify(session) {
    return !session || session.can_modify !== false;
}

/**
 * One sentence saying why this set cannot be changed, or null if it can.
 * @param {Object} session - An entry from `sessions/list`.
 * @returns {string|null}
 */
export function lockReason(session) {
    if (canModify(session)) return null;
    if (session.owner) {
        return `Belongs to ${session.owner}. Only they or an admin can delete or overwrite it.`;
    }
    return 'Saved before owners were recorded. Only an admin can delete or overwrite it.';
}

/**
 * Turn a failed fetch Response into the `{status: 'error', ...}` shape the
 * SessionManager returns, keeping the server's own sentence when it sent one
 * instead of the bare status text ("FORBIDDEN").
 * @param {Response} response
 * @returns {Promise<{status: string, message: string, reason: (string|null), owner: (string|null), taken: (Object|null), httpStatus: number}>}
 */
export async function errorFromResponse(response) {
    let body;
    try {
        body = await response.json();
    } catch {
        body = null;
    }
    const message = (body && (body.error || body.message))
        || `${hw.serverAnswered} ${response.status} ${response.statusText || ''}`.trim();
    return {
        status: 'error',
        message,
        reason: (body && body.reason) || null,
        owner: (body && body.owner) || null,
        taken: (body && body.taken) || null,      // {name, owner, version}: the set a save would have replaced
        httpStatus: response.status,
    };
}

/**
 * What the header should say about who is using the app, from `auth/me`.
 *
 * Local single-user mode says nothing. A server reachable from the network
 * with login disabled says so on every page, because that is the state in
 * which anyone can delete anyone's panel sets and nobody notices.
 *
 * @param {Object|null} me - `{auth_enabled, username, is_admin, exposed}`.
 * @returns {{text: string, title: string, variant: string, href: (string|null)}|null}
 */
export function authIndicator(me) {
    if (!me) return null;
    if (me.exposed) {
        return {
            text: 'No login',
            title: 'This server is reachable from the network with login disabled: '
                + 'anyone who can reach it can open every shared dataset and edit or delete every shared panel set.',
            variant: 'warning',
            href: null,
        };
    }
    if (me.auth_enabled && me.username) {
        return {
            text: me.is_admin ? `${me.username} (admin)` : me.username,
            title: me.is_admin
                ? `Signed in as ${me.username}, an admin: you can change any panel set, clear the server cache and, unless the server restricts it, open any dataset path it can read. Click to log out.`
                : `Signed in as ${me.username}: you can delete or overwrite the panel sets you saved. Click to log out.`,
            variant: 'user',
            href: appUrl('/logout'),
        };
    }
    return null;
}

const SIGN_OUT_MS = 8000;
let signingOut = null;      // one request at a time: a press meanwhile waits for the same answer

/**
 * Sign out. The server takes a POST with the CSRF token only (a link must not
 * be able to do it); the badge's href is the page with the button, for a click
 * the script did not see.
 *
 * Only the server's redirect ends the login: it takes the cookie away. After
 * any other answer, or none, the browser still holds it, so the page stays and
 * says so. The sign-in page would look like a sign-out, and tell the other tabs.
 * @param {function} [fetchImpl]
 * @param {function(string): void} [navigate] - goes to a URL
 * @param {number} [waitMs] - how long an answer is waited for
 * @returns {Promise<{title: string, message: string}|null>} what to tell the user, null when signed out
 */
export function signOut(fetchImpl = globalThis.fetch, navigate = (u) => { globalThis.location.href = u; }, waitMs = SIGN_OUT_MS) {
    signingOut ||= _signOut(fetchImpl, navigate, waitMs).finally(() => { signingOut = null; });
    return signingOut;
}

async function _signOut(fetchImpl, navigate, waitMs) {
    const stop = uiController();
    let timer;
    const silence = new Promise((done) => { timer = setTimeout(() => { done(null); stop.abort(); }, waitMs); });
    const ask = async () => {
        const response = await csrfFetch(appUrl('/logout'), { method: 'POST', redirect: 'manual', signal: stop.signal }, { fetchImpl });
        // the server's own refusal is a small page whose one paragraph says what to do (server/csrf.py)
        const refusal = response.status === 403 && /<p>(The page is out of date[^<]*)<\/p>/.exec(await readText(response));
        return { done: response.type === 'opaqueredirect', status: response.status, refusal: refusal ? refusal[1] : '' };
    };
    const answer = await Promise.race([ask().catch((error) => { console.warn('Sign-out request failed:', error); return null; }), silence]);
    clearTimeout(timer);
    if (answer && answer.done) {
        navigate(appUrl('/login'));
        return null;
    }
    const why = answer ? `${hw.serverAnswered} ${answer.status}.` : `${hw.Actor} did not answer.`;
    return {
        title: 'Not signed out',
        message: `You are still signed in. ${(answer && answer.refusal) || `${why} Try again; if that does not help, tell the administrator.`}`,
    };
}

/**
 * The line a dialog shows beside the action that failed (in place, where the
 * eyes are), for a failed server answer: the server's refusal as "Not allowed:
 * ...", anything else as "<what> failed: ...".
 * @param {{httpStatus?: number, message?: string}} result
 * @param {string} what - The action, e.g. "Saving this panel set".
 * @returns {string}
 */
export function failureLine(result, what) {
    const message = (result && result.message) || `${hw.Actor} gave no reason.`;
    if (result && result.httpStatus === 403) return `Not allowed: ${message}`;
    return `${what} failed: ${message}`;
}

/**
 * What the header's Refresh button does for this user.
 *
 * Every user's refresh asks the server to re-check the store against the
 * disk (POST data/refresh), which starts a new generation whatever it finds,
 * so every worker reads the dataset afresh for everyone.
 * On a hosted server (login on, or reachable from the network) clearing the
 * whole server cache is admin-only (POST /cache/reset answers 403
 * admin_only): the cache is shared by every user. Everyone else gets the
 * re-check and a refresh in their own browser, and a tooltip that does not
 * promise a server cache clear.
 * @param {Object|null} me - `{auth_enabled, username, is_admin, exposed}` from auth/me
 * @returns {{resetServerCache: boolean, allowed: boolean, title: string}}
 */
export function refreshPlan(me) {
    const hosted = !!(me && (me.auth_enabled || me.exposed));
    const resetServerCache = !hosted || !!(me && me.is_admin);
    return {
        resetServerCache,
        // the administrator turned Refresh off for this requester (dataset.refresh); an older server or no reply means allowed
        allowed: !(me && me.can_refresh === false),
        title: resetServerCache
            ? `Reload this dataset from the disk, and ${hw.cacheOfIt}`
            : `Reload this dataset from the disk: ${hw.actor} drops what it remembered of it${hw.adminCacheNote}`
    };
}

/**
 * Show or hide the header's Refresh dataset button (hidden, never greyed): it starts hidden in the page and appears once
 * auth/me says this requester may use it, so a button that is then taken away never flashes. Where auth/me cannot answer,
 * pass `{ allowed: true }`: the server's 403 is the backstop. A plan's `title` is set too.
 * @param {{allowed: boolean, title?: string}} plan
 */
export function showRefresh(plan) {
    const button = document.getElementById('refresh-dataset');
    if (!button) return;
    if (plan.title) button.title = plan.title;
    button.hidden = !plan.allowed;
}

/**
 * What to tell the user when a refresh answered `status: "partial"`: the
 * store has too many files to check within the server's time budget, so the
 * server cannot say whether anything changed. It does not need to: every
 * refresh makes the server drop what it remembered of the dataset and read
 * it again, so the notice says that and does not claim the data is unchanged.
 * @param {Object|null} result - the reply of POST data/refresh
 * @returns {{title: string, message: string}|null} null unless the check was partial
 */
export function partialRefreshNotice(result) {
    if (!result || result.status !== 'partial') return null;
    return {
        title: 'Large dataset refreshed',
        message: 'This dataset is too large to check file by file, so AnnZarro cannot tell whether it ' +
            'changed. It dropped everything it remembered of it and read it again from disk.'
    };
}

/**
 * What Refresh says when the walk found a layer whose kept gene statistics are out of date (A5 P0): `'X' has changed on
 * disk.` per layer, whether or not the reply says `changed`. The reply's `reference_stale` is `{layer: {blocks, of, signature}}`.
 * @param {Object|null} result - the reply of POST data/refresh
 * @returns {{title: string, message: string}|null} null when no layer is named
 */
export function staleLayersNotice(result) {
    const stale = result && result.reference_stale && typeof result.reference_stale === 'object' ? Object.keys(result.reference_stale) : [];
    if (!stale.length) return null;
    return { title: 'Dataset refreshed', message: stale.map((layer) => VOCABULARY.reference.refreshFound(layer)).join(' ') };
}
