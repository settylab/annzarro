import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { EventEmitter } from 'node:events';

const require = createRequire(import.meta.url);
const shell = require('../../desktop/electron/shell-logic.js');
const logic = require('../../desktop/electron/about-logic.js');
const { createAboutWindow } = require('../../desktop/electron/about-window.js');

const SERVER = 'http://127.0.0.1:39487';
const PLATFORMS = ['darwin', 'win32', 'linux'];
const flat = (items) => items.flatMap((i) => (i.submenu ? [i, ...flat(i.submenu)] : [i]));
const tmpl = (platform, extra = {}) => shell.menuTemplate({ platform, recents: [], ...extra });

// ── The menus ────────────────────────────────────────────────────────────

test('About AnnZarro is one item per platform, in the AnnZarro menu (macOS) or Help (Windows, Linux), always enabled', () => {
    for (const platform of PLATFORMS) {
        for (const state of [{ hasWindow: false }, { hasWindow: true, hasDataset: true }]) {
            const items = flat(tmpl(platform, state)).filter((i) => i.label === 'About AnnZarro');
            assert.equal(items.length, 1, platform);
            assert.deepEqual([items[0].id, items[0].action, items[0].role], ['about', 'open-about', undefined], platform);
            assert.equal(shell.enabledById(tmpl(platform, state)).about, true, `${platform} enabled with ${JSON.stringify(state)}`);
        }
    }
    const section = (platform, label) => tmpl(platform).find((i) => i.label === label).submenu;
    assert.equal(section('darwin', 'AnnZarro')[0].id, 'about');
    for (const platform of ['win32', 'linux']) assert.equal(section(platform, 'Help')[0].id, 'about');
    assert.equal(section('darwin', 'Help').some((i) => i.id === 'about'), false);
});

test('no accelerator is used twice on any platform with the About item in', () => {
    for (const platform of PLATFORMS) {
        const accelerators = flat(tmpl(platform)).map((i) => i.accelerator).filter(Boolean);
        assert.equal(new Set(accelerators).size, accelerators.length, platform);
    }
});

// ── The address ──────────────────────────────────────────────────────────

test('only the About page of this server is the About address; a fragment does not matter', () => {
    assert.equal(logic.aboutUrl(SERVER), `${SERVER}/desktop/about`);
    assert.equal(logic.aboutUrl(null), null);
    assert.ok(logic.isAboutUrl(`${SERVER}/desktop/about`, SERVER));
    assert.ok(logic.isAboutUrl(`${SERVER}/desktop/about#x`, SERVER));
    for (const bad of [`${SERVER}/`, `${SERVER}/desktop/settings`, `${SERVER}/desktop/about/`, `${SERVER}/desktop/about?x=1`, 'http://127.0.0.1:39488/desktop/about',
        'http://localhost:39487/desktop/about', 'http://u:p@127.0.0.1:39487/desktop/about', 'about:blank', '', null, undefined, 'not a url']) {
        assert.equal(logic.isAboutUrl(bad, SERVER), false, String(bad));
    }
    assert.equal(logic.isAboutUrl(`${SERVER}/desktop/about`, null), false);
});

// ── The last app window ──────────────────────────────────────────────────

test('after the last app window: the About window closes where the app then quits, and stays where it stays', () => {
    const after = (platform, keepRunning, settingsOpen, aboutOpen, smoke = false) => logic.afterLastAppWindow({ platform, keepRunning, smoke, settingsOpen, aboutOpen }, shell.afterAllClosed);
    for (const keepRunning of [false, true]) {
        assert.deepEqual(after('darwin', keepRunning, false, true), { action: 'stay', closeSettings: false, closeAbout: false });
    }
    for (const platform of ['win32', 'linux']) {
        assert.deepEqual(after(platform, true, false, true), { action: 'stay', closeSettings: false, closeAbout: false });
        assert.deepEqual(after(platform, false, false, true), { action: 'quit', closeSettings: false, closeAbout: true });
        assert.deepEqual(after(platform, false, true, true), { action: 'quit', closeSettings: true, closeAbout: true });
        assert.deepEqual(after(platform, false, true, false), { action: 'quit', closeSettings: true, closeAbout: false });
        assert.deepEqual(after(platform, false, false, false), { action: 'quit', closeSettings: false, closeAbout: false });
    }
    assert.deepEqual(after('darwin', true, false, true, true), { action: 'quit', closeSettings: false, closeAbout: true });
    for (const platform of PLATFORMS) for (const keepRunning of [false, true]) for (const smoke of [false, true]) {
        assert.equal(after(platform, keepRunning, false, true, smoke).action, shell.afterAllClosed({ platform, keepRunning, smoke }));
    }
});

test('the native fallback names the version', () => {
    const text = logic.fallbackDetail({ version: '0.9.7', platform: 'darwin' });
    assert.equal(text.title, 'About AnnZarro');
    assert.equal(text.message, 'AnnZarro 0.9.7');
    assert.ok(text.detail.includes('annzarro.readthedocs.io'));
});

// ── The window ───────────────────────────────────────────────────────────

function harness({ serverUrl = SERVER } = {}) {
    const state = { serverUrl };
    const opened = [];
    const external = [];
    let closedCalls = 0;
    let fallbacks = 0;
    class BrowserWindow extends EventEmitter {
        constructor(options) {
            super();
            this.options = options;
            this.destroyed = false;
            this.minimized = false;
            this.calls = [];
            this.scripts = [];
            this.measured = 700.2;
            this.url = '';
            const wc = new EventEmitter();
            wc.getURL = () => this.url;
            wc.setWindowOpenHandler = (fn) => { wc.openHandler = fn; };
            wc.executeJavaScript = async (code) => { this.scripts.push(code); return this.measured; };
            this.webContents = wc;
            opened.push(this);
        }
        loadURL(url) { this.url = url; this.calls.push(['loadURL', url]); return Promise.resolve(); }
        isDestroyed() { return this.destroyed; }
        isMinimized() { return this.minimized; }
        restore() { this.minimized = false; this.calls.push(['restore']); }
        show() { this.calls.push(['show']); }
        focus() { this.calls.push(['focus']); }
        getContentSize() { return [480, this.height || 640]; }
        setContentSize(w, h) { this.height = h; this.calls.push(['setContentSize', w, h]); }
        destroy() { this.destroyed = true; this.emit('closed'); }
    }
    const win = createAboutWindow({
        BrowserWindow, nativeTheme: { shouldUseDarkColors: false },
        shell: { openExternal: (u) => external.push(u) },
        log: { info() {}, warn() {}, error() {} },
        icon: '/i.png',
        getServerUrl: () => state.serverUrl,
        fallback: () => { fallbacks += 1; },
        onClosed: () => { closedCalls += 1; },
    });
    return { win, opened, external, state, closed: () => closedCalls, fallbacks: () => fallbacks };
}

test('the About window: about 480 wide, sandboxed, no preload and no bridge, on the page of this server', () => {
    const h = harness();
    assert.equal(h.win.open(), true);
    const w = h.opened[0];
    assert.equal(w.options.width, 480);
    assert.equal(w.options.useContentSize, true);
    assert.equal(w.options.title, 'About AnnZarro');
    assert.deepEqual(w.options.webPreferences, { nodeIntegration: false, contextIsolation: true, sandbox: true });
    assert.equal('parent' in w.options, false, 'not tied to an app window');
    assert.equal(w.options.resizable, process.platform !== 'darwin');
    assert.deepEqual(w.calls[0], ['loadURL', `${SERVER}/desktop/about`]);
    assert.equal(h.win.isOpen, true);
});

test('the window is made as tall as the page content once it has loaded, measured twice, and scrolls only past the limit', async () => {
    const h = harness();
    h.win.open();
    const w = h.opened[0];
    w.webContents.emit('did-finish-load');
    await new Promise((r) => setTimeout(r, 600));
    assert.deepEqual(w.calls.filter((c) => c[0] === 'setContentSize'), [['setContentSize', 480, 701]], 'ceil of the content, set once when the second measure agrees');
    assert.ok(w.scripts.includes(logic.MEASURE_SCRIPT));
    assert.ok(w.scripts.includes("document.body.style.overflowY = 'hidden'"), 'no scrollbar for content that fits');
    // content that grows after the first fit is fitted again; content past the limit scrolls
    const g = harness();
    g.win.open();
    const v = g.opened[0];
    v.measured = 1200;
    v.webContents.emit('did-finish-load');
    await new Promise((r) => setTimeout(r, 600));
    assert.equal(v.height, 900);
    assert.ok(v.scripts.includes("document.body.style.overflowY = 'auto'"));
});

test('the height for a measured page: the content, within the limits; a bad measure changes nothing', () => {
    assert.deepEqual(logic.fitHeight(500.1), { height: 501, scroll: false });
    assert.deepEqual(logic.fitHeight(100), { height: 360, scroll: false });
    assert.deepEqual(logic.fitHeight(900), { height: 900, scroll: false });
    assert.deepEqual(logic.fitHeight(900.5), { height: 900, scroll: true });
    assert.equal(logic.fitHeight(NaN), null);
    assert.equal(logic.fitHeight(undefined), null);
});

test('a second About focuses the open window and makes no other; after it closed the next one opens a new window', () => {
    const h = harness();
    h.win.open();
    h.opened[0].minimized = true;
    assert.equal(h.win.open(), true);
    assert.equal(h.opened.length, 1);
    assert.deepEqual(h.opened[0].calls.slice(1), [['restore'], ['show'], ['focus']]);
    h.opened[0].destroy();
    assert.equal(h.win.isOpen, false);
    assert.equal(h.closed(), 1);
    h.win.open();
    assert.equal(h.opened.length, 2);
    h.win.close();
    assert.equal(h.win.isOpen, false);
});

test('with the server down no window opens and the native dialog is shown instead', () => {
    const h = harness({ serverUrl: null });
    assert.equal(h.win.open(), false);
    assert.equal(h.opened.length, 0);
    assert.equal(h.fallbacks(), 1);
});

test('links go to the system browser, never into the window; the window never leaves its page', () => {
    const h = harness();
    h.win.open();
    const wc = h.opened[0].webContents;
    assert.deepEqual(wc.openHandler({ url: 'https://doi.org/10.5281/zenodo.23222216' }), { action: 'deny' });
    assert.deepEqual(h.external, ['https://doi.org/10.5281/zenodo.23222216']);
    // the app's own server is not sent out (the browser has no token for it), and a non-web address is not opened
    wc.openHandler({ url: `${SERVER}/desktop/settings` });
    wc.openHandler({ url: 'file:///etc/passwd' });
    assert.equal(h.external.length, 1);
    let prevented = 0;
    wc.emit('will-navigate', { preventDefault: () => { prevented += 1; } }, 'https://github.com/settylab/annzarro');
    assert.equal(prevented, 1);
    assert.equal(h.external.length, 2);
    wc.emit('will-navigate', { preventDefault: () => { prevented += 1; } }, `${SERVER}/desktop/about#top`);
    assert.equal(prevented, 1, 'its own page is allowed');
});

test('reload loads the page again from the server\'s new address; with the server down it does nothing', async () => {
    const h = harness();
    h.win.open();
    h.state.serverUrl = 'http://127.0.0.1:39999';
    await h.win.reload();
    assert.deepEqual(h.opened[0].calls.at(-1), ['loadURL', 'http://127.0.0.1:39999/desktop/about']);
    h.state.serverUrl = null;
    await h.win.reload();
    assert.equal(h.opened[0].calls.filter((c) => c[0] === 'loadURL').length, 2);
});

// ── Shipping and the smoke run ───────────────────────────────────────────

test('every module the main process requires by a relative path ships in build.files (a missing one stops the packaged app at start)', async () => {
    const fs = await import('node:fs');
    const path = await import('node:path');
    const dir = path.resolve(import.meta.dirname, '../../desktop/electron');
    const entries = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8')).build.files;
    // a name ships from this folder; an entry {from, to: '.', filter} ships the named files of another one beside main.js
    const files = new Map(entries.filter((e) => typeof e === 'string').map((name) => [name, path.join(dir, name)]));
    for (const e of entries.filter((x) => typeof x === 'object' && x.to === '.')) {
        for (const name of e.filter) files.set(name, path.resolve(dir, e.from, name));
    }
    const pending = ['main.js'];
    const seen = new Set();
    while (pending.length) {
        const name = pending.pop();
        if (seen.has(name)) continue;
        seen.add(name);
        assert.ok(files.has(name), `${name} is required but not in build.files`);
        const source = fs.readFileSync(files.get(name), 'utf8');
        for (const [, rel] of source.matchAll(/require\('\.\/([\w.-]+)'\)/g)) pending.push(rel.includes('.') ? rel : `${rel}.js`);
    }
    for (const name of ['about-window.js', 'about-logic.js', 'aux-window.js']) assert.ok(seen.has(name), `${name} is reached from main.js`);
});

test('a smoke run quits on every platform whatever the keep-running setting, with the Settings and About windows closed first', () => {
    for (const platform of PLATFORMS) for (const keepRunning of [false, true]) for (const [settingsOpen, aboutOpen] of [[false, false], [true, false], [false, true], [true, true]]) {
        const next = logic.afterLastAppWindow({ platform, keepRunning, smoke: true, settingsOpen, aboutOpen }, shell.afterAllClosed);
        assert.deepEqual(next, { action: 'quit', closeSettings: settingsOpen, closeAbout: aboutOpen }, `${platform} ${keepRunning}`);
    }
});
