/**
 * Back and Forward of a desktop window, as pure functions (no Electron), so annzarro/tests/js/desktop-nav.test.mjs can test them.
 * nav-window.js does the I/O around them.
 *
 * A window's history holds more than the app's pages: the loading page and the error page (file: addresses), /desktop/ routes
 * (the ticket entry, Settings) and, after a server restart, pages of another origin. Back and Forward only ever move to the
 * entry next to the current one when that entry is a page of the app's own server; otherwise they do nothing.
 *
 *   isAppUrl(url, serverUrl)         a page of the app: the server's origin, not a /desktop/ route
 *   canStep(entries, index, dir, serverUrl)   whether Back (-1) or Forward (+1) has somewhere to go
 *   navState(entries, index, serverUrl)       {canBack, canForward}
 *   goItems(platform, {canBack, canForward})  the View menu's Back and Forward items
 *   backKey(platform)                the shortcut the notices name
 */
'use strict';

/** The page-side exposure of main's answer: how many history entries the page can have seen (see nav-window.js). */
const BACK = -1;
const FORWARD = 1;

function isAppUrl(url, serverUrl) {
    try {
        const u = new URL(String(url));
        const s = new URL(String(serverUrl));
        if (u.protocol !== s.protocol || u.origin !== s.origin) return false;
        return !(u.pathname === '/desktop' || u.pathname.startsWith('/desktop/'));
    } catch (err) {
        return false;
    }
}

/** `entries` as navigationHistory.getAllEntries() gives them ({url}), `index` the active one. */
function canStep(entries, index, dir, serverUrl) {
    if (!Array.isArray(entries) || !Number.isInteger(index) || (dir !== BACK && dir !== FORWARD)) return false;
    const here = entries[index];
    const there = entries[index + dir];
    return Boolean(here && there && isAppUrl(here.url, serverUrl) && isAppUrl(there.url, serverUrl));
}

function navState(entries, index, serverUrl) {
    return { canBack: canStep(entries, index, BACK, serverUrl), canForward: canStep(entries, index, FORWARD, serverUrl) };
}

/** The shortcut of Back: Cmd+[ on macOS, Alt+Left elsewhere (Forward: Cmd+] and Alt+Right). */
function backKey(platform) {
    return platform === 'darwin' ? 'Cmd+[' : 'Alt+Left';
}

function goItems(platform, { canBack = false, canForward = false } = {}) {
    const mac = platform === 'darwin';
    return [
        { id: 'go-back', label: 'Back', accelerator: mac ? 'Cmd+[' : 'Alt+Left', action: 'nav-back', enabled: canBack },
        { id: 'go-forward', label: 'Forward', accelerator: mac ? 'Cmd+]' : 'Alt+Right', action: 'nav-forward', enabled: canForward },
        { type: 'separator' },
    ];
}

module.exports = { BACK, FORWARD, isAppUrl, canStep, navState, backKey, goItems };
