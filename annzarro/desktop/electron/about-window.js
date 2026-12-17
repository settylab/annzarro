/**
 * The About window: one small window that shows the app's own server page <serverUrl>/desktop/about, the content of the
 * web page's About dialog (templates/_about_body.html, filled by static/js/utils/about-dialog.js fillAbout). It has no
 * bridge and no preload, is not an app window, and works with no app window open (macOS after the last one closed).
 * The machinery is aux-window.js's, the Settings window's too. While the server is down there is no page: About shows
 * a native message with the version instead (`fallback`).
 *
 *   BrowserWindow, shell, nativeTheme, log, icon, getServerUrl, onClosed, show   as aux-window.js
 *   fallback()            show the native dialog (the server is down)
 */
'use strict';

const logic = require('./about-logic');
const settingsLogic = require('./settings-logic');
const { createAuxWindow } = require('./aux-window');

const MIN_HEIGHT = 360;
const MAX_HEIGHT = 900;

/** Make the window as tall as the page's content (within limits; the page scrolls beyond them). */
function fitHeight(win) {
    if (win.isDestroyed()) return Promise.resolve();
    return win.webContents.executeJavaScript('document.documentElement.scrollHeight').then((height) => {
        if (win.isDestroyed() || !Number.isFinite(height)) return;
        const [width] = win.getContentSize();
        win.setContentSize(width, Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, Math.ceil(height))));
    }).catch(() => {});
}

function createAboutWindow(deps) {
    const aux = createAuxWindow(deps, {
        title: logic.ABOUT_TITLE,
        width: 480,
        height: 640,
        useContentSize: true,
        // sized to the content (the page's text and logos) once it has loaded: a dialog, not a document
        minWidth: 400,
        minHeight: 360,
        onLoaded: fitHeight,
        resizable: process.platform !== 'darwin',
        pageUrl: logic.aboutUrl,
        isPageUrl: logic.isAboutUrl,
        isOwnOrigin: settingsLogic.isOwnOrigin,
        what: 'About',
    });

    /** About AnnZarro: the window, or while the server is down a native dialog with the version. */
    function open() {
        if (aux.open()) return true;
        if (deps.fallback) deps.fallback();
        return false;
    }

    return { open, close: aux.close, reload: aux.reload, get isOpen() { return aux.isOpen; }, get window() { return aux.window; } };
}

module.exports = { createAboutWindow };
