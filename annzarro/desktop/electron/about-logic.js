/**
 * The About window's decisions as pure functions (no Electron, no disk), so annzarro/tests/js/desktop-about-window.test.mjs
 * can test them. about-window.js, aux-window.js and main.js do the I/O.
 *
 *   - ABOUT_PATH / isAboutUrl         the page's address, and whether a URL is it (a fragment is allowed)
 *   - afterLastAppWindow              what happens to the Settings and About windows when the last app window closes
 *   - MEASURE_SCRIPT / fitHeight      the page's content height, and the window height for it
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

/**
 * Run in the page: the height of its content itself (the <main> and the body's margins), once the fonts and every image have
 * loaded and the layout has settled. Not documentElement.scrollHeight, which is never less than the window's own height.
 */
const MEASURE_SCRIPT = `(async () => {
    await document.fonts.ready;
    await Promise.all([...document.images].map((i) => (i.complete ? null : new Promise((r) => {
        i.addEventListener('load', r, { once: true });
        i.addEventListener('error', r, { once: true });
    }))));
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const style = getComputedStyle(document.body);
    return document.querySelector('main').getBoundingClientRect().height
        + (parseFloat(style.marginTop) || 0) + (parseFloat(style.marginBottom) || 0);
})()`;

const MIN_HEIGHT = 360;
const MAX_HEIGHT = 900;

/** The window's content height for a measured page height, and whether the page must scroll (taller than the limit). */
function fitHeight(measured) {
    if (!Number.isFinite(measured)) return null;
    const height = Math.ceil(measured);
    return { height: Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, height)), scroll: height > MAX_HEIGHT };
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

module.exports = { ABOUT_PATH, ABOUT_TITLE, MIN_HEIGHT, MAX_HEIGHT, MEASURE_SCRIPT, aboutUrl, isAboutUrl, afterLastAppWindow, fitHeight, fallbackDetail };
