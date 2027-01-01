import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';

import { BACK_SENTENCE, backKey, fixBackSentence, withBackHint, withoutEntry } from '../../../static/js/utils/back-hint.js';

const require = createRequire(import.meta.url);
const nav = require('../../desktop/electron/nav-logic.js');
const shell = require('../../desktop/electron/shell-logic.js');
const { createNav } = require('../../desktop/electron/nav-window.js');

const SERVER = 'http://127.0.0.1:5173';
const e = (url) => ({ url });
const APP = `${SERVER}/`;
const LOADING = 'file:///app/loading.html';

test('an app page is the server\'s origin outside /desktop/', () => {
    assert.ok(nav.isAppUrl(`${SERVER}/`, SERVER));
    assert.ok(nav.isAppUrl(`${SERVER}/?dataset_path=%2Fd#v=1`, SERVER));
    assert.ok(!nav.isAppUrl(LOADING, SERVER));
    assert.ok(!nav.isAppUrl('about:blank', SERVER));
    assert.ok(!nav.isAppUrl(`${SERVER}/desktop/enter?t=x`, SERVER));
    assert.ok(!nav.isAppUrl(`${SERVER}/desktop/settings`, SERVER));
    assert.ok(!nav.isAppUrl('http://127.0.0.1:5174/', SERVER));
    assert.ok(!nav.isAppUrl('https://127.0.0.1:5173/', SERVER));
    assert.ok(!nav.isAppUrl('https://example.org/', SERVER));
    assert.ok(!nav.isAppUrl('not a url', SERVER));
    assert.ok(!nav.isAppUrl(`${SERVER}/`, null));
});

test('Back and Forward move only between app pages', () => {
    const entries = [e(LOADING), e(APP), e(`${SERVER}/?a=1`), e(`${SERVER}/?a=2`)];
    assert.deepEqual(nav.navState(entries, 0, SERVER), { canBack: false, canForward: false }, 'on the loading page');
    assert.deepEqual(nav.navState(entries, 1, SERVER), { canBack: false, canForward: true }, 'the first app page: the loading page is no Back');
    assert.deepEqual(nav.navState(entries, 2, SERVER), { canBack: true, canForward: true });
    assert.deepEqual(nav.navState(entries, 3, SERVER), { canBack: true, canForward: false });
});

test('Back never goes to the error page, about:blank, /desktop/enter or another origin', () => {
    for (const other of ['file:///app/error.html', 'about:blank', `${SERVER}/desktop/enter?t=1`, 'http://127.0.0.1:9/', 'https://example.org/']) {
        const entries = [e(other), e(APP), e(other)];
        assert.deepEqual(nav.navState(entries, 1, SERVER), { canBack: false, canForward: false }, other);
    }
    // standing on a page that is not the app's, nothing moves either
    assert.deepEqual(nav.navState([e(APP), e('file:///app/error.html')], 1, SERVER), { canBack: false, canForward: false });
});

test('bad input answers false', () => {
    assert.equal(nav.canStep(null, 0, -1, SERVER), false);
    assert.equal(nav.canStep([e(APP)], 0, -1, SERVER), false);
    assert.equal(nav.canStep([e(APP), e(APP)], 1, 0, SERVER), false);
    assert.equal(nav.canStep([e(APP), e(APP)], undefined, -1, SERVER), false);
});

// ── the menu ────────────────────────────────────────────────────────────

const flat = (items) => items.flatMap((i) => [i, ...(i.submenu ? flat(i.submenu) : [])]);

test('the View menu leads with Back and Forward, with the platform\'s keys', () => {
    for (const platform of ['darwin', 'win32', 'linux']) {
        const view = shell.menuTemplate({ platform, hasWindow: true, recents: [] }).find((i) => i.label === 'View').submenu;
        assert.deepEqual(view.slice(0, 2).map((i) => i.label), ['Back', 'Forward'], platform);
        const keys = platform === 'darwin' ? ['Cmd+[', 'Cmd+]'] : ['Alt+Left', 'Alt+Right'];
        assert.deepEqual(view.slice(0, 2).map((i) => i.accelerator), keys, platform);
        assert.deepEqual(view.slice(0, 2).map((i) => i.action), ['nav-back', 'nav-forward']);
        assert.equal(nav.backKey(platform), keys[0]);
        assert.equal(backKey(platform), keys[0], 'the page names the same key');
        const all = flat(shell.menuTemplate({ platform, recents: [] }));
        const accelerators = all.map((i) => i.accelerator).filter(Boolean);
        assert.equal(new Set(accelerators).size, accelerators.length, `${platform}: no accelerator twice`);
        const ids = all.map((i) => i.id).filter(Boolean);
        assert.equal(new Set(ids).size, ids.length, `${platform}: no id twice`);
    }
});

test('Back and Forward are enabled only where there is somewhere to go, and with a window', () => {
    const flags = (state) => shell.enabledById(shell.menuTemplate({ platform: 'linux', recents: [], ...state }));
    assert.equal(flags({ hasWindow: true })['go-back'], false);
    assert.equal(flags({ hasWindow: true, canBack: true })['go-back'], true);
    assert.equal(flags({ hasWindow: true, canBack: true })['go-forward'], false);
    assert.equal(flags({ hasWindow: true, canForward: true })['go-forward'], true);
    assert.equal(flags({ hasWindow: false, canBack: true, canForward: true })['go-back'], false, 'no window, no Back');
});

// ── the I/O wrapper, with a fake window ─────────────────────────────────

function fakeEntry(urls, index) {
    const wc = new EventEmitter();
    const history = { entries: urls.map(e), index, gone: [] };
    wc.isDestroyed = () => false;
    wc.navigationHistory = {
        getAllEntries: () => history.entries,
        getActiveIndex: () => history.index,
        length: () => history.entries.length,
        goToIndex: (i) => { history.gone.push(i); history.index = i; },
    };
    const win = new EventEmitter();
    win.isDestroyed = () => false;
    return { entry: { id: 1, win, webContents: wc }, history };
}

test('go() moves one entry, only inside the app, and the window events drive it', () => {
    const { entry, history } = fakeEntry([LOADING, APP, `${SERVER}/?a=1`], 2);
    let changes = 0;
    const n = createNav({ registry: {}, getServerUrl: () => SERVER, log: { debug() {} }, onChange: () => { changes += 1; } });
    n.attach(entry);
    assert.deepEqual(n.state(entry), { canBack: true, canForward: false });
    assert.equal(n.go(entry, -1), true);
    assert.deepEqual(history.gone, [1]);
    assert.equal(n.go(entry, -1), false, 'the loading page is not a place Back goes to');
    entry.win.emit('app-command', {}, 'browser-forward');
    assert.deepEqual(history.gone, [1, 2], 'the mouse\'s forward button');
    entry.win.emit('app-command', {}, 'browser-backward');
    entry.win.emit('app-command', {}, 'media-play');
    assert.deepEqual(history.gone, [1, 2, 1]);
    entry.win.emit('swipe', {}, 'up');
    assert.deepEqual(history.gone, [1, 2, 1]);
    entry.webContents.emit('did-navigate-in-page');
    assert.ok(changes >= 1, 'a pushState updates the menu');
});

test('settle() waits for a pushState in flight, then answers', async () => {
    const { entry, history } = fakeEntry([LOADING, APP], 1);
    const n = createNav({ registry: {}, getServerUrl: () => SERVER, log: { debug() {} } });
    setTimeout(() => { history.entries.push(e(`${SERVER}/?a=1`)); history.index = 2; }, 50);
    assert.deepEqual(await n.settle(entry, 3), { canBack: true, canForward: false });
});

test('main.js and the preload wire it; the new modules are packaged', () => {
    const pkg = JSON.parse(fs.readFileSync(new URL('../../desktop/electron/package.json', import.meta.url), 'utf8'));
    assert.ok(pkg.build.files.includes('nav-logic.js') && pkg.build.files.includes('nav-window.js'));
    const main = fs.readFileSync(new URL('../../desktop/electron/main.js', import.meta.url), 'utf8');
    assert.match(main, /nav\.attach\(entry\)/);
    assert.match(main, /'app:navState'/);
    const pre = fs.readFileSync(new URL('../../desktop/electron/preload.js', import.meta.url), 'utf8');
    assert.match(pre, /navState/);
});

// ── the notices ─────────────────────────────────────────────────────────

test('a notice promises Back only when there is an earlier entry, and names the key in the app', () => {
    const msg = `Link opened here. ${BACK_SENTENCE}`;
    assert.equal(fixBackSentence(msg, { canBack: true }), msg, 'a browser keeps Back');
    assert.equal(fixBackSentence(msg, { canBack: false }), 'Link opened here.');
    assert.equal(fixBackSentence(msg, { canBack: true, platform: 'darwin' }), 'Link opened here. Back (Cmd+[) returns to the view you had.');
    assert.equal(fixBackSentence(msg, { canBack: true, platform: 'win32' }), 'Link opened here. Back (Alt+Left) returns to the view you had.');
    assert.equal(fixBackSentence(msg, { canBack: false, platform: 'darwin' }), 'Link opened here.');
    assert.equal(fixBackSentence(BACK_SENTENCE, { canBack: false }), '');
    assert.equal(fixBackSentence('Nothing to say.', { canBack: false }), 'Nothing to say.');
    assert.equal(fixBackSentence(`${BACK_SENTENCE} It has 9 panels.`, { canBack: false }), 'It has 9 panels.');
});

test('a view opened without data promises a reload, and only where the address holds the view before it', async () => {
    const at = (search, extra) => ({ location: { search }, history: { length: 3 }, document: { documentElement: { hasAttribute: () => false } }, ...extra });
    const msg = `Link opened here. ${BACK_SENTENCE} It has 30 panels.`, own = at('?dataset_path=in.zarr');
    assert.equal(withoutEntry(msg, own), 'Link opened here. Reload the page to return to the view you had. It has 30 panels.');
    assert.equal(await withBackHint(withoutEntry(msg, own), own), withoutEntry(msg, own), 'and nothing of Back is put to it');
    assert.equal(withoutEntry(msg, at('')), 'Link opened here. It has 30 panels.');
});

test('withBackHint asks the app in the desktop shell and the page\'s history in a browser', async () => {
    const win = (desktop, extra) => ({
        document: { documentElement: { hasAttribute: (a) => desktop && a === 'data-desktop' } },
        history: { length: 3 }, ...extra,
    });
    const msg = `Done. ${BACK_SENTENCE}`;
    let asked = null;
    const app = win(true, { api: { platform: 'darwin', navState: async (n) => { asked = n; return { canBack: true, canForward: false }; } } });
    assert.equal(await withBackHint(msg, app), 'Done. Back (Cmd+[) returns to the view you had.');
    assert.equal(asked, 3, 'the page sends its history length');
    const none = win(true, { api: { platform: 'linux', navState: async () => ({ canBack: false }) } });
    assert.equal(await withBackHint(msg, none), 'Done.');
    const broken = win(true, { api: { platform: 'linux', navState: async () => { throw new Error('x'); } } });
    assert.equal(await withBackHint(msg, broken), 'Done.');
    assert.equal(await withBackHint(msg, win(false, { navigation: { canGoBack: true } })), msg);
    assert.equal(await withBackHint(msg, win(false, { navigation: { canGoBack: false } })), 'Done.');
    assert.equal(await withBackHint(msg, win(false, {})), msg, 'no Navigation API: history length decides');
    assert.equal(await withBackHint(msg, { ...win(false, {}), history: { length: 1 } }), 'Done.');
});
