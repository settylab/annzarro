import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { EventEmitter } from 'node:events';

const require = createRequire(import.meta.url);
const shell = require('../../desktop/electron/shell-logic.js');
const { createWindowRegistry, leavePage } = require('../../desktop/electron/windows.js');

// ── routeOpen ────────────────────────────────────────────────────────────

const route = (windows, targetId, path, platform = 'linux') => shell.routeOpen({ windows, targetId, path, platform });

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
