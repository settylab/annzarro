// A stale ./contract.json left in the electron directory (by a build script of an earlier version) must not shadow the repo's contract
// in a source checkout: the repo path is read first, and the file beside contract.js serves only a packaged app, where the repo path is absent.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const ELECTRON = path.join(ROOT, 'annzarro/desktop/electron');
const REPO = path.join(ROOT, 'static/js/agents/contract.json');

function load(dir) {
    const run = spawnSync(process.execPath, ['-e', `process.stdout.write(JSON.stringify(require(${JSON.stringify(path.join(dir, 'contract.js'))})))`], { encoding: 'utf8' });
    assert.equal(run.status, 0, run.stderr);
    return JSON.parse(run.stdout);
}

test('a stale contract.json beside contract.js does not shadow the repo contract in a source checkout', () => {
    const stray = path.join(ELECTRON, 'contract.json');
    assert.ok(!fs.existsSync(stray), 'a stray contract.json is in the electron directory; delete it');
    fs.writeFileSync(stray, JSON.stringify({ stale: true }));
    try {
        assert.deepEqual(load(ELECTRON), JSON.parse(fs.readFileSync(REPO, 'utf8')));
    } finally {
        fs.rmSync(stray);
    }
});

test('a packaged app, with no repo path, reads the file beside contract.js', () => {
    const dir = fs.mkdtempSync(path.join(process.env.TMPDIR || '/tmp', 'packaged-'));
    try {
        const app = path.join(dir, 'a/b/c/app');
        fs.mkdirSync(app, { recursive: true });
        fs.copyFileSync(path.join(ELECTRON, 'contract.js'), path.join(app, 'contract.js'));
        fs.writeFileSync(path.join(app, 'contract.json'), JSON.stringify({ packaged: true }));
        assert.deepEqual(load(app), { packaged: true });
    } finally {
        fs.rmSync(dir, { recursive: true });
    }
});
