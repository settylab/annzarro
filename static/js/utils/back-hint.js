/**
 * What the notices say about Back. A notice that opened something promises "Back returns to the view you had." only when there is an
 * earlier entry to go back to, and in the desktop app names the way (the app has no browser buttons): "Back (Cmd+[) returns ...",
 * "Back (Alt+Left) returns ...". Pure helpers first, the page's own state after them.
 */

export const BACK_SENTENCE = 'Back returns to the view you had.';

/** The shortcut of Back in the desktop app (the View menu's own). */
// export-unused-ok: tested in annzarro/tests/js/desktop-nav.test.mjs
export function backKey(platform) {
    return platform === 'darwin' ? 'Cmd+[' : 'Alt+Left';
}

/**
 * `message` with its Back sentence made true: left out when there is nowhere to go back to, named by its shortcut in the desktop app.
 * @param {string} message
 * @param {{canBack: boolean, platform?: string|null}} state  platform: the desktop app's platform (null in a browser)
 */
// export-unused-ok: tested in annzarro/tests/js/desktop-nav.test.mjs
export function fixBackSentence(message, { canBack, platform = null }) {
    const text = String(message || '');
    if (!text.includes(BACK_SENTENCE)) return text;
    const sentence = canBack ? (platform ? `Back (${backKey(platform)}) returns to the view you had.` : BACK_SENTENCE) : '';
    return text.replace(BACK_SENTENCE, sentence).replace(/\s{2,}/g, ' ').trim();
}

/**
 * Whether Back has somewhere to go, and the desktop platform. In the desktop app the window's main process answers (its history also
 * holds the loading page, which Back never returns to); in a browser the page's own history does.
 * @returns {Promise<{canBack: boolean, platform: string|null}>}
 */
// export-unused-ok: the desktop test drives it through withBackHint
export async function backState(win = window) {
    const api = win.api;
    const desktop = win.document.documentElement.hasAttribute('data-desktop');
    if (desktop && api && typeof api.navState === 'function') {
        try {
            const state = await api.navState(win.history.length);
            return { canBack: Boolean(state && state.canBack), platform: api.platform || 'linux' };
        } catch {
            return { canBack: false, platform: api.platform || 'linux' };
        }
    }
    const nav = win.navigation;
    const canBack = nav && typeof nav.canGoBack === 'boolean' ? nav.canGoBack : win.history.length > 1;
    return { canBack, platform: null };
}

/**
 * `message` of a layout shown without data, which gets no entry in the history: Back would go past the view the user had. The address still
 * holds that view, so a reload opens it; where the address names no dataset there was none, and no way is promised.
 * @param {string} message
 * @param {Window} win
 */
export function withoutEntry(message, win = window) {
    const held = new URLSearchParams(win.location.search).has('dataset_path');
    return String(message || '').replace(BACK_SENTENCE, held ? 'Reload the page to return to the view you had.' : '').replace(/\s{2,}/g, ' ').trim();
}

/** `message` with its Back sentence made true for this page, now. */
export async function withBackHint(message, win = window) {
    if (!String(message || '').includes(BACK_SENTENCE)) return message;
    return fixBackSentence(message, await backState(win));
}
