/**
 * An auxiliary window: one small window that shows a page of the app's own server (the Settings window, the About window).
 * It is not in the window registry, so no menu command targets it and no dataset opens in it. One instance: a second open
 * raises it. The page loads in the default session, so the app's token header is added to its requests like any app window's.
 *
 * Dependencies (as settings-window.js passes them):
 *   BrowserWindow, shell, nativeTheme, log
 *   icon, preload         file paths (`preload` may be absent: a page with no bridge)
 *   getServerUrl()        the running server's address, or null while it is down
 *   onClosed()            the window closed
 *   show                  false for a smoke run (no window shown)
 * The page, by `spec`:
 *   title, width, height, minWidth, minHeight, resizable
 *   pageUrl(serverUrl)            the page's address
 *   isPageUrl(url, serverUrl)     whether a URL is the page (the window never leaves it)
 *   isOwnOrigin(url, serverUrl)   whether a URL is on the server (never sent to the system browser)
 *   useContentSize                width and height are the page's, not the frame's
 *   onLoaded(win)                 the page has loaded (the About window fits its height to the text)
 *   what                          its name in log lines
 */
'use strict';

function createAuxWindow(deps, spec) {
    const { BrowserWindow, shell, nativeTheme, log, preload, icon, getServerUrl } = deps;
    let win = null;

    const isOpen = () => Boolean(win) && !win.isDestroyed();

    function create() {
        const url = spec.pageUrl(getServerUrl());
        win = new BrowserWindow({
            width: spec.width,
            height: spec.height,
            minWidth: spec.minWidth,
            minHeight: spec.minHeight,
            useContentSize: Boolean(spec.useContentSize),
            resizable: spec.resizable !== false,
            // a dialog-like window: it never goes full screen or maximised on its own
            fullscreenable: spec.resizable !== false,
            show: deps.show !== false,
            title: spec.title,
            icon,
            backgroundColor: nativeTheme.shouldUseDarkColors ? '#14171a' : '#ffffff',
            // a native frame: this is a dialog-like window, not a document
            webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true, ...(preload ? { preload } : {}) },
        });
        const own = win;
        const wc = own.webContents;
        // the page's own <title> does not rename the window
        own.on('page-title-updated', (event) => event.preventDefault());
        // other links open in the system browser; the window stays on its own page
        // (a link to the app's own server is not sent out: the browser has no token for it)
        const toBrowser = (target) => {
            if (/^https?:\/\//.test(target) && !spec.isOwnOrigin(target, getServerUrl())) shell.openExternal(target);
        };
        wc.setWindowOpenHandler(({ url: target }) => {
            toBrowser(target);
            return { action: 'deny' };
        });
        const hold = (event, target) => {
            if (spec.isPageUrl(target, getServerUrl())) return;
            event.preventDefault();
            toBrowser(target);
        };
        wc.on('will-navigate', hold);
        wc.on('will-redirect', hold);
        own.on('closed', () => {
            if (win === own) win = null;
            if (deps.onClosed) deps.onClosed();
        });
        if (spec.onLoaded) wc.once('did-finish-load', () => spec.onLoaded(own));
        own.loadURL(url).catch((err) => log.warn(`The ${spec.what} page did not load: ${err.message}`));
        return own;
    }

    /** Show the window: a second call raises the one that is open. Resolves false (and opens nothing) while the server is down. */
    function open() {
        if (!getServerUrl()) return false;
        if (isOpen()) {
            if (win.isMinimized()) win.restore();
            win.show();
            win.focus();
            return true;
        }
        create();
        return true;
    }

    /** Close it (the server died, or the last app window closed on a platform that then quits). */
    function close() {
        if (isOpen()) win.destroy();
    }

    /** The server restarted, possibly on another port: load the page again from the new address. */
    function reload() {
        if (!isOpen() || !getServerUrl()) return Promise.resolve();
        return win.loadURL(spec.pageUrl(getServerUrl())).catch((err) => log.warn(`The ${spec.what} page did not reload: ${err.message}`));
    }

    return { open, close, reload, get isOpen() { return isOpen(); }, get window() { return win; } };
}

module.exports = { createAuxWindow };
