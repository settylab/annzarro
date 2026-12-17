/**
 * The Settings window: one auxiliary window that shows the app's own server page <serverUrl>/desktop/settings and gets the
 * bridge window.appSettings (settings-preload.js). It is not in the window registry, so no menu command targets it, no
 * dataset opens in it, and the `app:*` handlers refuse it; its own `settings:*` handlers refuse every other window, and
 * check the sender's address too.
 *
 * Dependencies are passed in, as menu.js does:
 *   BrowserWindow, ipcMain, shell, nativeTheme, log
 *   preload, icon         file paths
 *   getServerUrl()        the running server's address, or null while it is down
 *   getState()            the object window.appSettings.get() returns (settings-logic.settingsState)
 *   apply(patch)          async: apply a validated patch ({keepRunning, autoCheck, panelSetsOffer}); resolves {ok, error?}
 *   actions               {chooseDataFolder, showDataFolder, showLogFile, checkForUpdates, resetMessages}, each async -> {ok, error?}
 *   onClosed()            the window closed
 *   show                  false for a smoke run (no window shown)
 *
 * The window loads in the default session, so the app's token header is added to its requests like any app window's.
 */
'use strict';

const logic = require('./settings-logic');

const CHANNELS = ['settings:get', 'settings:set', 'settings:chooseDataFolder', 'settings:showDataFolder',
    'settings:showLogFile', 'settings:checkForUpdates', 'settings:resetMessages'];
const ACTIONS = ['chooseDataFolder', 'showDataFolder', 'showLogFile', 'checkForUpdates', 'resetMessages'];

function createSettingsWindow(deps) {
    const { BrowserWindow, ipcMain, shell, nativeTheme, log, preload, icon, getServerUrl, getState, apply, actions } = deps;
    let win = null;

    const isOpen = () => Boolean(win) && !win.isDestroyed();

    /** Whether an IPC call comes from this window's own top frame while it shows the Settings page. */
    function isSender(event) {
        if (!isOpen() || !event || event.sender !== win.webContents) return false;
        if (event.senderFrame && event.senderFrame.parent) return false;
        return logic.isSettingsUrl(win.webContents.getURL(), getServerUrl());
    }

    function setupIpc() {
        const refused = { ok: false, error: 'Not available here' };
        ipcMain.handle('settings:get', (event) => (isSender(event) ? getState() : null));
        ipcMain.handle('settings:set', async (event, patch) => {
            if (!isSender(event)) return refused;
            const checked = logic.validateSettingsPatch(patch);
            if (!checked.ok) return checked;
            try {
                const result = await apply(checked.patch);
                return result && result.ok === false ? result : { ok: true, settings: getState() };
            } catch (err) {
                log.warn(`Settings change failed: ${err.message}`);
                return { ok: false, error: err.message };
            }
        });
        for (const name of ACTIONS) {
            // no argument is read: whatever the page sends is ignored
            ipcMain.handle(`settings:${name}`, async (event) => {
                if (!isSender(event)) return refused;
                try {
                    const result = await actions[name]();
                    return result && typeof result === 'object' ? result : { ok: true };
                } catch (err) {
                    log.warn(`Settings ${name} failed: ${err.message}`);
                    return { ok: false, error: err.message };
                }
            });
        }
    }

    function create() {
        const url = logic.settingsUrl(getServerUrl());
        win = new BrowserWindow({
            width: 820,
            height: 640,
            minWidth: 560,
            minHeight: 420,
            show: deps.show !== false,
            title: logic.SETTINGS_TITLE,
            icon,
            backgroundColor: nativeTheme.shouldUseDarkColors ? '#14171a' : '#ffffff',
            // a native frame: this is a dialog-like window, not a document
            webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true, preload },
        });
        const own = win;
        const wc = own.webContents;
        // the page's own <title> does not rename the window
        own.on('page-title-updated', (event) => event.preventDefault());
        // other links open in the system browser; the window stays on its own page
        // (a link to the app's own server is not sent out: the browser has no token for it)
        const toBrowser = (target) => {
            if (/^https?:\/\//.test(target) && !logic.isOwnOrigin(target, getServerUrl())) shell.openExternal(target);
        };
        wc.setWindowOpenHandler(({ url: target }) => {
            toBrowser(target);
            return { action: 'deny' };
        });
        const hold = (event, target) => {
            if (logic.isSettingsUrl(target, getServerUrl())) return;
            event.preventDefault();
            toBrowser(target);
        };
        wc.on('will-navigate', hold);
        wc.on('will-redirect', hold);
        own.on('closed', () => {
            if (win === own) win = null;
            if (deps.onClosed) deps.onClosed();
        });
        own.loadURL(url).catch((err) => log.warn(`The Settings page did not load: ${err.message}`));
        return own;
    }

    /**
     * Show the window: a second call raises the one that is open. Resolves false (and opens nothing) while the server is down.
     */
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
        return win.loadURL(logic.settingsUrl(getServerUrl())).catch((err) => log.warn(`The Settings page did not reload: ${err.message}`));
    }

    /** A setting changed elsewhere: tell the page. */
    function notify() {
        if (!isOpen() || !logic.isSettingsUrl(win.webContents.getURL(), getServerUrl())) return;
        win.webContents.send('settings:changed', getState());
    }

    setupIpc();
    return { open, close, reload, notify, get isOpen() { return isOpen(); }, get window() { return win; } };
}

module.exports = { createSettingsWindow, CHANNELS };
