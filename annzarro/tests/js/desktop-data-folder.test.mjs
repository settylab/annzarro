// The desktop data folder (desktop/electron/data-folder-logic.js and its wiring): the launch order, the change flow with its
// cancels, the no-argument rule of the bridge, and the error page's button.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const require = createRequire(import.meta.url);
const df = require('../../desktop/electron/data-folder-logic.js');
const src = (name) => fs.readFileSync(new URL(`../../desktop/electron/${name}`, import.meta.url), 'utf8');

const VAR = 'ANNZARRO_DESKTOP_DATA_DIR';
const resolve = (over) => df.resolveDataDir({ env: {}, stored: null, exists: () => true, home: '/home/a', ...over });

// ── launch: variable, stored, default ────────────────────────────────────

test('resolveDataDir: the variable wins, then the stored folder, then the default', () => {
    assert.deepEqual(resolve({ env: { [VAR]: '/v' }, stored: '/s' }), { dir: '/v', source: 'env', fellBack: null });
    assert.deepEqual(resolve({ stored: '/s' }), { dir: '/s', source: 'stored', fellBack: null });
    assert.deepEqual(resolve({}), { dir: path.join('/home/a', 'annzarro-data'), source: 'default', fellBack: null });
    // an empty variable is no variable
    assert.equal(resolve({ env: { [VAR]: '' }, stored: '/s' }).source, 'stored');
});

test('resolveDataDir: a stored folder that is gone falls back to the default and is named once', () => {
    const r = resolve({ stored: '/gone', exists: (d) => d !== '/gone' });
    assert.deepEqual(r, { dir: path.join('/home/a', 'annzarro-data'), source: 'default', fellBack: '/gone' });
    // the variable still wins over a missing stored folder, and then there is nothing to report
    assert.deepEqual(resolve({ env: { [VAR]: '/v' }, stored: '/gone', exists: () => false }), { dir: '/v', source: 'env', fellBack: null });
    assert.match(df.missingText('/gone').detail, /\/gone was not found/);
});

// ── a chosen folder must be readable ─────────────────────────────────────

test('checkFolder: a readable folder passes; a missing path, a file and an unreadable folder get a sentence', () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'azdf-'));
    try {
        const file = path.join(dir, 'f.txt');
        fs.writeFileSync(file, 'x');
        assert.deepEqual(df.checkFolder(fs, dir), { ok: true });
        assert.match(df.checkFolder(fs, path.join(dir, 'nope')).error, /does not exist/);
        assert.match(df.checkFolder(fs, file).error, /not a folder/);
        const locked = { statSync: () => ({ isDirectory: () => true }), opendirSync: () => { throw new Error('EACCES'); } };
        assert.match(df.checkFolder(locked, '/x').error, /cannot read that folder/);
    } finally {
        fs.rmSync(dir, { recursive: true, force: true });
    }
});

// ── the change flow ──────────────────────────────────────────────────────

function flow(over = {}) {
    const calls = [];
    let stored = '/old';
    const deps = {
        fixed: false, current: '/cur', serverRunning: true,
        chooseFolder: async () => { calls.push('choose'); return '/new'; },
        check: () => { calls.push('check'); return { ok: true }; },
        confirmChange: async () => { calls.push('confirm'); return true; },
        flush: async () => { calls.push('flush'); },
        getStored: () => stored,
        store: (d) => { calls.push(`store ${d}`); stored = d; },
        restart: async () => { calls.push('restart'); },
        ...over,
    };
    return { run: () => df.changeDataFolder(deps), calls, stored: () => stored };
}

test('changeDataFolder: confirmed, it flushes, stores, then restarts, in that order', async () => {
    const f = flow();
    assert.deepEqual(await f.run(), { ok: true, dataDir: '/new' });
    assert.deepEqual(f.calls, ['choose', 'check', 'confirm', 'flush', 'store /new', 'restart']);
});

test('changeDataFolder: a cancel at the dialog or at the confirmation changes nothing', async () => {
    const a = flow({ chooseFolder: async () => null });
    assert.deepEqual(await a.run(), { ok: true, cancelled: true });
    assert.deepEqual(a.calls, []);
    const b = flow({ confirmChange: async () => false });
    assert.deepEqual(await b.run(), { ok: true, cancelled: true });
    assert.equal(b.calls.some((c) => /flush|store|restart/.test(c)), false);
    assert.equal(b.stored(), '/old');
});

test('changeDataFolder: an unreadable folder is refused with a sentence before any question; the variable refuses first', async () => {
    const a = flow({ check: () => ({ ok: false, error: 'AnnZarro cannot read that folder. Choose another one.' }) });
    assert.deepEqual(await a.run(), { ok: false, error: 'AnnZarro cannot read that folder. Choose another one.' });
    assert.equal(a.calls.includes('confirm'), false);
    const b = flow({ fixed: true });
    assert.deepEqual(await b.run(), { ok: false, error: 'The data folder is set by ANNZARRO_DESKTOP_DATA_DIR.' });
    assert.deepEqual(b.calls, [], 'no dialog opens');
});

test('changeDataFolder: the folder in use needs no restart, unless the server is down (the error page)', async () => {
    const same = flow({ chooseFolder: async () => '/cur' });
    assert.deepEqual(await same.run(), { ok: true, unchanged: true });
    assert.equal(same.calls.includes('restart'), false);
    const down = flow({ chooseFolder: async () => '/cur', serverRunning: false });
    assert.deepEqual(await down.run(), { ok: true, dataDir: '/cur' });
    assert.ok(down.calls.includes('restart'));
});

test('changeDataFolder: a restart that fails puts the old folder back and starts on it; an unwritable settings file restarts nothing', async () => {
    let restarts = 0;
    const f = flow({ restart: async () => { restarts += 1; if (restarts === 1) throw new Error('no server'); } });
    const r = await f.run();
    assert.equal(r.ok, false);
    assert.match(r.error, /could not start with that folder: no server/);
    assert.equal(f.stored(), '/old');
    assert.equal(restarts, 2);
    const g = flow({ store: () => { throw new Error('disk full'); } });
    const s = await g.run();
    assert.match(s.error, /could not be saved: disk full/);
    assert.equal(g.calls.includes('restart'), false);
});

test('printedAnswers: only under ANNZARRO_DESKTOP_DIALOG=print; the folder from a variable, the confirmation yes unless no', () => {
    assert.equal(df.printedAnswers({}), null);
    assert.equal(df.printedAnswers({ ANNZARRO_DESKTOP_DATA_FOLDER: '/x' }), null);
    assert.deepEqual(df.printedAnswers({ ANNZARRO_DESKTOP_DIALOG: 'print' }), { folder: null, confirm: true });
    assert.deepEqual(df.printedAnswers({ ANNZARRO_DESKTOP_DIALOG: 'print', ANNZARRO_DESKTOP_DATA_FOLDER: '/x' }), { folder: '/x', confirm: true });
    assert.equal(df.printedAnswers({ ANNZARRO_DESKTOP_DIALOG: 'print', ANNZARRO_DESKTOP_DATA_FOLDER: '/x', ANNZARRO_DESKTOP_DATA_FOLDER_CONFIRM: 'no' }).confirm, false);
});

// ── wiring: no argument, the error page, the placeholder gone ────────────

test('the page can never name a path: the bridge, the handlers and the flow take no argument', () => {
    assert.match(src('settings-preload.js'), /chooseDataFolder: action\('settings:chooseDataFolder'\)/);
    assert.match(src('settings-preload.js'), /const action = \(channel\) => \(\) => ipcRenderer\.invoke\(channel\)/);
    assert.match(src('preload.js'), /chooseDataFolder: \(\) => ipcRenderer\.invoke\('app:chooseDataFolder'\)/);
    const main = src('main.js');
    assert.match(main, /chooseDataFolder: async \(\) => \{/);
    assert.match(main, /handleFromWindow\('app:chooseDataFolder', \{ error: 'Unknown window' \}, async \(entry\) => \{/);
    assert.match(main, /async function changeDataFolder\(parent\)/);
    assert.equal(/not available yet/.test(main), false, 'E1 placeholder removed');
    assert.equal(/dataDirNote/.test(main), false);
    assert.ok(JSON.parse(src('package.json')).build.files.includes('data-folder-logic.js'));
});

test('main.js resolves the folder at launch through data-folder-logic and tells about a missing stored folder', () => {
    const main = src('main.js');
    assert.match(main, /dataFolder\.resolveDataDir\(\{ env: process\.env, stored: shellSettings\.dataDir/);
    assert.match(main, /tellMissingDataFolder\(\)/);
    assert.match(main, /dataDirFixed: Boolean\(process\.env\[dataFolder\.ENV_VAR\]\)/);
});

test('error.html: Choose Data Folder... beside Retry calls window.api.chooseDataFolder() and shows a refusal', () => {
    const html = src('error.html');
    const actions = html.slice(html.indexOf('<div class="actions">'), html.indexOf('</div>', html.indexOf('<div class="actions">')));
    assert.ok(actions.indexOf('id="restartBtn"') < actions.indexOf('id="dataFolderBtn"'), 'beside Retry, after it');
    assert.match(actions, /Choose Data Folder…/);
    assert.match(html, /getElementById\('dataFolderBtn'\)\.addEventListener\('click'/);
    assert.match(html, /window\.api\.chooseDataFolder\(\)/);
    assert.match(html, /result\.error/);
    assert.match(html, /Data folder: \$\{appInfo\.appDataPath\}/);
});
