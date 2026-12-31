/**
 * AnnZarro desktop app: an Electron window around the AnnZarro server.
 *
 * The server is the `annzarro` command frozen with PyInstaller
 * (annzarro/desktop/server/annzarro-server.spec), shipped in the app's
 * resources, so the user needs no Python. This process starts it as
 *
 *   annzarro-server start --host 127.0.0.1 --port <free port>
 *       --data-dir ~/annzarro-data --state-dir <userData>/state --auth-disabled --no-browser
 *
 * i.e. bound to the loopback interface only and with login off, which is the
 * server's local single-user mode: free browsing of the user's own disk,
 * read-only access to datasets (except panel sets saved in a dataset, if enabled). Run from a source checkout (`npm start`), it
 * runs `python -m annzarro.cli start` with the same arguments instead.
 *
 * Environment switches, for development and automated tests:
 *   ANNZARRO_SERVER_BINARY   run this server executable instead
 *   ANNZARRO_PYTHON          Python used from a source checkout (default python3/python)
 *   ANNZARRO_DESKTOP_DATA_DIR  data directory instead of ~/annzarro-data
 *   ANNZARRO_DESKTOP_USER_DATA profile directory (settings, local storage, log
 *                            and the single-instance lock) instead of the
 *                            user's; tests set it so they never meet a
 *                            running AnnZarro. ANNZARRO_DESKTOP_SMOKE=1 uses a
 *                            fresh temporary one when it is not set.
 *   ANNZARRO_DESKTOP_SMOKE=1 start, load the UI, check /api/v1/datasets, print
 *                            "ANNZARRO_DESKTOP_SMOKE ok <url>" and quit (exit 0,
 *                            or 1 on failure). The network is cut off for the
 *                            window: any request not to 127.0.0.1 is cancelled
 *                            and fails the check.
 *   ANNZARRO_DISABLE_UPDATES=1 never look for updates (managed installs); see updates.js.
 *                            Smoke and test profiles do not look for them either.
 */
const { app, BrowserWindow, dialog, ipcMain, Menu, MenuItem, nativeImage, nativeTheme, net: electronNet, screen: electronScreen, session, shell, Tray } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const net = require('net');
const { spawn } = require('child_process');
const crypto = require('crypto');
const log = require('electron-log');
const { createUpdater } = require('./updates');
const chrome = require('./window-chrome');
const logic = require('./dataset-open-logic');
const { createDatasetOpener } = require('./dataset-open');
const stateLogic = require('./state-logic');
const { createAgents } = require('./agents-main');
const shellLogic = require('./shell-logic');
const contract = require('./contract');
const settingsLogic = require('./settings-logic');
const dataFolder = require('./data-folder-logic');
const { createSettingsWindow } = require('./settings-window');
const { createAboutWindow } = require('./about-window');
const aboutLogic = require('./about-logic');
const { createWindowRegistry, leavePage } = require('./windows');
const { createAppMenu } = require('./menu');
const { createNav } = require('./nav-window');
const { createTray } = require('./tray');

log.transports.file.level = 'info';
log.transports.console.level = 'info';

const HOST = '127.0.0.1';
// First port tried; a less common one, to stay clear of other local servers.
const DEFAULT_PORT = 39487;
// First launch can be slow: macOS Gatekeeper and Windows Defender scan the
// server's libraries before it may run.
const SERVER_START_TIMEOUT_MS = 180 * 1000;
// From the moment the server answers, the UI page must finish loading in this
// time, or the window shows the error page instead of a spinner.
const UI_LOAD_TIMEOUT_MS = 60 * 1000;
// One readiness probe; a server that is up answers it in milliseconds.
const PROBE_TIMEOUT_MS = 3000;
const SMOKE = process.env.ANNZARRO_DESKTOP_SMOKE === '1';

// A test's profile: its own settings, local storage, log and single-instance
// lock, so a test never hands a user's launch to its own window (or restores
// its panels into the user's next session), and vice versa.
const PROFILE_DIR = process.env.ANNZARRO_DESKTOP_USER_DATA
    || (SMOKE ? fs.mkdtempSync(path.join(os.tmpdir(), 'annzarro-smoke-profile-')) : null);
if (PROFILE_DIR) {
    app.setPath('userData', PROFILE_DIR);
    const profileLog = path.join(PROFILE_DIR, 'logs', 'main.log');
    app.setPath('logs', path.dirname(profileLog));
    log.transports.file.resolvePathFn = () => profileLog; // electron-log 5
    log.transports.file.resolvePath = () => profileLog; // electron-log 4, which ignores the line above
    // never write to the user's own log whatever the installed electron-log does: no file at all instead
    if (!shellLogic.logInsideProfile(PROFILE_DIR, log.transports.file.getFile().path)) {
        log.transports.file.level = false;
        console.warn('AnnZarro: the log file is not inside the test profile; file logging is off');
    }
}

// Every window shows the one server (windows.js); an outside open that needs a window makes one
const registry = createWindowRegistry({
    onFlush: (entry, paths) => { if (opener) opener.flushQueued(entry, paths); },
    // the menu's enabled state follows the focused window and its dataset
    onChange: () => {
        if (appMenu) appMenu.update();
        if (!registry.size) afterLastAppWindowClosed();
    },
});
// Back and Forward of each window (nav-window.js); the menu's enabled state follows the window's history
const nav = createNav({ registry, getServerUrl: () => serverUrl, log, onChange: () => { if (appMenu) appMenu.update(); } });
// The server's start and a restart are shared by every window that waits for them
let starting = null;
let restarting = null;
let startupProgress = null;
let serverProcess = null;
// This run's secret for the server (ANNZARRO_REQUIRE_TOKEN): the windows and this process send it, nothing else does
let serverToken = null;
// The second secret: only the Settings window's requests carry it, and it is what lets a request change a setting
let settingsToken = null;
let serverUrl = null;
let isQuitting = false;
let appDataPath = null;
// The stored data folder that was gone at launch (the default is used); told to the user once
let missingDataFolder = null;
let updater = null;
let opener = null;
let appMenu = null;
let tray = null;
// The Settings window (settings-window.js): one auxiliary window, not in the registry
let settingsWin = null;
// The About window (about-window.js): the same kind of window, showing the About dialog's content
let aboutWin = null;
// Windows and Linux: closing the last window leaves the app and its server running, with a tray icon (shell-settings.json)
let shellSettings = shellLogic.normaliseShellSettings(null, process.platform);
// A browser was given access to the server during this run (Open in Browser): Quit asks once
let browserUsed = false;
// The user answered Quit to the prompt: the quit that follows does not ask again
let confirmedQuit = false;
// SMOKE: requests the window tried to make beyond the local server.
const externalRequests = [];

/** The account's own home folder (not the HOME variable), or null; see shell-logic.profileHome. */
function realHomeDir() {
    try { return os.userInfo().homedir; } catch (err) { return null; }
}

/**
 * The directory datasets are browsed from by default, created on first run. It is the datasets
 * folder itself: nothing is created inside it (an older install's datasets/ and sessions/ stay
 * as they are).
 */
function initDataDir() {
    const isDir = (dir) => { try { return fs.statSync(dir).isDirectory(); } catch (err) { return false; } };
    // the variable, else the folder chosen in Settings, else the default (data-folder-logic.resolveDataDir); a test
    // profile's default is inside the profile, never the user's own ~/annzarro-data
    const resolved = dataFolder.resolveDataDir({ env: process.env, stored: shellSettings.dataDir, exists: isDir, home: shellLogic.profileHome({ profileDir: PROFILE_DIR, home: os.homedir(), realHome: realHomeDir(), platform: process.platform }) });
    appDataPath = resolved.dir;
    if (resolved.fellBack) {
        log.warn(`The stored data folder ${resolved.fellBack} was not found; using ${appDataPath}`);
        missingDataFolder = resolved.fellBack;
    }
    fs.mkdirSync(appDataPath, { recursive: true });
    return appDataPath;
}

/** Where the server writes (logs, caches, panel sets): inside the app's own profile. */
function stateDir() {
    return stateLogic.stateDirFor(app.getPath('userData'));
}

// Agent connections: the owner header of the app's own requests and the hidden window that draws (agents-main.js)
let agents = null;
function setupAgents() {
    agents = createAgents({
        BrowserWindow, log, stateDir, session: session.defaultSession,
        mainWindows: () => registry.size,
        // the app's server wants its token on every request, the agent routes included
        serverHeaders: (url, headers) => shellLogic.headersWithToken(url, serverUrl, serverToken, headers),
    });
}

/**
 * The executable and leading arguments that run `annzarro`.
 */
function serverCommand() {
    const exe = process.platform === 'win32' ? 'annzarro-server.exe' : 'annzarro-server';
    if (process.env.ANNZARRO_SERVER_BINARY) {
        return { command: process.env.ANNZARRO_SERVER_BINARY, args: [] };
    }
    if (app.isPackaged) {
        return { command: path.join(process.resourcesPath, 'server', exe), args: [] }; // contract-value-ok: the directory of the bundled server, not the handshake label
    }
    // Source checkout: a server frozen by scripts/build_server.py, if any,
    // else the checkout's own Python package.
    const frozen = path.join(__dirname, 'server', 'annzarro-server', exe); // contract-value-ok: the directory of the bundled server, not the handshake label
    if (fs.existsSync(frozen)) {
        return { command: frozen, args: [] };
    }
    const python = process.env.ANNZARRO_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
    return {
        command: python,
        args: ['-m', 'annzarro.cli'],
        cwd: path.resolve(__dirname, '..', '..', '..'),
    };
}

function isPortFree(port) {
    return new Promise((resolve) => {
        const probe = net.createServer();
        probe.once('error', () => resolve(false));
        probe.once('listening', () => probe.close(() => resolve(true)));
        probe.listen(port, HOST);
    });
}

async function findFreePort(start) {
    for (let port = start; port < start + 50; port++) {
        if (await isPortFree(port)) return port;
    }
    throw new Error(`No free port in ${start}-${start + 49}`);
}

/**
 * Resolve once GET /api/v1/datasets answers; reject if the server exits
 * first or does not answer in time.
 */
function waitForServer(url, proc, instanceId, token) {
    // Every way out is armed independently of the polling: a probe that
    // hangs (another program holding the port, accepting connections and
    // never answering) used to block the loop, so neither the server's exit
    // nor the deadline was ever noticed and the window spun forever.
    return new Promise((resolve, reject) => {
        let done = false;
        const finish = (fn, arg) => {
            if (done) return;
            done = true;
            clearTimeout(deadline);
            proc.removeListener('exit', onExit);
            fn(arg);
        };
        const onExit = (code, signal) => finish(reject,
            new Error(`AnnZarro stopped (${signal || code}) before it was ready`));
        proc.once('exit', onExit);
        const deadline = setTimeout(() => finish(reject,
            new Error(`AnnZarro did not start within ${SERVER_START_TIMEOUT_MS / 1000}s`)),
            SERVER_START_TIMEOUT_MS);
        const attempt = async () => {
            if (done) return;
            try {
                // The first probe carries no secret: whoever holds the port might not be our server. Our server names itself
                // (X-AnnZarro-Instance) on every answer, a refusal included; only then does the token go to it. Another
                // AnnZarro that took the same port a moment earlier names another instance.
                const probe = await fetch(`${url}/api/v1/datasets`, { signal: AbortSignal.timeout(PROBE_TIMEOUT_MS) }); // contract-value-ok: the datasets route the app waits for, not the agent interface
                if (probe.headers.get(contract.headers.instance) === instanceId) {
                    const response = await fetch(`${url}/api/v1/datasets`, { // contract-value-ok: the datasets route the app waits for, not the agent interface
                        headers: { [shellLogic.TOKEN_HEADER]: token },
                        signal: AbortSignal.timeout(PROBE_TIMEOUT_MS),
                    });
                    if (response.ok) return finish(resolve);
                }
            } catch (err) {
                // not listening yet, or a probe that timed out
            }
            if (!done) setTimeout(attempt, 300); // contract-value-ok: milliseconds between two probes of the server, not limits.unlockKeyS
        };
        attempt();
    });
}

async function startServer() {
    if (serverProcess) return;
    const dataDir = initDataDir();
    // Two launches can pick the same free port at the same moment; the one
    // that loses the bind exits at once, and then tries the next port.
    let port = DEFAULT_PORT;
    for (let attempt = 1; ; attempt++) {
        port = await findFreePort(port);
        try {
            await startServerOn(port, dataDir);
            return;
        } catch (err) {
            if (!err.portInUse || attempt >= 5) throw err;
            log.warn(`Port ${port} was taken while the server started; trying the next one`);
            port += 1;
        }
    }
}

async function startServerOn(port, dataDir) {
    const { command, args, cwd } = serverCommand();
    const fullArgs = args.concat(stateLogic.serverArgs({ port, host: HOST, dataDir, stateDir: stateDir() }));
    log.info(`Starting server: ${command} ${fullArgs.join(' ')}`);
    fs.mkdirSync(app.getPath('userData'), { recursive: true });
    // It holds recent dataset paths, settings, the log and the server's state: the user's alone, whatever the umask
    try { fs.chmodSync(app.getPath('userData'), 0o700); } catch (err) { log.warn(`Could not close the app folder: ${err.message}`); }
    if (path.isAbsolute(command) && !fs.existsSync(command)) {
        throw new Error(`AnnZarro's program was not found: ${command}`);
    }
    const instanceId = crypto.randomUUID();
    // 32 random bytes for this server start, in its environment only
    const token = crypto.randomBytes(32).toString('hex');
    serverToken = token;
    settingsToken = crypto.randomBytes(32).toString('hex');
    const proc = spawn(command, fullArgs, {
        cwd: cwd || app.getPath('userData'),
        env: {
            ...process.env,
            ...stateLogic.serverEnv(instanceId, token, settingsToken),
        },
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true,
    });
    serverProcess = proc;
    let output = '';
    const onOutput = (d) => {
        const text = d.toString();
        if (output.length < 20000) output += text;
        log.info(`server: ${text.trimEnd()}`);
    };
    proc.stdout.on('data', onOutput);
    proc.stderr.on('data', onOutput);
    proc.on('error', (err) => log.error(`Server process error: ${err.message}`));
    proc.on('exit', (code, signal) => {
        log.info(`Server exited (code ${code}, signal ${signal || 'none'})`);
        if (serverProcess === proc) {
            serverProcess = null;
            serverToken = null;
            agents.stop();
            settingsToken = null;
            // the Settings page needs the server: it closes with it (Settings... then shows the error page, see openSettings)
            if (settingsWin) settingsWin.close();
            if (aboutWin) aboutWin.close();
        }
        if (!isQuitting && registry.size && serverUrl) {
            showErrorScreen('AnnZarro stopped unexpectedly. Use "Retry" to start it again.');
        }
        serverUrl = null;
    });

    const url = `http://${HOST}:${port}`;
    try {
        await waitForServer(url, proc, instanceId, token);
    } catch (err) {
        // 'exit' can come before the last of the server's output; wait for
        // the streams to close so the port-in-use message is not missed.
        const closed = new Promise((r) => {
            if (proc.stdout.readableEnded && proc.stderr.readableEnded) r();
            else proc.once('close', r);
        });
        await stopServer();
        await Promise.race([closed, new Promise((r) => setTimeout(r, 2000))]);
        if (/Port \d+ is in use|Address already in use/.test(output)) err.portInUse = true;
        throw err;
    }
    serverUrl = url;
    log.info(`Server ready at ${url}`);
    // A stable line for scripts that launch the app and wait for it.
    console.log(`ANNZARRO_DESKTOP_READY ${url}`);
    // before the page loads, so its first agent request already carries the owner token
    const agentsOn = await agents.start(url);
    if (appMenu) appMenu.setAgents(agentsOn);
    await applyServerSettings(url);
}

/**
 * Read from the app's own server what the menus depend on, once it runs. Both values are fixed for the run;
 * a failed read keeps the menu as it is.
 *   - Refresh: `can_refresh` in auth/me; the File menu leaves Refresh Dataset out when the configuration turns it off
 *     (the server refuses a refresh it does not allow, so a failed read keeps the item).
 *   - Panel menu: the registry's types (static/js/panels/panel-types.json, the file the page's chooser reads) that the
 *     policy leaves on (panel.<type>.enabled in policy/effective). No second list of panel names lives here.
 */
async function applyServerSettings(url) {
    try {
        const response = await serverFetch(`${url}/api/v1/auth/me`); // contract-value-ok: the sign-in route, not the agent interface
        if (response.ok) {
            const me = await response.json();
            if (appMenu) appMenu.setCanRefresh(me.can_refresh !== false);
        }
    } catch (err) {
        log.warn(`Could not read the Refresh setting: ${err.message}`);
    }
    try {
        const [types, policy] = await Promise.all([
            serverFetch(`${url}/static/js/panels/panel-types.json`),
            serverFetch(`${url}/api/v1/policy/effective`), // contract-value-ok: the effective-policy route, not the agent interface
        ]);
        if (!types.ok) return;
        const values = policy.ok ? (await policy.json()).values : null;
        if (appMenu) appMenu.setPanelTypes(shellLogic.panelMenuTypes(await types.json(), values));
    } catch (err) {
        log.warn(`Could not read the panel types for the Panel menu: ${err.message}`);
    }
}

/** A request from this process to the app's own server (the token header is added here). */
function serverFetch(url, init = {}) {
    return fetch(url, { ...init, headers: shellLogic.headersWithToken(url, serverUrl, serverToken, init.headers) });
}

/**
 * Stop the server: SIGTERM, then SIGKILL if it is still running after 3 s.
 * (On Windows, kill() terminates the process at once.)
 */
function stopServer() {
    const proc = serverProcess;
    serverProcess = null;
    serverUrl = null;
    if (agents) agents.stop();      // a quit can come before the app is ready
    serverToken = null;
    settingsToken = null;
    if (!proc || proc.exitCode !== null) return Promise.resolve();
    return new Promise((resolve) => {
        const timer = setTimeout(() => {
            try { proc.kill('SIGKILL'); } catch (e) { /* already gone */ }
            resolve();
        }, 3000);
        proc.once('exit', () => { clearTimeout(timer); resolve(); });
        try { proc.kill(); } catch (e) { clearTimeout(timer); resolve(); }
    });
}

/** Put the error page in one window, or in every window (the server is shared: it fails for all). */
function showErrorScreen(message, win = null) {
    log.error(message);
    const wins = win ? [win] : registry.all().map((e) => e.win);
    for (const w of wins) {
        if (w.isDestroyed()) continue;
        w.loadFile(path.join(__dirname, 'error.html'), { query: { error: message } });
    }
}

/**
 * Say on the loading page what is happening and for how long, so a slow
 * first start is never an anonymous spinner. Returns a function that stops it.
 */
function showStartupProgress() {
    const started = Date.now();
    const timer = setInterval(() => {
        if (serverUrl) return;
        const s = Math.round((Date.now() - started) / 1000);
        let text = `Starting AnnZarro (${s} s)`;
        if (s >= 15) {
            text += '. The first start after installing can take up to a minute while the system checks the app.';
        }
        if (s >= 90) {
            text += ` The app gives up after ${SERVER_START_TIMEOUT_MS / 1000} s and shows the log.`;
        }
        for (const { win } of registry.all()) {
            if (win.isDestroyed()) continue;
            win.webContents.executeJavaScript(
                `window.setStatus && window.setStatus(${JSON.stringify(text)})`).catch(() => {});
        }
    }, 1000);
    return () => clearInterval(timer);
}

/**
 * Load the UI; if it has not finished loading within UI_LOAD_TIMEOUT_MS,
 * or fails to load, show the error page instead.
 */
function loadUi(win) {
    if (!win || win.isDestroyed()) return Promise.resolve();
    return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
            reject(new Error(`the interface did not finish loading within ${UI_LOAD_TIMEOUT_MS / 1000} s`));
        }, UI_LOAD_TIMEOUT_MS);
        win.loadURL(serverUrl).then(
            () => { clearTimeout(timer); resolve(); },
            (err) => { clearTimeout(timer); reject(new Error(`the interface failed to load: ${err.message}`)); });
    });
}

/**
 * Run a CLI command of the bundled server (`paths`, `panel-sets migrate`) against the same data
 * and state folders as the running server. Resolves {code, stdout, stderr}.
 */
function runCli(command, extra = []) {
    return runCommand(stateLogic.cliArgs(command, { dataDir: appDataPath, stateDir: stateDir() }, extra));
}

/** Run the bundled program with these arguments as they are. */
function runCommand(words) {
    const { command: exe, args, cwd } = serverCommand();
    const fullArgs = args.concat(words);
    return new Promise((resolve) => {
        const proc = spawn(exe, fullArgs, {
            cwd: cwd || app.getPath('userData'),
            env: { ...process.env, ANNZARRO_HEADLESS: '1' },
            stdio: ['ignore', 'pipe', 'pipe'],
            windowsHide: true,
        });
        let stdout = '';
        let stderr = '';
        proc.stdout.on('data', (d) => { stdout += d; });
        proc.stderr.on('data', (d) => { stderr += d; });
        proc.on('error', (err) => resolve({ code: 1, stdout, stderr: err.message }));
        proc.on('close', (code) => resolve({ code, stdout, stderr }));
    });
}

const panelSetsSettingsFile = () => path.join(app.getPath('userData'), stateLogic.SETTINGS_FILE);
let askedAboutPanelSets = false;

function readPanelSetsSettings() {
    try {
        return stateLogic.normalizeSettings(JSON.parse(fs.readFileSync(panelSetsSettingsFile(), 'utf8')));
    } catch (err) {
        return stateLogic.normalizeSettings(null);
    }
}

function writePanelSetsSettings(next) {
    try {
        settingsLogic.writeFileAtomic(fs, panelSetsSettingsFile(), JSON.stringify(next, null, 2));
    } catch (err) {
        log.warn(`Could not save the panel-set settings: ${err.message}`);
    }
}

/**
 * An install from before panel sets had a folder of their own keeps them in <data folder>/sessions
 * and the server goes on using that. Offer, once per launch, to copy them to the app's state
 * folder; the copy never deletes anything. "Don't ask again" is remembered in the app's settings.
 */
async function offerPanelSetsCopy() {
    const settings = readPanelSetsSettings();
    if (settings.panelSetsOffer === 'never' || askedAboutPanelSets) return;
    const paths = await runCli(['paths'], ['--format', 'json']);
    if (!stateLogic.shouldOffer({ legacy: stateLogic.isLegacy(paths.stdout), settings, askedThisLaunch: askedAboutPanelSets })) return;
    askedAboutPanelSets = true;
    const parent = () => { const t = registry.target(); return t && !t.win.isDestroyed() ? t.win : null; };
    if (!parent()) return;
    const { response } = await dialog.showMessageBox(parent(), {
        type: 'question',
        noLink: true,
        buttons: ['Copy now', 'Not now', "Don't ask again"],
        defaultId: 0,
        cancelId: 1,
        message: 'Copy your panel sets to the app\'s own folder?',
        detail: `Your panel sets are saved in ${path.join(appDataPath, 'sessions')}, inside your data folder. `
            + 'AnnZarro can copy them to its own state folder, so the data folder holds only data. '
            + 'The originals stay where they are; nothing is deleted.',
    });
    const next = stateLogic.afterAnswer(settings, response);
    if (next.panelSetsOffer !== settings.panelSetsOffer) writePanelSetsSettings(next);
    if (stateLogic.CHOICES[response] !== 'copy') return;
    const result = await runCli(['panel-sets', 'migrate']);
    const summary = stateLogic.migrationSummary(result.code, result.stdout, result.stderr);
    log.info(`Panel-set copy ${summary.ok ? 'finished' : 'failed'}: ${summary.detail}`);
    if (parent()) {
        await dialog.showMessageBox(parent(), {
            type: summary.ok ? 'info' : 'warning',
            noLink: true,
            message: summary.ok ? 'Panel sets copied' : 'Could not copy all panel sets',
            detail: summary.detail,
        });
    }
}

/**
 * Start the server once for every window that needs it: the windows opened before it is ready share
 * this one start. Rejects for each of them if it fails.
 */
function ensureServer() {
    if (serverUrl) return Promise.resolve();
    if (!starting) {
        startupProgress = showStartupProgress();
        starting = startServer().finally(() => {
            starting = null;
            if (startupProgress) startupProgress();
            startupProgress = null;
        });
    }
    return starting;
}

/** Bring one window to the app's page: the server first, then the page. */
async function loadWindow(entry) {
    const { win } = entry;
    try {
        await ensureServer();
        if (win.isDestroyed()) return;
        await loadUi(win);
        log.info(`Interface loaded from ${serverUrl} (window ${entry.id})`);
        if (SMOKE) await smokeCheck(win);
        else {
            tellMissingDataFolder().catch((err) => log.warn(`Data-folder notice failed: ${err.message}`));
            offerPanelSetsCopy().catch((err) => log.warn(`Panel-set offer failed: ${err.message}`));
        }
    } catch (err) {
        log.error(`Failed to start: ${err.message}`);
        if (SMOKE) {
            console.log(`ANNZARRO_DESKTOP_SMOKE failed: ${err.message}`);
            isQuitting = true;
            await stopServer();
            app.exit(1);
            return;
        }
        if (!win.isDestroyed()) showErrorScreen(`AnnZarro could not start: ${err.message}`, win);
    }
}

/** Agents are on: the bundled command finds this server's encrypted address, checks its key and gets an unlock key there. */
async function smokeAgents() {
    const run = await runCommand(['agent', 'unlock', '--state-dir', stateDir()]); // contract-value-ok: the name of the command, not handshake.purposeUnlock
    if (run.code !== 0 || !run.stdout.startsWith('Unlock key')) {
        throw new Error(`\`agent unlock\` failed (${run.code}): ${run.stderr.trim()}`);
    }
}

/**
 * ANNZARRO_DESKTOP_SMOKE=1: the window has loaded the UI from the bundled
 * server; check the page and the dataset list, then quit.
 */
async function smokeCheck(win) {
    const title = await win.webContents.executeJavaScript('document.title');
    const hasPlotly = await win.webContents.executeJavaScript(
        'new Promise(r => { const t = Date.now(); (function w() { if (window.Plotly) r(true); ' +
        'else if (Date.now() - t > 30000) r(false); else setTimeout(w, 200); })(); })');
    const response = await serverFetch(`${serverUrl}/api/v1/datasets`); // contract-value-ok: the datasets route of the smoke check, not the agent interface
    const datasets = await response.json();
    if (!hasPlotly || !response.ok) {
        throw new Error(`UI loaded without Plotly (${hasPlotly}) or /api/v1/datasets failed (${response.status})`); // contract-value-ok: the datasets route named in the smoke check message, not the agent interface
    }
    // The preload marks <html> for the frame this platform has (no frame flag on Linux)
    const frame = await win.webContents.executeJavaScript(
        "document.documentElement.getAttribute('data-desktop-frame') || ''");
    if (frame !== (chrome.frameFlag(process.platform) || '')) {
        throw new Error(`<html data-desktop-frame> is "${frame}" on ${process.platform}`);
    }
    if (process.env.ANNZARRO_AGENT_CONNECTIONS) await smokeAgents();
    if (externalRequests.length) {
        throw new Error(`the UI requested external resources: ${externalRequests.join(', ')}`);
    }
    console.log(`ANNZARRO_DESKTOP_SMOKE ok ${serverUrl} title="${title}" datasets=${datasets.length} external_requests=0`);
    isQuitting = true;
    await stopServer();
    app.exit(0);
}

/**
 * Open a window (on the loading page, then the app's page as soon as the server is ready) and register
 * it. `from` is the window a new one is made from: it sits offset from that one. Returns the entry.
 */
function createWindow({ from = null } = {}) {
    let position = {};
    if (from && !from.isDestroyed()) {
        const [x, y] = from.getPosition();
        const [width, height] = from.getSize();
        const area = electronScreen.getDisplayMatching(from.getBounds()).workArea;
        position = shellLogic.cascadePosition({ x, y }, area, { width, height });
    }
    const win = new BrowserWindow({
        width: 1200,
        height: 800,
        minWidth: 800,
        minHeight: 600, // contract-value-ok: a window height in pixels, not limits.viewResendS
        ...position,
        show: !SMOKE,
        // Linux keeps its native frame: the menu bar shows on Alt and under the page's menu button, not twice
        autoHideMenuBar: process.platform === 'linux',
        // No white flash before the page paints. nativeTheme.themeSource stays "system":
        // the page follows the OS through prefers-color-scheme (static/css/theme.css)
        backgroundColor: nativeTheme.shouldUseDarkColors ? '#14171a' : '#ffffff',
        icon: path.join(__dirname, 'icons', 'icon.png'),
        // No native title bar on macOS and Windows: the page's header is the title bar
        ...chrome.frameOptions(process.platform, nativeTheme.shouldUseDarkColors),
        webPreferences: {
            additionalArguments: chrome.frameArguments(process.platform),
            nodeIntegration: false,
            contextIsolation: true,
            sandbox: true,
            preload: path.join(__dirname, 'preload.js'),
        },
    });
    const entry = registry.add(win);
    nav.attach(entry);
    win.loadFile(path.join(__dirname, 'loading.html'));

    // The window controls follow the page: loading.html and error.html have their own colours,
    // the app's page sets those of its header (static/js/utils/desktop-frame.js)
    win.webContents.on('did-finish-load', () => {
        if (win.webContents.getURL().startsWith('file:')) setOverlay(win, chrome.pageOverlay(nativeTheme.shouldUseDarkColors));
    });
    // Datasets asked for by the OS wait until this window's app page is loaded (dataset-open.js)
    win.webContents.on('did-start-navigation', (event, url, isInPlace, isMainFrame) => {
        if (isMainFrame && !isInPlace && opener) opener.markPageBusy(entry);
    });
    win.webContents.on('did-finish-load', () => {
        const url = win.webContents.getURL();
        if (opener && serverUrl && (url === serverUrl || url.startsWith(serverUrl + '/'))) opener.markPageReady(entry);
    });
    win.on('enter-full-screen', () => win.webContents.send('app:fullscreen', true));
    win.on('leave-full-screen', () => win.webContents.send('app:fullscreen', false));

    // Links to anything but the local server open in the system browser.
    const isLocal = (url) => Boolean(serverUrl) && (url === serverUrl || url.startsWith(serverUrl + '/'));
    win.webContents.setWindowOpenHandler(({ url }) => {
        if (isLocal(url)) return { action: 'allow' };
        if (/^https?:\/\//.test(url)) shell.openExternal(url);
        return { action: 'deny' };
    });
    win.webContents.on('will-navigate', (event, url) => {
        if (isLocal(url) || url.startsWith('file:')) return;
        event.preventDefault();
        if (/^https?:\/\//.test(url)) shell.openExternal(url);
    });

    // F10 opens the application menu, as the menu bar key does (Windows and Linux)
    win.webContents.on('before-input-event', (event, input) => {
        if (!shellLogic.isMenuKey(input, process.platform)) return;
        event.preventDefault();
        if (appMenu) appMenu.popup(win, null);
    });

    win.webContents.on('render-process-gone', (event, details) => {
        if (!isQuitting) showErrorScreen(`The window's renderer stopped (${details.reason}).`, win);
    });

    // Closing a window lets its page save first (window.annzarro.leave, 1 s at most), then destroys it
    let closing = false;
    win.on('close', (event) => {
        if (isQuitting || closing) return;
        event.preventDefault();
        closing = true;
        (async () => {
            // Windows and Linux: closing the last window ends the app, which a browser may still use
            if (shellLogic.needsQuitPrompt({
                platform: process.platform, keepRunning: shellSettings.keepRunning, browserUsed, windowsOpen: registry.size, via: 'close',
            })) {
                if (!await confirmQuit(win)) {
                    closing = false;
                    return;
                }
                confirmedQuit = true;
            }
            await leavePage(win);
            if (!win.isDestroyed()) win.destroy();
        })().catch((err) => {
            log.error(`Closing the window failed: ${err.message}`);
            if (!win.isDestroyed()) win.destroy();
        });
    });

    // never unseen: the hidden window that draws for agents goes with the last window (agents-main.js)
    win.on('closed', () => { if (agents) agents.reconcile(); });
    loadWindow(entry);
    return entry;
}

const shellSettingsFile = () => path.join(app.getPath('userData'), shellLogic.SHELL_SETTINGS_FILE);

function loadShellSettings() {
    try {
        shellSettings = shellLogic.normaliseShellSettings(JSON.parse(fs.readFileSync(shellSettingsFile(), 'utf8')), process.platform);
    } catch (err) {
        shellSettings = shellLogic.normaliseShellSettings(null, process.platform);
    }
}

function saveShellSettings(patch) {
    shellSettings = shellLogic.normaliseShellSettings({ ...shellSettings, ...patch }, process.platform);
    try {
        settingsLogic.writeFileAtomic(fs, shellSettingsFile(), JSON.stringify(shellSettings, null, 2));
    } catch (err) {
        log.warn(`Could not save the shell settings: ${err.message}`);
        return false;
    }
    return true;
}

/** Turn "Keep Running When the Window Is Closed" on or off (Windows and Linux): the setting, the menu's checkbox and the tray follow. */
function setKeepRunning(on) {
    if (process.platform === 'darwin') return;
    saveShellSettings({ keepRunning: Boolean(on) });
    if (appMenu) appMenu.setKeepRunning(shellSettings.keepRunning);
    if (tray) tray.sync();
    if (settingsWin) settingsWin.notify();
    // Off with no window open: nothing is left to see, so the app ends. An open Settings window is something to see: the
    // app ends when it closes (window-all-closed), not under the hand that just turned the setting off.
    if (!shellSettings.keepRunning && !registry.size && !(settingsWin && settingsWin.isOpen) && !(aboutWin && aboutWin.isOpen) && !isQuitting && !SMOKE) app.quit();
}

/** The last app window closed: with the Settings or the About window open, where the platform rule says quit, close it so the app can end. */
function afterLastAppWindowClosed() {
    const settingsOpen = Boolean(settingsWin && settingsWin.isOpen);
    const aboutOpen = Boolean(aboutWin && aboutWin.isOpen);
    if (isQuitting || (!settingsOpen && !aboutOpen)) return;
    const next = aboutLogic.afterLastAppWindow({
        platform: process.platform, keepRunning: shellSettings.keepRunning, smoke: SMOKE, settingsOpen, aboutOpen,
    }, shellLogic.afterAllClosed);
    if (next.closeSettings) settingsWin.close();
    if (next.closeAbout) aboutWin.close();
}

/** About AnnZarro: the About window; while the server is down there is no page, so a native dialog with the version. */
function openAbout() {
    return aboutWin.open();
}

/** The server is down: About says the version in a native dialog (no page to show). */
function showAboutFallback() {
    const text = aboutLogic.fallbackDetail({ version: app.getVersion(), platform: process.platform });
    const printed = shellLogic.printedDialog(process.env, 'about-fallback');   // ANNZARRO_DESKTOP_DIALOG=print: printed, not shown
    if (printed) {
        console.log(`${printed} ${text.message}`);
        return Promise.resolve();
    }
    return dialog.showMessageBox({ type: 'info', noLink: true, title: text.title, message: text.message, detail: text.detail })
        .catch((err) => log.warn(`About dialog failed: ${err.message}`));
}

/** Settings...: the Settings window; while the server is down, an app window (which shows the error page, with Retry). */
function openSettings() {
    if (settingsWin.open()) return;
    focusEntry(registry.target() || openNewWindow());
}

/** What window.appSettings.get() returns (settings-logic.settingsState). */
function settingsState() {
    return settingsLogic.settingsState({
        platform: process.platform,
        shellSettings,
        autoCheck: updater ? updater.getAutoCheck() : true,
        updatesReason: updater ? updater.disabledReason() : null,
        panelSetsOffer: readPanelSetsSettings().panelSetsOffer,
        dataDir: appDataPath,
        dataDirFixed: Boolean(process.env.ANNZARRO_DESKTOP_DATA_DIR),
        appVersion: app.getVersion(),
        logFile: log.transports.file.getFile().path,
    });
}

/** window.appSettings.set(patch): the patch is validated (settings-logic.validateSettingsPatch); all of it applies or none. */
async function applySettingsPatch(patch) {
    if ('autoCheck' in patch && (!updater || updater.disabledReason())) {
        return { ok: false, error: (updater && updater.disabledReason()) || 'Updates are not ready yet' };
    }
    if ('keepRunning' in patch) setKeepRunning(patch.keepRunning);
    if ('autoCheck' in patch) updater.setAutoCheck(patch.autoCheck);
    if ('panelSetsOffer' in patch) writePanelSetsSettings({ panelSetsOffer: patch.panelSetsOffer ? 'ask' : 'never' });
    return { ok: true };
}

/** Show a folder or file in the system's file manager. ANNZARRO_DESKTOP_BROWSER=print prints the path instead (the packaged test). */
function reveal(target, { select = false } = {}) {
    if (process.env.ANNZARRO_DESKTOP_BROWSER === 'print') {
        console.log(`ANNZARRO_DESKTOP_REVEAL ${target}`);
        return { ok: true };
    }
    if (select) shell.showItemInFolder(target);
    else shell.openPath(target);
    return { ok: true };
}

/** The Settings window's actions: none takes an argument, so the page never names a path. */
const settingsActions = {
    chooseDataFolder: async () => {
        const result = await changeDataFolder(settingsWin && settingsWin.window);
        return result.ok ? { ok: true } : result;
    },
    showDataFolder: async () => reveal(appDataPath),
    showLogFile: async () => reveal(log.transports.file.getFile().path, { select: true }),
    checkForUpdates: async () => {
        if (!updater || updater.disabledReason()) return { ok: false, error: (updater && updater.disabledReason()) || 'Updates are not ready yet' };
        await updater.check({ manual: true });
        return { ok: true };
    },
    // Show all messages again: the first-close notice, the panel-set offer and a skipped update version
    resetMessages: async () => {
        keepRunningNoticeShown = false;
        saveShellSettings({ keepRunningNotice: 'show' });
        writePanelSetsSettings({ panelSetsOffer: 'ask' });
        if (updater) updater.resetSkippedVersion();
        if (settingsWin) settingsWin.notify();
        return { ok: true };
    },
};

/** Stop the server, start it again (on the stored data folder), and load every window, Settings included, from the new address. */
function restartAll() {
    return (async () => {
        await stopServer();
        await ensureServer();
        await Promise.all(registry.all().map((e) => loadUi(e.win)));
        if (settingsWin) await settingsWin.reload();
        if (aboutWin) await aboutWin.reload();
    })().finally(() => { restarting = null; });
}

/** The folder dialog and the confirmation, native or answered from the environment (ANNZARRO_DESKTOP_DIALOG=print). */
async function askDataFolder(parent) {
    const answers = dataFolder.printedAnswers(process.env);
    const owner = parent && !parent.isDestroyed() ? [parent] : [];
    return {
        chooseFolder: async () => {
            if (answers) {
                console.log(shellLogic.printedDialog(process.env, 'data-folder-choose'));
                return answers.folder;
            }
            const result = await dialog.showOpenDialog(...owner, {
                title: 'Choose Data Folder', defaultPath: appDataPath || undefined, properties: ['openDirectory', 'createDirectory'],
            });
            return result.canceled ? null : result.filePaths[0];
        },
        confirmChange: async (folder) => {
            if (answers) {
                console.log(shellLogic.printedDialog(process.env, 'data-folder-confirm'));
                return answers.confirm;
            }
            const text = dataFolder.confirmText(folder);
            const { response } = await dialog.showMessageBox(...owner, {
                type: 'question', noLink: true, message: text.message, detail: text.detail, buttons: text.buttons, defaultId: 0, cancelId: 1,
            });
            return response === 0;
        },
    };
}

/**
 * Choose data folder... (Settings and the error page; neither names a path): dialog, confirmation, the windows save, the folder
 * is stored, the server restarts on it and every window reloads. Resolves data-folder-logic.changeDataFolder's answer.
 */
async function changeDataFolder(parent) {
    while (restarting) await restarting.catch(() => {});
    const ask = await askDataFolder(parent);
    const result = await dataFolder.changeDataFolder({
        fixed: Boolean(process.env[dataFolder.ENV_VAR]),
        current: appDataPath,
        serverRunning: Boolean(serverUrl),
        ...ask,
        check: (dir) => dataFolder.checkFolder(fs, dir),
        flush: () => Promise.all(registry.all().map((e) => leavePage(e.win))),
        getStored: () => shellSettings.dataDir,
        store: (dir) => { if (!saveShellSettings({ dataDir: dir })) throw new Error('the settings file could not be written'); },
        restart: () => {
            restarting = restartAll();
            return restarting;
        },
    });
    // neither folder started the server: every window shows the error page, with Retry and Choose data folder...
    if (!result.ok && !serverUrl) showErrorScreen(`AnnZarro could not start: ${result.error}`);
    return result;
}

/** The stored data folder was gone at launch: say so once (the default is in use). */
async function tellMissingDataFolder() {
    const folder = missingDataFolder;
    missingDataFolder = null;
    const target = registry.target();
    if (!folder || !target || target.win.isDestroyed()) return;
    if (shellLogic.printedDialog(process.env, 'data-folder-missing')) {
        console.log(shellLogic.printedDialog(process.env, 'data-folder-missing'));
        return;
    }
    const text = dataFolder.missingText(folder);
    await dialog.showMessageBox(target.win, { type: 'warning', noLink: true, message: text.message, detail: text.detail });
}

/** A window for the tray's Open Window: the one in use, raised, or a new one. */
function openWindowNow() {
    focusEntry(registry.target() || openNewWindow());
}

/** The first time the last window closes with keep-running on, say where the app went (until "Don't show again"). */
let keepRunningNoticeShown = false;
async function showKeepRunningNotice() {
    if (keepRunningNoticeShown || shellSettings.keepRunningNotice === 'off') return;
    keepRunningNoticeShown = true;
    const n = shellLogic.KEEP_RUNNING_NOTICE;
    const { checkboxChecked } = await dialog.showMessageBox({
        type: 'info', noLink: true, message: n.message, detail: n.detail, buttons: ['OK'], checkboxLabel: n.checkbox,
    });
    if (checkboxChecked) saveShellSettings({ keepRunningNotice: 'off' });
}

/** Ask once whether to end the app while a browser uses it. Resolves to whether to go on. */
async function confirmQuit(parent) {
    const printed = shellLogic.printedDialog(process.env, 'quit-browser-prompt');   // ANNZARRO_DESKTOP_DIALOG=print: answered with Quit
    if (printed) {
        console.log(printed);
        return true;
    }
    const q = shellLogic.QUIT_PROMPT;
    const options = { type: 'question', noLink: true, message: q.message, detail: q.detail, buttons: q.buttons, defaultId: 1, cancelId: 1 };
    const { response } = parent && !parent.isDestroyed()
        ? await dialog.showMessageBox(parent, options)
        : await dialog.showMessageBox(options);
    return response === 0;
}

/** The address a window shows: its page flushes the address and answers (window.annzarro.viewUrl), else the window's own. */
async function viewHref(win) {
    if (!win || win.isDestroyed()) return null;
    const ask = win.webContents.executeJavaScript(`(async () => {
        try {
            if (window.annzarro && typeof window.annzarro.viewUrl === 'function') return await window.annzarro.viewUrl();
        } catch (err) { /* the address below is the next best */ }
        return location.href;
    })()`, true).catch(() => null);
    return Promise.race([ask, new Promise((resolve) => setTimeout(() => resolve(null), 3000))]);
}

/**
 * File > Open in Browser: a browser gets the view the target window shows (the bare address with no window). The server
 * wants the token, which a browser cannot send, so main asks it for a one-time ticket and sends the browser to
 * /desktop/enter, which trades the ticket for a cookie and redirects to the view. The ticket is in the address for one use
 * and 60 s; it is never logged here.
 *
 * ANNZARRO_DESKTOP_BROWSER=print prints "ANNZARRO_DESKTOP_BROWSER <url>" instead of opening the browser (the packaged test).
 */
async function openInBrowser() {
    if (!serverUrl) {
        dialog.showMessageBox({ type: 'info', message: 'AnnZarro is not running yet.' }).catch(() => {});
        return;
    }
    try {
        const response = await serverFetch(`${serverUrl}${shellLogic.TICKET_PATH}`, { method: 'POST', signal: AbortSignal.timeout(5000) });
        if (!response.ok) throw new Error(`AnnZarro answered ${response.status}`);
        const { ticket } = await response.json();
        if (typeof ticket !== 'string' || !ticket) throw new Error('AnnZarro gave no ticket');
        const target = registry.target();
        const url = shellLogic.enterUrl({ serverUrl, ticket, href: await viewHref(target && target.win) });
        browserUsed = true;
        log.info('Opening the view in the browser');
        if (process.env.ANNZARRO_DESKTOP_BROWSER === 'print') console.log(`ANNZARRO_DESKTOP_BROWSER ${url}`);
        else await shell.openExternal(url);
    } catch (err) {
        log.error(`Open in Browser failed: ${err.message}`);
        dialog.showMessageBox({
            type: 'warning', noLink: true, message: 'Could not open the view in your browser', detail: err.message,
        }).catch(() => {});
    }
}

/** A new window on Welcome, beside the target. */
function openNewWindow() {
    const target = registry.target();
    return createWindow({ from: target ? target.win : null });
}

function setOverlay(win, colors) {
    if (process.platform !== 'win32' || !win || win.isDestroyed()) return;
    try {
        win.setTitleBarOverlay({ ...colors, height: chrome.WIN_OVERLAY_HEIGHT_PX });
    } catch (err) {
        log.warn(`Could not set the title bar colours: ${err.message}`);
    }
}

/**
 * Register an IPC handler that serves the app's own windows only: `fn(entry, event, ...args)` gets the
 * window the call came from, found through the registry from the sender, and a call from anything the
 * registry does not know is refused with `refused`.
 */
function handleFromWindow(channel, refused, fn) {
    ipcMain.handle(channel, (event, ...args) => {
        const entry = registry.fromSender(event);
        if (!entry || entry.win.isDestroyed()) return refused;
        return fn(entry, event, ...args);
    });
}

function setupIpcHandlers() {
    // The page's notices say whether Back has somewhere to go (the length is its history.length, so a pushState in flight is awaited)
    handleFromWindow('app:navState', { canBack: false, canForward: false }, (entry, event, length) => nav.settle(entry, length));
    handleFromWindow('app:navigate', false, (entry, event, dir) => nav.go(entry, dir === 1 ? 1 : -1));
    handleFromWindow('app:isFullScreen', false, (entry) => entry.win.isFullScreen());
    handleFromWindow('app:setTitleBarOverlay', false, (entry, event, colors) => {
        const clean = chrome.sanitizeOverlay(colors);
        if (clean) setOverlay(entry.win, clean);
        return Boolean(clean);
    });
    // The page's menu button (Windows and Linux) pops the application menu up under itself
    handleFromWindow('app:showMenu', false, (entry, event, rect) => appMenu.popup(entry.win, rect));
    handleFromWindow('app:getVersion', null, () => app.getVersion());
    // Choose data folder... on the error page: the same native dialog and flow as Settings; no argument is read
    handleFromWindow('app:chooseDataFolder', { error: 'Unknown window' }, async (entry) => {
        const result = await changeDataFolder(entry.win);
        if (result.ok) return result.cancelled ? { cancelled: true } : { success: true };
        return { error: result.error };
    });
    // Retry on the error page, from any window: the server restarts once for all of them and every
    // window loads the page again. A window that asks after another one has already done it just loads.
    handleFromWindow('app:restartServer', { error: 'Unknown window' }, async (entry) => {
        try {
            if (!restarting) {
                if (serverUrl) {
                    await loadUi(entry.win);
                    return { success: true };
                }
                restarting = restartAll();
            }
            await restarting;
            return { success: true };
        } catch (err) {
            log.error(`Failed to restart server: ${err.message}`);
            return { error: err.message };
        }
    });
    // The File menu's dialogs, the browser's "open a file or folder" button and a drop all end
    // here. {which: 'h5ad' | 'zarr'} shows a dialog (none: the platform's best: one for a file or
    // a folder on macOS); {path} opens a local path. Both validate in the main process and then
    // run window.annzarro.openDataset(path) in the page of the window that asked, replacing its dataset.
    // Resolves to {path, kind, result} (result:
    // the page's answer) or {path, kind, error}; null when the dialog was cancelled.
    handleFromWindow('app:openDataset', null, async (entry, event, request) => {
        const req = request && typeof request === 'object' ? request : {};
        if (typeof req.path === 'string' && req.path) return opener.open(req.path, { allowFolder: Boolean(req.allowFolder), win: entry.win });
        return opener.openDialog(req.which === 'h5ad' || req.which === 'zarr' ? req.which : undefined, entry.win);
    });
    // Files dropped on a window (preload.js resolves their paths)
    handleFromWindow('app:dropPaths', null, async (entry, event, paths) => {
        if (!Array.isArray(paths)) return null;
        return opener.openDropped(paths, entry.win);
    });
    // A starting page asks whether to reopen the dataset opened last (the app's one window) or stay on Welcome
    handleFromWindow('app:opensLast', false, (entry) => shellLogic.opensLast({ windows: registry.routing(), id: entry.id }));
    // The page reports the dataset it has open, wherever it was opened from
    handleFromWindow('app:datasetOpened', false, (entry, event, p) => opener.datasetOpened(p, entry.win));
    // The page: an allowed agent that is not paused exists, so a hidden window may draw (static/js/agents/desktop-page.js)
    handleFromWindow('app:agentLane', false, (entry, event, wanted) => {
        agents.setWanted(wanted);
        return true;
    });
    // Kept until the page's folder button moves to app:openDataset
    handleFromWindow('app:selectDirectory', null, async (entry) => {
        const result = await dialog.showOpenDialog(entry.win, { properties: ['openDirectory'] });
        return result.canceled ? null : result.filePaths[0];
    });
    handleFromWindow('app:getInfo', null, () => ({
        version: app.getVersion(),
        isPackaged: app.isPackaged,
        serverUrl,
        appDataPath,
        dataDirFixed: Boolean(process.env[dataFolder.ENV_VAR]),
        serverCommand: serverCommand().command,
        // the program the app ships, for the command of the Agents panel's Connect text; none for a source checkout's `python -m`
        cliPath: serverCommand().args.length ? null : serverCommand().command,
        logFile: log.transports.file.getFile().path,
    }));
    handleFromWindow('app:getSystemInfo', null, () => ({
        platform: process.platform,
        arch: process.arch,
        osVersion: os.release(),
        cpus: os.cpus().length,
        totalMemory: Math.round(os.totalmem() / (1024 ** 3)),
        freeMemory: Math.round(os.freemem() / (1024 ** 3)),
    }));
}

// Native dialogs that wait for an answer (every dialog of the app goes through this object, also those of
// updates.js and dataset-open.js, which are handed it); a reopen leaves the focus where the dialog is
const openDialogs = [];
for (const name of ['showMessageBox', 'showOpenDialog']) {
    const original = dialog[name].bind(dialog);
    dialog[name] = (...args) => {
        const pending = original(...args); // a call that throws leaves nothing counted
        const token = { parent: args[0] && typeof args[0].isDestroyed === 'function' ? args[0] : null };
        openDialogs.push(token);
        return Promise.resolve(pending).finally(() => { openDialogs.splice(openDialogs.indexOf(token), 1); });
    };
}

/**
 * An explicit reopen (macOS `activate`, a second launch elsewhere): bring the app forward, with the last used
 * window raised above other apps' windows, or open one when none is. shell-logic.reopenAction decides; this does it.
 */
function reopenApp() {
    const auxWindows = { settings: settingsWin, about: aboutWin };
    const focusedAux = Object.keys(auxWindows).find((k) => auxWindows[k] && auxWindows[k].isOpen && auxWindows[k].window.isFocused());
    const entries = registry.ordered();
    const sheet = openDialogs.find((d) => d.parent && !d.parent.isDestroyed());
    const sheetEntry = sheet ? entries.find((e) => e.win === sheet.parent) : null;
    const decision = shellLogic.reopenAction({
        windows: entries.map((e) => ({
            id: e.id, minimised: e.win.isMinimized(), visible: e.win.isVisible(), focused: e.win.isFocused(),
        })),
        auxFocused: focusedAux || null,
        dialogOpen: openDialogs.length > 0,
        dialogParentId: sheetEntry ? sheetEntry.id : null,
    });
    if (decision.action === 'new') {
        createWindow();
    } else if (decision.action === 'raise' || decision.action === 'aux') {
        const win = decision.action === 'aux' ? auxWindows[decision.which].window : (registry.get(decision.id) || {}).win;
        if (!win || win.isDestroyed()) return;
        if (win.isMinimized()) win.restore();
        win.show();
        win.focus();
    }
    const focus = shellLogic.reopenFocus({ platform: process.platform, decision });
    const parent = focus.windowId === null ? null : registry.get(focus.windowId);
    if (parent && !parent.win.isDestroyed()) parent.win.focus();
    if (focus.appFocus === 'steal') app.focus({ steal: true });
    else if (focus.appFocus === 'plain') app.focus();
}

/** Show a window: restore, raise, focus. */
function focusEntry(entry) {
    if (!entry || entry.win.isDestroyed()) return;
    if (entry.win.isMinimized()) entry.win.restore();
    entry.win.show();
    entry.win.focus();
}

// One instance per profile: a second launch hands its paths to the running app, which routes each to a
// window (shell-logic.routeOpen) and otherwise just shows a window.
if (!app.requestSingleInstanceLock()) {
    log.info('AnnZarro is already running; handing this launch to its window');
    app.quit();
} else {
    app.on('second-instance', (event, argv) => {
        log.info('Second launch');
        const paths = logic.argvPaths(argv, process.defaultApp);
        if (paths.length && opener) {
            opener.openFromOs(paths);
            return;
        }
        reopenApp();
    });

    app.whenReady().then(() => {
        log.info(`AnnZarro ${app.getVersion()} starting (packaged: ${app.isPackaged})`);
        if (SMOKE) {
            // Everything the UI needs is bundled; prove it by cutting it off.
            session.defaultSession.webRequest.onBeforeRequest((details, callback) => {
                const local = /^(https?|wss?):\/\/127\.0\.0\.1(:\d+)?\//.test(details.url)
                    || /^(file|data|blob|devtools|chrome):/.test(details.url);
                if (!local) externalRequests.push(details.url);
                callback({ cancel: !local });
            });
        }
        // The server answers only requests that carry this run's token: add it to every request of a window to the app's own
        // server, and to no other (shell-logic.headersWithToken decides by origin)
        // Electron keeps one listener per session: this one also asks the agent wiring for the owner header (agents-main.js)
        session.defaultSession.webRequest.onBeforeSendHeaders((details, callback) => {
            const win = settingsWin && settingsWin.window;
            const fromSettings = Boolean(win) && !win.isDestroyed() && details.webContentsId === win.webContents.id;
            const headers = shellLogic.headersWithToken(details.url, serverUrl, serverToken, details.requestHeaders, settingsToken, fromSettings);
            callback({ requestHeaders: agents ? agents.requestHeaders(details, headers) : headers });
        });
        loadShellSettings();
        setupIpcHandlers();
        setupAgents();
        settingsWin = createSettingsWindow({
            BrowserWindow, ipcMain, shell, nativeTheme, log,
            preload: path.join(__dirname, 'settings-preload.js'),
            icon: path.join(__dirname, 'icons', 'icon.png'),
            getServerUrl: () => serverUrl,
            getState: settingsState,
            apply: applySettingsPatch,
            actions: settingsActions,
            show: !SMOKE,
        });
        aboutWin = createAboutWindow({
            BrowserWindow, shell, nativeTheme, log,
            icon: path.join(__dirname, 'icons', 'icon.png'),
            getServerUrl: () => serverUrl,
            fallback: showAboutFallback,
            show: !SMOKE,
        });
        opener = createDatasetOpener({
            app, dialog, log,
            registry,
            newWindow: openNewWindow,
            userDataDir: app.getPath('userData'),
            onRecentsChanged: () => { if (appMenu) appMenu.build(); },
        });
        appMenu = createAppMenu({
            Menu, shell, app, log, registry, opener, nav,
            newWindow: openNewWindow,
            openInBrowser,
            setKeepRunning,
            openSettings,
            openAbout,
            keepRunning: shellSettings.keepRunning,
            // the updater adds its items to whichever menu is current
            onBuilt: () => { if (updater) updater.installMenu(); },
        });
        opener.start();
        appMenu.start();
        tray = createTray({
            Tray, Menu, nativeImage, log,
            iconDir: path.join(__dirname, 'icons'),
            getKeepRunning: () => shellSettings.keepRunning,
            actions: {
                openWindow: openWindowNow,
                openInBrowser,
                openSettings,
                setKeepRunning,
                quit: () => app.quit(),
            },
        });
        tray.sync();
        // Datasets the launch was asked to open make the first window (or share one): see routeOpen
        opener.openFromOs(pendingOsPaths.splice(0));
        opener.openFromOs(logic.argvPaths(process.argv, process.defaultApp));
        if (!registry.size) createWindow();
        updater = createUpdater({
            app, dialog, shell, Menu, MenuItem, net: electronNet, log, prepareToQuit,
            getWindow: () => { const t = registry.target(); return t ? t.win : null; },
            whenWindow: () => registry.whenWindow(),
            testProfile: SMOKE || Boolean(PROFILE_DIR),
            onSettingsChanged: () => { if (settingsWin) settingsWin.notify(); },
        });
        updater.start();
        // macOS: a double click on the icon, or a click on the Dock icon, of the running app
        app.on('activate', () => reopenApp());
    });
}

// macOS: double click, "Open With" and a drop on the Dock icon arrive here, also before the
// app is ready; Windows and Linux pass the path as an argument (above).
const pendingOsPaths = [];
app.on('open-file', (event, p) => {
    event.preventDefault();
    if (opener) opener.openFromOs(p);
    else pendingOsPaths.push(p);
});

// macOS stays in the Dock and the server keeps running, whatever the windows do; Windows and Linux quit unless keep-running is on
app.on('window-all-closed', () => {
    const next = shellLogic.afterAllClosed({ platform: process.platform, keepRunning: shellSettings.keepRunning, smoke: SMOKE });
    if (next === 'quit') {
        app.quit();
        return;
    }
    if (process.platform !== 'darwin' && !isQuitting) showKeepRunningNotice().catch((err) => log.warn(`Keep-running notice failed: ${err.message}`));
});

/**
 * Get ready to exit: let every page autosave (preload.js), stop the server and
 * mark the app as quitting, so the before-quit handler below lets the quit
 * through. The updater calls this before it installs an update.
 */
async function prepareToQuit() {
    isQuitting = true;
    for (const { win } of registry.all()) {
        if (!win.isDestroyed() && win.webContents) win.webContents.send('app:will-quit');
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
    await stopServer();
}

let quitAsking = false;
app.on('before-quit', (event) => {
    if (isQuitting) return;
    event.preventDefault();
    if (quitAsking) return;
    quitAsking = true;
    (async () => {
        const ask = !confirmedQuit && shellLogic.needsQuitPrompt({
            platform: process.platform, keepRunning: shellSettings.keepRunning, browserUsed, windowsOpen: registry.size, via: 'quit',
        });
        if (ask) {
            const target = registry.target();
            if (!await confirmQuit(target && target.win)) return;
        }
        confirmedQuit = true;
        await prepareToQuit();
        app.exit(0);
    })().catch((err) => {
        log.error(`Quit failed: ${err.message}`);
        app.exit(1);
    }).finally(() => { quitAsking = false; });
});
