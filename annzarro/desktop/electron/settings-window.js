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
const { createAuxWindow } = require('./aux-window');

const CHANNELS = ['settings:get', 'settings:set', 'settings:chooseDataFolder', 'settings:showDataFolder',
    'settings:showLogFile', 'settings:checkForUpdates', 'settings:resetMessages'];
const ACTIONS = ['chooseDataFolder', 'showDataFolder', 'showLogFile', 'checkForUpdates', 'resetMessages'];

function createSettingsWindow(deps) {
    const { ipcMain, log, getServerUrl, getState, apply, actions } = deps;
    // the window itself (one instance, the token header, the navigation rules) is aux-window.js's, the About window's too
    const aux = createAuxWindow(deps, {
        title: logic.SETTINGS_TITLE,
        width: 820,
        height: 640,
        minWidth: 560,
        minHeight: 420,
        pageUrl: logic.settingsUrl,
        isPageUrl: logic.isSettingsUrl,
        isOwnOrigin: logic.isOwnOrigin,
        what: 'Settings',
    });
    const isOpen = () => aux.isOpen;

    /** Whether an IPC call comes from this window's own top frame while it shows the Settings page. */
    function isSender(event) {
        if (!isOpen() || !event || event.sender !== aux.window.webContents) return false;
        if (event.senderFrame && event.senderFrame.parent) return false;
        return logic.isSettingsUrl(aux.window.webContents.getURL(), getServerUrl());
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

    /** A setting changed elsewhere: tell the page. */
    function notify() {
        if (!isOpen() || !logic.isSettingsUrl(aux.window.webContents.getURL(), getServerUrl())) return;
        aux.window.webContents.send('settings:changed', getState());
    }

    setupIpc();
    return { open: aux.open, close: aux.close, reload: aux.reload, notify, get isOpen() { return isOpen(); }, get window() { return aux.window; } };
}

module.exports = { createSettingsWindow, CHANNELS };
