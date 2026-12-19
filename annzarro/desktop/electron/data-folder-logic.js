/**
 * The data folder as pure decisions and one injected flow (no Electron, no disk of its own), so
 * annzarro/tests/js/desktop-data-folder.test.mjs can test them. main.js supplies the dialogs, the files and the restart.
 *
 *   resolveDataDir        which folder a launch uses: the environment variable, else the stored one, else the default
 *   checkFolder           whether a chosen folder can be read (a sentence when not)
 *   changeDataFolder      the steps of "Choose Data Folder...": dialog, check, confirmation, flush, store, restart, reload
 *   printedAnswers        the test switch that answers the dialog and the confirmation from the environment
 *
 * The page never names a path: the folder comes from the native dialog only (settings-window.js and the app:chooseDataFolder
 * handler take no argument).
 */
'use strict';

const path = require('path');

const ENV_VAR = 'ANNZARRO_DESKTOP_DATA_DIR';
const FIXED_SENTENCE = `The data folder is set by ${ENV_VAR}.`;
const DEFAULT_FOLDER_NAME = 'annzarro-data';

/**
 * The folder a launch uses. `env` is process.env, `stored` the dataDir of shell-settings.json (or null), `exists(dir)` says
 * whether a folder is there, `home` the user's home folder. Resolves {dir, source: 'env' | 'stored' | 'default', fellBack}:
 * `fellBack` is the stored folder that is gone (the default is used and the app says so once), else null. The variable wins
 * over a stored folder, and a stored folder is never created: a folder that vanished (an unplugged drive) is not made again.
 */
function resolveDataDir({ env, stored, exists, home }) {
    const fromEnv = env && env[ENV_VAR];
    if (fromEnv) return { dir: fromEnv, source: 'env', fellBack: null };
    const fallback = path.join(home, DEFAULT_FOLDER_NAME);
    if (stored) {
        if (exists(stored)) return { dir: stored, source: 'stored', fellBack: null };
        return { dir: fallback, source: 'default', fellBack: stored };
    }
    return { dir: fallback, source: 'default', fellBack: null };
}

/** Whether `dir` is a folder that can be read, with `fs` node's (injected for tests). Resolves {ok: true} or {ok: false, error}. */
function checkFolder(fs, dir) {
    let stat;
    try {
        stat = fs.statSync(dir);
    } catch (err) {
        return { ok: false, error: 'That folder does not exist.' };
    }
    if (!stat.isDirectory()) return { ok: false, error: 'That is not a folder.' };
    try {
        fs.opendirSync(dir).closeSync();
    } catch (err) {
        return { ok: false, error: 'AnnZarro cannot read that folder. Choose another one.' };
    }
    return { ok: true };
}

/** The native confirmation's text (the folder is named in it so the user sees what they chose). */
function confirmText(folder) {
    return {
        message: 'Change the data folder?',
        detail: `AnnZarro will use ${folder} and restart its server. Every window reloads; work in the windows is saved first.`,
        buttons: ['Change Folder', 'Cancel'],
    };
}

/** The message shown once when the stored folder is gone. */
function missingText(folder) {
    return {
        message: 'The data folder is not available',
        detail: `${folder} was not found, so AnnZarro uses ${path.join('~', DEFAULT_FOLDER_NAME)} for now. `
            + 'Choose a data folder in Settings to use another one.',
    };
}

/**
 * The test switch: with ANNZARRO_DESKTOP_DIALOG=print the folder dialog is answered with ANNZARRO_DESKTOP_DATA_FOLDER (no
 * value: cancelled) and the confirmation with yes, or no when ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM=no. Resolves null when
 * the switch is off (the native dialogs show).
 */
function printedAnswers(env) {
    if (!env || env.ANNZARRO_DESKTOP_DIALOG !== 'print') return null;
    const folder = env.ANNZARRO_DESKTOP_DATA_FOLDER;
    return { folder: typeof folder === 'string' && folder ? folder : null, confirm: env.ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM !== 'no' };
}

const sameFolder = (a, b) => Boolean(a) && Boolean(b) && path.resolve(a) === path.resolve(b);

/**
 * Change the data folder. Everything outside the decision is passed in:
 *   fixed            the variable sets the folder: nothing can change (resolves the sentence)
 *   current          the folder in use
 *   serverRunning    false: choosing the folder in use still starts the server (the error page)
 *   chooseFolder()   the native dialog: a path, or null when cancelled
 *   check(dir)       checkFolder
 *   confirmChange(dir)     the native confirmation: true to go on
 *   flush()          every app window saves its state, as closing does
 *   getStored() / store(dir)   the dataDir of shell-settings.json (store throws when it cannot write)
 *   restart()        stop the server, start it on the stored folder, reload every window and Settings
 * Resolves {ok: true, cancelled: true} (nothing changed), {ok: true, unchanged: true}, {ok: true, dataDir}, or {ok: false,
 * error}. A cancel at either step changes nothing; a restart that fails puts the old folder back and starts on it again.
 */
async function changeDataFolder({ fixed, current, serverRunning, chooseFolder, check, confirmChange, flush, getStored, store, restart }) {
    if (fixed) return { ok: false, error: FIXED_SENTENCE };
    const chosen = await chooseFolder();
    if (!chosen) return { ok: true, cancelled: true };
    const checked = check(chosen);
    if (!checked.ok) return { ok: false, error: checked.error };
    if (serverRunning && sameFolder(chosen, current)) return { ok: true, unchanged: true };
    if (!await confirmChange(chosen)) return { ok: true, cancelled: true };
    await flush();
    const before = getStored();
    try {
        store(chosen);
    } catch (err) {
        return { ok: false, error: `The choice could not be saved: ${err.message}` };
    }
    try {
        await restart();
    } catch (err) {
        try { store(before); } catch (e) { /* the old value stays unrecorded; the next launch falls back on its own */ }
        try { await restart(); } catch (e) { /* the windows show the error page */ }
        return { ok: false, error: `AnnZarro could not start with that folder: ${err.message}` };
    }
    return { ok: true, dataDir: chosen };
}

module.exports = { ENV_VAR, FIXED_SENTENCE, resolveDataDir, checkFolder, confirmText, missingText, printedAnswers, changeDataFolder };
