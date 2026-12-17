/**
 * Preload of the Settings window, and of no other window: exposes window.appSettings, the bridge between the page the server
 * serves at /desktop/settings and the shell's own settings. It holds three booleans and five actions without an argument,
 * so the page can never name a path or a command: the folder comes from a native dialog.
 *
 *   get()                    {platform, appVersion, keepRunning, autoCheck, panelSetsOffer, dataDir, logFile, updatesReason,
 *                             readOnly: {dataDir, updates}}
 *   set(patch)               patch holds only keepRunning, autoCheck, panelSetsOffer (booleans); anything else refuses the whole
 *                            patch. Resolves {ok: true, settings} or {ok: false, error}
 *   chooseDataFolder() showDataFolder() showLogFile() checkForUpdates() resetMessages()
 *                            resolve {ok: true} or {ok: false, error}; they take no argument
 *   onChange(callback)       callback(settings) when a setting changed elsewhere (the File menu, the tray); returns a function that stops it
 *
 * Every call is checked again in the main process (sender and address), so this file is a convenience, not the guard.
 */
'use strict';

const { contextBridge, ipcRenderer } = require('electron');

const action = (channel) => () => ipcRenderer.invoke(channel);

contextBridge.exposeInMainWorld('appSettings', {
    get: () => ipcRenderer.invoke('settings:get'),
    set: (patch) => ipcRenderer.invoke('settings:set', patch),
    chooseDataFolder: action('settings:chooseDataFolder'),
    showDataFolder: action('settings:showDataFolder'),
    showLogFile: action('settings:showLogFile'),
    checkForUpdates: action('settings:checkForUpdates'),
    resetMessages: action('settings:resetMessages'),
    onChange: (callback) => {
        if (typeof callback !== 'function') return () => {};
        const listener = (event, settings) => callback(settings);
        ipcRenderer.on('settings:changed', listener);
        return () => ipcRenderer.removeListener('settings:changed', listener);
    },
});
