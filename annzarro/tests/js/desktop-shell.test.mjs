import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';

const require = createRequire(import.meta.url);
const shell = require('../../desktop/electron/shell-logic.js');
const { createWindowRegistry, leavePage } = require('../../desktop/electron/windows.js');

// ── routeOpen ────────────────────────────────────────────────────────────

const route = (windows, targetId, path, platform = 'linux') => shell.routeOpen({ windows, targetId, path, platform });

test('only the one window of the app, with nothing on its way to it, reopens the dataset opened last', () => {
    assert.equal(shell.opensLast({ windows: [{ id: 1, dataset: null }], id: 1 }), true);
    assert.equal(shell.opensLast({ windows: [{ id: 1, dataset: '/d/a.zarr' }, { id: 2, dataset: null }], id: 2 }), false, 'a second window');
    assert.equal(shell.opensLast({ windows: [{ id: 1, dataset: '/d/b.h5ad' }], id: 1 }), false, 'a file from outside is about to open there');
    assert.equal(shell.opensLast({ windows: [], id: 1 }), false);
});

test('a dataset a window already has is focused there', () => {
    const windows = [{ id: 1, dataset: '/d/a.h5ad' }, { id: 2, dataset: null }];
    assert.deepEqual(route(windows, 2, '/d/a.h5ad'), { action: 'focus', id: 1 });
});

test('the target on Welcome takes the dataset', () => {
    const windows = [{ id: 1, dataset: '/d/a.h5ad' }, { id: 2, dataset: null }];
    assert.deepEqual(route(windows, 2, '/d/b.h5ad'), { action: 'use', id: 2 });
});

test('a target that shows a dataset, or no target, gives a new window', () => {
    const windows = [{ id: 1, dataset: '/d/a.h5ad' }, { id: 2, dataset: null }];
    assert.deepEqual(route(windows, 1, '/d/b.h5ad'), { action: 'new' });
    assert.deepEqual(route(windows, null, '/d/b.h5ad'), { action: 'new' });
    assert.deepEqual(route([], null, '/d/b.h5ad'), { action: 'new' });
});

test('a window on Welcome that is not the target is left alone', () => {
    const windows = [{ id: 1, dataset: null }, { id: 2, dataset: '/d/a.h5ad' }];
    assert.deepEqual(route(windows, 2, '/d/b.h5ad'), { action: 'new' });
});

test('an already open dataset wins over the target on Welcome', () => {
    const windows = [{ id: 1, dataset: null }, { id: 2, dataset: '/d/a.h5ad' }];
    assert.deepEqual(route(windows, 1, '/d/a.h5ad'), { action: 'focus', id: 2 });
});

test('paths are compared by place: a trailing slash is nothing, case matters except on Windows', () => {
    assert.ok(shell.samePath('/d/a.zarr/', '/d/a.zarr', 'darwin'));
    assert.ok(!shell.samePath('/d/A.zarr', '/d/a.zarr', 'darwin'));
    assert.ok(shell.samePath('C:\\Data\\A.h5ad', 'c:/data/a.h5ad', 'win32'));
    assert.ok(!shell.samePath('C:\\Data\\A.h5ad', 'c:/data/b.h5ad', 'win32'));
    assert.ok(!shell.samePath('', '', 'linux'));
    assert.ok(shell.samePath('/', '/', 'linux'));
    // an address is never the same as a local path
    assert.ok(!shell.samePath('https://x.org/a.h5ad', '/d/a.h5ad', 'linux'));
});

test('Windows paths with a different case are one window', () => {
    const windows = [{ id: 4, dataset: 'C:\\Data\\A.H5AD' }];
    assert.deepEqual(route(windows, 4, 'c:\\data\\a.h5ad', 'win32'), { action: 'focus', id: 4 });
});

// ── cascadePosition ──────────────────────────────────────────────────────

test('a new window sits 24 px right of and below the one it was made from', () => {
    const area = { x: 0, y: 0, width: 1920, height: 1080 };
    assert.deepEqual(shell.cascadePosition({ x: 100, y: 80 }, area, { width: 1200, height: 800 }), { x: 124, y: 104 });
});

test('a cascade that would leave the screen starts again at the corner', () => {
    const area = { x: 0, y: 25, width: 1440, height: 875 };
    assert.deepEqual(shell.cascadePosition({ x: 230, y: 40 }, area, { width: 1200, height: 800 }), { x: 24, y: 49 });
    assert.deepEqual(shell.cascadePosition({ x: 10, y: 120 }, area, { width: 1200, height: 800 }), { x: 24, y: 49 });
});

test('the first window is placed by the system', () => {
    assert.deepEqual(shell.cascadePosition(null, null, null), {});
    assert.deepEqual(shell.cascadePosition({ x: NaN, y: 3 }, null, null), {});
});

// ── The window registry ──────────────────────────────────────────────────

class FakeWindow extends EventEmitter {
    constructor() {
        super();
        this.webContents = { id: Math.random(), isDestroyed: () => this.destroyed, executeJavaScript: async () => null };
        this.focused = false;
        this.destroyed = false;
    }
    isFocused() { return this.focused; }
    isDestroyed() { return this.destroyed; }
    focus() { this.focused = true; this.emit('focus'); }
    blur() { this.focused = false; this.emit('blur'); }
    close() { this.destroyed = true; this.emit('closed'); }
}

test('the target is the focused window, else the last focused, else none', () => {
    const reg = createWindowRegistry();
    assert.equal(reg.target(), null);
    const a = reg.add(new FakeWindow());
    const b = reg.add(new FakeWindow());
    // nothing focused yet: the first one added
    assert.equal(reg.target().id, a.id);
    b.win.focus();
    assert.equal(reg.target().id, b.id);
    a.win.focus();
    b.win.blur();
    assert.equal(reg.target().id, a.id);
    // the app lost focus: the last focused one stays the target
    a.win.blur();
    assert.equal(reg.target().id, a.id);
    // it closes: the one focused before it
    a.win.close();
    assert.equal(reg.target().id, b.id);
    b.win.close();
    assert.equal(reg.target(), null);
    assert.equal(reg.size, 0);
});

test('a call is resolved to its window by its sender; any other sender is unknown', () => {
    const reg = createWindowRegistry();
    const a = reg.add(new FakeWindow());
    const b = reg.add(new FakeWindow());
    assert.equal(reg.fromSender({ sender: a.win.webContents }).id, a.id);
    assert.equal(reg.fromSender(b.win.webContents).id, b.id);
    assert.equal(reg.fromSender({ sender: { id: 1 } }), null);
    assert.equal(reg.fromSender(null), null);
    b.win.close();
    assert.equal(reg.fromSender(b.win.webContents), null);
});

test('each window keeps its own dataset, and a claim counts as one until it ends', () => {
    const reg = createWindowRegistry();
    const a = reg.add(new FakeWindow());
    const b = reg.add(new FakeWindow());
    reg.setDataset(a.id, '/d/a.h5ad');
    assert.deepEqual(reg.routing(), [{ id: a.id, dataset: '/d/a.h5ad' }, { id: b.id, dataset: null }]);
    b.claim = '/d/b.h5ad';
    assert.equal(reg.routing()[1].dataset, '/d/b.h5ad');
    // two paths that arrive together do not both land in the window on Welcome
    assert.deepEqual(route(reg.routing(), b.id, '/d/c.h5ad'), { action: 'new' });
    b.claim = null;
    reg.setDataset(a.id, null);
    assert.equal(reg.routing()[0].dataset, null);
    reg.setDataset(a.id, '');
    assert.equal(a.dataset, null);
});

test('each window has its own queue; paths wait for that window\'s page', () => {
    const flushed = [];
    const reg = createWindowRegistry({ onFlush: (entry, paths) => flushed.push([entry.id, paths]) });
    const a = reg.add(new FakeWindow());
    const b = reg.add(new FakeWindow());
    a.queue.push(['/d/a.h5ad']);
    b.queue.push(['/d/b.h5ad', '/d/c.h5ad']);
    assert.deepEqual(flushed, []);
    b.queue.markReady();
    assert.deepEqual(flushed, [[b.id, ['/d/b.h5ad', '/d/c.h5ad']]]);
    a.queue.markReady();
    assert.equal(flushed.length, 2);
    assert.deepEqual(flushed[1], [a.id, ['/d/a.h5ad']]);
    // a window that is busy again holds its paths
    a.queue.markBusy();
    a.queue.push(['/d/d.h5ad']);
    assert.equal(flushed.length, 2);
});

test('the registry reports every change that menu state depends on', () => {
    let count = 0;
    const reg = createWindowRegistry({ onChange: () => { count += 1; } });
    const a = reg.add(new FakeWindow());
    const n = count;
    a.win.focus();
    reg.setDataset(a.id, '/d/a.h5ad');
    reg.setDataset(a.id, '/d/a.h5ad');   // no change
    a.win.blur();
    a.win.close();
    assert.equal(count - n, 4);
});

// ── leavePage ────────────────────────────────────────────────────────────

test('closing waits for the page to save, at most the cap, and never rejects', async () => {
    const win = new FakeWindow();
    win.webContents.executeJavaScript = async () => 'http://127.0.0.1:1/#view';
    assert.equal(await leavePage(win, 50), 'http://127.0.0.1:1/#view');
    win.webContents.executeJavaScript = () => new Promise(() => {});
    const t = Date.now();
    assert.equal(await leavePage(win, 30), null);
    assert.ok(Date.now() - t < 1000);
    win.webContents.executeJavaScript = async () => { throw new Error('gone'); };
    assert.equal(await leavePage(win, 30), null);
    win.destroyed = true;
    assert.equal(await leavePage(win, 30), null);
    assert.equal(await leavePage(null), null);
});

// ── The opener routes outside opens to windows ───────────────────────────

const { createDatasetOpener } = require('../../desktop/electron/dataset-open.js');

function openerWith(platform = 'linux') {
    const flushed = [];
    const registry = createWindowRegistry({ onFlush: (entry, paths) => flushed.push([entry.id, paths]) });
    const made = [];
    const newWindow = () => {
        const win = new FakeWindow();
        win.isMinimized = () => false;
        win.restore = () => {};
        win.show = () => {};
        const entry = registry.add(win);
        made.push(entry);
        return entry;
    };
    const log = { info() {}, warn() {}, error() {} };
    const opener = createDatasetOpener({ app: {}, dialog: {}, Menu: {}, log, registry, newWindow, userDataDir: '/nonexistent', platform });
    return { opener, registry, made, flushed, newWindow };
}

test('a dataset from outside goes to the window on Welcome, then to new windows, and a repeat focuses', () => {
    const { opener, registry, made, flushed, newWindow } = openerWith();
    const first = newWindow();
    first.win.focus();
    opener.openFromOs('/d/a.h5ad');
    assert.equal(made.length, 1);
    assert.equal(first.claim, '/d/a.h5ad');
    // a second path while the first is still opening: a new window, not the same one
    opener.openFromOs('/d/b.h5ad');
    assert.equal(made.length, 2);
    assert.equal(made[1].claim, '/d/b.h5ad');
    // the same dataset again: focus, no third window
    let focused = false;
    first.win.focus = () => { focused = true; };
    opener.openFromOs('/d/a.h5ad');
    assert.equal(made.length, 2);
    assert.ok(focused);
    // each window's queue holds its path until its page is ready
    assert.deepEqual(flushed, []);
    first.queue.markReady();
    assert.deepEqual(flushed, [[first.id, ['/d/a.h5ad']]]);
    assert.equal(registry.size, 2);
});

test('several paths at once go to one window', () => {
    const { opener, made } = openerWith();
    opener.openFromOs(['/d/a.h5ad', '/d/b.h5ad']);
    assert.equal(made.length, 1);
    opener.openFromOs([]);
    opener.openFromOs(null);
    assert.equal(made.length, 1);
});

// ── Menus ────────────────────────────────────────────────────────────────

const PLATFORMS = ['darwin', 'win32', 'linux'];
const tmpl = (platform, state = {}) => shell.menuTemplate({ platform, recents: [], ...state });
const menuOf = (platform, label, state) => tmpl(platform, state).find((i) => i.label === label).submenu;
const flat = (items) => items.flatMap((i) => [i, ...(i.submenu ? flat(i.submenu) : [])]);
const labelsOf = (items) => items.filter((i) => i.label).map((i) => i.label);

test('the File menu has one dialog on macOS and one item per kind elsewhere', () => {
    const mac = menuOf('darwin', 'File');
    assert.deepEqual(labelsOf(mac).slice(0, 3), ['New Window', 'Open Dataset...', 'Open File or Folder...']);
    assert.equal(mac.find((i) => i.id === 'open-path').accelerator, 'CmdOrCtrl+Shift+O');
    for (const platform of ['win32', 'linux']) {
        const items = menuOf(platform, 'File');
        assert.deepEqual(labelsOf(items).slice(0, 4), ['New Window', 'Open Dataset...', 'Open .h5ad File...', 'Open .zarr Folder...'], platform);
        assert.equal(items.some((i) => i.action === 'open-path'), false);
        assert.equal(items.find((i) => i.action === 'open-h5ad').accelerator, 'CmdOrCtrl+Shift+O');
    }
    for (const platform of PLATFORMS) {
        const items = menuOf(platform, 'File');
        assert.ok(items.some((i) => i.label === 'Open Recent'), platform);
        assert.ok(items.some((i) => i.label === 'Refresh Dataset' && i.action === 'refresh'), platform);
    }
});

test('the menu keeps the platform\'s standard menus; macOS has the AnnZarro menu, the others do not', () => {
    const names = (platform) => tmpl(platform).map((i) => i.role || i.label);
    assert.deepEqual(names('darwin'), ['AnnZarro', 'File', 'Edit', 'Panel', 'View', 'windowMenu', 'help']);
    assert.deepEqual(names('win32'), ['File', 'Edit', 'Panel', 'View', 'windowMenu', 'help']);
    assert.equal(menuOf('darwin', 'File').at(-1).role, 'close');
    assert.equal(menuOf('win32', 'File').at(-1).role, 'quit');
    assert.equal(menuOf('linux', 'File').at(-1).role, 'quit');
    const app = menuOf('darwin', 'AnnZarro');
    assert.equal(app[0].label, 'About AnnZarro');
    assert.equal(app.at(-1).role, 'quit');
});

test('About is the app\'s own About window on every platform (one item), never the native panel', () => {
    for (const platform of PLATFORMS) {
        const items = flat(tmpl(platform));
        assert.equal(items.some((i) => i.role === 'about'), false, platform);
        const about = items.filter((i) => i.label === 'About AnnZarro');
        assert.equal(about.length, 1, platform);
        assert.deepEqual([about[0].action, about[0].command, about[0].opens], ['open-about', undefined, undefined], platform);
    }
    // on Windows and Linux it sits in Help, on macOS in the AnnZarro menu
    assert.ok(menuOf('win32', 'Help').some((i) => i.id === 'about'));
    assert.ok(!menuOf('darwin', 'Help').some((i) => i.id === 'about'));
});

test('accelerators are unique per platform, and the menu\'s own keys are the ones the design names', () => {
    for (const platform of PLATFORMS) {
        const accelerators = flat(tmpl(platform)).map((i) => i.accelerator).filter(Boolean);
        assert.equal(new Set(accelerators).size, accelerators.length, `${platform}: ${accelerators.join(' ')}`);
    }
    const file = menuOf('darwin', 'File');
    const key = (id) => file.find((i) => i.id === id).accelerator;
    assert.equal(key('new-window'), 'CmdOrCtrl+N');
    assert.equal(key('save-panel-set'), 'CmdOrCtrl+S');
    assert.equal(key('load-panel-set'), 'CmdOrCtrl+Shift+L');
    assert.equal(key('share-link'), 'CmdOrCtrl+Shift+C');
    assert.equal(key('open-in-browser'), 'CmdOrCtrl+Shift+B');
    assert.equal(menuOf('darwin', 'Help').find((i) => i.id === 'shortcuts').accelerator, 'Cmd+/');
    assert.equal(menuOf('win32', 'Help').find((i) => i.id === 'shortcuts').accelerator, 'F1');
});

test('Open Recent lists the paths, says when there are none, and clears', () => {
    const empty = menuOf('darwin', 'File').find((i) => i.label === 'Open Recent').submenu;
    assert.equal(empty[0].label, 'No Recent Datasets');
    assert.equal(empty[0].enabled, false);
    assert.equal(empty.find((i) => i.action === 'clear-recent').enabled, false);
    const sub = menuOf('linux', 'File', { recents: ['/a/x.zarr', '/b/y.h5ad'] }).find((i) => i.label === 'Open Recent').submenu;
    const entries = sub.filter((i) => i.action === 'open-recent');
    assert.deepEqual(entries.map((i) => [i.label, i.path]), [['x.zarr', '/a/x.zarr'], ['y.h5ad', '/b/y.h5ad']]);
    assert.equal(sub.find((i) => i.action === 'clear-recent').enabled, true);
});

test('the File menu leaves Refresh Dataset and its separator out when the configuration turns Refresh off', () => {
    for (const platform of PLATFORMS) {
        const on = menuOf(platform, 'File');
        assert.ok(on.some((i) => i.id === 'refresh-dataset'), `${platform}: the default still has it`);
        const off = menuOf(platform, 'File', { canRefresh: false });
        assert.equal(off.some((i) => i.id === 'refresh-dataset'), false, platform);
        // no two separators in a row where the item was
        off.forEach((item, n) => { if (item.type === 'separator') assert.notEqual(off[n + 1] && off[n + 1].type, 'separator', platform); });
    }
});

test('the Edit menu: Undo, Redo and Copy ask the page, the rest is the standard Edit menu', () => {
    for (const platform of PLATFORMS) {
        const items = menuOf(platform, 'Edit', { hasWindow: true });
        const [undo, redo] = items;
        assert.deepEqual([undo.label, undo.accelerator, undo.action], ['Undo', 'CmdOrCtrl+Z', 'edit-undo'], platform);
        assert.deepEqual([redo.label, redo.action], ['Redo', 'edit-redo'], platform);
        assert.equal(redo.accelerator, platform === 'darwin' ? 'Shift+Cmd+Z' : 'Ctrl+Y', platform);
        assert.equal(items[2].type, 'separator');
        const copy = items[4];
        assert.deepEqual([copy.label, copy.accelerator, copy.action, copy.role], ['Copy', 'CmdOrCtrl+C', 'edit-copy', undefined], platform);
        const roles = items.slice(3).map((i) => i.role);
        assert.deepEqual(roles, platform === 'darwin'
            ? ['cut', undefined, 'paste', 'pasteAndMatchStyle', 'delete', 'selectAll']
            : ['cut', undefined, 'paste', 'delete', 'selectAll'], platform);
    }
});

test('enabled state: W needs a window, D a dataset in the target, O items work with no window', () => {
    const flags = (hasWindow, hasDataset, platform = 'darwin') => shell.enabledById(tmpl(platform, { hasWindow, hasDataset, panelTypes: [{ type: 'cell-plot', label: 'Cell Plot' }] }));
    const none = flags(false, false);
    const win = flags(true, false);
    const data = flags(true, true);
    // O: open a window first, so always enabled (About has a window of its own and is always enabled too)
    for (const id of ['about', 'open-dataset', 'open-path', 'open-link', 'open-recent', 'load-panel-set', 'shortcuts', 'new-window', 'open-in-browser']) {
        for (const f of [none, win, data]) assert.equal(f[id], true, id);
    }
    // W
    for (const id of ['close-window', 'edit-undo', 'edit-copy', 'edit-paste', 'close-all-panels', 'view-reload', 'view-devtools']) {
        assert.deepEqual([none[id], win[id], data[id]], [false, true, true], id);
    }
    // W and D
    for (const id of ['refresh-dataset', 'save-panel-set', 'share-link', 'add-panel-cell-plot']) {
        assert.deepEqual([none[id], win[id], data[id]], [false, false, true], id);
    }
    // a dataset with no window does not enable what needs a window
    assert.equal(flags(false, true)['save-panel-set'], false);
    // Help links need nothing
    assert.equal(none['help-subsets'], true);
    assert.equal(none['help-report-issue'], true);
});

test('the Panel menu has one Add item per type the server offers, then Close All Panels', () => {
    const registry = [
        { type: 'cell-plot', label: 'Cell Plot' },
        { type: 'gene-plot', label: 'Gene Plot' },
        { type: 'gene-set', label: 'Gene Set Analysis' },
        { type: 'future', label: 'Future', released: false },
        { type: 'gene-count', reserved: true },
        { type: 'cell-table', label: 'Cell Table' },
    ];
    const types = shell.panelMenuTypes(registry, { 'panel.gene-set.enabled': false, 'panel.cell-plot.enabled': true });
    assert.deepEqual(types.map((t) => t.type), ['cell-plot', 'gene-plot', 'cell-table']);
    assert.deepEqual(shell.panelMenuTypes(registry, null).map((t) => t.type), ['cell-plot', 'gene-plot', 'gene-set', 'cell-table']);
    assert.deepEqual(shell.panelMenuTypes(null, null), []);
    const items = menuOf('darwin', 'Panel', { hasWindow: true, hasDataset: true, panelTypes: types });
    assert.deepEqual(labelsOf(items), ['Add Cell Plot', 'Add Gene Plot', 'Add Cell Table', 'Close All Panels']);
    const add = items[1];
    assert.deepEqual([add.action, add.command, add.arg], ['run', 'add-panel', 'gene-plot']);
    // before the server answers: Close All Panels only
    assert.deepEqual(labelsOf(menuOf('darwin', 'Panel')), ['Close All Panels']);
});

test('the Panel menu lists the real registry\'s types, labelled as the page does', () => {
    const registry = JSON.parse(fs.readFileSync(new URL('../../../static/js/panels/panel-types.json', import.meta.url), 'utf8'));
    const types = shell.panelMenuTypes(registry, null);
    assert.equal(types.length, 9);
    assert.ok(types.some((t) => t.label === 'Cell Count Plot'));
    assert.ok(!types.some((t) => t.type === 'gene-count' || t.type === 'group-stat'));
});

test('every Help topic is a page of the user guide', () => {
    const dir = new URL('../../../docs/user-guide/', import.meta.url);
    assert.equal(shell.HELP_TOPICS.length, 12);
    for (const { slug, label } of shell.HELP_TOPICS) {
        assert.ok(fs.existsSync(new URL(`${slug}.md`, dir)), `${label}: docs/user-guide/${slug}.md`);
    }
    assert.equal(new Set(shell.HELP_TOPICS.map((t) => t.slug)).size, 12);
    for (const platform of PLATFORMS) {
        const help = menuOf(platform, 'Help');
        const links = help.filter((i) => i.action === 'open-url');
        assert.ok(links.length >= 14, platform);
        for (const link of links) assert.match(link.url, /^https:\/\/(annzarro\.readthedocs\.io|github\.com\/settylab\/annzarro)\//, link.label);
        assert.ok(links.some((l) => l.label === 'Subsets' && l.url.endsWith('/user-guide/subsets.html')));
    }
});

test('Help links point to the docs of the installed version, stable for a development build, never latest', () => {
    assert.equal(shell.docsBase('0.9.6', true), 'https://annzarro.readthedocs.io/en/v0.9.6/');
    for (const [v, packaged] of [['0.9.6', false], ['0.9.7.dev3', true], ['0.9.6-rc1', true], ['', true], [undefined, true]]) {
        assert.equal(shell.docsBase(v, packaged), 'https://annzarro.readthedocs.io/en/stable/', String(v));
    }
    const links = menuOf('darwin', 'Help').filter((i) => i.action === 'open-url' && i.url.includes('readthedocs'));
    assert.ok(links.length >= 13);
    for (const l of links) assert.ok(l.url.includes('/en/stable/'), l.url);
    const pinned = shell.menuTemplate({ platform: 'darwin', recents: [], docs: shell.docsBase('0.9.6', true) }).find((i) => i.label === 'Help').submenu;
    for (const l of pinned.filter((i) => i.url && i.url.includes('readthedocs'))) assert.ok(l.url.includes('/en/v0.9.6/user-guide/'), l.url);
    assert.ok(!JSON.stringify(shell.menuTemplate({ platform: 'linux', recents: [] })).includes('/en/latest/'));
});

test('the Dock menu: New Window, Open Dataset, Open in Browser and Settings', () => {
    const items = shell.dockTemplate();
    assert.deepEqual(labelsOf(items), ['New Window', 'Open Dataset...', 'Open in Browser', 'Settings...']);
    assert.equal(items.find((i) => i.id === 'dock-open-dataset').opens, true);
});

test('the menu button pops the menu up under itself; F10 alone is the menu key', () => {
    assert.deepEqual(shell.popupPosition({ left: 10.4, bottom: 40.6 }), { x: 10, y: 41 });
    assert.deepEqual(shell.popupPosition({ x: 12, y: 8, width: 30, height: 30 }), { x: 12, y: 38 });
    // anything unusable falls back to the top left of the window
    for (const bad of [null, undefined, 5, {}, { left: NaN, bottom: NaN, x: NaN, y: NaN }, { left: -4, bottom: 10 }, { left: 1, bottom: 1e9 }]) {
        assert.deepEqual(shell.popupPosition(bad), { x: 8, y: 40 }, JSON.stringify(bad));
    }
    const f10 = { type: 'keyDown', key: 'F10' };
    assert.ok(shell.isMenuKey(f10, 'win32'));
    assert.ok(shell.isMenuKey(f10, 'linux'));
    assert.ok(!shell.isMenuKey(f10, 'darwin'));
    assert.ok(!shell.isMenuKey({ ...f10, shift: true }, 'win32'));
    assert.ok(!shell.isMenuKey({ ...f10, type: 'keyUp' }, 'win32'));
    assert.ok(!shell.isMenuKey({ type: 'keyDown', key: 'F9' }, 'win32'));
    assert.ok(!shell.isMenuKey(null, 'win32'));
});

// ── menu.js against a fake Menu ──────────────────────────────────────────

const { createAppMenu } = require('../../desktop/electron/menu.js');

function fakeMenuKit() {
    const built = [];
    const Menu = {
        current: null,
        setApplicationMenu(menu) { this.current = menu; },
        getApplicationMenu() { return this.current; },
        buildFromTemplate(template) {
            const items = [];
            const walk = (list) => list.map((t) => {
                const item = { ...t, enabled: t.enabled !== false };
                items.push(item);
                if (t.submenu) item.submenu = { items: walk(t.submenu) };
                return item;
            });
            const top = walk(template);
            const menu = { items: top, getMenuItemById: (id) => items.find((i) => i.id === id) || null, popups: [], popup(o) { this.popups.push(o); } };
            built.push(menu);
            return menu;
        },
    };
    return { Menu, built };
}

function menuHarness(platform = 'linux', env = {}) {
    const { Menu, built } = fakeMenuKit();
    const calls = [];
    const registry = createWindowRegistry();
    const opener = {
        recents: [],
        focusWindow() {},
        waitForPage: async () => true,
        openBrowser: async (f, w) => calls.push(['openBrowser', w]),
        run: async (c, a, w) => { calls.push(['run', c, a, w]); return true; },
        refreshDataset: async (w) => calls.push(['refresh', w]),
        openFromOs: (p) => calls.push(['openFromOs', p]),
        editStep: async (which) => calls.push(['editStep', which]),
        clearRecents: () => calls.push(['clearRecents']),
    };
    const opened = [];
    const newWindow = () => {
        const win = new FakeWindow();
        const entry = registry.add(win);
        registry.setReady(entry, true);
        opened.push(entry);
        return entry;
    };
    const shellApi = { openExternal: (u) => { calls.push(['openExternal', u]); } };
    const log = { info() {}, warn() {}, error() {} };
    const menu = createAppMenu({ Menu, shell: shellApi, app: { getVersion: () => '0.9.6', isPackaged: true }, log, registry, opener, newWindow, openInBrowser: () => calls.push(['openInBrowser']), setKeepRunning: (on) => calls.push(['setKeepRunning', on]), openAbout: () => calls.push('openAbout'), platform, env });
    return { menu, Menu, built, calls, registry, opened, newWindow };
}

const clickItem = async (h, id) => {
    h.Menu.current.getMenuItemById(id).click();
    await new Promise((r) => setImmediate(r));
};

test('menu.js: the enabled flags follow the windows and their datasets without rebuilding the menu', () => {
    const h = menuHarness();
    h.menu.start();
    const built = h.Menu.current;
    const enabled = (id) => h.Menu.current.getMenuItemById(id).enabled;
    assert.equal(enabled('save-panel-set'), false);
    assert.equal(enabled('open-dataset'), true);
    const a = h.newWindow();
    h.menu.update();
    assert.equal(enabled('close-all-panels'), true);
    assert.equal(enabled('save-panel-set'), false);
    h.registry.setDataset(a.id, '/d/a.h5ad');
    h.menu.update();
    assert.equal(enabled('save-panel-set'), true);
    a.win.close();
    h.menu.update();
    assert.equal(enabled('save-panel-set'), false);
    assert.equal(h.Menu.current, built, 'the menu object is the same one');
});

test('menu.js: a click acts on the target window; an opening item makes a window when there is none', async () => {
    const h = menuHarness();
    h.menu.start();
    // W item with no window does nothing
    await clickItem(h, 'close-all-panels');
    assert.deepEqual(h.calls, []);
    // About opens its own window and makes no app window
    await clickItem(h, 'about');
    assert.equal(h.opened.length, 0);
    assert.deepEqual(h.calls, ['openAbout']);
    h.calls.length = 0;
    // O item with no window: a window is made, then the page is asked
    await clickItem(h, 'load-panel-set');
    assert.equal(h.opened.length, 1);
    assert.deepEqual(h.calls.at(-1), ['run', 'load-panel-set', undefined, h.opened[0].win]);
    // with two windows the focused one gets the command
    const b = h.newWindow();
    b.win.focus();
    h.registry.setDataset(b.id, '/d/b.h5ad');
    h.menu.update();
    await clickItem(h, 'save-panel-set');
    assert.deepEqual(h.calls.at(-1), ['run', 'save-panel-set', undefined, b.win]);
    h.opened[0].win.focus();
    h.menu.update();
    // the focused window shows Welcome: its Save is disabled again
    assert.equal(h.Menu.current.getMenuItemById('save-panel-set').enabled, false);
    await clickItem(h, 'open-dataset');
    assert.deepEqual(h.calls.at(-1), ['openBrowser', h.opened[0].win]);
    // New Window always opens one
    const before = h.opened.length;
    await clickItem(h, 'new-window');
    assert.equal(h.opened.length, before + 1);
});

test('menu.js: Help links open in the browser, Open in Browser calls the shell', async () => {
    const h = menuHarness();
    h.menu.start();
    await clickItem(h, 'help-subsets');
    assert.deepEqual(h.calls.at(-1), ['openExternal', shell.helpUrl('subsets', 'https://annzarro.readthedocs.io/en/v0.9.6/')]);
    await clickItem(h, 'open-in-browser');
    assert.deepEqual(h.calls.at(-1), ['openInBrowser']);
});

test('menu.js: the Panel menu fills in when the server\'s types arrive, and Add Panel carries the type', async () => {
    const h = menuHarness();
    h.menu.start();
    assert.equal(h.Menu.current.getMenuItemById('add-panel-cell-plot'), null);
    h.menu.setPanelTypes([{ type: 'cell-plot', label: 'Cell Plot' }]);
    const a = h.newWindow();
    h.registry.setDataset(a.id, '/d/a.h5ad');
    h.menu.update();
    await clickItem(h, 'add-panel-cell-plot');
    assert.deepEqual(h.calls.at(-1), ['run', 'add-panel', 'cell-plot', a.win]);
    // the Refresh setting rebuilds without the item
    assert.ok(h.Menu.current.getMenuItemById('refresh-dataset'));
    h.menu.setCanRefresh(false);
    assert.equal(h.Menu.current.getMenuItemById('refresh-dataset'), null);
});

test('menu.js: the popup shows the menu under the button on Windows and Linux, and prints in test mode', () => {
    const h = menuHarness('win32');
    h.menu.start();
    const a = h.newWindow();
    assert.equal(h.menu.popup(a.win, { left: 5, bottom: 30 }), true);
    assert.deepEqual(h.Menu.current.popups, [{ window: a.win, x: 5, y: 30 }]);
    const mac = menuHarness('darwin');
    mac.menu.start();
    assert.equal(mac.menu.popup(mac.newWindow().win, { left: 5, bottom: 30 }), false);
    const printed = [];
    const log = console.log;
    console.log = (line) => printed.push(line);
    try {
        const t = menuHarness('linux', { ANNZARRO_DESKTOP_MENU: 'print' });
        t.menu.start();
        assert.equal(t.menu.popup(t.newWindow().win, { left: 7, bottom: 9 }), true);
        assert.deepEqual(t.Menu.current.popups, []);
    } finally {
        console.log = log;
    }
    assert.deepEqual(printed, ['ANNZARRO_DESKTOP_MENU popup {"x":7,"y":9}']);
});

// ── Lifecycle, settings and the tray ─────────────────────────────────────

test('after the last window: macOS stays, Windows and Linux quit unless keep-running is on, a smoke run quits', () => {
    const after = (platform, keepRunning, smoke = false) => shell.afterAllClosed({ platform, keepRunning, smoke });
    assert.equal(after('darwin', false), 'stay');
    assert.equal(after('darwin', true), 'stay');
    for (const platform of ['win32', 'linux']) {
        assert.equal(after(platform, false), 'quit', platform);
        assert.equal(after(platform, true), 'stay', platform);
    }
    for (const platform of PLATFORMS) assert.equal(after(platform, true, true), 'quit', `${platform} smoke`);
});

test('the keep-running setting is off by default, and does not exist on macOS', () => {
    // version 2 of the file adds `version` and `dataDir` (settings-logic tests cover reading a version 1 file)
    assert.deepEqual(shell.normaliseShellSettings(null, 'win32'), { version: 2, keepRunning: false, keepRunningNotice: 'show', dataDir: null });
    assert.deepEqual(shell.normaliseShellSettings({ keepRunning: true }, 'linux'), { version: 2, keepRunning: true, keepRunningNotice: 'show', dataDir: null });
    assert.equal(shell.normaliseShellSettings({ keepRunning: true }, 'darwin').keepRunning, false);
    // only a real true counts, and junk is ignored
    assert.equal(shell.normaliseShellSettings({ keepRunning: 'yes' }, 'win32').keepRunning, false);
    assert.equal(shell.normaliseShellSettings('x', 'win32').keepRunning, false);
    assert.equal(shell.normaliseShellSettings({ keepRunningNotice: 'off' }, 'win32').keepRunningNotice, 'off');
    assert.equal(shell.normaliseShellSettings({ keepRunningNotice: 7 }, 'win32').keepRunningNotice, 'show');
});

test('the checkbox is in the File menu on Windows and Linux above Quit, and not on macOS', () => {
    for (const platform of ['win32', 'linux']) {
        const file = menuOf(platform, 'File');
        assert.deepEqual(file.slice(-2).map((i) => i.id), ['keep-running', 'quit'], platform);
        const box = file.at(-2);
        assert.deepEqual([box.type, box.checked, box.label, box.action], ['checkbox', false, 'Keep Running When the Window Is Closed', 'toggle-keep-running']);
        assert.equal(menuOf(platform, 'File', { keepRunning: true }).at(-2).checked, true);
        // always enabled: it needs no window
        assert.equal(shell.enabledById(tmpl(platform))['keep-running'], true);
    }
    assert.equal(menuOf('darwin', 'File').some((i) => i.id === 'keep-running'), false);
});

test('the tray shows only on Windows and Linux with keep-running on, and has the five entries', () => {
    assert.equal(shell.trayShown({ platform: 'win32', keepRunning: true }), true);
    assert.equal(shell.trayShown({ platform: 'linux', keepRunning: true }), true);
    assert.equal(shell.trayShown({ platform: 'linux', keepRunning: false }), false);
    assert.equal(shell.trayShown({ platform: 'darwin', keepRunning: true }), false);
    const items = shell.trayTemplate({ keepRunning: true });
    assert.deepEqual(items.filter((i) => i.label).map((i) => i.label),
        ['Open Window', 'Open in Browser', 'Settings...', 'Keep Running When the Window Is Closed', 'Quit AnnZarro']);
    assert.deepEqual(items.find((i) => i.id === 'tray-keep-running').checked, true);
    assert.equal(shell.trayTemplate({ keepRunning: false }).find((i) => i.id === 'tray-keep-running').checked, false);
    assert.equal(shell.trayIconFile('win32'), '16x16.png');
    assert.equal(shell.trayIconFile('linux'), '24x24.png');
    for (const f of ['16x16.png', '24x24.png']) {
        assert.ok(fs.existsSync(new URL(`../../desktop/electron/icons/${f}`, import.meta.url)), f);
    }
});

test('Quit asks once, and only when a browser was given access during this run', () => {
    const base = { platform: 'win32', keepRunning: false, windowsOpen: 1 };
    // no browser: never
    for (const via of ['quit', 'close']) assert.equal(shell.needsQuitPrompt({ ...base, browserUsed: false, via }), false);
    // Quit always asks
    for (const platform of PLATFORMS) assert.equal(shell.needsQuitPrompt({ ...base, platform, browserUsed: true, via: 'quit' }), true, platform);
    // closing: only the last window of a Windows or Linux app that ends with it
    assert.equal(shell.needsQuitPrompt({ ...base, browserUsed: true, via: 'close' }), true);
    assert.equal(shell.needsQuitPrompt({ ...base, platform: 'linux', browserUsed: true, via: 'close' }), true);
    assert.equal(shell.needsQuitPrompt({ ...base, windowsOpen: 2, browserUsed: true, via: 'close' }), false);
    assert.equal(shell.needsQuitPrompt({ ...base, keepRunning: true, browserUsed: true, via: 'close' }), false);
    assert.equal(shell.needsQuitPrompt({ ...base, platform: 'darwin', browserUsed: true, via: 'close' }), false);
    assert.deepEqual(shell.QUIT_PROMPT.buttons, ['Quit', 'Cancel']);
    assert.equal(shell.QUIT_PROMPT.detail, 'The view open in your browser will stop working.');
    assert.match(shell.KEEP_RUNNING_NOTICE.detail, /tray icon.*starting AnnZarro again.*Quit is in the menu/);
});

test('whenWindow resolves as soon as a window opens', async () => {
    const reg = createWindowRegistry();
    let done = false;
    const waiting = reg.whenWindow().then(() => { done = true; });
    await new Promise((r) => setImmediate(r));
    assert.equal(done, false);
    reg.add(new FakeWindow());
    await waiting;
    assert.equal(done, true);
    assert.equal(await reg.whenWindow(), true);
});

const { createTray } = require('../../desktop/electron/tray.js');

function trayHarness(platform, initial, env = {}) {
    const state = { keepRunning: initial };
    const made = [];
    const calls = [];
    class Tray extends EventEmitter {
        constructor(image) { super(); this.image = image; this.menu = null; this.destroyed = false; made.push(this); }
        setToolTip(t) { this.tip = t; }
        setContextMenu(m) { this.menu = m; }
        destroy() { this.destroyed = true; }
    }
    const Menu = { buildFromTemplate: (t) => ({ items: t }) };
    const nativeImage = { createFromPath: (p) => ({ path: p }) };
    const actions = {
        openWindow: () => calls.push('openWindow'),
        openInBrowser: () => calls.push('openInBrowser'),
        openSettings: () => calls.push('openSettings'),
        setKeepRunning: (on) => calls.push(['setKeepRunning', on]),
        quit: () => calls.push('quit'),
    };
    const log = { info() {}, warn() {}, error() {} };
    const tray = createTray({ Tray, Menu, nativeImage, iconDir: '/icons', log, platform, env, getKeepRunning: () => state.keepRunning, actions });
    return { tray, state, made, calls };
}
const settle = () => new Promise((r) => setImmediate(r));

test('tray.js: created while the setting is on, gone when it is off, never on macOS', () => {
    const h = trayHarness('win32', false);
    h.tray.sync();
    assert.equal(h.made.length, 0);
    h.state.keepRunning = true;
    h.tray.sync();
    assert.equal(h.made.length, 1);
    assert.equal(h.tray.shown, true);
    assert.equal(h.made[0].image.path, '/icons/16x16.png');
    h.tray.sync();   // the checkbox is refreshed, no second icon
    assert.equal(h.made.length, 1);
    h.state.keepRunning = false;
    h.tray.sync();
    assert.equal(h.made[0].destroyed, true);
    assert.equal(h.tray.shown, false);
    const mac = trayHarness('darwin', true);
    mac.tray.sync();
    assert.equal(mac.made.length, 0);
});

test('tray.js: under ANNZARRO_DESKTOP_MENU=print every sync prints what the packaged check reads, and otherwise nothing', () => {
    const lines = [];
    const original = console.log;
    console.log = (line) => lines.push(String(line));
    try {
        const quiet = trayHarness('linux', true);
        quiet.tray.sync();
        assert.deepEqual(lines, []);
        const h = trayHarness('linux', false, { ANNZARRO_DESKTOP_MENU: 'print' });
        h.tray.sync();
        h.state.keepRunning = true;
        h.tray.sync();
        h.state.keepRunning = false;
        h.tray.sync();
    } finally {
        console.log = original;
    }
    assert.deepEqual(lines.map((l) => l.replace('ANNZARRO_DESKTOP_TRAY ', '')).map(JSON.parse), [
        { want: false, shown: false, keepRunning: false },
        { want: true, shown: true, keepRunning: true },
        { want: false, shown: false, keepRunning: false },
    ]);
    assert.ok(lines.every((l) => l.startsWith('ANNZARRO_DESKTOP_TRAY ')));
});

test('tray.js: a click opens a window, and the menu runs its five actions', async () => {
    const h = trayHarness('linux', true);
    h.tray.sync();
    const icon = h.made[0];
    icon.emit('click');
    await settle();
    assert.deepEqual(h.calls, ['openWindow']);
    const byId = (id) => icon.menu.items.find((i) => i.id === id);
    byId('tray-open-window').click();
    byId('tray-open-in-browser').click();
    byId('tray-settings').click();
    byId('tray-keep-running').click({ checked: false });
    byId('tray-quit').click();
    await settle();
    assert.deepEqual(h.calls, ['openWindow', 'openWindow', 'openInBrowser', 'openSettings', ['setKeepRunning', false], 'quit']);
    assert.equal(byId('tray-keep-running').checked, true);
    h.state.keepRunning = false;
    h.tray.sync();
    assert.equal(h.made[0].destroyed, true);
});

test('menu.js: the keep-running checkbox calls the setting and follows it', async () => {
    const h = menuHarness('linux');
    h.menu.start();
    assert.equal(h.Menu.current.getMenuItemById('keep-running').checked, false);
    h.menu.setKeepRunning(true);
    assert.equal(h.Menu.current.getMenuItemById('keep-running').checked, true);
    h.menu.setKeepRunning(false);
    h.Menu.current.getMenuItemById('keep-running').click({ checked: true });
    await new Promise((r) => setImmediate(r));
    assert.deepEqual(h.calls.at(-1), ['setKeepRunning', true]);
});

test('the Settings secret goes only with the Settings window\'s requests to the app\'s own server', () => {
    const go = (url, from, secret = 'S') => shell.headersWithToken(url, SERVER, 'T', {}, secret, from);
    assert.equal(go(`${SERVER}/api/v1/admin/policy`, true)['X-AnnZarro-Settings'], 'S');
    assert.equal(go(`${SERVER}/api/v1/admin/policy`, true)['X-AnnZarro-Token'], 'T');
    assert.equal(go(`${SERVER}/api/v1/admin/policy`, false)['X-AnnZarro-Settings'], undefined, 'an app window gets none');
    assert.equal(go(`${SERVER}/api/v1/admin/policy`, false)['X-AnnZarro-Token'], 'T', 'but the run token');
    assert.equal(go('https://example.org/', true)['X-AnnZarro-Settings'], undefined, 'another origin gets none');
    assert.equal(go(`${SERVER}/`, true, null)['X-AnnZarro-Settings'], undefined, 'no secret, none sent');
    assert.equal(shell.headersWithToken(`${SERVER}/`, SERVER, 'T', {}, 'S')['X-AnnZarro-Settings'], undefined, 'default: not the Settings window');
});

test('main.js decides the Settings window by its webContents id', () => {
    const src = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    assert.match(src, /details\.webContentsId === win\.webContents\.id/);
});

// ── The token and Open in Browser ────────────────────────────────────────

const SERVER = 'http://127.0.0.1:39487';

test('the token goes to the app\'s own server and to no other origin', () => {
    const go = (url, headers) => shell.headersWithToken(url, SERVER, 'T', headers);
    assert.equal(go(`${SERVER}/api/v1/datasets`, { Accept: 'x' })['X-AnnZarro-Token'], 'T');
    assert.equal(go(`${SERVER}/`, {}).Accept, undefined);
    assert.equal(go(`${SERVER}/api`, { Accept: 'x' }).Accept, 'x', 'other headers stay');
    for (const other of ['http://127.0.0.1:39488/', 'http://localhost:39487/', 'https://127.0.0.1:39487/', 'https://example.org/', 'file:///x', 'not a url', 'http://127.0.0.1:39487.evil.org/']) {
        assert.equal(go(other, {})['X-AnnZarro-Token'], undefined, other);
    }
    // no token (no server yet) or no server: nothing added
    assert.equal(shell.headersWithToken(`${SERVER}/`, SERVER, null, {})['X-AnnZarro-Token'], undefined);
    assert.equal(shell.headersWithToken(`${SERVER}/`, null, 'T', {})['X-AnnZarro-Token'], undefined);
    // the caller's headers are not changed
    const mine = { A: '1' };
    go(`${SERVER}/`, mine);
    assert.deepEqual(mine, { A: '1' });
});

test('Open in Browser sends the view: path and query as next, the fragment kept, the ticket encoded', () => {
    const href = `${SERVER}/panels/x?dataset=a%20b&panel=1#v=eyJ4Ijoi%2B%3D`;
    const url = shell.enterUrl({ serverUrl: SERVER, ticket: 'a+b/c=', href });
    assert.equal(url, `${SERVER}/desktop/enter?t=a%2Bb%2Fc%3D&next=%2Fpanels%2Fx%3Fdataset%3Da%2520b%26panel%3D1#v=eyJ4Ijoi%2B%3D`);
    // what the server decodes is the path and query as they were
    const parsed = new URL(url);
    assert.equal(parsed.searchParams.get('next'), '/panels/x?dataset=a%20b&panel=1');
    assert.equal(parsed.searchParams.get('t'), 'a+b/c=');
    assert.equal(parsed.hash, '#v=eyJ4Ijoi%2B%3D');
});

test('Open in Browser with no window, another origin or a broken address opens the bare address', () => {
    const bare = `${SERVER}/desktop/enter?t=T&next=%2F`;
    assert.equal(shell.enterUrl({ serverUrl: SERVER, ticket: 'T', href: null }), bare);
    assert.equal(shell.enterUrl({ serverUrl: SERVER, ticket: 'T', href: 'https://example.org/a#b' }), bare);
    assert.equal(shell.enterUrl({ serverUrl: SERVER, ticket: 'T', href: 'file:///x/loading.html' }), bare);
    assert.equal(shell.enterUrl({ serverUrl: SERVER, ticket: 'T', href: 'nonsense' }), bare);
    assert.equal(shell.enterUrl({ serverUrl: SERVER, ticket: 'T', href: `${SERVER}/` }), bare);
});

test('the next the server would refuse is never sent: one leading slash, no backslash', () => {
    for (const href of [`${SERVER}//evil.org/x`, `${SERVER}/a\\b`, `${SERVER}/a?x=\\y`]) {
        const { next } = shell.viewTarget(href, SERVER);
        assert.ok(next.startsWith('/') && !next.startsWith('//') && !next.includes('\\'), `${href} -> ${next}`);
    }
    assert.equal(shell.viewTarget(`${SERVER}//evil.org/x`, SERVER).next, '/');
    // the routes are the server's (annzarro/server/request_token.py)
    assert.equal(shell.TICKET_PATH, '/api/v1/desktop/browser-ticket');
    assert.equal(shell.ENTER_PATH, '/desktop/enter');
    assert.equal(shell.TOKEN_HEADER, 'X-AnnZarro-Token');
});

test('main.js keeps the secret out of the command line and the log, and sends it only through the guarded paths', () => {
    const src = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    // the environment, not the arguments, carries it
    assert.match(src, /stateLogic\.serverEnv\(instanceId, token, settingsToken\)/);
    // no log call names a token or a ticket variable
    for (const line of src.split('\n').filter((l) => /log\.(info|warn|error)\(/.test(l))) {
        assert.ok(!/\b(token|serverToken|ticket)\b/.test(line), line.trim());
    }
    // every request main makes to the server goes through serverFetch, except the two probes that name their header themselves
    const raw = src.split('\n').filter((l) => /\bfetch\(/.test(l) && !/serverFetch\(|function serverFetch|return fetch\(url, \{ \.\.\.init/.test(l));
    assert.equal(raw.length, 2, raw.join('\n'));
});

test('the dialog print switch prints the prompt only when asked to', () => {
    assert.equal(shell.printedDialog({ ANNZARRO_DESKTOP_DIALOG: 'print' }, 'quit-browser-prompt'), 'ANNZARRO_DESKTOP_DIALOG quit-browser-prompt');
    for (const env of [{}, { ANNZARRO_DESKTOP_DIALOG: '' }, { ANNZARRO_DESKTOP_DIALOG: '1' }, { ANNZARRO_DESKTOP_DIALOG: 'PRINT' }, null, undefined]) {
        assert.equal(shell.printedDialog(env, 'quit-browser-prompt'), null);
    }
});

test('File > Agents... is there only when agents are on (M3-CONTRACT 10.4)', () => {
    for (const platform of ['darwin', 'win32', 'linux']) {
        const off = shell.fileMenuItems({ platform, hasWindow: true, recents: [] });
        assert.equal(off.some((i) => i.id === 'agents'), false, platform);
        const file = shell.menuTemplate({ platform, hasWindow: true, recents: [], agents: true }).find((i) => i.label === 'File').submenu;
        const item = file.find((i) => i.id === 'agents');
        assert.deepEqual([item.label, item.action, item.opens], ['Agents…', 'open-agents', true], platform);
        const at = file.indexOf(item);
        assert.equal(file[at + 1].type, 'separator', platform);
        assert.notEqual(file[at - 1].id, 'agents', platform);
    }
});

test('a log file counts as inside a test profile only when it lies below it', () => {
    assert.equal(shell.logInsideProfile('/t/profile', '/t/profile/logs/main.log'), true);
    assert.equal(shell.logInsideProfile('/t/profile/', '/t/profile/logs/main.log'), true);
    assert.equal(shell.logInsideProfile('C:\\t\\p', 'C:\\t\\p\\logs\\main.log'), true);
    assert.equal(shell.logInsideProfile('/t/profile', '/Users/u/Library/Logs/AnnZarro/main.log'), false);
    assert.equal(shell.logInsideProfile('/t/profile', '/t/profile-other/logs/main.log'), false);
    assert.equal(shell.logInsideProfile('', '/x/main.log'), false);
    assert.equal(shell.logInsideProfile('/t/profile', undefined), false);
});

test('main.js points both electron-log generations, the logs path and the default data folder at a test profile', () => {
    const src = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    assert.match(src, /resolvePathFn = /);
    assert.match(src, /transports\.file\.resolvePath = /);
    assert.match(src, /setPath\('logs'/);
    assert.match(src, /logInsideProfile\(PROFILE_DIR/);
    assert.match(src, /home: shellLogic\.profileHome\(\{ profileDir: PROFILE_DIR, home: os\.homedir\(\), realHome: realHomeDir\(\)/);
});

// ── reopenAction ─────────────────────────────────────────────────────────

const win = (id, extra = {}) => ({ id, minimised: false, visible: true, focused: false, ...extra });

test('a reopen with no window opens one', () => {
    assert.deepEqual(shell.reopenAction({ windows: [] }), { action: 'new' });
});

test('a reopen with only Settings or About open raises that window, and never opens another', () => {
    assert.deepEqual(shell.reopenAction({ windows: [], auxFocused: 'settings' }), { action: 'aux', which: 'settings', steal: true });
    assert.deepEqual(shell.reopenAction({ windows: [win(1)], auxFocused: 'about' }), { action: 'aux', which: 'about', steal: true });
});

test('a reopen restores and raises a minimised last used window, taking the focus on purpose', () => {
    assert.deepEqual(
        shell.reopenAction({ windows: [win(2, { minimised: true, visible: false })] }),
        { action: 'raise', id: 2, restore: true, steal: true },
    );
});

test('a reopen shows a hidden window and raises a visible one that is behind other apps', () => {
    assert.deepEqual(shell.reopenAction({ windows: [win(1, { visible: false })] }), { action: 'raise', id: 1, restore: false, steal: true });
    assert.deepEqual(shell.reopenAction({ windows: [win(1)] }), { action: 'raise', id: 1, restore: false, steal: true });
});

test('a reopen leaves a window the user minimised on purpose while another one is visible', () => {
    const windows = [win(3, { minimised: true, visible: false }), win(1), win(2)];
    assert.deepEqual(shell.reopenAction({ windows }), { action: 'raise', id: 1, restore: false, steal: true });
});

test('a reopen takes the last used window when every window is minimised or hidden', () => {
    const windows = [win(4, { minimised: true, visible: false }), win(5, { visible: false })];
    assert.deepEqual(shell.reopenAction({ windows }), { action: 'raise', id: 4, restore: true, steal: true });
});

test('a reopen raises the window that already has the focus, which may be out of sight, and never does nothing', () => {
    const windows = [win(1), win(2, { focused: true, visible: false })];
    assert.deepEqual(shell.reopenAction({ windows }), { action: 'raise', id: 2, restore: false, steal: true });
});

test('a reopen with a dialog up brings the app forward and changes no window', () => {
    assert.deepEqual(shell.reopenAction({ windows: [win(1)], dialogOpen: true }), { action: 'app', steal: true, id: null });
    assert.deepEqual(shell.reopenAction({ windows: [win(1, { focused: true }), win(2, { minimised: true, visible: false })], dialogOpen: true }), { action: 'app', steal: true, id: null });
    assert.deepEqual(shell.reopenAction({ windows: [], dialogOpen: true }), { action: 'app', steal: true, id: null });
    assert.deepEqual(shell.reopenAction({ windows: [win(1)], dialogOpen: true, auxFocused: 'settings' }), { action: 'app', steal: true, id: null });
});

test('a reopen with a dialog up restores a window when the dialog could not be reached otherwise', () => {
    const gone = { minimised: true, visible: false };
    // every window minimised: the last used returns
    assert.deepEqual(shell.reopenAction({ windows: [win(4, gone), win(5, gone)], dialogOpen: true }), { action: 'raise', id: 4, restore: true, steal: true });
    // the dialog is a sheet of a minimised window while another one is on screen: that parent returns
    assert.deepEqual(shell.reopenAction({ windows: [win(1), win(2, gone)], dialogOpen: true, dialogParentId: 2 }), { action: 'raise', id: 2, restore: true, steal: true });
    // a sheet of a window that is on screen changes nothing
    assert.deepEqual(shell.reopenAction({ windows: [win(1), win(2, gone)], dialogOpen: true, dialogParentId: 1 }), { action: 'app', steal: true, id: 1 });
});

test('main.js sends activate and second-instance through the reopen decision, with the focus stolen only there', () => {
    const src = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    assert.match(src, /app\.on\('activate', \(\) => reopenApp\(\)\)/);
    assert.match(src, /shellLogic\.reopenAction\(/);
    assert.equal((src.match(/steal: true/g) || []).length, 1);
});

test('the registry lists its windows, last used first', () => {
    const made = [];
    const mk = () => { const w = new EventEmitter(); w.webContents = {}; w.isDestroyed = () => false; made.push(w); return w; };
    const reg = createWindowRegistry();
    const [a, b] = [reg.add(mk()), reg.add(mk())];
    assert.deepEqual(reg.ordered().map((e) => e.id), [a.id, b.id]);
    made[1].emit('focus');
    assert.deepEqual(reg.ordered().map((e) => e.id), [b.id, a.id]);
});

test('main.js counts every dialog of the app, also those that throw at once', () => {
    const src = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    // the count rises only after the call returned, so a call that throws leaves nothing counted
    assert.ok(src.indexOf('const pending = original(...args)') < src.indexOf('openDialogs.push(token)'));
    // updates.js and dataset-open.js are given the very dialog object that is wrapped, and call its methods at call time
    for (const file of ['updates.js', 'dataset-open.js']) {
        const mod = fs.readFileSync(new URL(`../../desktop/electron/${file}`, import.meta.url), 'utf8');
        assert.match(mod, /const \{[^}]*\bdialog\b[^}]*\} = deps;/);
        assert.doesNotMatch(mod, /require\('electron'\)/);
    }
    assert.match(src, /createUpdater\(\{\s*app, dialog,/);
    assert.match(src, /createDatasetOpener\(\{\s*app, dialog,/);
});

test('after a reopen the app-level focus is for macOS only, and a waiting dialog is reached through its parent elsewhere', () => {
    const raise = { action: 'raise', id: 1, restore: false, steal: true };
    const aux = { action: 'aux', which: 'settings', steal: true };
    const app = (id) => ({ action: 'app', steal: true, id });
    for (const decision of [raise, aux, { action: 'new' }, app(1), app(null)]) {
        assert.deepEqual(shell.reopenFocus({ platform: 'darwin', decision }), { appFocus: 'steal', windowId: null });
    }
    for (const platform of ['win32', 'linux']) {
        // app.focus() would focus the first window and undo the raise of Settings or the last used window
        for (const decision of [raise, aux, { action: 'new' }]) {
            assert.deepEqual(shell.reopenFocus({ platform, decision }), { appFocus: null, windowId: null });
        }
        assert.deepEqual(shell.reopenFocus({ platform, decision: app(7) }), { appFocus: null, windowId: 7 });
        assert.deepEqual(shell.reopenFocus({ platform, decision: app(null) }), { appFocus: 'plain', windowId: null });
    }
});

test('a dialog up with a known parent names it in the decision', () => {
    assert.deepEqual(shell.reopenAction({ windows: [win(1), win(2)], dialogOpen: true, dialogParentId: 2 }), { action: 'app', steal: true, id: 2 });
    assert.deepEqual(shell.reopenAction({ windows: [win(1)], dialogOpen: true }), { action: 'app', steal: true, id: null });
});

test('a test profile stands for the home only while the home is the account\'s real one', () => {
    const p = (home, realHome, platform = 'linux') => shell.profileHome({ profileDir: '/t/profile', home, realHome, platform });
    assert.equal(p('/Users/u', '/Users/u'), '/t/profile');
    assert.equal(p('/Users/u/', '/Users/u'), '/t/profile');
    // a test's own scratch HOME stays
    assert.equal(p('/tmp/scratch-home', '/Users/u'), '/tmp/scratch-home');
    // no profile, or no way to tell the real home: the home as it is
    assert.equal(shell.profileHome({ profileDir: null, home: '/Users/u', realHome: '/Users/u', platform: 'linux' }), '/Users/u');
    assert.equal(p('/Users/u', null), '/Users/u');
    // Windows: case and separators do not tell two homes apart
    assert.equal(p('C:\\Users\\U', 'c:/users/u', 'win32'), '/t/profile');
    assert.equal(p('C:\\Temp\\scratch', 'C:\\Users\\u', 'win32'), 'C:\\Temp\\scratch');
    // macOS paths differ by case on a case-sensitive volume
    assert.equal(p('/users/u', '/Users/u', 'darwin'), '/users/u');
});

test('the desktop guide names every item of the File menu, Agents included', () => {
    const guide = fs.readFileSync(new URL('../../../docs/getting-started/desktop-app.md', import.meta.url), 'utf8').replaceAll('…', '...');
    for (const platform of ['darwin', 'win32', 'linux']) {
        const file = shell.menuTemplate({ platform, hasWindow: true, hasDataset: true, recents: [], agents: true }).find((i) => i.label === 'File').submenu;
        const labels = file.filter((i) => i.label).map((i) => i.label.replace('…', '...').replace('&&', '&'));
        assert.deepEqual(labels.filter((label) => !guide.includes(`**${label}**`)), [], platform);
    }
});
