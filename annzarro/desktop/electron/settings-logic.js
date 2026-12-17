/**
 * The Settings window's decisions as pure functions (no Electron, no disk), so
 * annzarro/tests/js/desktop-settings-window.test.mjs can test them. settings-window.js and main.js do the I/O.
 *
 *   - SETTINGS_PATH / isSettingsUrl   the page's address, and whether a URL is it (a fragment is allowed)
 *   - validateSettingsPatch           the bridge's set(patch): three booleans, anything else refuses the whole patch
 *   - afterLastAppWindow              what happens when the last app window closes with the Settings window open
 *   - settingsState                   the object window.appSettings.get() returns
 *   - writeFileAtomic                 temporary file, then rename
 */
'use strict';

const path = require('path');

const SETTINGS_PATH = '/desktop/settings';
const SETTINGS_TITLE = 'AnnZarro Settings';
/** The only names the page may set, each a boolean. */
const PATCH_KEYS = ['keepRunning', 'autoCheck', 'panelSetsOffer'];

/** The page's address on this server. */
function settingsUrl(serverUrl) {
    return serverUrl ? `${new URL(serverUrl).origin}${SETTINGS_PATH}` : null;
}

/**
 * Whether `url` is the Settings page of the server at `serverUrl`: same origin and path. A fragment (the pane) does not
 * matter; a query or another path does, so the bridge works for that one page only.
 */
function isSettingsUrl(url, serverUrl) {
    if (!url || !serverUrl) return false;
    try {
        const u = new URL(url);
        const s = new URL(serverUrl);
        return u.origin === s.origin && u.pathname === SETTINGS_PATH && u.search === '' && u.username === '' && u.password === '';
    } catch (err) {
        return false;
    }
}

/** Whether `url` is on the origin of the server at `serverUrl`. */
function isOwnOrigin(url, serverUrl) {
    try {
        return new URL(url).origin === new URL(serverUrl).origin;
    } catch (err) {
        return false;
    }
}

/**
 * The patch of window.appSettings.set(patch): a plain object with at least one of keepRunning, autoCheck and panelSetsOffer,
 * each a real boolean. Any other name, any other type, an empty patch or a non-object refuses the whole patch.
 * Resolves to {ok: true, patch} with only the three names, or {ok: false, error}.
 */
function validateSettingsPatch(patch) {
    if (!patch || typeof patch !== 'object' || Array.isArray(patch)) return { ok: false, error: 'The settings must be an object' };
    if (Object.getPrototypeOf(patch) !== Object.prototype && Object.getPrototypeOf(patch) !== null) return { ok: false, error: 'The settings must be a plain object' };
    const names = Object.keys(patch);
    if (!names.length) return { ok: false, error: 'No setting was given' };
    const clean = {};
    for (const name of names) {
        if (!PATCH_KEYS.includes(name)) return { ok: false, error: `Unknown setting: ${name}` };
        if (typeof patch[name] !== 'boolean') return { ok: false, error: `${name} must be true or false` };
        clean[name] = patch[name];
    }
    return { ok: true, patch: clean };
}

/**
 * What to do when the last app window has closed (the Settings window is not an app window and does not count).
 * Electron raises window-all-closed only when no BrowserWindow is left, so an open Settings window would keep a Windows or
 * Linux app alive after its last app window: where the platform rule says quit, the Settings window is closed first.
 * Resolves to {action: 'stay' | 'quit', closeSettings}. The rule is shell-logic.afterAllClosed's (macOS stays, Windows and
 * Linux quit unless keep-running is on, a smoke run quits); `afterAllClosed` is passed in to keep this module standalone.
 */
function afterLastAppWindow({ platform, keepRunning, smoke, settingsOpen }, afterAllClosed = require('./shell-logic').afterAllClosed) {
    const action = afterAllClosed({ platform, keepRunning, smoke });
    return { action, closeSettings: action === 'quit' && Boolean(settingsOpen) };
}

/**
 * What window.appSettings.get() returns. Values come from the shell's files, not from the server.
 *   keepRunning, autoCheck, panelSetsOffer   booleans (panelSetsOffer: true is "ask", false is "never")
 *   dataDir                                  the current data folder (read only until the folder can be changed)
 *   platform, appVersion, logFile
 *   updatesReason                            why updates are off (a sentence), or null
 *   readOnly                                 {dataDir, updates}: false, or a sentence saying why the control is fixed
 */
function settingsState({ platform, shellSettings, autoCheck, updatesReason, panelSetsOffer, dataDir, dataDirFixed, dataDirNote, appVersion, logFile }) {
    return {
        platform,
        appVersion,
        keepRunning: platform !== 'darwin' && Boolean(shellSettings && shellSettings.keepRunning),
        autoCheck: !updatesReason && Boolean(autoCheck),
        panelSetsOffer: panelSetsOffer !== 'never',
        dataDir: dataDir || null,
        logFile: logFile || null,
        updatesReason: updatesReason || null,
        // a sentence says why the control is fixed; false: it can be changed
        readOnly: {
            dataDir: dataDirFixed ? 'The data folder is set by ANNZARRO_DESKTOP_DATA_DIR.' : (dataDirNote || false),
            updates: updatesReason || false,
        },
    };
}

/**
 * Write `text` to `file` so a reader never sees half of it: a temporary file in the same folder, then a rename.
 * `fs` is node's (injected for tests). The temporary file is removed when the write fails.
 */
function writeFileAtomic(fs, file, text) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const tmp = `${file}.${process.pid}.tmp`;
    try {
        fs.writeFileSync(tmp, text);
        fs.renameSync(tmp, file);
    } catch (err) {
        try { fs.unlinkSync(tmp); } catch (e) { /* nothing to remove */ }
        throw err;
    }
}

module.exports = {
    SETTINGS_PATH, SETTINGS_TITLE, PATCH_KEYS, settingsUrl, isSettingsUrl, isOwnOrigin, validateSettingsPatch, afterLastAppWindow, settingsState,
    writeFileAtomic,
};
