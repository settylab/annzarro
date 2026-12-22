#!/usr/bin/env node
/**
 * The Settings window of a built AnnZarro app, and what it changes.
 *
 *   node test/settings-window.js <app executable> <dataset .zarr to copy>
 *
 * Driven like shell-lifecycle.js (playwright-core's Electron driver; on Linux CI under xvfb-run) with the same test switches:
 * ANNZARRO_DESKTOP_MENU=print (tray and menu print what a driver cannot see), ANNZARRO_DESKTOP_BROWSER=print (Show Log File
 * and Show Data Folder print their path), ANNZARRO_DESKTOP_DIALOG=print with ANNZARRO_DESKTOP_DATA_FOLDER[_CONFIRM] (the folder
 * dialog and its confirmation answered from the environment). Every launch has its own profile (ANNZARRO_DESKTOP_USER_DATA),
 * state folder (ANNZARRO_HOME), home folder (so the default data folder is a scratch one) and scratch data folders; nothing of
 * the real user's is read or written. The token is never exposed outside the app: every request here is made from a window.
 *
 * Launch 1 (profile A, default data folder)
 *   1. Settings... opens one Settings window; a second Settings... does not open another
 *   2. the page loads with the token and has window.appSettings; no app window has it; an app window's settings:* call is
 *      refused by the handler (where the driver can reach the handler), the Settings window's is answered
 *   3. keep-running (Windows, Linux) in step: the pane, the File checkbox, the tray, shell-settings.json, both directions;
 *      macOS: no checkbox and the Dock line
 *   4. a display default changed in the pane is the effective policy an app window reads
 *   5. Show Log File and Show Data Folder print the log file and the data folder
 *   6. Choose Data Folder: a cancel, a "no" at the confirmation, a folder that is gone and one that cannot be read change
 *      nothing (same server process, file unchanged, no reload); a chosen folder is stored (version 2), the server restarts on
 *      it (new process, its datasets are listed) and the app window and the Settings window both load again
 * Launch 2 (profile A again): the stored folder is used. Launch 3: the stored folder is gone, the default is used, the app
 *   says so once and keeps the stored value. Launch 4: ANNZARRO_DESKTOP_DATA_DIR wins over the stored folder, the row is
 *   read-only with its sentence, choosing is refused and no dialog line is printed.
 * Launch 5 (profile B, no variable): the server is killed: Settings closes, the app window shows the error page with the
 *   data folder and Choose data folder...; Settings... opens nothing; Retry starts the server and Settings... works again; kill
 *   again; Choose data folder... on the error page starts the server on the chosen folder and the window loads.
 * Launches 6 and 7 (profile C): closing the last app window with Settings open ends the process and frees the port on
 *   Windows and Linux, and keeps both on macOS; with keep-running on it stays, turning it off with no app window open does
 *   not quit, closing Settings then does.
 */
const { _electron: electron } = require('playwright-core');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const STEP_TIMEOUT = 90000;
const MAC = process.platform === 'darwin';
const WIN = process.platform === 'win32';
const FIXED_SENTENCE = 'The data folder is set by ANNZARRO_DESKTOP_DATA_DIR.';
const POINT_SIZE = 'ui.defaults.point_size';

const problems = [];
const t0 = Date.now();
const log = (msg) => console.log(`[${((Date.now() - t0) / 1000).toFixed(1)}s] ${msg}`);
const check = (ok, what) => {
    log(`${ok ? 'ok  ' : 'FAIL'} ${what}`);
    if (!ok) problems.push(what);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function until(what, fn, ms = STEP_TIMEOUT) {
    const end = Date.now() + ms;
    for (;;) {
        let value = null;
        try {
            value = await fn();
        } catch (err) {
            // a page that is navigating answers with a destroyed context; try again
            if (!/context|navigat|closed|detached/i.test(String(err && err.message))) throw err;
        }
        if (value) return value;
        if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
        await sleep(150);
    }
}

/** One request from Node, no redirects, no token: what any other program on the computer could send. */
function request(url) {
    return new Promise((resolve, reject) => {
        const u = new URL(url);
        const req = http.request({ hostname: u.hostname, port: u.port, path: u.pathname, method: 'GET' }, (res) => {
            res.resume();
            res.on('end', () => resolve({ status: res.statusCode }));
        });
        req.setTimeout(10000, () => req.destroy(new Error('timed out')));
        req.on('error', reject);
        req.end();
    });
}

const samePath = (a, b) => {
    const real = (p) => { try { return fs.realpathSync(p); } catch (e) { return path.resolve(p); } };
    return Boolean(a) && Boolean(b) && real(a) === real(b);
};

// ---- one launch ---------------------------------------------------------------------------------------------------------

let scratch = null;
const base = () => scratch.root;

/** Fresh scratch folders for a profile: {profile, annzarroHome, home}. */
function dirsFor(name) {
    const dir = path.join(base(), name);
    const out = { profile: path.join(dir, 'profile'), annzarroHome: path.join(dir, 'state'), home: path.join(dir, 'home') };
    for (const d of Object.values(out)) fs.mkdirSync(d, { recursive: true });
    return out;
}

/**
 * Start the app. `env` adds to (and may remove, with null) the test environment. Resolves
 * {app, page, printed, exited, count(prefix), waitLine(prefix, from)}: `page` is the first app window, loaded.
 */
async function launch(dirs, env = {}) {
    const full = {
        ...process.env,
        HOME: dirs.home, USERPROFILE: dirs.home,
        ANNZARRO_DESKTOP_USER_DATA: dirs.profile, ANNZARRO_HOME: dirs.annzarroHome,
        ANNZARRO_DESKTOP_BROWSER: 'print', ANNZARRO_DESKTOP_MENU: 'print', ANNZARRO_DESKTOP_DIALOG: 'print',
        ...env,
    };
    for (const name of ['ANNZARRO_DESKTOP_DATA_DIR', 'ANNZARRO_DESKTOP_DATA_FOLDER', 'ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM']) {
        if (!(name in env)) delete full[name];
    }
    for (const [name, value] of Object.entries(env)) if (value === null) delete full[name];
    const app = await electron.launch({
        executablePath: path.resolve(scratch.exe),
        // ANNZARRO_TEST_APP_DIR: a source checkout's app folder run by a bare Electron (a local dry run), not a packaged app
        args: [...(process.env.ANNZARRO_TEST_APP_DIR ? [process.env.ANNZARRO_TEST_APP_DIR] : []), ...(process.platform === 'linux' ? ['--no-sandbox'] : [])],
        env: full,
    });
    const printed = [];
    // the child process, taken once: Playwright's app.process() throws once the app has gone (seen on Windows)
    const proc = app.process();
    proc.stdout.on('data', (chunk) => {
        for (const line of String(chunk).split(/\r?\n/)) if (line.startsWith('ANNZARRO_DESKTOP_')) printed.push(line);
    });
    const exited = new Promise((resolve) => proc.once('exit', resolve));
    const page = await app.firstWindow();
    page.setDefaultTimeout(STEP_TIMEOUT);
    await appReady(page);
    return {
        app, proc, page, printed, exited,
        count: (prefix) => printed.filter((l) => l.startsWith(prefix)).length,
        waitLine: (prefix, from = 0) => until(`the line ${prefix}`, () => printed.slice(from).find((l) => l.startsWith(prefix))),
    };
}

async function appReady(page) {
    await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\//);
    await page.waitForFunction(() => window.annzarro && typeof window.annzarro.run === 'function');
}

/** Whether the app's process is still running (the child process taken at launch, never asked of Playwright again). */
const isAlive = (run) => run.proc.exitCode === null && run.proc.signalCode === null;

/** Quit and wait; kills the process by the stored handle when it does not end. An app that is already gone is done. */
async function finish(run) {
    if (isAlive(run)) {
        // the app may already be gone, or Playwright may have dropped its connection: either way there is nothing to ask
        await run.app.evaluate(({ app }) => { setTimeout(() => app.quit(), 0); }).catch(() => {});
        await Promise.race([run.exited, sleep(30000)]);
    }
    if (isAlive(run)) {
        try { run.proc.kill(); } catch (err) { /* it ended meanwhile */ }
    }
}

async function closeWindow(run, page) {
    const handle = await run.app.browserWindow(page);
    await handle.evaluate((w) => w.close());
}

// ---- helpers on a running app ---------------------------------------------------------------------------------------------

const isSettingsPage = (page) => /\/desktop\/settings(#.*)?$/.test(page.url());
const settingsPages = (run) => run.app.windows().filter(isSettingsPage);
const appPages = (run) => run.app.windows().filter((p) => !isSettingsPage(p));

async function menuClick(app, id) {
    return app.evaluate(({ Menu }, itemId) => {
        const item = Menu.getApplicationMenu().getMenuItemById(itemId);
        if (!item) return false;
        item.click();
        return true;
    }, id);
}

const menuChecked = (app, id) => app.evaluate(({ Menu }, itemId) => {
    const item = Menu.getApplicationMenu().getMenuItemById(itemId);
    return item ? item.checked : null;
}, id);

/** Set (or, with null, remove) variables in the running app: the dialog switches are read at the moment of use. */
const setEnv = (app, vars) => app.evaluate((_, v) => {
    for (const [name, value] of Object.entries(v)) {
        if (value === null) delete process.env[name];
        else process.env[name] = value;
    }
}, vars);

/** Settings... from the menu, then the loaded page. */
async function openSettings(run) {
    check(await menuClick(run.app, 'settings'), 'the Settings... menu item exists');
    const page = await until('the Settings window', () => settingsPages(run)[0]);
    page.setDefaultTimeout(STEP_TIMEOUT);
    await page.waitForSelector('#admin-nav a');
    await page.waitForFunction(() => typeof window.appSettings === 'object');
    return page;
}

const bridgeGet = (page) => page.evaluate(() => window.appSettings.get());

/** Run a bridge call and say how it ended: {ok: true} or {ok: false, error}. */
const bridgeCall = (page, name) => page.evaluate(async (n) => {
    try {
        await window.appSettings[n]();
        return { ok: true };
    } catch (err) {
        return { ok: false, error: err.message };
    }
}, name);

/** The server process's id, as the server itself reports it (the same on every platform). */
const serverPid = (page) => page.evaluate(async () => {
    const reply = await fetch('/api/v1/admin/health');
    if (!reply.ok) return null;
    return ((await reply.json()).workers || [])[0].pid;
});

const datasetNames = (page) => page.evaluate(async () => {
    const reply = await fetch('/api/v1/datasets');
    return reply.ok ? (await reply.json()).map((d) => d.name) : null;
});

const shellFile = (dirs) => path.join(dirs.profile, 'shell-settings.json');
const readShell = (dirs) => {
    try { return JSON.parse(fs.readFileSync(shellFile(dirs), 'utf8')); } catch (e) { return null; }
};

const mark = (page) => page.evaluate(() => { window.__t1s = 1; });
const unmarked = (page) => page.evaluate(() => window.__t1s === undefined).catch(() => false);

/** A folder with a copy of the dataset in it, so the server reading it is told from one reading another. */
function folderWith(name) {
    const dir = path.join(base(), name);
    fs.mkdirSync(dir, { recursive: true });
    fs.cpSync(path.resolve(scratch.dataset), path.join(dir, `in-${name}.zarr`), { recursive: true });
    return dir;
}

const trayLines = (run) => run.printed.filter((l) => l.startsWith('ANNZARRO_DESKTOP_TRAY ')).map((l) => JSON.parse(l.slice('ANNZARRO_DESKTOP_TRAY '.length)));
const lastTray = (run) => trayLines(run).at(-1) || null;

// ---- launch 1: the window, the bridge, the settings, the data folder ---------------------------------------------------------

async function windowAndBridge(run, dirs) {
    const { app, page: pageA } = run;
    // 1. One window; a second Settings... raises it
    const settings = await openSettings(run);
    check(settingsPages(run).length === 1, 'Settings... opens one Settings window');
    check(await menuClick(app, 'settings'), 'Settings... a second time');
    await sleep(1000);
    check(settingsPages(run).length === 1, 'a second Settings... opens no second window');
    const handle = await app.browserWindow(settings);
    check(await handle.evaluate((w) => w.isVisible() && !w.isMinimized()), 'the one window is shown, not minimised');
    check(await handle.evaluate((w) => w.getTitle()) === 'AnnZarro Settings', 'the window is titled AnnZarro Settings');

    // 2. The bridge is in the Settings window and nowhere else
    check(new URL(settings.url()).origin === new URL(pageA.url()).origin, 'Settings loads from the app\'s own server');
    check((await settings.locator('#admin-nav a').allInnerTexts()).join() === 'General,Plots,Privacy,Features,Advanced,Diagnostics', 'the page has its six panes');
    check(await settings.evaluate(() => typeof window.appSettings.get === 'function' && typeof window.appSettings.set === 'function'), 'window.appSettings exists in the Settings window');
    check(await pageA.evaluate(() => typeof window.appSettings === 'undefined'), 'an app window has no window.appSettings');
    const state = await bridgeGet(settings);
    check(state && state.platform === process.platform && typeof state.appVersion === 'string', `get() answers (${state && state.platform} ${state && state.appVersion})`);
    check(state.readOnly && state.readOnly.dataDir === false, 'the data folder is not fixed with no variable');
    check(samePath(state.dataDir, path.join(dirs.home, 'annzarro-data')), `the default data folder is in the scratch home (${state.dataDir})`);
    await mark(pageA);
    await refusedFromAppWindow(run, pageA, settings);
    await appWindowCannotWrite(pageA, settings);

    // 3. keep-running
    await keepRunningInStep(run, dirs, settings);

    // 4. A display default reaches the effective policy an app window reads
    await settings.evaluate(() => { window.location.hash = '#plots'; });
    const row = settings.locator(`.policy-row[data-key="${POINT_SIZE}"]`);
    await row.waitFor();
    const box = row.locator('input[type=number]');
    await box.fill('7');
    await box.blur();       // a number is taken when its field is left
    await until('the change stored', async () => (await row.locator('.badge').innerText()) === 'changed');
    const seen = await until('the app window reading it', async () => {
        const values = await pageA.evaluate(async () => (await (await fetch('/api/v1/policy/effective')).json()).values);
        return values[POINT_SIZE] === 7 ? values : null;
    });
    check(seen[POINT_SIZE] === 7, 'a point size set in the pane is the effective policy an app window reads');
    await row.locator('button', { hasText: 'reset' }).click();
    await until('the change removed', async () => (await row.locator('.badge').innerText()) === 'default');

    // 5. Show Log File and Show Data Folder
    const before = run.printed.length;
    check((await bridgeCall(settings, 'showLogFile')).ok, 'Show Log File answers');
    const logLine = await run.waitLine('ANNZARRO_DESKTOP_REVEAL ', before);
    check(logLine.slice('ANNZARRO_DESKTOP_REVEAL '.length) === state.logFile, 'Show Log File prints the log file');
    const mid = run.printed.length;
    check((await bridgeCall(settings, 'showDataFolder')).ok, 'Show Data Folder answers');
    const dataLine = await run.waitLine('ANNZARRO_DESKTOP_REVEAL ', mid);
    check(samePath(dataLine.slice('ANNZARRO_DESKTOP_REVEAL '.length), state.dataDir), 'Show Data Folder prints the data folder');
    return settings;
}

/** A script in an app window holds the run token but not the Settings secret: its PUT is refused, the Settings window's is not. */
async function appWindowCannotWrite(pageA, settings) {
    const put = (page) => page.evaluate(async () => {
        const reply = await fetch('/api/v1/admin/policy', {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}),
        });
        return { status: reply.status, body: await reply.text() };
    });
    const fromApp = await put(pageA);
    check(fromApp.status === 403 && /settings_window_only/.test(fromApp.body), `a PUT of owner settings from an app window is refused (${fromApp.status})`);
    const fromSettings = await put(settings);
    check(fromSettings.status !== 403, `the same PUT from the Settings window passes the gate (${fromSettings.status})`);
}

/** An app window's settings:* call is refused by the handler; the Settings window's is answered. */
async function refusedFromAppWindow(run, pageA, settings) {
    const idOf = async (page) => (await run.app.browserWindow(page)).evaluate((w) => w.webContents.id);
    const call = (id, channel, ...args) => run.app.evaluate(async ({ ipcMain, webContents }, [wcId, name, rest]) => {
        const handlers = ipcMain._invokeHandlers;
        if (!handlers || typeof handlers.get !== 'function' || !handlers.get(name)) return { unreachable: true };
        const wc = webContents.fromId(wcId);
        return { value: (await handlers.get(name)({ sender: wc, senderFrame: wc.mainFrame }, ...rest)) || null };
    }, [id, channel, args]);
    const appId = await idOf(pageA);
    const settingsId = await idOf(settings);
    const answered = await call(settingsId, 'settings:get');
    if (answered.unreachable) {
        log('note the driver cannot reach the IPC handlers here; the sender check is covered by desktop-settings-window.test.mjs');
        return;
    }
    check(answered.value && answered.value.platform === process.platform, 'settings:get from the Settings window is answered');
    const refused = await call(appId, 'settings:get');
    check(refused.value === null, 'settings:get from an app window is refused');
    const set = await call(appId, 'settings:set', { keepRunning: true });
    check(set.value && set.value.ok === false, 'settings:set from an app window is refused');
    for (const action of ['chooseDataFolder', 'showDataFolder', 'showLogFile', 'checkForUpdates', 'resetMessages']) {
        const reply = await call(appId, `settings:${action}`);
        check(reply.value && reply.value.ok === false, `settings:${action} from an app window is refused`);
    }
}

/** The pane, the File checkbox, the tray and the file say the same thing, whichever one is clicked. */
async function keepRunningInStep(run, dirs, settings) {
    if (MAC) {
        await settings.waitForSelector('#general-mac-line');
        check(/stays in the Dock/.test(await settings.locator('#general-mac-line').innerText()), 'macOS: the pane says the app stays in the Dock');
        check(await menuChecked(run.app, 'keep-running') === null && await settings.locator('#general-keep-running').count() === 0, 'macOS: no keep-running checkbox, in the menu or the pane');
        return;
    }
    const box = settings.locator('#general-keep-running');
    await box.waitFor();
    check(!(await box.isChecked()) && await menuChecked(run.app, 'keep-running') === false, 'keep-running starts off in the pane and the File menu');
    check(!lastTray(run) || !lastTray(run).want, 'and the tray is not wanted');
    const stored = () => (readShell(dirs) || {}).keepRunning === true;
    const inStep = async (on, what) => {
        await until(`${what}: the File checkbox`, async () => (await menuChecked(run.app, 'keep-running')) === on);
        await until(`${what}: the pane`, async () => (await box.isChecked()) === on);
        await until(`${what}: the tray`, () => { const t = lastTray(run); return t && t.want === on && t.keepRunning === on; });
        await until(`${what}: the file`, () => stored() === on);
        check(true, `${what}: the pane, the File checkbox, the tray and shell-settings.json all say ${on ? 'on' : 'off'}`);
    };
    await box.check();
    await inStep(true, 'the pane turned it on');
    const tray = lastTray(run);
    log(`the tray icon ${tray.shown ? 'exists' : 'could not be created here (no tray host?)'}`);
    check(await menuClick(run.app, 'keep-running'), 'the File checkbox is clicked');
    await inStep(false, 'the File menu turned it off');
    check(await menuClick(run.app, 'keep-running'), 'the File checkbox is clicked again');
    await inStep(true, 'the File menu turned it on');
    await box.uncheck();
    await inStep(false, 'the pane turned it off');
}

// ---- the data folder ------------------------------------------------------------------------------------------------------

async function dataFolder(run, dirs, settings) {
    const { app, page: pageA } = run;
    const pid0 = await serverPid(pageA);
    const dir0 = (await bridgeGet(settings)).dataDir;
    const fileBefore = fs.existsSync(shellFile(dirs)) ? fs.readFileSync(shellFile(dirs), 'utf8') : null;
    await mark(pageA);
    await mark(settings);
    const unchanged = async (what) => {
        check(await serverPid(pageA) === pid0, `${what}: the server is the same process`);
        const now = fs.existsSync(shellFile(dirs)) ? fs.readFileSync(shellFile(dirs), 'utf8') : null;
        check(JSON.parse(now || '{}').dataDir === JSON.parse(fileBefore || '{}').dataDir, `${what}: the stored folder did not change`);
        check(!(await unmarked(pageA)) && !(await unmarked(settings)), `${what}: no window was reloaded`);
        check(samePath((await bridgeGet(settings)).dataDir, dir0), `${what}: the folder in use is the same`);
    };
    const target = folderWith('folder-b');

    // 4. nothing happens on a cancel, a "no", or a folder that cannot be used
    await setEnv(app, { ANNZARRO_DESKTOP_DATA_FOLDER: null, ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM: null });
    let from = run.printed.length;
    let result = await bridgeCall(settings, 'chooseDataFolder');
    await run.waitLine('ANNZARRO_DESKTOP_DIALOG data-folder-choose', from);
    check(result.ok && !run.printed.slice(from).some((l) => l.includes('data-folder-confirm')), 'a cancelled dialog resolves and asks nothing more');
    await unchanged('after a cancel');

    await setEnv(app, { ANNZARRO_DESKTOP_DATA_FOLDER: target, ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM: 'no' });
    from = run.printed.length;
    result = await bridgeCall(settings, 'chooseDataFolder');
    await run.waitLine('ANNZARRO_DESKTOP_DIALOG data-folder-confirm', from);
    check(result.ok, 'a "no" at the confirmation resolves');
    await unchanged('after a "no"');

    await setEnv(app, { ANNZARRO_DESKTOP_DATA_FOLDER: path.join(base(), 'no-such-folder'), ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM: null });
    result = await bridgeCall(settings, 'chooseDataFolder');
    check(!result.ok && /does not exist/.test(result.error), `a folder that is gone is refused (${result.error})`);
    await unchanged('after a missing folder');

    if (!WIN && process.getuid && process.getuid() !== 0) {
        const locked = path.join(base(), 'locked-folder');
        fs.mkdirSync(locked);
        fs.chmodSync(locked, 0o000);
        try {
            await setEnv(app, { ANNZARRO_DESKTOP_DATA_FOLDER: locked });
            result = await bridgeCall(settings, 'chooseDataFolder');
            check(!result.ok && /cannot read that folder/.test(result.error), `a folder that cannot be read is refused (${result.error})`);
            await unchanged('after an unreadable folder');
        } finally {
            fs.chmodSync(locked, 0o755);
        }
    }

    // 1-3. a chosen folder: stored, server restarted on it, every window loaded again
    await setEnv(app, { ANNZARRO_DESKTOP_DATA_FOLDER: target, ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM: null });
    from = run.printed.length;
    // the Settings page is loaded again while the call is open, which ends the call with a destroyed context
    result = await bridgeCall(settings, 'chooseDataFolder').catch(() => ({ ok: true, reloaded: true }));
    await run.waitLine('ANNZARRO_DESKTOP_DIALOG data-folder-choose', from);
    await run.waitLine('ANNZARRO_DESKTOP_DIALOG data-folder-confirm', from);
    check(result.ok, `choosing a folder ends well${result.error ? ` (${result.error})` : ''}`);
    await until('both windows loaded again', async () => (await unmarked(pageA)) && (await unmarked(settings)) && settingsPages(run).length === 1);
    await appReady(pageA);
    await settings.waitForFunction(() => typeof window.appSettings === 'object');
    await settings.waitForSelector('#admin-nav a');
    const stored = readShell(dirs);
    check(stored && stored.version === 2 && samePath(stored.dataDir, target), 'shell-settings.json is version 2 and holds the chosen folder');
    const pid1 = await serverPid(pageA);
    check(pid1 && pid1 !== pid0, `the server restarted (process ${pid0} -> ${pid1})`);
    const after = await bridgeGet(settings);
    check(samePath(after.dataDir, target) && after.readOnly.dataDir === false, 'get() reports the new folder, not fixed');
    check((await datasetNames(pageA) || []).includes('in-folder-b.zarr'), 'the server reads the chosen folder (its dataset is listed)');
    check((await datasetNames(settings) || []).includes('in-folder-b.zarr'), 'and the Settings window reaches it on the new address');
    return target;
}

// ---- launches 2 to 4: the stored folder at launch --------------------------------------------------------------------------

async function storedFolderAtLaunch(dirs, target) {
    // 6. relaunch: the stored folder is used
    let run = await launch(dirs);
    try {
        const settings = await openSettings(run);
        check(samePath((await bridgeGet(settings)).dataDir, target), 'a relaunch uses the stored folder');
        check((await datasetNames(run.page) || []).includes('in-folder-b.zarr'), 'and the server reads it');
        check(run.count('ANNZARRO_DESKTOP_DIALOG data-folder-missing') === 0, 'with no message');
    } finally {
        await finish(run);
    }
    // 7. the stored folder is gone: the default, said once, the stored value kept
    fs.rmSync(target, { recursive: true, force: true });
    run = await launch(dirs);
    try {
        const settings = await openSettings(run);
        await run.waitLine('ANNZARRO_DESKTOP_DIALOG data-folder-missing');
        check(samePath((await bridgeGet(settings)).dataDir, path.join(dirs.home, 'annzarro-data')), 'a missing stored folder falls back to the default');
        check(run.count('ANNZARRO_DESKTOP_DIALOG data-folder-missing') === 1, 'and says so once');
        check(samePath((readShell(dirs) || {}).dataDir, target), 'the stored folder is kept (a drive may come back)');
    } finally {
        await finish(run);
    }
    // 8. the variable beats the stored folder, and the row is read-only
    const fixed = folderWith('folder-c');
    run = await launch(dirs, { ANNZARRO_DESKTOP_DATA_DIR: fixed, ANNZARRO_DESKTOP_DATA_FOLDER: path.join(base(), 'folder-c') });
    try {
        const settings = await openSettings(run);
        const state = await bridgeGet(settings);
        check(samePath(state.dataDir, fixed), 'ANNZARRO_DESKTOP_DATA_DIR beats the stored folder');
        check(state.readOnly.dataDir === FIXED_SENTENCE, `the row is read-only with its sentence (${state.readOnly.dataDir})`);
        check((await datasetNames(run.page) || []).includes('in-folder-c.zarr'), 'the server reads the variable\'s folder');
        await settings.evaluate(() => { window.location.hash = '#general'; });
        await settings.waitForSelector('#general-choose-folder');
        check(await settings.locator('#general-choose-folder').isDisabled(), 'the Change... button is disabled');
        check(/ANNZARRO_DESKTOP_DATA_DIR/.test(await settings.locator('#general-data-locked').innerText()), 'and the page says why');
        const result = await bridgeCall(settings, 'chooseDataFolder');
        check(!result.ok && result.error === FIXED_SENTENCE, `choosing is refused with the sentence (${result.error})`);
        check(run.count('ANNZARRO_DESKTOP_DIALOG data-folder-choose') === 0, 'no dialog was opened');
        check(run.count('ANNZARRO_DESKTOP_DIALOG data-folder-missing') === 0, 'and no "folder is gone" message (the variable decided)');
    } finally {
        await finish(run);
    }
}

// ---- launch 5: the server is gone ------------------------------------------------------------------------------------------

async function serverGone(dirs) {
    const run = await launch(dirs);
    try {
        const { app, page } = run;
        const defaultDir = path.join(dirs.home, 'annzarro-data');
        const kill = async (what) => {
            const pid = await serverPid(page);
            process.kill(pid);
            await until(`${what}: the error page`, async () => /stopped unexpectedly/.test(await page.locator('#errorMessage').innerText()));
            return pid;
        };

        let settings = await openSettings(run);
        const closed = settings.waitForEvent('close', { timeout: STEP_TIMEOUT });
        const pid0 = await kill('first kill');
        await closed;
        check(settingsPages(run).length === 0, 'killing the server closes the Settings window');
        check(await page.locator('#dataFolderBtn').isVisible(), 'the error page offers Choose data folder...');
        const named = (await page.locator('#dataFolder').innerText()).replace(/^Data folder:\s*/, '');
        check(samePath(named, defaultDir), `and names the data folder (${named})`);
        check(await menuClick(app, 'settings'), 'Settings... is still in the menu');
        await sleep(1500);
        check(settingsPages(run).length === 0, 'with the server down Settings... opens no Settings window');
        check(/stopped unexpectedly/.test(await page.locator('#errorMessage').innerText()), 'it leaves the error page in view');

        // Retry: the server is started again and Settings... works
        await page.locator('#restartBtn').click();
        await appReady(page);
        settings = await openSettings(run);
        const pid1 = await serverPid(page);
        check(pid1 && pid1 !== pid0, `Retry starts the server again (process ${pid0} -> ${pid1}) and Settings opens`);

        // Choose data folder... on the error page
        const chosen = folderWith('folder-d');
        await kill('second kill');
        await until('the Settings window closed', () => settingsPages(run).length === 0);
        await setEnv(app, { ANNZARRO_DESKTOP_DATA_FOLDER: chosen, ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM: null });
        const from = run.printed.length;
        await page.locator('#dataFolderBtn').click();
        await run.waitLine('ANNZARRO_DESKTOP_DIALOG data-folder-choose', from);
        await appReady(page);
        check(samePath((readShell(dirs) || {}).dataDir, chosen), 'the error page stored the chosen folder');
        check((await datasetNames(page) || []).includes('in-folder-d.zarr'), 'the server started on it and the window loaded');
        settings = await openSettings(run);
        check(samePath((await bridgeGet(settings)).dataDir, chosen), 'and Settings opens on it');
    } finally {
        await finish(run);
    }
}

// ---- launches 6 and 7: the last app window ----------------------------------------------------------------------------------

async function lastWindow(dirs) {
    // the port must be free (or, on macOS, still answered) after the process ends
    const closeApp = (run) => closeWindow(run, run.page);
    // the first-close notice is a native dialog: say it was seen, so the keep-running leg is not held by it
    fs.writeFileSync(shellFile(dirs), JSON.stringify({ version: 2, keepRunning: false, keepRunningNotice: 'off' }));
    let run = await launch(dirs);
    try {
        const origin = new URL(run.page.url()).origin;
        const settings = await openSettings(run);
        await closeApp(run);
        if (MAC) {
            await until('the app window gone', () => appPages(run).length === 0);
            await sleep(1500);
            check(isAlive(run) && settingsPages(run).length === 1, 'macOS: closing the last app window leaves the app and the Settings window');
            check((await request(`${origin}/`).catch(() => ({ status: 0 }))).status === 403, 'macOS: and the server still answers');
            await closeWindow(run, settings);
            await sleep(1500);
            check(isAlive(run), 'macOS: closing Settings too still leaves the app (the Dock)');
        } else {
            await Promise.race([run.exited, sleep(30000)]);
            check(!isAlive(run), 'closing the last app window with Settings open ends the process');
            await until('the port freed', async () => request(`${origin}/`).then(() => false, () => true), 30000);
            check(true, 'and the server is gone (its port refuses connections)');
        }
    } finally {
        await finish(run);
    }
    if (MAC) return;

    // keep-running on: the app stays; off with no app window open does not quit; closing Settings then ends it
    run = await launch(dirs);
    try {
        const origin = new URL(run.page.url()).origin;
        const settings = await openSettings(run);
        const box = settings.locator('#general-keep-running');
        await box.waitFor();
        await box.check();
        await until('the setting stored', () => (readShell(dirs) || {}).keepRunning === true);
        await closeApp(run);
        await until('the app window gone', () => appPages(run).length === 0);
        await sleep(1500);
        check(isAlive(run) && settingsPages(run).length === 1, 'keep-running on: closing the last app window leaves the app and Settings');
        await box.uncheck();
        await until('the setting stored', () => (readShell(dirs) || {}).keepRunning === false);
        await sleep(1500);
        check(isAlive(run) && settingsPages(run).length === 1, 'turning keep-running off with no app window open does not quit under the user\'s hand');
        check((await request(`${origin}/`).catch(() => ({ status: 0 }))).status === 403, 'the server still answers');
        await closeWindow(run, settings);
        await Promise.race([run.exited, sleep(30000)]);
        check(!isAlive(run), 'closing the Settings window then ends the app');
    } finally {
        await finish(run);
    }
}

// ---- main ------------------------------------------------------------------------------------------------------------------

async function section(name, fn) {
    log(`-- ${name}`);
    try {
        await fn();
    } catch (err) {
        problems.push(`${name}: ${String(err && err.message || err).split('\n').slice(0, 3).join(' ')}`);
        console.error(err);
    }
}

async function main() {
    setTimeout(() => { console.error('settings window test timed out'); process.exit(1); }, 1500000).unref();
    const [exe, dataset] = process.argv.slice(2);
    if (!exe || !dataset) {
        console.error('usage: settings-window.js <app executable> <dataset .zarr to copy>');
        process.exit(2);
    }
    process.on('unhandledRejection', () => {});
    scratch = { exe, dataset, root: fs.mkdtempSync(path.join(os.tmpdir(), 'annzarro-settings-')) };
    const profileA = dirsFor('profile-a');
    let target = null;
    try {
        await section('launch 1: the window, the bridge, keep-running, display defaults, the data folder', async () => {
            const run = await launch(profileA);
            try {
                const settings = await windowAndBridge(run, profileA);
                target = await dataFolder(run, profileA, settings);
            } finally {
                await finish(run);
            }
        });
        if (target) await section('launches 2 to 4: the stored folder at launch', () => storedFolderAtLaunch(profileA, target));
        await section('launch 5: the server is gone', () => serverGone(dirsFor('profile-b')));
        await section('launches 6 and 7: the last app window', () => lastWindow(dirsFor('profile-c')));
    } finally {
        try { fs.chmodSync(path.join(scratch.root, 'locked-folder'), 0o755); } catch (e) { /* not made */ }
        fs.rmSync(scratch.root, { recursive: true, force: true });
    }

    if (problems.length) {
        console.log(`settings window test FAILED:\n  ${problems.join('\n  ')}`);
        process.exit(1);
    }
    console.log('settings window test passed');
}

main().catch((err) => {
    console.error(String(err).split('\n').slice(0, 3).join('\n'));
    process.exit(1);
});
