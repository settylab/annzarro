/**
 * What the desktop app's menu asks of the page (design-desktop-shell.md, section 3 and A5).
 *
 * `window.annzarro.run(command, arg)` takes one command and returns true when the page took
 * it. Commands: save-panel-set, load-panel-set, close-all-panels, share-link, shortcuts,
 * about, add-panel (arg: the panel type). Most are the clicks of the header's own buttons,
 * so the menu and the buttons cannot drift apart. The desktop's main process calls it through
 * executeJavaScript(..., true), which makes a click a user gesture (clipboard, dialogs).
 *
 * `leave()` (a window about to close: the final autosave and the pending address write, resolves
 * with the address, at most a second) and `viewUrl()` (the view as a share link, a promise) serve the main process too.
 *
 * The page also shows a menu button on desktop Windows and Linux, where the window has no
 * menu bar the user can see: it asks the main process for the native application menu as a
 * popup (`window.api.showMenu(rect)`), and so does F10.
 */

/** The button of a command, by id: the header's own. */
const BUTTONS = {
    'save-panel-set': 'btn-save-session',
    'load-panel-set': 'btn-load-session',
    'close-all-panels': 'btn-close-all',
    'share-link': 'btn-share-link',
    about: 'about-open'
};

// export-unused-ok: the Node test (page-bridge.test.mjs)
export const COMMANDS = [...Object.keys(BUTTONS), 'shortcuts', 'add-panel'];

/**
 * @param {Object} p
 * @param {Document} [p.doc]
 * @param {function(): void} p.shortcuts - opens Keyboard Shortcuts
 * @param {function(string): any} p.addPanel - adds a panel of this type; null when it cannot
 * @returns {function(string, any=): boolean} run
 */
// export-unused-ok: the Node test (page-bridge.test.mjs)
export function createRunBridge({ doc = document, shortcuts, addPanel }) {
    const press = (id) => {
        const el = doc.getElementById(id);
        if (!el || el.disabled || el.hidden || el.getAttribute('aria-disabled') === 'true') return false;
        el.click();
        return true;
    };
    return function run(command, arg) {
        try {
            if (BUTTONS[command]) return press(BUTTONS[command]);
            if (command === 'shortcuts') { shortcuts(); return true; }
            if (command === 'add-panel') return !!arg && !!addPanel(String(arg));
        } catch (error) {
            console.error(`The menu command ${command} failed:`, error);
        }
        return false;
    };
}

/** How long the main process waits for leave() before it closes the window anyway. */
// export-unused-ok: the Node test (page-bridge.test.mjs)
export const LEAVE_MS = 1000;

/**
 * run, leave and viewUrl for window.annzarro, and the menu button's wiring.
 * @param {Object} p
 * @param {function(): void} p.shortcuts - opens Keyboard Shortcuts
 * @param {Object} p.panels - PanelManager (createPanelInLayout)
 * @param {Object} p.policy - Policy (panelEnabled)
 * @param {Object} p.sessions - SessionManager (saveToLocalStorage, leaveOnPurpose)
 * @param {{ENABLED: boolean}} p.autosave - Config.AUTOSAVE
 * @param {function(): Promise<string>} p.shareUrl - the link Copy Share Link would copy (no local path)
 * @param {function(): {writeNow: function(): void}} p.history - the address that follows the view
 * @param {{href: string}} [p.location]
 * @param {Document} [p.doc]
 * @param {Window} [p.win]
 */
export function pageEntries({ shortcuts, panels, policy, sessions, autosave, history, shareUrl, doc, win, location: where = window.location }) {
    const flushAddress = () => history().writeNow();
    installMenuButton({ doc, win });
    return {
        run: createRunBridge({ doc, shortcuts, addPanel: (type) => policy.panelEnabled(type) && panels.createPanelInLayout(type) }),
        leave: async () => {
            // first, as the shell waits no longer than the save: a window it destroys sends no pagehide, and did not crash
            if (sessions.leaveOnPurpose) sessions.leaveOnPurpose();
            let timer;
            try {
                const saved = Promise.resolve(autosave.ENABLED ? sessions.saveToLocalStorage() : null).catch(() => {});
                await Promise.race([saved, new Promise((resolve) => { timer = setTimeout(resolve, LEAVE_MS); })]);
            } finally {
                clearTimeout(timer);
            }
            flushAddress();
            return where.href;
        },
        viewUrl: async () => { flushAddress(); return shareUrl ? shareUrl() : where.href; }
    };
}

/** Whether the page shows the menu button: the desktop app on Windows or Linux, whose preload offers showMenu. */
// export-unused-ok: the Node test (page-bridge.test.mjs)
export function menuButtonWanted(api) {
    return !!api && typeof api.showMenu === 'function' && !!api.platform && api.platform !== 'darwin';
}

/** The button's place, as the plain object the main process puts the popup under. */
// export-unused-ok: the Node test (page-bridge.test.mjs)
export function popupRect(rect) {
    return { x: Math.round(rect.left), y: Math.round(rect.bottom), width: Math.round(rect.width), height: Math.round(rect.height) };
}

/**
 * Show the button when wanted and open the native menu on its click and on F10.
 * @param {{doc?: Document, win?: Window}} [where]
 * @returns {{open: function(): Promise<void>, shown: boolean}}
 */
function installMenuButton({ doc = document, win = window } = {}) {
    const button = doc.getElementById('btn-app-menu');
    const api = win.api;
    if (!button || !menuButtonWanted(api)) return { open: async () => {}, shown: false };
    button.hidden = false;
    let busy = false;
    const open = async () => {
        if (busy) return;
        busy = true;
        button.setAttribute('aria-expanded', 'true');
        try {
            await api.showMenu(popupRect(button.getBoundingClientRect()));
        } catch (error) {
            console.error('The menu did not open:', error);
        } finally {
            button.setAttribute('aria-expanded', 'false');
            busy = false;
        }
    };
    button.addEventListener('click', open);
    doc.addEventListener('keydown', (e) => {
        if (e.key === 'F10' && !e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey) {
            e.preventDefault();
            open();
        }
    });
    return { open, shown: true };
}
