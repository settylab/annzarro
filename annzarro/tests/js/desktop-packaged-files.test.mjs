/**
 * The desktop app's packaged file list holds every file the main process requires. electron-builder reads package.json build.files in
 * every build path (the mac script, the CI workflow, desktop/builder.py), so the list is resolved here the way it would be, and the
 * module graph from `main` is walked against it.
 *
 * Run:  node --test annzarro/tests/js/desktop-packaged-files.test.mjs
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const ELECTRON = path.resolve(import.meta.dirname, '../../desktop/electron');
const ROOT = path.resolve(ELECTRON, '../../..');
const pkg = JSON.parse(fs.readFileSync(`${ELECTRON}/package.json`, 'utf8'));

function walk(dir) {
    return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
        e.isDirectory() ? walk(path.join(dir, e.name)).map((f) => `${e.name}/${f}`) : [e.name]);
}

/** The app-relative paths build.files puts in the asar: a bare name counts only when the electron dir holds that file. */
function packaged(entries) {
    const set = new Set();
    for (const entry of entries) {
        if (typeof entry === 'string') {
            if (entry.endsWith('/**/*')) {
                const dir = entry.slice(0, -5);
                for (const f of walk(path.join(ELECTRON, dir))) set.add(`${dir}/${f}`);
            } else if (fs.existsSync(path.join(ELECTRON, entry)) && fs.statSync(path.join(ELECTRON, entry)).isFile()) set.add(entry);
            continue;
        }
        const from = path.resolve(ELECTRON, entry.from);
        const to = path.posix.normalize(entry.to || '.');
        const names = fs.statSync(from).isDirectory() ? walk(from) : [path.basename(from)];
        for (const name of names) {
            if (entry.filter && !entry.filter.includes(name)) continue;
            set.add(path.posix.normalize(`${to}/${name}`));
        }
    }
    return set;
}

/** Local requires of one module, comments dropped. `../` requires leave the app: contract.js's development fallback only. */
function localRequires(file) {
    const code = fs.readFileSync(path.join(ELECTRON, file), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
    return [...code.matchAll(/require\(\s*'(\.\/[^']+)'\s*\)/g)].map((m) => m[1]);
}

function resolveRequire(from, spec) {
    const base = path.posix.normalize(path.posix.join(path.posix.dirname(from), spec));
    return [base, `${base}.js`, `${base}.json`].find((c) => fs.existsSync(path.join(ELECTRON, c)) && fs.statSync(path.join(ELECTRON, c)).isFile()) ?? base;
}

function graph(main) {
    const seen = new Set();
    const todo = [main];
    while (todo.length) {
        const f = todo.pop();
        if (seen.has(f)) continue;
        seen.add(f);
        if (f.endsWith('.js')) for (const spec of localRequires(f)) todo.push(resolveRequire(f, spec));
    }
    return seen;
}

test('the packaged file list holds contract.json', () => {
    assert.ok(packaged(pkg.build.files).has('contract.json'), 'package.json build.files puts no contract.json beside contract.js');
});

test('every file the main process requires is packaged', () => {
    const files = packaged(pkg.build.files);
    const required = graph(pkg.main);
    assert.ok(required.size > 5, `the module graph from ${pkg.main} found only ${required.size} files`);
    const missing = [...required].filter((f) => !files.has(f));
    assert.deepEqual(missing, [], `required by the main process but not in package.json build.files: ${missing.join(', ')}`);
    assert.ok(required.has('contract.json'), 'the walk from main does not reach contract.json through contract.js');
});

test('no build path depends on the build script for the contract', () => {
    const script = fs.readFileSync(path.join(ELECTRON, '../scripts/electron_build.js'), 'utf8');
    assert.doesNotMatch(script, /contract\.json/, 'electron_build.js still handles contract.json: the mac script alone would ship it');
    const invokers = [path.join(ROOT, '.github/workflows/build.yml'), path.join(ROOT, 'annzarro/desktop/builder.py')];
    for (const f of invokers) {
        assert.match(fs.readFileSync(f, 'utf8'), /electron-builder/, `${f} no longer invokes electron-builder directly`);
        assert.doesNotMatch(fs.readFileSync(f, 'utf8'), /contract\.json/, `${f} stages contract.json itself: build.files is the only source`);
    }
});
