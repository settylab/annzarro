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
    // a copy of the layout in a temporary tree, so that no sibling test ever sees the stray file
    const dir = fs.mkdtempSync(path.join(process.env.TMPDIR || '/tmp', 'checkout-'));
    try {
        const electron = path.join(dir, 'annzarro/desktop/electron');
        const agents = path.join(dir, 'static/js/agents');
        fs.mkdirSync(electron, { recursive: true });
        fs.mkdirSync(agents, { recursive: true });
        fs.copyFileSync(path.join(ELECTRON, 'contract.js'), path.join(electron, 'contract.js'));
        fs.copyFileSync(REPO, path.join(agents, 'contract.json'));
        fs.writeFileSync(path.join(electron, 'contract.json'), JSON.stringify({ stale: true }));
        assert.deepEqual(load(electron), JSON.parse(fs.readFileSync(REPO, 'utf8')));
    } finally {
        fs.rmSync(dir, { recursive: true });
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
