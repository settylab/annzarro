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

/**
 * Make the window as tall as the page's content (within limits). The content can still grow after the first fit (a late
 * font or a site line), so it is measured again a moment later. A page taller than the limit scrolls; otherwise it never does.
 */
async function fitHeight(win) {
    for (let pass = 0; pass < 2; pass += 1) {
        if (pass) await new Promise((resolve) => setTimeout(resolve, 400));
        if (win.isDestroyed()) return;
        const fit = logic.fitHeight(await win.webContents.executeJavaScript(logic.MEASURE_SCRIPT));
        if (!fit || win.isDestroyed()) return;
        const [width, height] = win.getContentSize();
        if (height !== fit.height) win.setContentSize(width, fit.height);
        await win.webContents.executeJavaScript(`document.body.style.overflowY = ${fit.scroll ? "'auto'" : "'hidden'"}`);
    }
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
        onLoaded: (win) => fitHeight(win).catch(() => {}),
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
