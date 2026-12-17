import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const require = createRequire(import.meta.url);
const shell = require('../../desktop/electron/shell-logic.js');
const logic = require('../../desktop/electron/settings-logic.js');
const { createSettingsWindow } = require('../../desktop/electron/settings-window.js');
const { createAppMenu } = require('../../desktop/electron/menu.js');

const SERVER = 'http://127.0.0.1:39487';
const PLATFORMS = ['darwin', 'win32', 'linux'];
const flat = (items) => items.flatMap((i) => (i.submenu ? [i, ...flat(i.submenu)] : [i]));
const tmpl = (platform) => shell.menuTemplate({ platform, recents: [] });

// ── shell-settings.json, version 2 ───────────────────────────────────────

test('shell settings version 2: dataDir is an absolute path or null, and the version is always 2', () => {
    const n = (raw, platform = 'linux') => shell.normaliseShellSettings(raw, platform);
    assert.equal(n(null).version, 2);
    assert.equal(n({ version: 99 }).version, 2);
    assert.equal(n({ dataDir: '/home/a/data' }).dataDir, '/home/a/data');
    assert.equal(n({ dataDir: 'C:\\Users\\a\\data' }, 'win32').dataDir, 'C:\\Users\\a\\data');
    assert.equal(n({ dataDir: '\\\\server\\share\\data' }, 'win32').dataDir, '\\\\server\\share\\data');
    for (const bad of ['relative/data', '', 7, null, {}, [], 'a\0b', `/${'x'.repeat(5000)}`]) assert.equal(n({ dataDir: bad }).dataDir, null, String(bad).slice(0, 20));
    // an unknown field is dropped
    assert.equal('extra' in n({ extra: 1 }), false);
});

test('a version 1 file reads unchanged: the same values, the new field empty', () => {
    const v1 = { keepRunning: true, keepRunningNotice: 'off' };
    assert.deepEqual(shell.normaliseShellSettings(v1, 'win32'), { version: 2, keepRunning: true, keepRunningNotice: 'off', dataDir: null });
    assert.deepEqual(shell.normaliseShellSettings({ ...v1, version: 1 }, 'linux'), { version: 2, keepRunning: true, keepRunningNotice: 'off', dataDir: null });
    // a version 2 file survives a round trip
    const v2 = shell.normaliseShellSettings({ keepRunning: true, keepRunningNotice: 'off', dataDir: '/d' }, 'linux');
    assert.deepEqual(shell.normaliseShellSettings(JSON.parse(JSON.stringify(v2)), 'linux'), v2);
    // keep-running still does not exist on macOS
    assert.equal(shell.normaliseShellSettings(v1, 'darwin').keepRunning, false);
});

test('writeFileAtomic: the file is replaced whole, no temporary file stays, a failed write leaves the old file', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'annzarro-atomic-'));
    try {
        const file = path.join(dir, 'sub', 'shell-settings.json');
        logic.writeFileAtomic(fs, file, '{"a":1}');
        assert.equal(fs.readFileSync(file, 'utf8'), '{"a":1}');
        logic.writeFileAtomic(fs, file, '{"a":2}');
        assert.equal(fs.readFileSync(file, 'utf8'), '{"a":2}');
        assert.deepEqual(fs.readdirSync(path.dirname(file)), ['shell-settings.json']);
        // the rename fails: the old content is kept and the temporary file is gone
        const broken = { ...fs, renameSync() { throw new Error('disk'); } };
        assert.throws(() => logic.writeFileAtomic(broken, file, '{"a":3}'), /disk/);
        assert.equal(fs.readFileSync(file, 'utf8'), '{"a":2}');
        assert.deepEqual(fs.readdirSync(path.dirname(file)), ['shell-settings.json']);
    } finally {
        fs.rmSync(dir, { recursive: true, force: true });
    }
});

// ── validateSettingsPatch ────────────────────────────────────────────────

test('a patch holds keepRunning, autoCheck and panelSetsOffer as booleans, and nothing else', () => {
    assert.deepEqual(logic.validateSettingsPatch({ keepRunning: true }), { ok: true, patch: { keepRunning: true } });
    assert.deepEqual(logic.validateSettingsPatch({ keepRunning: false, autoCheck: true, panelSetsOffer: false }),
        { ok: true, patch: { keepRunning: false, autoCheck: true, panelSetsOffer: false } });
    assert.deepEqual(logic.PATCH_KEYS, ['keepRunning', 'autoCheck', 'panelSetsOffer']);
});

test('a patch with one unknown name or one wrong type is refused whole', () => {
    const bad = [
        { keepRunning: true, dataDir: '/x' },
        { dataDir: '/x' },
        { keepRunningNotice: 'off' },
        { autoCheck: true, __proto__x: 1 },
        { keepRunning: 'yes' },
        { keepRunning: 1 },
        { keepRunning: null },
        { autoCheck: true, keepRunning: undefined },
        { panelSetsOffer: 'never' },
        { keepRunning: true, autoCheck: 'false' },
        {},
        null,
        undefined,
        'keepRunning',
        7,
        [],
        [true],
        Object.create({ keepRunning: true }),
    ];
    for (const patch of bad) {
        const r = logic.validateSettingsPatch(patch);
        assert.equal(r.ok, false, JSON.stringify(patch));
        assert.equal(typeof r.error, 'string');
        assert.equal('patch' in r, false);
    }
});

test('an inherited or prototype name is not a setting', () => {
    const r = logic.validateSettingsPatch(JSON.parse('{"__proto__": {"keepRunning": true}}'));
    assert.equal(r.ok, false);
});

// ── afterLastAppWindow ───────────────────────────────────────────────────

test('after the last app window: platform, keep-running and an open Settings window', () => {
    const after = (platform, keepRunning, settingsOpen, smoke = false) => logic.afterLastAppWindow({ platform, keepRunning, smoke, settingsOpen });
    for (const keepRunning of [false, true]) {
        for (const settingsOpen of [false, true]) {
            // macOS stays whatever the setting, and the Settings window with it
            assert.deepEqual(after('darwin', keepRunning, settingsOpen), { action: 'stay', closeSettings: false }, `darwin ${keepRunning} ${settingsOpen}`);
        }
    }
    for (const platform of ['win32', 'linux']) {
        assert.deepEqual(after(platform, true, true), { action: 'stay', closeSettings: false }, `${platform} keep-running with Settings: it stays open`);
        assert.deepEqual(after(platform, true, false), { action: 'stay', closeSettings: false });
        assert.deepEqual(after(platform, false, true), { action: 'quit', closeSettings: true }, `${platform}: Settings closes so the app can end`);
        assert.deepEqual(after(platform, false, false), { action: 'quit', closeSettings: false });
    }
    // a smoke run quits anywhere
    assert.deepEqual(after('darwin', true, true, true), { action: 'quit', closeSettings: true });
    // it agrees with the lifecycle rule for every combination
    for (const platform of PLATFORMS) for (const keepRunning of [false, true]) for (const smoke of [false, true]) {
        assert.equal(after(platform, keepRunning, false, smoke).action, shell.afterAllClosed({ platform, keepRunning, smoke }));
    }
});

// ── Menus ────────────────────────────────────────────────────────────────

test('Settings... has Cmd+, on macOS in the AnnZarro menu, Ctrl+, on Windows and Linux in File, and is always enabled', () => {
    const mac = tmpl('darwin');
    const appMenu = mac.find((i) => i.label === 'AnnZarro').submenu;
    const item = appMenu.find((i) => i.id === 'settings');
    assert.deepEqual([item.label, item.accelerator, item.action], ['Settings...', 'CmdOrCtrl+,', 'open-settings']);
    assert.equal(mac.find((i) => i.label === 'File').submenu.some((i) => i.id === 'settings'), false);
    for (const platform of ['win32', 'linux']) {
        const file = tmpl(platform).find((i) => i.label === 'File').submenu;
        const s = file.find((i) => i.id === 'settings');
        assert.deepEqual([s.label, s.accelerator, s.action], ['Settings...', 'CmdOrCtrl+,', 'open-settings'], platform);
        assert.equal(tmpl(platform).some((i) => i.label === 'AnnZarro'), false);
        // above the keep-running checkbox, which stays one with the pane's
        const ids = file.map((i) => i.id);
        assert.ok(ids.indexOf('settings') < ids.indexOf('keep-running'));
        assert.deepEqual(ids.slice(-2), ['keep-running', 'quit']);
    }
    for (const platform of PLATFORMS) {
        assert.equal(shell.enabledById(tmpl(platform)).settings, true, platform);
        assert.equal(shell.enabledById(shell.menuTemplate({ platform, hasWindow: false })).settings, true);
        // exactly one, and no other item takes the key
        const all = flat(tmpl(platform));
        assert.equal(all.filter((i) => i.id === 'settings').length, 1);
        assert.equal(all.filter((i) => i.accelerator === 'CmdOrCtrl+,').length, 1);
        const accelerators = all.map((i) => i.accelerator).filter(Boolean);
        assert.equal(new Set(accelerators).size, accelerators.length, platform);
    }
});

test('the tray and the Dock have Settings...', () => {
    const tray = shell.trayTemplate({ keepRunning: true });
    const t = tray.find((i) => i.id === 'tray-settings');
    assert.deepEqual([t.label, t.action], ['Settings...', 'open-settings']);
    assert.ok(tray.indexOf(t) < tray.findIndex((i) => i.id === 'tray-keep-running'));
    assert.equal(shell.trayTemplate({ keepRunning: false }).some((i) => i.id === 'tray-settings'), true);
    const dock = shell.dockTemplate().find((i) => i.id === 'dock-settings');
    assert.deepEqual([dock.label, dock.action], ['Settings...', 'open-settings']);
});

test('menu.js: Settings... calls the opener, with no window needed', async () => {
    const items = [];
    const Menu = {
        current: null,
        setApplicationMenu(m) { this.current = m; },
        getApplicationMenu() { return this.current; },
        buildFromTemplate(template) {
            const walk = (list) => list.map((t) => {
                const item = { ...t };
                items.push(item);
                if (t.submenu) item.submenu = { items: walk(t.submenu) };
                return item;
            });
            return { items: walk(template), getMenuItemById: (id) => items.findLast((i) => i.id === id) || null };
        },
    };
    const calls = [];
    const registry = { size: 0, target: () => null };
    const log = { info() {}, warn() {}, error(m) { calls.push(['error', m]); } };
    for (const platform of PLATFORMS) {
        calls.length = 0;
        const menu = createAppMenu({
            Menu, shell: {}, app: { getVersion: () => '0.9.7', isPackaged: true, dock: null }, log, registry, opener: { recents: [] },
            newWindow() {}, openInBrowser() {}, setKeepRunning() {}, openSettings: () => calls.push('openSettings'), platform,
        });
        menu.start();
        Menu.getApplicationMenu().getMenuItemById('settings').click();
        await new Promise((r) => setImmediate(r));
        assert.deepEqual(calls, ['openSettings'], platform);
    }
});

// ── settingsState ────────────────────────────────────────────────────────

test('get() values: booleans, the folder, the platform, and what is fixed', () => {
    const base = {
        platform: 'linux', shellSettings: { keepRunning: true }, autoCheck: true, updatesReason: null, panelSetsOffer: 'ask',
        dataDir: '/d', dataDirFixed: false, appVersion: '0.9.7', logFile: '/l/main.log',
    };
    assert.deepEqual(logic.settingsState(base), {
        platform: 'linux', appVersion: '0.9.7', keepRunning: true, autoCheck: true, panelSetsOffer: true, dataDir: '/d',
        logFile: '/l/main.log', updatesReason: null, readOnly: { dataDir: false, updates: false },
    });
    assert.equal(logic.settingsState({ ...base, dataDirNote: 'not yet' }).readOnly.dataDir, 'not yet');
    const off = logic.settingsState({ ...base, updatesReason: 'Updates are turned off', panelSetsOffer: 'never', dataDirFixed: true });
    assert.equal(off.autoCheck, false);
    assert.equal(off.panelSetsOffer, false);
    assert.deepEqual(off.readOnly, { dataDir: 'The data folder is set by ANNZARRO_DESKTOP_DATA_DIR.', updates: 'Updates are turned off' });
    assert.equal(off.updatesReason, 'Updates are turned off');
    // macOS has no keep-running
    assert.equal(logic.settingsState({ ...base, platform: 'darwin' }).keepRunning, false);
    assert.equal(logic.settingsState({ ...base, shellSettings: null }).keepRunning, false);
});

// ── The address ──────────────────────────────────────────────────────────

test('only the Settings page of this server is the Settings address; a fragment does not matter', () => {
    assert.equal(logic.settingsUrl(SERVER), `${SERVER}/desktop/settings`);
    assert.equal(logic.settingsUrl(null), null);
    for (const ok of [`${SERVER}/desktop/settings`, `${SERVER}/desktop/settings#plots`, `${SERVER}/desktop/settings#`]) assert.ok(logic.isSettingsUrl(ok, SERVER), ok);
    for (const bad of [`${SERVER}/`, `${SERVER}/desktop/settings/`, `${SERVER}/desktop/settings?x=1`, `${SERVER}/desktop/settingsx`, `${SERVER}/admin`,
        'http://127.0.0.1:39488/desktop/settings', 'http://localhost:39487/desktop/settings', 'https://127.0.0.1:39487/desktop/settings',
        `http://u:p@127.0.0.1:39487/desktop/settings`, 'file:///x/error.html', 'about:blank', '', null, undefined, 'not a url']) {
        assert.equal(logic.isSettingsUrl(bad, SERVER), false, String(bad));
    }
    assert.equal(logic.isSettingsUrl(`${SERVER}/desktop/settings`, null), false);
});

// ── The window and its handlers ──────────────────────────────────────────

function windowHarness({ serverUrl = SERVER, actions = {} } = {}) {
    const state = { serverUrl };
    const handlers = new Map();
    const ipcMain = { handle: (channel, fn) => handlers.set(channel, fn) };
    const opened = [];
    const external = [];
    let closedCalls = 0;
    class BrowserWindow extends EventEmitter {
        constructor(options) {
            super();
            this.options = options;
            this.destroyed = false;
            this.minimized = false;
            this.calls = [];
            this.url = '';
            this.sent = [];
            const wc = new EventEmitter();
            wc.getURL = () => this.url;
            wc.setWindowOpenHandler = (fn) => { wc.openHandler = fn; };
            wc.send = (channel, payload) => this.sent.push([channel, payload]);
            this.webContents = wc;
            opened.push(this);
        }
        loadURL(url) { this.url = url; this.calls.push(['loadURL', url]); return Promise.resolve(); }
        isDestroyed() { return this.destroyed; }
        isMinimized() { return this.minimized; }
        restore() { this.minimized = false; this.calls.push(['restore']); }
        show() { this.calls.push(['show']); }
        focus() { this.calls.push(['focus']); }
        destroy() { this.destroyed = true; this.emit('closed'); }
    }
    const applied = [];
    const win = createSettingsWindow({
        BrowserWindow, ipcMain, nativeTheme: { shouldUseDarkColors: false },
        shell: { openExternal: (u) => external.push(u) },
        log: { info() {}, warn() {}, error() {} },
        preload: '/p/settings-preload.js', icon: '/i.png',
        getServerUrl: () => state.serverUrl,
        getState: () => ({ keepRunning: false }),
        apply: async (patch) => { applied.push(patch); return { ok: true }; },
        actions: {
            chooseDataFolder: async () => ({ ok: false, error: 'not yet' }),
            showDataFolder: async () => ({ ok: true }),
            showLogFile: async () => ({ ok: true }),
            checkForUpdates: async () => ({ ok: true }),
            resetMessages: async () => ({ ok: true }),
            ...actions,
        },
        onClosed: () => { closedCalls += 1; },
    });
    const call = (channel, sender, ...args) => handlers.get(channel)({ sender }, ...args);
    return { win, handlers, opened, external, applied, state, call, closed: () => closedCalls };
}

const ALL_CHANNELS = ['settings:get', 'settings:set', 'settings:chooseDataFolder', 'settings:showDataFolder', 'settings:showLogFile', 'settings:checkForUpdates', 'settings:resetMessages'];

test('the Settings window: 820 by 640, sandboxed, with its own preload, on the page of this server', () => {
    const h = windowHarness();
    assert.equal(h.win.open(), true);
    const w = h.opened[0];
    assert.equal(w.options.width, 820);
    assert.equal(w.options.height, 640);
    assert.equal(w.options.title, 'AnnZarro Settings');
    assert.deepEqual(w.options.webPreferences, { nodeIntegration: false, contextIsolation: true, sandbox: true, preload: '/p/settings-preload.js' });
    assert.equal('frame' in w.options, false, 'a native frame');
    assert.deepEqual(w.calls[0], ['loadURL', `${SERVER}/desktop/settings`]);
    assert.equal(h.win.isOpen, true);
});

test('a second Settings... focuses the open window and makes no other', () => {
    const h = windowHarness();
    h.win.open();
    h.opened[0].minimized = true;
    assert.equal(h.win.open(), true);
    assert.equal(h.opened.length, 1);
    assert.deepEqual(h.opened[0].calls.slice(1), [['restore'], ['show'], ['focus']]);
    // after it closed, the next one opens a new window
    h.opened[0].destroy();
    assert.equal(h.win.isOpen, false);
    assert.equal(h.closed(), 1);
    h.win.open();
    assert.equal(h.opened.length, 2);
});

test('with the server down nothing opens (main then shows the error page in an app window)', () => {
    const h = windowHarness({ serverUrl: null });
    assert.equal(h.win.open(), false);
    assert.equal(h.opened.length, 0);
});

test('every settings:* handler answers the Settings window on its page, and nothing else', async () => {
    const h = windowHarness();
    h.win.open();
    const w = h.opened[0];
    assert.deepEqual([...h.handlers.keys()].sort(), [...ALL_CHANNELS].sort());
    assert.deepEqual(await h.call('settings:get', w.webContents), { keepRunning: false });
    assert.deepEqual(await h.call('settings:set', w.webContents, { keepRunning: true }), { ok: true, settings: { keepRunning: false } });
    for (const a of ['chooseDataFolder', 'showDataFolder', 'showLogFile', 'checkForUpdates', 'resetMessages']) {
        const r = await h.call(`settings:${a}`, w.webContents);
        assert.equal(typeof r.ok, 'boolean', a);
    }
    assert.equal((await h.call('settings:chooseDataFolder', w.webContents)).ok, false);
    // the fragment (the pane) is still the page
    w.url = `${SERVER}/desktop/settings#advanced`;
    assert.ok(await h.call('settings:get', w.webContents));

    // an app window (any other webContents), a destroyed sender and no sender are refused
    const app = new EventEmitter();
    app.getURL = () => SERVER + '/';
    h.applied.length = 0;
    assert.equal(await h.call('settings:get', app), null);
    for (const channel of ALL_CHANNELS.filter((c) => c !== 'settings:get')) {
        assert.deepEqual(await h.call(channel, app, { keepRunning: true }), { ok: false, error: 'Not available here' }, channel);
        assert.equal((await h.call(channel, undefined, { keepRunning: true })).ok, false);
    }
    assert.deepEqual(h.applied, []);
});

test('the Settings window itself is refused when it is not on its page, from a frame, or when closed', async () => {
    const h = windowHarness();
    h.win.open();
    const w = h.opened[0];
    for (const url of [`${SERVER}/`, `${SERVER}/admin`, 'file:///app/error.html', `${SERVER}/desktop/settings?x=1`, 'http://127.0.0.1:1/desktop/settings']) {
        w.url = url;
        assert.equal(await h.call('settings:get', w.webContents), null, url);
        assert.equal((await h.call('settings:set', w.webContents, { keepRunning: true })).ok, false, url);
    }
    w.url = `${SERVER}/desktop/settings`;
    assert.ok(await h.handlers.get('settings:get')({ sender: w.webContents, senderFrame: { parent: null } }));
    assert.equal(await h.handlers.get('settings:get')({ sender: w.webContents, senderFrame: { parent: {} } }), null);
    // the server moved to another port: the old address is no longer the page
    h.state.serverUrl = 'http://127.0.0.1:39500';
    assert.equal(await h.call('settings:get', w.webContents), null);
    h.state.serverUrl = SERVER;
    w.destroy();
    assert.equal(await h.call('settings:get', w.webContents), null);
});

test('set(): a bad patch is refused whole before anything is applied; the actions ignore their arguments', async () => {
    let seen = null;
    const h = windowHarness({ actions: { showLogFile: async (...args) => { seen = args; return { ok: true }; } } });
    h.win.open();
    const sender = h.opened[0].webContents;
    for (const patch of [{ keepRunning: true, dataDir: '/etc' }, { keepRunning: 'true' }, {}, null, 'x']) {
        const r = await h.call('settings:set', sender, patch);
        assert.equal(r.ok, false, JSON.stringify(patch));
    }
    assert.deepEqual(h.applied, []);
    await h.call('settings:set', sender, { autoCheck: false, panelSetsOffer: true });
    assert.deepEqual(h.applied, [{ autoCheck: false, panelSetsOffer: true }]);
    await h.call('settings:showLogFile', sender, '/etc/passwd', { path: '/x' });
    assert.deepEqual(seen, []);
});

test('an apply that fails or an action that throws answers {ok: false, error}', async () => {
    const h = windowHarness({ actions: { checkForUpdates: async () => { throw new Error('offline'); } } });
    h.win.open();
    const sender = h.opened[0].webContents;
    assert.deepEqual(await h.call('settings:checkForUpdates', sender), { ok: false, error: 'offline' });
});

test('navigation is held to its own page: other links open in the system browser', () => {
    const h = windowHarness();
    h.win.open();
    const wc = h.opened[0].webContents;
    const nav = (url) => { let prevented = false; wc.emit('will-navigate', { preventDefault: () => { prevented = true; } }, url); return prevented; };
    assert.equal(nav(`${SERVER}/desktop/settings#plots`), false);
    assert.equal(nav('https://annzarro.readthedocs.io/'), true);
    assert.equal(nav(`${SERVER}/admin`), true);
    assert.equal(nav('file:///etc/passwd'), true);
    assert.deepEqual(h.external, ['https://annzarro.readthedocs.io/']);
    assert.deepEqual(wc.openHandler({ url: 'https://example.org/x' }), { action: 'deny' });
    assert.deepEqual(wc.openHandler({ url: `${SERVER}/desktop/settings` }), { action: 'deny' });
    assert.deepEqual(h.external, ['https://annzarro.readthedocs.io/', 'https://example.org/x']);
    // the page's own title does not rename the window
    let prevented = false;
    h.opened[0].emit('page-title-updated', { preventDefault: () => { prevented = true; } });
    assert.equal(prevented, true);
});

test('reload() loads the page from the new address; notify() tells the page; close() ends it', async () => {
    const h = windowHarness();
    await h.win.reload();    // nothing open: nothing happens
    h.win.notify();
    h.win.open();
    const w = h.opened[0];
    h.win.notify();
    assert.deepEqual(w.sent, [['settings:changed', { keepRunning: false }]]);
    h.state.serverUrl = 'http://127.0.0.1:39500';
    await h.win.reload();
    assert.deepEqual(w.calls.at(-1), ['loadURL', 'http://127.0.0.1:39500/desktop/settings']);
    // while the server is down it is not reloaded, and the page is not told
    h.state.serverUrl = null;
    await h.win.reload();
    assert.equal(w.calls.filter((c) => c[0] === 'loadURL').length, 2);
    h.win.notify();
    assert.equal(w.sent.length, 1);
    h.win.close();
    assert.equal(h.win.isOpen, false);
    assert.equal(h.closed(), 1);
    h.win.close();    // closing twice is nothing
    assert.equal(h.closed(), 1);
});

test('the bridge file exposes exactly the contract: no path argument, three-name set, onChange', async () => {
    const source = fs.readFileSync(new URL('../../desktop/electron/settings-preload.js', import.meta.url), 'utf8');
    const exposed = [];
    const handlers = [];
    const replies = {};
    const fakeRequire = (name) => {
        assert.equal(name, 'electron');
        return {
            contextBridge: { exposeInMainWorld: (key, api) => exposed.push([key, api]) },
            ipcRenderer: {
                invoke: (...a) => { handlers.push(a); return Promise.resolve(replies[a[0]] === undefined ? null : replies[a[0]]); },
                on: (ch, fn) => handlers.push(['on', ch, fn]),
                removeListener: (ch, fn) => handlers.push(['off', ch, fn]),
            },
        };
    };
    new Function('require', source)(fakeRequire);
    assert.equal(exposed.length, 1);
    const [key, api] = exposed[0];
    assert.equal(key, 'appSettings');
    assert.deepEqual(Object.keys(api).sort(), ['checkForUpdates', 'chooseDataFolder', 'get', 'onChange', 'resetMessages', 'set', 'showDataFolder', 'showLogFile']);
    // the five actions send nothing but their channel
    for (const name of ['chooseDataFolder', 'showDataFolder', 'showLogFile', 'checkForUpdates', 'resetMessages']) {
        handlers.length = 0;
        api[name]('/etc/passwd', { x: 1 });
        assert.deepEqual(handlers, [[`settings:${name}`]], name);
    }
    handlers.length = 0;
    api.get();
    api.set({ keepRunning: true });
    assert.deepEqual(handlers, [['settings:get'], ['settings:set', { keepRunning: true }]]);
    handlers.length = 0;
    const seen = [];
    const stop = api.onChange((s) => seen.push(s));
    handlers[0][2]({}, { keepRunning: true });
    assert.deepEqual(seen, [{ keepRunning: true }]);
    stop();
    assert.equal(handlers[1][0], 'off');
    assert.equal(typeof api.onChange('not a function'), 'function');
    // set resolves the new state and rejects a refusal; an action rejects with the reason or resolves its message
    replies['settings:set'] = { ok: true, settings: { keepRunning: true } };
    assert.deepEqual(await api.set({ keepRunning: true }), { keepRunning: true });
    replies['settings:set'] = { ok: false, error: 'Unknown setting: x' };
    await assert.rejects(api.set({ x: 1 }), /Unknown setting: x/);
    replies['settings:chooseDataFolder'] = { ok: false, error: 'not yet' };
    await assert.rejects(api.chooseDataFolder(), /not yet/);
    replies['settings:showLogFile'] = { ok: true };
    assert.equal(await api.showLogFile(), undefined);
    replies['settings:resetMessages'] = { ok: true, message: 'Messages reset' };
    assert.equal(await api.resetMessages(), 'Messages reset');
});

test('the app windows have no settings:* access and the Settings window none of app:*', () => {
    const main = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    const appPreload = fs.readFileSync(new URL('../../desktop/electron/preload.js', import.meta.url), 'utf8');
    const settingsPreload = fs.readFileSync(new URL('../../desktop/electron/settings-preload.js', import.meta.url), 'utf8');
    assert.equal(/settings:/.test(appPreload), false);
    assert.equal(/['"`]app:/.test(settingsPreload), false);
    // main registers no settings:* handler outside settings-window.js, and app:* handlers go through the registry
    assert.equal(/ipcMain\.handle\(\s*['"`]settings:/.test(main), false);
    assert.ok(/handleFromWindow\('app:/.test(main));
    assert.equal(/preload: path\.join\(__dirname, 'settings-preload\.js'\)/.test(main), true, 'only createSettingsWindow gets it');
    assert.equal((main.match(/settings-preload/g) || []).length, 1);
});
