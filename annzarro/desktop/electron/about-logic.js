/**
 * The About window's decisions as pure functions (no Electron, no disk), so annzarro/tests/js/desktop-about-window.test.mjs
 * can test them. about-window.js, aux-window.js and main.js do the I/O.
 *
 *   - ABOUT_PATH / isAboutUrl         the page's address, and whether a URL is it (a fragment is allowed)
 *   - afterLastAppWindow              what happens to the Settings and About windows when the last app window closes
 *   - fallbackDetail                  the words of the native dialog About shows while the server is down
 */
'use strict';

const settingsLogic = require('./settings-logic');

const ABOUT_PATH = '/desktop/about';
const ABOUT_TITLE = 'About AnnZarro';

/** The page's address on this server. */
function aboutUrl(serverUrl) {
    return serverUrl ? `${new URL(serverUrl).origin}${ABOUT_PATH}` : null;
}

/** Whether `url` is the About page of the server at `serverUrl`: same origin and path, no query. */
function isAboutUrl(url, serverUrl) {
    if (!url || !serverUrl) return false;
    try {
        const u = new URL(url);
        const s = new URL(serverUrl);
        return u.origin === s.origin && u.pathname === ABOUT_PATH && u.search === '' && u.username === '' && u.password === '';
    } catch (err) {
        return false;
    }
}

/**
 * What to do when the last app window has closed with the Settings or the About window open (neither is an app window).
 * Electron raises window-all-closed only when no BrowserWindow is left, so an open one would keep a Windows or Linux app
 * alive: where the platform rule says quit, both are closed first. {action, closeSettings, closeAbout}; the rule is
 * settings-logic.afterLastAppWindow's.
 */
function afterLastAppWindow({ platform, keepRunning, smoke, settingsOpen, aboutOpen }, afterAllClosed) {
    const next = settingsLogic.afterLastAppWindow({ platform, keepRunning, smoke, settingsOpen: Boolean(settingsOpen || aboutOpen) }, afterAllClosed);
    return {
        action: next.action,
        closeSettings: next.closeSettings && Boolean(settingsOpen),
        closeAbout: next.closeSettings && Boolean(aboutOpen),
    };
}

/** The native dialog About shows while the server is down (no page to show): {title, message, detail}. */
function fallbackDetail({ version, platform }) {
    return {
        title: ABOUT_TITLE,
        message: `AnnZarro ${version || ''}`.trim(),
        detail: `Interactive exploration of single-cell data, straight from Zarr.\n\nThe about page needs the app's server, which is not running (${platform}). `
            + 'Restart AnnZarro or use Retry in a window to start it again.\n\nhttps://annzarro.readthedocs.io',
    };
}

module.exports = { ABOUT_PATH, ABOUT_TITLE, aboutUrl, isAboutUrl, afterLastAppWindow, fallbackDetail };
